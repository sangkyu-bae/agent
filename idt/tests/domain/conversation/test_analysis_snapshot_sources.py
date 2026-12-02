"""구조 원천 저장·복원 규칙 (analysis-source-carryover Design §3.2, T-1~T-5)."""

from datetime import datetime

from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy
from src.domain.conversation.entities import ConversationMessage
from src.domain.conversation.value_objects import (
    AgentId,
    MessageRole,
    SessionId,
    TurnIndex,
    UserId,
)


def _sheet(rows: int, cols: int) -> dict:
    columns = [f"c{i}" for i in range(cols)]
    data = [{c: r for c in columns} for r in range(rows)]
    return {"columns": columns, "data": data, "row_count": rows, "truncated": False}


def _source(origin: str, rows: int = 144, cols: int = 5) -> dict:
    return {
        "origin": origin,
        "kind": "raw_source",
        "source_type": "tool_table",
        "excel": {"filename": origin, "sheets": {"표1": _sheet(rows, cols)}},
    }


def _snapshot(question: str = "q") -> dict:
    return {
        "version": 1,
        "question": question,
        "items": [
            {"origin": "w", "kind": "raw_source", "content": "x", "truncated": False}
        ],
    }


def _msg(turn: int, data: dict | None, role: MessageRole = MessageRole.ASSISTANT):
    return ConversationMessage(
        id=None,
        user_id=UserId("u1"),
        session_id=SessionId("s1"),
        agent_id=AgentId.super(),
        role=role,
        content=f"m{turn}",
        turn_index=TurnIndex(turn),
        created_at=datetime(2026, 12, 2),
        analysis_data=data,
    )


POLICY = AnalysisSnapshotPolicy(source_max_cells=1000)


class TestCountCells:  # T-1
    def test_sum_rows_times_columns(self):
        two_sheets = _source("w")
        two_sheets["excel"]["sheets"]["표2"] = _sheet(10, 3)
        assert AnalysisSnapshotPolicy.count_cells([two_sheets]) == 144 * 5 + 30

    def test_malformed_entries_count_zero(self):
        assert AnalysisSnapshotPolicy.count_cells([{}, {"excel": None}, "x"]) == 0


class TestAttachSources:  # T-2·T-3
    def test_within_limit_stores_sources_without_carried_marker(self):
        src = {**_source("w"), "carried_from": "이전 질문"}
        out = POLICY.attach_sources(_snapshot(), [src])
        assert "sources_omitted" not in out
        assert out["sources"] == [_source("w")]
        assert "carried_from" in src  # 입력은 바꾸지 않는다

    def test_over_limit_records_omitted(self):
        out = POLICY.attach_sources(_snapshot(), [_source("w", rows=300, cols=5)])
        assert "sources" not in out
        assert out["sources_omitted"] == {"cells": 1500}

    def test_no_sources_or_no_snapshot(self):
        snap = _snapshot()
        assert POLICY.attach_sources(snap, []) == snap
        assert "sources" not in POLICY.attach_sources(snap, [])
        assert POLICY.attach_sources(None, [_source("w")]) is None

    def test_default_limit_is_200k(self):
        assert AnalysisSnapshotPolicy()._source_max_cells == 200_000


class TestLatestSources:  # T-4·T-5
    def test_only_latest_snapshot_with_carried_marker(self):
        old = {**_snapshot("첫 질문"), "sources": [_source("old")]}
        new = {**_snapshot("둘째 질문"), "sources": [_source("new")]}
        msgs = [
            _msg(1, None, MessageRole.USER),
            _msg(2, old),
            _msg(3, None, MessageRole.USER),
            _msg(4, new),
        ]
        sources, omitted = POLICY.latest_sources(msgs)
        assert omitted is None
        assert [s["origin"] for s in sources] == ["new"]
        assert sources[0]["carried_from"] == "둘째 질문"

    def test_latest_omitted(self):
        new = {**_snapshot(), "sources_omitted": {"cells": 500000}}
        sources, omitted = POLICY.latest_sources([_msg(2, new)])
        assert sources == [] and omitted == {"cells": 500000}

    def test_latest_without_keys_does_not_fall_back_to_older(self):
        old = {**_snapshot(), "sources": [_source("old")]}
        msgs = [_msg(2, old), _msg(4, _snapshot())]
        assert POLICY.latest_sources(msgs) == ([], None)

    def test_malformed_entries_dropped(self):
        bad = {**_snapshot(), "sources": [_source("ok"), "x", {"origin": "y"}]}
        sources, _ = POLICY.latest_sources([_msg(2, bad)])
        assert [s["origin"] for s in sources] == ["ok"]

    def test_no_snapshot(self):
        assert POLICY.latest_sources([_msg(1, None, MessageRole.USER)]) == ([], None)
