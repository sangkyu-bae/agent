"""비슷한 과거 거래 고르기 — ma-journal-recall Design §3.1 (R1)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from src.domain.market_analysis.journal_recall import (
    JournalCase,
    RecallMode,
    pick_cases,
)

NOW = datetime(2026, 12, 2, 1, 0)


def _case(jid, symbol="060560", sector=None, regime="strong_bear", days_ago=1):
    return JournalCase(
        journal_id=jid,
        symbol=symbol,
        name=f"종목{symbol}",
        sector=sector,
        entry_regime=regime,
        exit_at=NOW - timedelta(days=days_ago),
        exit_reason="stop",
        profit_rate=Decimal("-9.42"),
        holding_days=0,
        one_line="요약",
        lessons=("교훈1", "교훈2", "교훈3"),
    )


def _ids(picked):
    return [(p.case.journal_id, p.score, p.match) for p in picked]


def test_r1_same_symbol_beats_sector_and_regime():
    cases = [
        _case(1, symbol="005930", sector="전기·전자", regime="neutral"),
        _case(2, symbol="000660", sector="전기·전자", regime="strong_bear"),
        _case(3, symbol="111111", sector=None, regime="strong_bear"),
    ]
    got = pick_cases(cases, symbol="005930", sector="전기·전자", regime="strong_bear")
    assert _ids(got) == [
        (1, 5, ("same_symbol", "same_sector")),
        (2, 3, ("same_sector", "same_regime")),
        (3, 1, ("same_regime",)),
    ]


def test_r1_sector_needs_both_values():
    cases = [_case(1, symbol="000660", sector=None, regime="neutral")]
    assert pick_cases(cases, symbol="005930", sector=None, regime="strong_bear") == []
    assert pick_cases(cases, symbol="005930", sector="전기·전자", regime="bull") == []


def test_r1_zero_score_is_dropped_and_none_regime_does_not_match():
    cases = [_case(1, symbol="000660", regime=None)]
    assert pick_cases(cases, symbol="005930", sector=None, regime=None) == []


def test_r1_ties_break_by_recent_exit_then_id():
    cases = [_case(1, days_ago=5), _case(2, days_ago=1), _case(3, days_ago=1)]
    got = pick_cases(cases, symbol="999999", sector=None, regime="strong_bear")
    assert [p.case.journal_id for p in got] == [3, 2, 1]


def test_r1_limit():
    cases = [_case(i, days_ago=i) for i in range(1, 6)]
    got = pick_cases(cases, symbol="999999", sector=None, regime="strong_bear")
    assert [p.case.journal_id for p in got] == [1, 2, 3]
    one = pick_cases(cases, symbol="x", sector=None, regime="strong_bear", limit=1)
    assert len(one) == 1


def test_modes():
    assert [m.value for m in RecallMode] == ["off", "shadow", "on"]
