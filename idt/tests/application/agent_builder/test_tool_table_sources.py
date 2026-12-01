"""도구 결과 표 → raw 원천 배선 테스트.

excel-report-pivot-sources Design §3.7~§3.9, §8.2 C7~C10.

- tool_table_sources: ToolMessage·도구 원문의 표를 raw_source 항목으로 (도구 이름 무관)
- merge_analysis_sources: 같은 워커(origin)는 교체, 다른 워커는 누적
- _wrap_worker: 표를 analysis_source로 올리되 messages 규약(AIMessage 1건)은 그대로
- collect 노드: 압축(LLM) 전 원문에서 추출 — 압축본은 표가 깨진다
"""

import json
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from src.application.agent_builder.collect_pipeline import (
    CollectPipelinePolicy,
    create_collect_node,
)
from src.application.agent_builder.supervisor_state import merge_analysis_sources
from src.application.agent_builder.tool_table_sources import (
    MAX_TABLE_SOURCES_PER_TURN,
    TOOL_TABLE_SOURCE_TYPE,
    table_sources_from_messages,
    table_sources_from_text,
)
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.domain.llm.interfaces import LLMFactoryInterface

LEDGER = {
    "columns": ["부서", "기간", "계정", "금액"],
    "rows": [["A", "2026-01", "급여", 52000000], ["B", "2026-01", "급여", 48000000]],
    "total": 2,
    "truncated": False,
}
WIKI_MD = (
    "[위키 문서: 데모 원장]\n경로: - | 갱신: 2026-12-01 | 출처유형: manual\n\n"
    "| 부서 | 기간 | 금액 |\n|---|---|---|\n| A | 2026-01 | 1,000 |\n"
)


def _tool_msg(content, name="ledger_query", call_id="c1"):
    return ToolMessage(content=content, name=name, tool_call_id=call_id)


class TestTableSourcesFromText:
    def test_standard_json_entry_shape(self):
        entries = table_sources_from_text(
            json.dumps(LEDGER, ensure_ascii=False),
            origin="db_worker",
            tool_name="ledger_query",
        )
        assert len(entries) == 1
        e = entries[0]
        assert e["origin"] == "db_worker" and e["kind"] == "raw_source"
        assert e["source_type"] == TOOL_TABLE_SOURCE_TYPE
        assert e["excel"]["filename"] == "ledger_query"
        sheet = e["excel"]["sheets"]["ledger_query 표1"]
        assert sheet["columns"] == LEDGER["columns"]
        assert sheet["data"][0] == {
            "부서": "A",
            "기간": "2026-01",
            "계정": "급여",
            "금액": 52000000,
        }
        assert sheet["row_count"] == 2 and sheet["truncated"] is False

    def test_wiki_title_used_for_sheet_name(self):
        entries = table_sources_from_text(
            WIKI_MD, origin="wiki_worker", tool_name="wiki_read"
        )
        assert list(entries[0]["excel"]["sheets"]) == ["데모 원장 표1"]

    def test_no_table_returns_empty(self):
        assert table_sources_from_text("표 없음", origin="w", tool_name="t") == []


class TestTableSourcesFromMessages:
    def test_only_tool_messages(self):
        messages = [
            HumanMessage(content=WIKI_MD),  # 사용자가 붙여 넣은 표는 원천 아님
            AIMessage(content=WIKI_MD),
            _tool_msg(json.dumps(LEDGER)),
        ]
        entries = table_sources_from_messages(messages, origin="w", logger=MagicMock())
        assert len(entries) == 1 and entries[0]["excel"]["filename"] == "ledger_query"

    def test_block_list_content(self):
        msg = _tool_msg([{"type": "text", "text": json.dumps(LEDGER)}])
        entries = table_sources_from_messages([msg], origin="w", logger=MagicMock())
        assert len(entries) == 1

    def test_turn_cap_and_warning(self):
        logger = MagicMock()
        many = {"tables": [LEDGER] * 5}
        messages = [
            _tool_msg(json.dumps(list(many["tables"])), call_id=f"c{i}")
            for i in range(6)
        ]
        entries = table_sources_from_messages(messages, origin="w", logger=logger)
        sheets = sum(len(e["excel"]["sheets"]) for e in entries)
        assert sheets == MAX_TABLE_SOURCES_PER_TURN
        assert any(
            c.args[0] == "tool table sources capped"
            for c in logger.warning.call_args_list
        )

    def test_log_has_counts_not_values(self):
        logger = MagicMock()
        table_sources_from_messages(
            [_tool_msg(json.dumps(LEDGER))], origin="w", logger=logger
        )
        call = logger.info.call_args
        assert call.args[0] == "tool table sources extracted"
        assert call.kwargs["table_count"] == 1 and call.kwargs["row_counts"] == [2]
        assert "52000000" not in repr(logger.mock_calls)


class TestMergeAnalysisSources:  # C8
    def test_same_origin_replaced_others_kept(self):
        a1 = {"origin": "analysis", "v": 1}
        w1 = {"origin": "wiki", "v": 1}
        a2 = {"origin": "analysis", "v": 2}
        state = merge_analysis_sources([], [a1])
        state = merge_analysis_sources(state, [w1])
        state = merge_analysis_sources(state, [a2])
        assert state == [w1, a2]

    def test_none_and_empty(self):
        assert merge_analysis_sources(None, None) == []
        assert merge_analysis_sources([{"origin": "x"}], []) == [{"origin": "x"}]


def _compiler():
    return WorkflowCompiler(
        tool_factory=MagicMock(),
        llm_factory=MagicMock(spec=LLMFactoryInterface),
        logger=MagicMock(),
    )


class _FakeAgent:
    def __init__(self, messages):
        self._messages = messages

    async def ainvoke(self, _payload):
        return {"messages": self._messages}


class TestWrapWorker:  # C7·C10
    @pytest.mark.asyncio
    async def test_tables_lifted_and_message_contract_kept(self):
        trace = [
            HumanMessage(content="질문"),
            AIMessage(content="", name="w"),
            _tool_msg(WIKI_MD, name="wiki_read"),
            AIMessage(content="요약 답변"),
        ]
        node = _compiler()._wrap_worker("wiki_worker", _FakeAgent(trace))
        out = await node({"messages": [HumanMessage(content="질문")], "token_usage": 0})
        assert len(out["messages"]) == 1 and isinstance(out["messages"][0], AIMessage)
        assert out["analysis_source"][0]["origin"] == "wiki_worker"

    @pytest.mark.asyncio
    async def test_no_tables_no_key(self):
        trace = [
            HumanMessage(content="q"),
            _tool_msg("평문 결과"),
            AIMessage(content="a"),
        ]
        node = _compiler()._wrap_worker("w", _FakeAgent(trace))
        out = await node({"messages": [HumanMessage(content="q")], "token_usage": 0})
        assert "analysis_source" not in out


class _Tool:
    def __init__(self, result):
        self.name = "ledger_query"
        self.description = "원장 조회"
        self.mcp_tool_name = "ledger_query"
        self.mcp_input_schema = {"type": "object", "properties": {}}
        self._result = result

    async def ainvoke(self, payload):
        return self._result


class _Structured:
    async def ainvoke(self, _messages, config=None):
        out = MagicMock()
        out.arguments_json = "{}"
        out.grounded = True
        out.missing = ""
        return out


class _LLM:
    def __init__(self):
        self.compress_calls = 0

    def with_structured_output(self, _schema):
        return _Structured()

    async def ainvoke(self, _messages, config=None):
        self.compress_calls += 1
        return AIMessage(content="압축된 요약(표 없음)")


class TestCollectNode:
    @pytest.mark.asyncio
    async def test_tables_extracted_before_compression(self):
        llm = _LLM()
        node = create_collect_node(
            worker_id="db_worker",
            tool=_Tool(json.dumps(LEDGER)),
            pipeline_llm=llm,
            policy=CollectPipelinePolicy(10),
            logger=MagicMock(),
        )
        out = await node(
            {"messages": [HumanMessage(content="원장 조회")], "token_usage": 0}
        )
        assert llm.compress_calls == 1  # 본문은 압축됐지만
        sheet = next(iter(out["analysis_source"][0]["excel"]["sheets"].values()))
        assert sheet["row_count"] == 2  # 원천은 압축 전 원문에서

    @pytest.mark.asyncio
    async def test_failure_or_plain_text_has_no_sources(self):
        node = create_collect_node(
            worker_id="w",
            tool=_Tool("평문"),
            pipeline_llm=_LLM(),
            policy=CollectPipelinePolicy(),
            logger=MagicMock(),
        )
        out = await node({"messages": [HumanMessage(content="q")], "token_usage": 0})
        assert "analysis_source" not in out


class TestRunAgentCapture:  # C9 — 노드 델타가 이어 와도 원천이 누적된다
    def test_chain_end_merges_sources(self):
        from src.application.agent_builder.run_agent_use_case import (
            RunAgentUseCase,
            _StreamState,
        )

        uc = RunAgentUseCase.__new__(RunAgentUseCase)
        uc._tool_access_resolver = None
        uc._logger = MagicMock()
        state = _StreamState()
        wiki = {"origin": "wiki_worker", "kind": "raw_source"}
        analysis = {"origin": "analysis_worker", "kind": "raw_source"}
        for name, src in (("wiki_worker", wiki), ("analysis_worker", analysis)):
            uc._map_chain_end(
                name,
                {"output": {"messages": [], "analysis_source": [src]}},
                set(),
                MagicMock(),
                None,
                state,
            )
        assert state.analysis_source == [wiki, analysis]
        # 최종 전체 상태(top-level)가 와도 결과 동일
        uc._map_chain_end(
            "LangGraph",
            {"output": {"messages": [], "analysis_source": [wiki, analysis]}},
            set(),
            MagicMock(),
            None,
            state,
        )
        assert state.analysis_source == [wiki, analysis]


class TestRejectedTableWarning:  # Analysis G-7
    def test_warns_when_malformed_json_table_skipped(self):
        logger = MagicMock()
        bad = dict(LEDGER, rows=[["A", "2026-01"]])
        entries = table_sources_from_messages(
            [_tool_msg(json.dumps([LEDGER, bad]))], origin="w", logger=logger
        )
        assert len(entries) == 1
        warn = [c for c in logger.warning.call_args_list
                if c.args[0] == "tool table skipped"]
        assert warn and warn[0].kwargs["rejected_count"] == 1
