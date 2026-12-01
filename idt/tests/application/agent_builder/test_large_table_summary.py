"""큰 표 요약 연결 (agent-stream-noise-fix Design §4.3~§4.6, T-8~T-14).

- 원문 보관·추출(module-3): 워커 LLM에는 요약본, 엑셀 원천은 보관한 원문 전체
- 워커 미들웨어(module-4): react·위키 워커 체인 맨 끝에서 ToolMessage 교체
- collect 분기(module-5): 큰 표면 LLM 압축 대신 결정적 요약
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from src.application.agent_builder.collect_pipeline import (
    CollectPipelinePolicy,
    create_collect_node,
)
from src.application.agent_builder.large_table_summary_middleware import (
    LargeTableSummaryMiddleware,
)
from src.application.agent_builder.tool_result_raw import (
    TOOL_RAW_TEXT_KEY,
    raw_tool_text,
)
from src.application.agent_builder.tool_table_sources import (
    table_sources_from_messages,
)
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.application.pii_masking.middleware import PiiMaskingMiddleware
from src.domain.agent_builder.schemas import WorkerDefinition, WorkflowDefinition
from src.domain.llm_model.entity import LlmModel
from src.domain.tabular_source.table_summary_policy import TableSummaryPolicy

POLICY = TableSummaryPolicy(min_rows=50, sample_rows=5)
COLUMNS = ["부서", "기간", "계정", "금액"]


def _ledger(n: int) -> str:
    rows = [
        [f"팀{i % 10}", f"2026-{i % 12 + 1:02d}", "급여", 1000 + i]
        for i in range(n)
    ]
    return json.dumps(
        {"columns": COLUMNS, "rows": rows, "total": n, "truncated": False},
        ensure_ascii=False,
    )


def _tool_msg(content, **kwargs) -> ToolMessage:
    return ToolMessage(
        content=content, name="ledger_query", tool_call_id="c1", **kwargs,
    )


def _request():
    req = MagicMock()
    req.tool_call = {"name": "ledger_query", "args": {}, "id": "c1"}
    return req


def _middleware() -> LargeTableSummaryMiddleware:
    return LargeTableSummaryMiddleware(policy=POLICY, logger=MagicMock())


# ── module-3: 원문 보관 키·추출 ─────────────────────────────────────────────
class TestRawToolText:
    def test_prefers_kept_raw(self):
        msg = _tool_msg("요약", additional_kwargs={TOOL_RAW_TEXT_KEY: "원문"})
        assert raw_tool_text(msg) == "원문"

    def test_falls_back_to_content(self):  # E-4 옛 메시지
        assert raw_tool_text(_tool_msg("본문")) == "본문"

    def test_block_list_content(self):
        msg = _tool_msg([{"type": "text", "text": "블록"}])
        assert raw_tool_text(msg) == "블록"


class TestSourcesUseRaw:  # T-10 / SC-3
    def test_sources_read_full_table_from_kept_raw(self):
        raw = _ledger(358)
        summary = _middleware()._shape(_tool_msg(raw), _request())
        entries = table_sources_from_messages(
            [summary], origin="db_worker", logger=MagicMock(),
        )
        sheet = next(iter(entries[0]["excel"]["sheets"].values()))
        assert sheet["row_count"] == 358


class TestProviderConversion:  # T-12 — 원문이 LLM 입력으로 다시 나가지 않는다
    def _msgs(self):
        ai = AIMessage(content="", tool_calls=[{"name": "t", "args": {}, "id": "c1"}])
        tool = ToolMessage(
            content="SUMMARY", tool_call_id="c1", name="t",
            additional_kwargs={TOOL_RAW_TEXT_KEY: "RAW-ONLY-TEXT"},
        )
        return [HumanMessage(content="q"), ai, tool]

    def test_openai(self):
        from langchain_openai.chat_models.base import _convert_message_to_dict

        converted = [_convert_message_to_dict(m) for m in self._msgs()]
        assert "RAW-ONLY-TEXT" not in json.dumps(converted)
        assert "SUMMARY" in json.dumps(converted)

    def test_anthropic(self):
        from langchain_anthropic.chat_models import _format_messages

        converted = _format_messages(self._msgs())
        assert "RAW-ONLY-TEXT" not in json.dumps(converted, default=str)
        assert "SUMMARY" in json.dumps(converted, default=str)


# ── module-4: 미들웨어 ──────────────────────────────────────────────────────
class TestMiddleware:  # T-8·T-9
    def test_large_table_replaced_and_raw_kept(self):
        raw = _ledger(358)
        original = _tool_msg(raw, artifact={"structured": 1})
        out = _middleware().wrap_tool_call(_request(), lambda _r: original)

        data = json.loads(out.content)
        assert len(data["rows"]) == 5
        assert out.additional_kwargs[TOOL_RAW_TEXT_KEY] == raw
        assert out.artifact == {"structured": 1}
        assert (out.tool_call_id, out.name) == ("c1", "ledger_query")
        assert original.content == raw  # 원본 객체는 바꾸지 않는다

    @pytest.mark.asyncio
    async def test_async_path(self):
        raw = _ledger(120)

        async def handler(_r):
            return _tool_msg(raw)

        out = await _middleware().awrap_tool_call(_request(), handler)
        assert out.additional_kwargs[TOOL_RAW_TEXT_KEY] == raw

    @pytest.mark.parametrize(
        "result",
        [
            _tool_msg(_ledger(50)),
            _tool_msg("평문 결과"),
            _tool_msg(_ledger(358), status="error"),
            _tool_msg("이미 요약", additional_kwargs={TOOL_RAW_TEXT_KEY: _ledger(358)}),
        ],
    )
    def test_untouched_results_are_same_object(self, result):
        assert _middleware().wrap_tool_call(_request(), lambda _r: result) is result

    def test_command_passes_through(self):
        cmd = Command(update={})
        assert _middleware().wrap_tool_call(_request(), lambda _r: cmd) is cmd

    def test_policy_error_keeps_original(self):  # E-1
        mw = _middleware()
        result = _tool_msg(_ledger(358))
        with patch(
            "src.application.agent_builder.large_table_summary_middleware."
            "summarize_large_tables",
            side_effect=RuntimeError("boom"),
        ):
            assert mw.wrap_tool_call(_request(), lambda _r: result) is result

    def test_log_has_counts_not_values(self):
        logger = MagicMock()
        mw = LargeTableSummaryMiddleware(policy=POLICY, logger=logger)
        mw.wrap_tool_call(_request(), lambda _r: _tool_msg(_ledger(358)))
        logged = json.dumps(logger.info.call_args.kwargs, ensure_ascii=False)
        assert "358" in logged and "팀1" not in logged


class TestPiiChainOrder:  # T-13 — PII(바깥) → 요약(안쪽): LLM이 받는 본문은 요약본
    @pytest.mark.asyncio
    async def test_outer_pii_sees_summary(self):
        masker = MagicMock()
        masker.has_orphan = MagicMock(return_value=False)
        pii = PiiMaskingMiddleware(masker=masker, scope=MagicMock())
        mw = _middleware()

        async def tool(_r):
            return _tool_msg(_ledger(358))

        async def inner(r):
            return await mw.awrap_tool_call(r, tool)

        out = await pii.awrap_tool_call(_request(), inner)
        assert len(json.loads(out.content)["rows"]) == 5
        assert TOOL_RAW_TEXT_KEY in out.additional_kwargs


# ── module-4: 컴파일러 배선 (T-14) ───────────────────────────────────────────
def _llm_model() -> LlmModel:
    now = datetime.now(UTC)
    return LlmModel(
        id="m-1", provider="openai", model_name="gpt-4o",
        display_name="GPT-4o", description=None, api_key_env="OPENAI_API_KEY",
        max_tokens=128000, is_active=True, is_default=True,
        created_at=now, updated_at=now,
    )


def _workflow(tool_id: str) -> WorkflowDefinition:
    return WorkflowDefinition(
        supervisor_prompt="프롬프트",
        workers=[WorkerDefinition(
            tool_id=tool_id, worker_id="w0", description="d", sort_order=0,
        )],
        flow_hint="test",
    )


def _compiler(policy) -> WorkflowCompiler:
    tool_factory = MagicMock()
    tool_factory.create = MagicMock(return_value=MagicMock())
    llm_factory = MagicMock()
    llm_factory.create = MagicMock(return_value=MagicMock())
    return WorkflowCompiler(
        tool_factory=tool_factory, llm_factory=llm_factory, logger=MagicMock(),
        table_summary_policy=policy,
    )


async def _worker_middleware(policy, tool_id: str) -> list:
    with patch(
        "src.application.agent_builder.workflow_compiler.create_agent",
        return_value=MagicMock(),
    ) as mock_create:
        await _compiler(policy).compile(_workflow(tool_id), _llm_model(), "req-1")
    return mock_create.call_args.kwargs["middleware"]


class TestCompilerWiring:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_id", ["python_code_executor", "wiki_read"])
    async def test_summary_middleware_last_when_policy_given(self, tool_id):
        middleware = await _worker_middleware(POLICY, tool_id)
        assert isinstance(middleware[-1], LargeTableSummaryMiddleware)
        assert sum(isinstance(m, LargeTableSummaryMiddleware) for m in middleware) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("tool_id", ["python_code_executor", "wiki_read"])
    async def test_no_summary_middleware_without_policy(self, tool_id):
        middleware = await _worker_middleware(None, tool_id)
        assert not any(isinstance(m, LargeTableSummaryMiddleware) for m in middleware)


# ── module-5: collect 분기 (T-11) ────────────────────────────────────────────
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
        return AIMessage(content="압축된 요약")


async def _collect(result: str, llm: _LLM, table_policy, logger=None) -> dict:
    node = create_collect_node(
        worker_id="db_worker",
        tool=_Tool(result),
        pipeline_llm=llm,
        policy=CollectPipelinePolicy(10),
        logger=logger or MagicMock(),
        table_policy=table_policy,
    )
    state = {"messages": [HumanMessage(content="원장 조회")], "token_usage": 0}
    return await node(state)


def _body(out: dict) -> str:
    return out["messages"][-1].content


class TestCollectSummary:
    @pytest.mark.asyncio
    async def test_large_table_uses_summary_not_llm(self):
        llm = _LLM()
        out = await _collect(_ledger(358), llm, POLICY)
        assert llm.compress_calls == 0
        assert '"shown_rows": 5' in _body(out)
        sheet = next(iter(out["analysis_source"][0]["excel"]["sheets"].values()))
        assert sheet["row_count"] == 358  # 원천은 원문 전체

    @pytest.mark.asyncio
    async def test_small_or_plain_result_keeps_compression_path(self):
        llm = _LLM()
        await _collect("평문 " * 20, llm, POLICY)
        assert llm.compress_calls == 1

    @pytest.mark.asyncio
    async def test_no_policy_keeps_existing_behavior(self):
        llm = _LLM()
        out = await _collect(_ledger(358), llm, None)
        assert llm.compress_calls == 1
        assert "압축된 요약" in _body(out)

    @pytest.mark.asyncio
    async def test_summary_failure_falls_back_to_compression(self):  # G-5 / E-1
        llm = _LLM()
        with patch(
            "src.application.agent_builder.collect_pipeline.summarize_large_tables",
            side_effect=RuntimeError("boom"),
        ):
            out = await _collect(_ledger(358), llm, POLICY)
        assert llm.compress_calls == 1
        sheet = next(iter(out["analysis_source"][0]["excel"]["sheets"].values()))
        assert sheet["row_count"] == 358

    @pytest.mark.asyncio
    async def test_summary_logged_with_counts_not_values(self):  # G-4
        logger = MagicMock()
        await _collect(_ledger(358), _LLM(), POLICY, logger=logger)
        calls = [
            c for c in logger.info.call_args_list
            if c.args and c.args[0] == "collect_node tables summarized"
        ]
        assert len(calls) == 1
        assert calls[0].kwargs["rows_total"] == 358
        assert "팀1" not in json.dumps(calls[0].kwargs, ensure_ascii=False)
