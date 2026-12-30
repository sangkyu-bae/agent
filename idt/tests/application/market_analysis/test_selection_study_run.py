"""ma-candidate-selection module-4 — 기록과 일봉을 비교 결과로 조립 (Design §5·§6)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from src.application.market_analysis.selection_study_run import (
    StudyInput,
    build_report,
    parse_bars,
)
from src.domain.market_analysis.selection_rules import (
    CANDIDATES,
    SelectionRule,
    StudyBar,
)
from src.domain.market_analysis.selection_study import (
    EXIT,
    ExitAssumption,
    PriceMode,
    StudyRound,
    StudyRow,
)
from src.domain.market_analysis.selection_verdict import CONFIRM_FROM, Verdict

D = Decimal
ASSUME = ExitAssumption(D(5), D(8), D(5))


def _bars(start, growth, count=60):
    return [
        StudyBar(start + timedelta(days=i), *(D(100) + D(growth) * i,) * 4, 10)
        for i in range(count)
    ]


def _input(day=CONFIRM_FROM, days=3, **changes):
    start = day - timedelta(days=30)
    rows = (
        StudyRow("A", "A", ({"rule": "x"}, {"rule": "y"}), "done", 5),
        StudyRow("B", "B", ({"rule": "x"},), "over_cap", 9),
        StudyRow("C", "C", ({"rule": "x"},), "over_cap", 1),
    )
    base = {
        "since": day,
        "rounds": [
            StudyRound(i + 1, day + timedelta(days=i), rows) for i in range(days)
        ],
        "regimes": {day: "bear"},
        "bars": {
            "A": _bars(start, 0),
            "B": _bars(start, 1),
            "C": _bars(start, "0.5"),
        },
        "price_mode": PriceMode.SCAN,
        "assume": ASSUME,
        "failed": (),
    }
    return StudyInput(**{**base, **changes})


def test_report_covers_every_rule_and_the_actual_picks():
    r = build_report(_input())
    assert [line.rule for line in r.lines] == [None, *SelectionRule]
    assert [c.rule for c in r.comparisons] == [
        x for x in SelectionRule if x is not SelectionRule.CURRENT
    ]
    assert set(r.comparisons[0].by_horizon) == {5, 10, 20}
    assert set(r.judgements) == set(CANDIDATES)
    assert (r.first_day, r.rounds, r.days) == (CONFIRM_FROM, 3, 3)
    assert r.regime_days == {"bear": 1, "unknown": 2}
    assert r.match.recorded == (3, 3)
    assert r.volume_fallback_rounds == 0
    assert {line.picked for line in r.lines} == {3}


def test_line_values_and_gap_to_the_pool():
    r = build_report(_input(days=1))
    current = next(x for x in r.lines if x.rule is SelectionRule.CURRENT).metrics
    fewest = next(x for x in r.lines if x.rule is SelectionRule.FEWEST).metrics
    # 판단일은 31번째 봉: A 100 → 100, B 130 → 135, C 115 → 117.5
    assert current[5].mean == pytest.approx(-0.25)
    assert fewest[5].mean == pytest.approx(5 / 130 * 100 - 0.25)
    assert fewest[5].vs_pool == pytest.approx(5 / 130 * 100 - 2.5 / 115 * 100)
    assert (current[5].days, current[EXIT].days, current[EXIT].vs_pool) == (1, 1, None)


def test_verdict_is_withheld_when_conditions_are_not_met():
    def verdicts(**changes):
        return {j.verdict for j in build_report(_input(**changes)).judgements.values()}

    assert verdicts() == {Verdict.WAIT}
    assert verdicts(failed=("C",)) == {Verdict.EXPLORE}  # 3종목 중 1 > 5%
    assert verdicts(price_mode=PriceMode.CLOSE) == {Verdict.EXPLORE}
    assert verdicts(day=CONFIRM_FROM - timedelta(days=1)) == {Verdict.EXPLORE}
    assert verdicts(since=CONFIRM_FROM + timedelta(days=1)) == {Verdict.EXPLORE}


def test_rounds_without_analysis_are_not_counted_as_days():
    idle = StudyRound(
        99,
        CONFIRM_FROM + timedelta(days=9),
        (StudyRow("A", "A", (), "over_cap", None),),
    )
    r = build_report(_input(rounds=[*_input().rounds, idle]))
    assert (r.rounds, r.days) == (3, 3)


def test_same_input_gives_the_same_report():
    assert build_report(_input()) == build_report(_input())


# ── 일봉 읽기 ────────────────────────────────────────────────────────────────


def _raw(ts, **changes):
    row = {"open": "1", "high": "3", "low": "1", "close": "2", "volume": 5}
    return {"ts": ts, **row, **changes}


def test_parse_bars_keeps_confirmed_valid_bars_in_order():
    rows = [
        _raw("2026-12-03"),
        _raw("2026-12-01", volume=None),
        _raw("2026-12-02", high="0"),
        _raw("2026-12-04", provisional=True),
        _raw("이상한 날짜"),
        "문자열",
    ]
    bars = parse_bars(rows)
    assert [b.day.day for b in bars] == [1, 3]
    assert (bars[0].volume, bars[1].volume, bars[1].high) == (0, 5, 3)
    assert parse_bars(None) == []
