"""ma-candidate-selection module-3 — 회차 재현과 수익률 (Design §3.4~§3.6, U7~U9)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from src.domain.market_analysis.selection_rules import SelectionRule, StudyBar
from src.domain.market_analysis.selection_study import (
    EXIT,
    ExitAssumption,
    Market,
    PriceMode,
    RetState,
    StudyRound,
    StudyRow,
    actual_picks,
    build_pool,
    daily_values,
    exit_return,
    horizon_return,
    match_rate,
    picked_count,
    pool_medians,
    replay,
)

D = Decimal
R = SelectionRule
DAY = date(2026, 12, 1)
ASSUME = ExitAssumption(D(5), D(8), D(5))


def _bar(i, close, *, o=None, h=None, low=None, volume=100, base=DAY):
    c = D(close)
    pick = lambda v: c if v is None else D(v)  # noqa: E731
    return StudyBar(base + timedelta(days=i), pick(o), pick(h), pick(low), c, volume)


def _row(symbol, status="over_cap", n=1, volume=None, signals=None):
    signals = signals or tuple({"rule": f"r{i}", "values": {}} for i in range(n))
    return StudyRow(symbol, symbol, signals, status, volume)


def _pool(rows, bars=None, *, rid=1, day=DAY, mode=PriceMode.SCAN):
    return build_pool(StudyRound(rid, day, tuple(rows)), Market(bars or {}), mode)


# ── 후보 만들기 (§3.3 · §3.4) ────────────────────────────────────────────────


def test_pool_drops_held_keeps_duplicate_and_counts_k():
    p = _pool(
        [
            _row("A", "done"),
            _row("B", "failed"),
            _row("C"),
            _row("D", "duplicate"),
            _row("E", "held"),
        ]
    )
    assert [i.candidate.symbol for i in p.items] == ["A", "B", "C", "D"]
    assert (p.k, p.actual, p.duplicate) == (2, ("A", "B"), frozenset({"D"}))


def test_volume_source_is_one_per_round():
    bars = {s: [_bar(0, 100, volume=v)] for s, v in (("A", 11), ("B", 22))}
    stored = _pool([_row("A", volume=5), _row("B")], bars)
    assert [i.candidate.volume for i in stored.items] == [5, None]
    assert stored.volume_recorded is True
    old = _pool([_row("A"), _row("B")], bars)
    assert [i.candidate.volume for i in old.items] == [11, 22]
    assert old.volume_recorded is False


def test_scan_price_ignores_the_day_bar_and_fallback_is_counted():
    prior = [_bar(-i, 100) for i in range(20, 0, -1)]
    known = _row("A", signals=({"rule": "x", "values": {"close": 110.0}},))
    rows = [known, _row("B")]
    seen = []
    for close in (105, 129):
        bars = {s: [*prior, _bar(0, close)] for s in ("A", "B")}
        p = _pool(rows, bars)
        seen.append(p.items[0].features)
        assert p.items[1].features.change_pct == close - 100
        assert p.price_fallback == 1
    assert seen[0] == seen[1] and seen[0].change_pct == 10
    by_close = _pool(rows, bars, mode=PriceMode.CLOSE)
    assert by_close.items[0].features.change_pct == 29


def test_missing_bars_stay_in_pool_and_are_counted():
    p = _pool([_row("A"), _row("B")], {"A": [_bar(0, 100)]})
    assert len(p.items) == 2 and p.no_features == 2


# ── U7 재현 ──────────────────────────────────────────────────────────────────


def test_replay_excludes_the_rules_own_earlier_picks():
    first = _pool([_row("A", "done", 3), _row("B", n=2), _row("C", n=1)], rid=1)
    second = _pool([_row("A", "duplicate", 3), _row("B", "done", 2), _row("C")], rid=2)
    nextday = _pool([_row("A", "done", 3)], rid=3, day=DAY + timedelta(days=1))
    pools = [nextday, second, first]  # 입력 순서와 관계없다
    assert replay(pools, R.CURRENT) == {
        DAY: (("A", "B"),),
        DAY + timedelta(days=1): (("A",),),
    }
    # 신호 적은 순은 C 를 먼저 고르고, 실제로는 분석된 A 도 뒤 회차 후보로 남는다
    assert replay(pools, R.FEWEST)[DAY] == (("C", "B"),)


def test_replay_skips_rounds_without_analysis():
    assert replay([_pool([_row("A")])], R.CURRENT) == {}


def test_random_replay_draws_many_times_with_a_fixed_seed():
    p = _pool([_row(s, "done" if s == "A" else "over_cap") for s in "ABCDEF"])
    got = replay([p], R.RANDOM)
    assert len(got[DAY]) == 200 and len(set(got[DAY])) == 6
    assert got == replay([p], R.RANDOM)


def test_match_rate_uses_what_was_actually_excluded():
    first = _pool([_row("A", "done", 1, 9), _row("B", n=1, volume=1)], rid=1)
    second = _pool([_row("A", "duplicate", 5, 9), _row("B", "done", 2, 1)], rid=2)
    old = _pool([_row("A", "over_cap", 5), _row("B", "done", 1)], rid=3)
    m = match_rate([first, second, old])
    assert m.recorded == (2, 2) and m.fallback == (0, 1)


def test_actual_picks_are_grouped_by_day_without_repeats():
    pools = [
        _pool([_row("A", "failed")], rid=1),
        _pool([_row("A", "done"), _row("B", "done")], rid=2),
    ]
    assert actual_picks(pools) == {DAY: (("A", "B"),)}


# ── U8 수익률 ────────────────────────────────────────────────────────────────


def _market(closes, symbol="A", **extra):
    return Market({symbol: [_bar(i, c) for i, c in enumerate(closes)], **extra})


def test_horizon_return_deducts_cost():
    m = _market([100, 1, 1, 1, 1, 110])
    r = horizon_return(m, "A", DAY, 5)
    assert (r.state, r.value) == (RetState.OK, D("9.75"))


def test_horizon_return_states():
    calendar = [_bar(i, 100) for i in range(7)]
    m = Market(
        {
            "CAL": calendar,
            "GAP": [_bar(0, 100), _bar(6, 100)],
            "ZERO": [_bar(0, 100), _bar(5, 100, volume=0)],
            "NOBASE": [_bar(5, 100)],
        }
    )
    assert horizon_return(m, "CAL", DAY, 10).state is RetState.PENDING
    for s in ("GAP", "ZERO", "NOBASE", "UNKNOWN"):
        assert horizon_return(m, s, DAY, 5).state is RetState.HALTED
    # 아직 확정 봉이 없는 판단일
    later = DAY + timedelta(days=30)
    assert horizon_return(m, "CAL", later, 5).state is RetState.PENDING


# ── U9 청산 근사 ─────────────────────────────────────────────────────────────


def _exit(days, regime="neutral", fill=20):
    bars = [_bar(0, 100), *days]
    last = int((bars[-1].day - DAY).days)
    bars += [_bar(i, 100) for i in range(last + 1, fill + 1)]
    return exit_return(Market({"A": bars}), "A", DAY, regime, ASSUME)


@pytest.mark.parametrize(
    ("days", "regime", "expected"),
    [
        ([_bar(1, 95, o=90, h=96, low=89)], "neutral", "-10.25"),  # 갭 하락은 시가
        ([_bar(1, 95, o=99, h=99, low=93)], "neutral", "-7.25"),  # 손절가 닿음
        # 고점 110 → 종가 104.5 는 정확히 5% 아래
        ([_bar(1, "104.5", o=101, h=110, low=101)], "neutral", "4.25"),
        ([_bar(1, "104.6", o=101, h=110, low=101)], "neutral", "-0.25"),  # 만기 종가
        ([_bar(1, "104.5", o=101, h=110, low=101)], "bull", "-0.25"),  # 8% 허용
        ([_bar(1, "101.2", o=101, h=110, low=101)], "strong_bull", "0.95"),
        # 고점이 +5% 에 못 미치면 켜지지 않는다
        ([_bar(1, 95, o=101, h="104.9", low=95)], "neutral", "-0.25"),
    ],
)
def test_exit_return(days, regime, expected):
    if expected == "-0.25":  # 만기까지 100 으로 끝나는 경우 — 중간 되돌림을 없앤다
        days = [*days, *(_bar(i, "104.6") for i in range(2, 20))]
        if regime == "neutral" and days[0].high < 105:
            days = [days[0], *(_bar(i, 100) for i in range(2, 20))]
    r = _exit(days, regime)
    assert (r.state, r.value) == (RetState.OK, D(expected))


def test_exit_waits_until_twenty_days_even_if_already_stopped():
    """먼저 끝난 종목만 세면 최근 날짜가 손절 쪽으로 치우친다."""
    r = _exit([_bar(1, 80)], fill=19)
    assert r.state is RetState.PENDING


def test_exit_uses_last_traded_close_when_halted_at_the_end():
    m = Market(
        {
            "CAL": [_bar(i, 100) for i in range(21)],
            "A": [_bar(0, 100), _bar(1, 102), _bar(2, 90, volume=0)],
        }
    )
    assert exit_return(m, "A", DAY, None, ASSUME).value == D("1.75")
    m2 = Market({"CAL": [_bar(i, 100) for i in range(21)], "A": [_bar(0, 100)]})
    assert exit_return(m2, "A", DAY, None, ASSUME).state is RetState.HALTED


# ── 하루 값 ──────────────────────────────────────────────────────────────────


def test_daily_values_average_known_picks_only():
    end = {"A": 110, "B": 120, "C": 90}
    bars = {s: [*(_bar(i, 100) for i in range(5)), _bar(5, e)] for s, e in end.items()}
    m = Market({**bars, "H": [_bar(0, 100)]})
    v = daily_values({DAY: (("A", "B", "H"),)}, m, {}, ASSUME)
    assert v[5].by_day == {DAY: pytest.approx(14.75)}
    assert v[5].median == pytest.approx(14.75)
    assert (v[5].halted, v[10].pending) == (1, 3)
    assert v[10].by_day == {} and v[EXIT].by_day == {} and v[10].median is None
    # 여러 번 뽑은 경우: 추출별 평균의 평균
    draws = daily_values({DAY: (("A",), ("B", "C"), ("H",))}, m, {}, ASSUME)
    assert draws[5].by_day[DAY] == pytest.approx((9.75 + 4.75) / 2)


def test_picked_count_averages_the_draws():
    assert picked_count({DAY: (("A", "B"),), date(2026, 12, 2): ((),)}) == 2
    assert picked_count({DAY: (("A",), ("A", "B"))}) == 1.5


def test_pool_medians_count_each_symbol_once_per_day():
    end = {"A": 110, "B": 120, "C": 90}
    m = Market(
        {s: [_bar(0, 100), _bar(5, e)] for s, e in end.items()}
        | {"CAL": [_bar(i, 100) for i in range(6)]}
    )
    pools = [_pool([_row("A"), _row("B")], rid=1), _pool([_row("B"), _row("C")], rid=2)]
    assert pool_medians(pools, m)[5] == {DAY: pytest.approx(9.75)}
