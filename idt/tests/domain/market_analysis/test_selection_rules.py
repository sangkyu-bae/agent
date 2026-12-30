"""ma-candidate-selection module-2 — 선별 규칙과 특징 (Design §3.2·§3.3, U1~U6)."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
from src.domain.market_analysis.round import RoundCapPolicy, SignaledCandidate
from src.domain.market_analysis.selection_rules import (
    CANDIDATES,
    Features,
    PoolItem,
    SelectionRule,
    StudyBar,
    features_of,
    scan_price,
    select,
)

D = Decimal
EMPTY = Features(None, None, None)
R = SelectionRule


def _item(symbol, n=1, volume=0, features=EMPTY):
    signals = tuple({"rule": f"r{i}"} for i in range(n))
    return PoolItem(SignaledCandidate(symbol, symbol, volume, signals), features)


def _pick(rule, pool, k, taken=(), seed=1):
    return select(rule, pool, k, taken=set(taken), rng=random.Random(seed))


def _bars(closes, *, spread=0, start=date(2026, 11, 2)):
    return [
        StudyBar(start + timedelta(days=i), D(c), D(c) + spread, D(c) - spread, D(c), 9)
        for i, c in enumerate(closes)
    ]


# ── U1 지금 순서 ─────────────────────────────────────────────────────────────


def test_current_matches_round_cap_policy():
    pool = [
        _item("A", 1, 999),
        _item("B", 3, 1),
        _item("C", 3, 50),
        _item("E", 3, 50),
        _item("D", 3, None),
        _item("F", 2, 7),
    ]
    for taken in (set(), {"C"}):
        for k in (1, 3, 6):
            actual = RoundCapPolicy.decide(
                [p.candidate for p in pool],
                analyzed_today=taken,
                held=set(),
                max_per_round=k,
                max_per_day=50,
            )
            assert _pick(R.CURRENT, pool, k, taken) == [
                c.symbol for c in actual.selected
            ]


# ── U2 경계값 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("rule", "field", "limit"),
    [
        (R.NO_OVERHEAT, "ma20_gap_pct", "15"),
        (R.NO_SURGE, "change_pct", "8"),
        (R.NO_VOLATILE, "atr_pct", "8"),
    ],
)
def test_filters_drop_only_above_the_limit(rule, field, limit):
    def item(symbol, n, value):
        values = {"ma20_gap_pct": None, "change_pct": None, "atr_pct": None}
        return _item(symbol, n, 0, Features(**{**values, field: D(value)}))

    over, same, under = D(limit) + D("0.01"), D(limit), D(limit) - D("0.01")
    pool = [item("OVER", 5, over), item("SAME", 4, same), item("UNDER", 3, under)]
    assert _pick(R.CURRENT, pool, 3) == ["OVER", "SAME", "UNDER"]
    assert _pick(rule, pool, 3) == ["SAME", "UNDER"]  # U3 — 모자라도 채우지 않는다
    assert _pick(rule, pool, 1) == ["SAME"]


# ── U3 재료 없음 · 빈 후보 ───────────────────────────────────────────────────


@pytest.mark.parametrize("rule", list(R))
def test_unknown_features_are_kept_and_empty_pool_is_empty(rule):
    assert _pick(rule, [_item("A")], 3) == ["A"]
    assert _pick(rule, [], 3) == []
    assert _pick(rule, [_item("A")], 0) == []
    assert _pick(rule, [_item("A"), _item("B")], 3, taken={"A"}) == ["B"]


def test_fewest_orders_by_signals_then_volume_then_symbol():
    pool = [_item("A", 3, 9), _item("C", 1, 5), _item("B", 1, 5), _item("D", 1, 8)]
    assert _pick(R.FEWEST, pool, 4) == ["D", "B", "C", "A"]


def test_candidates_are_the_three_fixed_rules():
    assert CANDIDATES == (R.NO_OVERHEAT, R.NO_SURGE, R.NO_VOLATILE)


# ── U4 무작위 ────────────────────────────────────────────────────────────────


def test_random_is_reproducible_and_ignores_input_order():
    pool = [_item(f"{i:02d}") for i in range(30)]
    first = _pick(R.RANDOM, pool, 5, seed=3)
    assert first == _pick(R.RANDOM, pool[::-1], 5, seed=3)
    assert len(set(first)) == 5
    assert first != _pick(R.RANDOM, pool, 5, seed=4)


# ── U5 선별 시점 가격 ────────────────────────────────────────────────────────


def _sig(**values):
    return {"rule": "x", "values": values}


@pytest.mark.parametrize(
    ("signals", "prev", "expected"),
    [
        ((_sig(change_pct=3.0), _sig(close=105.0)), "100", "105.0"),  # close 우선
        ((_sig(gap_pct=1), _sig(change_pct=-2.5)), "100", "97.5"),
        ((_sig(close=131.0),), "100", "131.0"),
        ((_sig(close=131.1),), "100", None),  # 가격제한폭 밖 → 수정주가 기준이 다름
        ((_sig(close=68.9),), "100", None),
        # 저장된 전일 종가가 지금 일봉과 다르면 그 비율로 맞춘다 (무상증자·분할)
        ((_sig(close=105.0), _sig(prev_close=100.0)), "50", "52.5"),
        ((_sig(close=520.0), _sig(prev_close=500.0)), "100", "104"),
        ((_sig(close=105.0), _sig(prev_close=0)), "100", "105.0"),
        ((_sig(change_pct=3.0), _sig(prev_close=100.0)), "50", "51.5"),
        ((_sig(change_pct=3.0),), None, None),
        ((_sig(close=105.0),), None, "105.0"),
        ((_sig(close=None), _sig(close=float("nan")), _sig(close=0)), "100", None),
        (({"rule": "x"},), "100", None),
        ((), "100", None),
    ],
)
def test_scan_price(signals, prev, expected):
    got = scan_price(signals, None if prev is None else D(prev))
    assert got == (None if expected is None else D(expected))


# ── U6 특징 ──────────────────────────────────────────────────────────────────


def test_features_match_hand_calculation():
    # 전날까지 20봉 모두 100, 고가 102 · 저가 98 → 변동폭 4
    f = features_of(D(120), _bars([100] * 20, spread=2))
    assert f.change_pct == 20
    assert round(f.ma20_gap_pct, 4) == D("18.8119")  # 120 / 101 - 1
    assert round(f.atr_pct, 4) == D("3.3333")  # 4 / 120


def test_true_range_uses_previous_close():
    f = features_of(D(100), _bars([50] + [100] * 14))
    assert round(f.atr_pct, 4) == D("3.5714")  # 첫날 50 상승, 나머지 0 → 50/14


def test_features_need_enough_bars():
    assert features_of(None, _bars([100] * 30)) == EMPTY
    assert features_of(D(100), []) == EMPTY
    f = features_of(D(100), _bars([100] * 14))
    assert (f.change_pct, f.ma20_gap_pct, f.atr_pct) == (0, None, None)
    f = features_of(D(100), _bars([100] * 15))
    assert f.atr_pct == 0 and f.ma20_gap_pct is None
    assert features_of(D(100), _bars([100] * 19)).ma20_gap_pct == 0
