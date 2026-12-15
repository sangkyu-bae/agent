"""같은 대화 후속 요청의 원천 표 이어받기.

analysis-source-carryover Design §4, T-6~T-11.
"""

from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage
from src.application.agent_builder.schemas import RunAgentRequest
from src.application.agent_builder.supervisor_nodes import (
    _render_data_context_block,
    build_initial_state,
)
from src.application.agent_builder.supervisor_state import merge_analysis_sources
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy

from tests.application.agent_builder.test_run_agent_raw_source import (
    _PARSED,
    _conv_msg,
    _make_use_case,
    _saved_analysis_data,
)


def _src(origin: str = "wiki_read_worker", parsed: dict | None = None) -> dict:
    return {
        "origin": origin,
        "kind": "raw_source",
        "source_type": "tool_table",
        "excel": parsed or _PARSED,
    }


def _snap(question: str = "엑셀 만들어줘", sources=None, omitted=None) -> dict:
    snap = {
        "version": 1,
        "question": question,
        "items": [
            {
                "origin": "wiki_read_worker",
                "kind": "raw_source",
                "content": "[원천 데이터: vac.xlsx]\n월,잔여\n1월,14",
                "truncated": False,
            }
        ],
    }
    if sources is not None:
        snap["sources"] = sources
    if omitted is not None:
        snap["sources_omitted"] = omitted
    return snap


def _initial_state(mock_graph) -> dict:
    return mock_graph.ainvoke.call_args[0][0]


class TestBuildInitialState:  # T-6
    def test_analysis_source_argument(self):
        config = MagicMock(max_iterations=5, token_limit=0)
        state = build_initial_state(
            [],
            config,
            [],
            analysis_source=[_src()],
            carried_sources_omitted={"cells": 9},
        )
        assert state["analysis_source"] == [_src()]
        assert state["carried_sources_omitted"] == {"cells": 9}

    def test_defaults(self):
        state = build_initial_state([], MagicMock(max_iterations=5, token_limit=0), [])
        assert state["analysis_source"] == []
        assert state["carried_sources_omitted"] is None


class TestReducerReplacesCarried:  # T-9
    def test_same_origin_new_collection_replaces_carried(self):
        carried = {**_src(), "carried_from": "이전 질문"}
        fresh = _src()
        merged = merge_analysis_sources([carried, _src("other")], [fresh])
        assert merged == [_src("other"), fresh]


class TestRestoreOnNextTurn:  # T-7
    @pytest.mark.asyncio
    async def test_latest_snapshot_sources_restored(self):
        existing = [
            _conv_msg(1, "user", "엑셀 만들어줘"),
            _conv_msg(
                2, "assistant", "만들었습니다", analysis_data=_snap(sources=[_src()])
            ),
        ]
        uc, agent, _, mock_graph = _make_use_case(existing_messages=existing)
        req = RunAgentRequest(
            query="소수 둘째 자리로 다시", user_id="user-1", session_id="sess-1"
        )
        await uc.execute(agent.id, req, "req-1")

        state = _initial_state(mock_graph)
        assert [s["origin"] for s in state["analysis_source"]] == ["wiki_read_worker"]
        assert state["analysis_source"][0]["excel"] == _PARSED
        assert state["analysis_source"][0]["carried_from"] == "엑셀 만들어줘"
        assert state["carried_sources_omitted"] is None

    @pytest.mark.asyncio
    async def test_omitted_passed_to_state(self):
        existing = [
            _conv_msg(1, "user", "q"),
            _conv_msg(
                2, "assistant", "a", analysis_data=_snap(omitted={"cells": 300000})
            ),
        ]
        uc, agent, _, mock_graph = _make_use_case(existing_messages=existing)
        req = RunAgentRequest(query="다시", user_id="user-1", session_id="sess-1")
        await uc.execute(agent.id, req, "req-1")
        state = _initial_state(mock_graph)
        assert state["analysis_source"] == []
        assert state["carried_sources_omitted"] == {"cells": 300000}


class TestSaveAtTurnEnd:  # T-8
    @pytest.mark.asyncio
    async def test_sources_saved_without_carried_marker(self):
        carried = {**_src(), "carried_from": "이전 질문"}
        uc, agent, message_repo, _ = _make_use_case(
            final_messages=[AIMessage(content="답변")],
            analysis_source=[carried],
        )
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        data = _saved_analysis_data(message_repo)
        assert data["sources"] == [_src()]
        assert "sources_omitted" not in data

    @pytest.mark.asyncio
    async def test_date_and_nan_cells_saved_as_json(self):
        # analysis-snapshot-json-safe: 원천의 Timestamp·NaN 이 JSON 저장을 깨지 않는다
        import json

        import pandas as pd

        parsed = {"filename": "거래.xlsx", "sheets": {"거래": {
            "columns": ["거래일", "채널"],
            "data": [{"거래일": pd.Timestamp("2026-10-01"), "채널": float("nan")}],
            "row_count": 1,
        }}}
        uc, agent, message_repo, _ = _make_use_case(
            final_messages=[AIMessage(content="답변")],
            analysis_source=[_src(parsed=parsed)],
        )
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        data = _saved_analysis_data(message_repo)
        json.dumps(data, ensure_ascii=False, allow_nan=False)
        rows = data["sources"][0]["excel"]["sheets"]["거래"]["data"]
        assert rows == [{"거래일": "2026-10-01", "채널": None}]

    @pytest.mark.asyncio
    async def test_over_limit_records_omitted(self):
        uc, agent, message_repo, _ = _make_use_case(
            final_messages=[AIMessage(content="답변")],
            analysis_source=[_src()],
            snapshot_policy=AnalysisSnapshotPolicy(source_max_cells=1),
        )
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        data = _saved_analysis_data(message_repo)
        assert "sources" not in data
        assert data["sources_omitted"] == {"cells": 4}


class TestOperationalLogs:  # Act-1 G-1·G-2 (Design §6 E-1·E-2)
    @pytest.mark.asyncio
    async def test_over_limit_logs_info_with_cells(self):
        uc, agent, _, _ = _make_use_case(
            final_messages=[AIMessage(content="답변")],
            analysis_source=[_src()],
            snapshot_policy=AnalysisSnapshotPolicy(source_max_cells=1),
        )
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        calls = [
            c for c in uc._logger.info.call_args_list
            if c.args and c.args[0] == "analysis sources omitted"
        ]
        assert len(calls) == 1 and calls[0].kwargs["cells"] == 4

    @pytest.mark.asyncio
    async def test_within_limit_no_omitted_log(self):
        uc, agent, _, _ = _make_use_case(
            final_messages=[AIMessage(content="답변")], analysis_source=[_src()],
        )
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        assert all(
            not (c.args and c.args[0] == "analysis sources omitted")
            for c in uc._logger.info.call_args_list
        )

    @pytest.mark.asyncio
    async def test_dropped_entries_logged_as_warning(self):
        broken = {"origin": "x", "excel": "not-a-dict"}
        existing = [
            _conv_msg(1, "user", "q"),
            _conv_msg(
                2, "assistant", "a", analysis_data=_snap(sources=[_src(), broken])
            ),
        ]
        uc, agent, _, mock_graph = _make_use_case(existing_messages=existing)
        req = RunAgentRequest(query="다시", user_id="user-1", session_id="sess-1")
        await uc.execute(agent.id, req, "req-1")
        assert len(_initial_state(mock_graph)["analysis_source"]) == 1
        calls = [
            c for c in uc._logger.warning.call_args_list
            if c.args and c.args[0] == "carried sources dropped"
        ]
        assert len(calls) == 1
        assert calls[0].kwargs == {"dropped": 1, "restored": 1}


class TestNoRegression:  # T-11
    @pytest.mark.asyncio
    async def test_no_session_starts_empty(self):
        uc, agent, _, mock_graph = _make_use_case()
        await uc.execute(agent.id, RunAgentRequest(query="q", user_id="user-1"), "r")
        state = _initial_state(mock_graph)
        assert (
            state["analysis_source"] == [] and state["carried_sources_omitted"] is None
        )

    @pytest.mark.asyncio
    async def test_policy_not_injected(self):
        existing = [
            _conv_msg(1, "user", "q"),
            _conv_msg(2, "assistant", "a", analysis_data=_snap(sources=[_src()])),
        ]
        uc, agent, _, mock_graph = _make_use_case(
            existing_messages=existing,
            snapshot_policy=None,
        )
        req = RunAgentRequest(query="다시", user_id="user-1", session_id="sess-1")
        await uc.execute(agent.id, req, "req-1")
        assert _initial_state(mock_graph)["analysis_source"] == []


class TestInventory:  # T-10
    def test_carried_sources_listed(self):
        carried = {**_src(), "carried_from": "엑셀 만들어줘"}
        block = _render_data_context_block([], [carried], None)
        assert "[이전 턴 원천 표]" in block
        assert "wiki_read_worker" in block and "Sheet1 2행×2열" in block
        assert "엑셀 만들어줘" in block
        assert "바로 계산" in block

    def test_omitted_notice(self):
        block = _render_data_context_block([], [], {"cells": 300000})
        assert "다시 수집" in block

    def test_unchanged_without_carry(self):
        assert _render_data_context_block([], [], None) == ""
        assert (
            _render_data_context_block([], [_src()], None) == ""
        )  # 이번 턴 수집분은 표시 안 함
