"""agent-run-memory-extraction §4.5 — 정밀도 집계 스크립트 (T-15·16)."""
import re
from pathlib import Path

from scripts.memory_extraction_precision import PathSummary, render, summarize


def test_t15_groups_by_path_and_rates_approval() -> None:
    rows = [
        ("agent", "active", 3),
        ("agent", "rejected", 1),
        ("agent", "pending", 2),
        ("general-chat", "active", 1),
        ("general-chat", "expired", 4),
        ("unknown", "pending", 1),
    ]
    by_path = {s.path: s for s in summarize(rows)}

    assert by_path["agent"] == PathSummary(
        path="agent", pending=2, active=3, rejected=1, expired=0,
    )
    assert by_path["agent"].approval_rate == 0.75
    assert by_path["general-chat"].approval_rate == 1.0
    # 분모(승인+거절) 0 이면 비율 없음
    assert by_path["unknown"].approval_rate is None


def test_t15_paths_are_ordered_and_unknown_status_ignored() -> None:
    rows = [
        ("unknown", "pending", 1),
        ("agent", "weird", 9),
        ("general-chat", "active", 1),
    ]
    summaries = summarize(rows)
    assert [s.path for s in summaries] == ["general-chat", "agent", "unknown"]
    assert summaries[1].total == 0


def test_render_mentions_deleted_rows_limit() -> None:
    text = render(summarize([("agent", "active", 1)]), days=30)
    assert "agent" in text
    assert "삭제" in text  # 삭제된 후보는 집계에 없다는 한계 표기
    assert "-" in render(summarize([("agent", "pending", 1)]), days=30)


def test_t16_script_is_read_only() -> None:
    root = Path(__file__).resolve().parents[2]
    src = (root / "scripts" / "memory_extraction_precision.py").read_text(
        encoding="utf-8"
    )
    assert not re.search(r"\b(INSERT|UPDATE|DELETE)\b", src, re.IGNORECASE)
    assert ".commit(" not in src and ".add(" not in src


def test_join_pins_collation() -> None:
    """로컬 실측: agent_memory(0900_ai_ci)·ai_run(unicode_ci) 정렬 규칙이 달라
    조인이 1267 오류로 실패했다 — 조인 조건에 정렬 규칙을 명시한다."""
    from scripts.memory_extraction_precision import _QUERY

    assert "COLLATE utf8mb4_unicode_ci" in str(_QUERY)


def test_render_is_cp949_safe() -> None:
    """Windows 콘솔(cp949)에서 UnicodeEncodeError 가 나지 않는다(로컬 실측 결함)."""
    render(summarize([("agent", "active", 1)]), days=30).encode("cp949")


def test_join_accepts_legacy_runid_repr() -> None:
    """Act-1 G-1: 수정 전 일반 채팅이 저장한 "RunId(value='<uuid>')" 도 조인한다."""
    from scripts.memory_extraction_precision import _QUERY

    sql = str(_QUERY)
    assert "RunId(value=" in sql
    assert "SUBSTRING(m.source_run_id, 14, 36)" in sql
