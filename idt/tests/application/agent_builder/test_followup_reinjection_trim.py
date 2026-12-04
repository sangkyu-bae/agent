"""후속 턴 재주입 축소.

followup-reinjection-trim Design §3.2~3.3, T-4~T-10.
"""
import pytest
from langchain_core.messages import AIMessage
from src.application.agent_builder.schemas import RunAgentRequest
from src.application.agent_builder.search_pipeline import is_search_result
from src.application.agent_builder.supervisor_nodes import _render_data_context_block
from src.domain.conversation.analysis_snapshot_policy import (
    REINJECTED_MARKER,
    AnalysisSnapshotPolicy,
)

from tests.application.agent_builder.test_run_agent_raw_source import (
    _conv_msg,
    _make_use_case,
    _saved_analysis_data,
)

# Act-2: 축소는 글자 사본이 이미 잘리는 큰 원천만 — 200행 상한을 넘는 250행 표
ROWS = 250


def _excel() -> dict:
    data = [{"지점": f"지점{i}", "실적": i} for i in range(ROWS)]
    return {
        "filename": "wiki_read",
        "sheets": {
            "표1": {"columns": ["지점", "실적"], "data": data, "row_count": ROWS},
        },
    }


def _src(origin: str = "wiki_read_worker") -> dict:
    return {"origin": origin, "kind": "raw_source", "source_type": "tool_table",
            "excel": _excel()}


def _full_text() -> str:
    return AnalysisSnapshotPolicy().render_raw_source(_excel())


def _snap(question="엑셀 만들어줘", origin="wiki_read_worker", sources=True,
          extra_items=None) -> dict:
    snap = {
        "version": 1, "question": question,
        "items": [{"origin": origin, "kind": "raw_source", "content": _full_text(),
                   "truncated": False}, *(extra_items or [])],
    }
    if sources:
        snap["sources"] = [_src(origin)]
    return snap


def _existing(*snaps) -> list:
    msgs = []
    turn = 1
    for snap in snaps:
        msgs.append(_conv_msg(turn, "user", snap["question"]))
        msgs.append(
            _conv_msg(turn + 1, "assistant", "만들었습니다", analysis_data=snap)
        )
        turn += 2
    return msgs


async def _injected(existing, **kwargs) -> list:
    uc, agent, _, mock_graph = _make_use_case(existing_messages=existing, **kwargs)
    req = RunAgentRequest(query="다시 만들어줘", user_id="user-1", session_id="sess-1")
    await uc.execute(agent.id, req, "req-1")
    state = mock_graph.ainvoke.call_args[0][0]
    return [m for m in state["messages"] if is_search_result(m)], state


class TestTrimCarried:  # T-4, T-7
    @pytest.mark.asyncio
    async def test_carried_raw_becomes_preview(self):
        injected, state = await _injected(_existing(_snap()))
        assert len(injected) == 1
        body = injected[0].content
        assert REINJECTED_MARKER in body and "(질문: 엑셀 만들어줘)" in body
        assert "지점4,4" in body and "지점5,5" not in body
        assert "전체 250행은 엑셀 생성 단계에 구조로 전달됩니다" in body
        assert len(body) < len(_full_text()) // 3
        assert [s["origin"] for s in state["analysis_source"]] == ["wiki_read_worker"]


class TestSmallSourceKept:  # Act-2 (Check G-1 후속)
    @pytest.mark.asyncio
    async def test_small_source_keeps_full_text(self):
        small = {"filename": "wiki_read", "sheets": {"표1": {
            "columns": ["지점", "실적"],
            "data": [{"지점": f"지점{i}", "실적": i} for i in range(144)],
            "row_count": 144,
        }}}
        policy = AnalysisSnapshotPolicy()
        full = policy.render_raw_source(small)
        snap = {
            "version": 1, "question": "엑셀 만들어줘",
            "items": [{"origin": "wiki_read_worker", "kind": "raw_source",
                       "content": full, "truncated": False}],
            "sources": [{"origin": "wiki_read_worker", "kind": "raw_source",
                         "excel": small}],
        }
        injected, state = await _injected(_existing(snap))
        assert "지점143,143" in injected[0].content
        assert "구조로 전달됩니다" not in injected[0].content
        assert len(state["analysis_source"]) == 1


class TestUnchanged:  # T-5, T-10
    @pytest.mark.asyncio
    async def test_no_sources_keeps_full_text(self):
        injected, _ = await _injected(_existing(_snap(sources=False)))
        assert "지점143,143" in injected[0].content

    @pytest.mark.asyncio
    async def test_non_raw_item_untouched(self):
        search = {"origin": "web_search_worker", "kind": "search_result",
                  "content": "검색 본문 그대로", "truncated": False}
        injected, _ = await _injected(_existing(_snap(extra_items=[search])))
        bodies = [m.content for m in injected]
        assert any("검색 본문 그대로" in b for b in bodies)

    @pytest.mark.asyncio
    async def test_omitted_keeps_full_text(self):
        snap = _snap(sources=False)
        snap["sources_omitted"] = {"cells": 300000}
        injected, _ = await _injected(_existing(snap))
        assert "지점143,143" in injected[0].content

    @pytest.mark.asyncio
    async def test_policy_not_injected(self):
        injected, _ = await _injected(_existing(_snap()), snapshot_policy=None)
        assert injected == []


class TestSameOriginTwoSnapshots:  # T-6
    @pytest.mark.asyncio
    async def test_only_latest_kept_as_preview(self):
        injected, _ = await _injected(
            _existing(_snap("첫 질문"), _snap("두 번째 질문"))
        )
        raw = [m.content for m in injected if "원천 데이터" in m.content]
        assert len(raw) == 1
        assert "(질문: 두 번째 질문)" in raw[0]
        assert "지점143,143" not in raw[0]


class TestSnapshotSavedInFull:  # T-8
    @pytest.mark.asyncio
    async def test_next_snapshot_has_full_raw_text(self):
        uc, agent, message_repo, _ = _make_use_case(
            existing_messages=_existing(_snap()),
            final_messages=[AIMessage(content="답변")],
            analysis_source=[_src()],
        )
        req = RunAgentRequest(query="다시", user_id="user-1", session_id="sess-1")
        await uc.execute(agent.id, req, "r")
        data = _saved_analysis_data(message_repo)
        raw = [it for it in data["items"] if it["kind"] == "raw_source"]
        assert "지점143,143" in raw[0]["content"]


class TestInventoryGuide:  # T-9
    def test_value_question_guide(self):
        carried = {**_src(), "carried_from": "엑셀 만들어줘"}
        block = _render_data_context_block([], [carried], None)
        assert "개별 값" in block and "계산 워커" in block
