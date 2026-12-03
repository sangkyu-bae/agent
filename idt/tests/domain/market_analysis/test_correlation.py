"""ma-correlation-guard §3.1 — 일간 수익률·상관·묶음 판정 (C1·C2)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from src.domain.market_analysis.correlation import (
    CorrelationMode,
    assess_correlation,
    daily_returns,
    pair_correlation,
)
from src.domain.market_analysis.judgement_facts import JudgementParams


def _days(n: int, start: date = date(2026, 6, 1)) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def _closes(prices: list[float], days: list[str] | None = None):
    days = days or _days(len(prices))
    return tuple(zip(days, prices, strict=True))


def _walk(n: int, seed: int) -> list[float]:
    """결정적 가격 경로 — 날마다 다른 수익률."""
    price, out = 100.0, []
    for i in range(n):
        step = ((i * 7 + seed * 13) % 11 - 5) / 100
        price *= 1 + step
        out.append(round(price, 4))
    return out


# C1 — 계산


def test_daily_returns_keyed_by_day():
    r = daily_returns(_closes([100.0, 110.0, 99.0], ["d1", "d2", "d3"]))
    assert r == pytest.approx({"d2": 0.1, "d3": -0.1})


def test_identical_paths_correlate_to_one():
    a = _closes(_walk(70, 1))
    corr, overlap, note = pair_correlation(a, a, window=60, min_overlap=40)
    assert corr == pytest.approx(1.0)
    assert (overlap, note) == (60, None)


def test_opposite_returns_correlate_to_minus_one():
    up = _walk(70, 2)
    down = [100.0]
    for prev, cur in zip(up, up[1:], strict=False):
        down.append(down[-1] * (1 - (cur / prev - 1)))
    corr, _, _ = pair_correlation(_closes(up), _closes(down), window=60, min_overlap=40)
    assert corr == pytest.approx(-1.0)


def test_only_common_days_count():
    days = _days(70)
    a = _closes(_walk(70, 3), days)
    b = _closes(_walk(70, 3)[::2], days[::2])  # 이틀에 하루만 있음
    _, overlap, note = pair_correlation(a, b, window=60, min_overlap=10)
    # b 수익률 34개 중 a 와 날짜가 겹치는 것만 센다
    assert overlap == len(set(daily_returns(a)) & set(daily_returns(b)))
    assert note is None


def test_too_few_common_days_is_insufficient():
    a = _closes(_walk(40, 4))  # 수익률 39개
    corr, overlap, note = pair_correlation(a, a, window=60, min_overlap=40)
    assert (corr, overlap, note) == (None, 39, "insufficient")


def test_flat_series_is_insufficient():
    flat = _closes([100.0] * 70)
    corr, _, note = pair_correlation(
        _closes(_walk(70, 5)), flat, window=60, min_overlap=40
    )
    assert (corr, note) == (None, "insufficient")


def test_missing_held_bars_is_unavailable():
    corr, overlap, note = pair_correlation(
        _closes(_walk(70, 6)), None, window=60, min_overlap=40
    )
    assert (corr, overlap, note) == (None, 0, "bars_unavailable")


def test_window_uses_latest_days_only():
    """앞 30일은 반대, 뒤 60일은 같음 → window 60 이면 1.0."""
    tail = _walk(61, 7)
    head_a, head_b = _walk(30, 8), _walk(30, 9)
    a = _closes(head_a + [p * head_a[-1] / tail[0] for p in tail])
    b = _closes(head_b + [p * head_b[-1] / tail[0] for p in tail])
    corr, overlap, _ = pair_correlation(a, b, window=60, min_overlap=40)
    assert overlap == 60
    assert corr == pytest.approx(1.0)


# C2 — 판정


def _assess(held, threshold=0.7, max_held=1, target=None):
    target = target or _closes(_walk(70, 1))
    return assess_correlation(
        target, held, window=60, threshold=threshold, max_held=max_held
    )


def test_correlated_holding_blocks_with_reason():
    same = _closes(_walk(70, 1))
    other = _closes(_walk(70, 4))
    a = _assess({"000660": same, "035720": other})
    assert a.correlated == ("000660",)
    assert a.would_block is True
    assert a.reason == "CORRELATION_LIMIT(000660 1.00)"
    assert [p.symbol for p in a.pairs][0] == "000660"


def test_threshold_is_inclusive():
    same = _closes(_walk(70, 1))
    a = _assess({"000660": same}, threshold=1.0)
    assert a.correlated == ("000660",)


def test_max_held_two_needs_two_correlated():
    same = _closes(_walk(70, 1))
    a = _assess({"000660": same}, max_held=2)
    assert a.correlated == ("000660",)
    assert (a.would_block, a.reason) == (False, None)
    b = _assess({"000660": same, "005930": same}, max_held=2)
    assert b.would_block is True
    assert b.reason == "CORRELATION_LIMIT(000660 1.00, 005930 1.00)"


def test_undetermined_pairs_are_not_correlated_and_sort_last():
    a = _assess({"999999": None, "000660": _closes(_walk(70, 4))})
    assert a.correlated == ()
    assert a.would_block is False
    assert [p.symbol for p in a.pairs] == ["000660", "999999"]
    assert a.pairs[1].note == "bars_unavailable"


def test_no_holdings():
    a = _assess({})
    assert (a.pairs, a.correlated, a.would_block, a.reason) == ((), (), False, None)


def test_record_rounds_to_two_decimals():
    a = _assess({"000660": _closes(_walk(70, 4))})
    corr = a.pairs[0].corr
    assert corr is not None and round(corr, 2) == corr


def test_modes():
    assert [m.value for m in CorrelationMode] == ["off", "shadow", "live"]


# §3.2 — 판단 임계값 3키


def test_params_defaults_and_ranges():
    p = JudgementParams()
    assert (p.correlation_window, p.correlation_max_held) == (60, 1)
    assert str(p.correlation_threshold) == "0.70"
    got = JudgementParams.from_dict(
        {"correlation_window": 120, "correlation_threshold": "0.8"}
    )
    assert got.correlation_window == 120
    for bad in (
        {"correlation_window": 19},
        {"correlation_window": 250},
        {"correlation_threshold": "0.49"},
        {"correlation_threshold": "0.96"},
        {"correlation_max_held": 0},
        {"correlation_max_held": 6},
    ):
        with pytest.raises(ValueError):
            JudgementParams.from_dict(bad)
