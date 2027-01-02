"""매수 판단 사후 성과 측정 규칙 — ma-outcome-tracking design §3.1, §8.2 M1~M8."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.domain.market_analysis.outcome import (
    DayBar,
    HorizonState,
    Reach,
    Subject,
    adjust_factor,
    base_date,
    measure,
)

D = Decimal


def _weekdays(start: date, count: int) -> list[date]:
    out, day = [], start
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


DAYS = _weekdays(date(2026, 11, 2), 40)  # 월요일부터
BASE = DAYS[0]


def _utc(y, m, d, hh, mm=0) -> datetime:
    """KST 시각 → UTC naive."""
    return datetime(y, m, d, hh, mm) - timedelta(hours=9)


def _bar(day: date, close, *, high=None, low=None, volume=100) -> DayBar:
    c = D(str(close))
    return DayBar(
        day=day,
        high=D(str(high)) if high is not None else c,
        low=D(str(low)) if low is not None else c,
        close=c,
        volume=volume,
    )


def _subject(price="100", target=None, stop=None) -> Subject:
    return Subject(
        decision_id=1,
        symbol="005930",
        decided_at=_utc(2026, 11, 2, 10),
        price=D(price),
        target=None if target is None else D(target),
        stop=None if stop is None else D(stop),
    )


def _measure(bars, *, days=None, subject=None, factor=D(1), index=None):
    return measure(
        subject or _subject(),
        base=BASE,
        factor=factor,
        bars=bars,
        index_closes=index,
        trading_days=days if days is not None else DAYS,
    )


# ── M1·M2 기준일 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("decided", "expected"),
    [
        (_utc(2026, 11, 5, 10), date(2026, 11, 5)),  # 목 장중
        (_utc(2026, 11, 5, 23), date(2026, 11, 5)),  # 마감 뒤
        (_utc(2026, 11, 5, 9, 0), date(2026, 11, 5)),  # 개장 시각은 그날
        (_utc(2026, 11, 5, 8, 59), date(2026, 11, 4)),  # 장전은 직전 거래일 (D-1)
        (_utc(2026, 11, 8, 14), date(2026, 11, 6)),  # 일요일 → 금요일
        (_utc(2026, 11, 9, 8, 0), date(2026, 11, 6)),  # 월요일 장전 → 금요일
    ],
)
def test_base_date_m1(decided, expected):
    assert base_date(decided, DAYS) == expected


def test_base_date_waits_until_the_day_is_confirmed_m2():
    until_wed = [d for d in DAYS if d <= date(2026, 11, 4)]
    # 목요일 장중 판단인데 목요일 봉이 아직 확정 전 — 수요일로 잡지 않는다
    assert base_date(_utc(2026, 11, 5, 10), until_wed) is None
    assert base_date(_utc(2026, 11, 5, 8), until_wed) == date(2026, 11, 4)
    assert base_date(_utc(2026, 11, 5, 10), []) is None


def test_base_date_before_first_known_day_is_unknown():
    assert base_date(_utc(2026, 10, 30, 10), DAYS) is None


# ── M3 기간 경계 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("after", "ready"),
    [(0, ()), (4, ()), (5, (5,)), (9, (5,)), (10, (5, 10)), (19, (5, 10))],
)
def test_horizons_open_only_when_the_day_is_confirmed_m3(after, ready):
    days = DAYS[: after + 1]
    out = _measure([_bar(d, 100 + i) for i, d in enumerate(days)], days=days)
    assert tuple(h for h, r in out.horizons.items() if r.state) == ready
    assert not out.done


def test_all_horizons_at_twenty_days_m3():
    days = DAYS[:21]
    out = _measure([_bar(d, 100 + i) for i, d in enumerate(days)], days=days)
    assert [out.horizons[h].ret for h in (5, 10, 20)] == [D(5), D(10), D(20)]
    assert out.done


def test_waiting_horizon_has_no_values():
    out = _measure([_bar(BASE, 100)], days=DAYS[:1])
    r = out.horizons[5]
    assert (r.state, r.ret, r.excess, r.high, r.low) == (None,) * 5


# ── M4 거래정지 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("missing", [True, False])
def test_halted_day_is_empty_not_zero_m4(missing):
    bars = [_bar(d, 100) for d in DAYS[:21] if d != DAYS[5]]
    if not missing:
        bars.append(_bar(DAYS[5], 100, volume=0))
    r = _measure(bars, days=DAYS[:21]).horizons
    assert r[5].state is HorizonState.HALTED
    assert (r[5].ret, r[5].high, r[5].low) == (None, None, None)
    assert r[10].state is HorizonState.OK


def test_halted_twentieth_day_still_finishes():
    out = _measure([_bar(d, 100) for d in DAYS[:20]], days=DAYS[:21])
    assert out.horizons[20].state is HorizonState.HALTED and out.done


def test_unknown_volume_counts_as_traded():
    bars = [_bar(d, 100, volume=None) for d in DAYS[:6]]
    assert _measure(bars, days=DAYS[:6]).horizons[5].state is HorizonState.OK


# ── M5 최고·최저 ───────────────────────────────────────────────────────────


def test_high_low_excludes_base_day_and_includes_nth_day_m5():
    bars = [_bar(d, 100) for d in DAYS[:7]]
    bars[0] = _bar(DAYS[0], 100, high=200, low=10)  # D0 는 판단 전 가격이 섞임
    bars[3] = _bar(DAYS[3], 100, high=100, low=93)
    bars[5] = _bar(DAYS[5], 100, high=112, low=100)  # N번째 날
    bars[6] = _bar(DAYS[6], 100, high=300, low=1)  # 기간 밖
    r = _measure(bars, days=DAYS[:7]).horizons[5]
    assert (r.high, r.low) == (D(12), D(-7))


# ── M6 액면분할 (SC-2) ─────────────────────────────────────────────────────


def test_split_adjustment_matches_unsplit_result_m6():
    plain = [_bar(d, 100 + i, high=103 + i, low=98) for i, d in enumerate(DAYS[:21])]
    split = [DayBar(b.day, b.high / 5, b.low / 5, b.close / 5, b.volume) for b in plain]
    subject = _subject(target="110", stop="90")
    factor = adjust_factor(adjusted_close=split[0].close, raw_close=D(100))
    assert factor == D("0.2")
    a = _measure(plain, days=DAYS[:21], subject=subject)
    b = _measure(split, days=DAYS[:21], subject=subject, factor=factor)
    assert b.horizons == a.horizons
    assert (
        (b.reach, b.reach_date)
        == (a.reach, a.reach_date)
        == (
            Reach.TARGET,
            DAYS[7],
        )
    )


# ── M7 목표·손절 도달 ──────────────────────────────────────────────────────


def _with(day_index: int, **kw) -> list[DayBar]:
    bars = [_bar(d, 100) for d in DAYS[:21]]
    bars[day_index] = _bar(DAYS[day_index], 100, **kw)
    return bars


@pytest.mark.parametrize(
    ("bars", "expected", "day"),
    [
        (_with(3, high=110), Reach.TARGET, DAYS[3]),  # 경계값 포함
        (_with(3, low=90), Reach.STOP, DAYS[3]),
        (_with(3, high=120, low=80), Reach.BOTH, DAYS[3]),
        (_with(0, high=120, low=80), Reach.NONE, None),  # D0 는 보지 않는다
        (_with(20, high=110), Reach.TARGET, DAYS[20]),
    ],
)
def test_reach_m7(bars, expected, day):
    out = _measure(bars, days=DAYS[:21], subject=_subject(target="110", stop="90"))
    assert (out.reach, out.reach_date) == (expected, day)


def test_reach_is_open_until_twenty_days():
    subject = _subject(target="110", stop="90")
    out = _measure([_bar(d, 100) for d in DAYS[:20]], days=DAYS[:20], subject=subject)
    assert out.reach is None


@pytest.mark.parametrize(
    ("target", "stop"),
    [(None, "90"), ("110", None), ("99", "90"), ("110", "100"), ("110", "105")],
)
def test_reach_needs_ordered_levels(target, stop):
    bars = _with(3, high=500, low=1)
    out = _measure(bars, days=DAYS[:21], subject=_subject(target=target, stop=stop))
    assert out.reach is None


# ── 채운 가격 기준 도달 (ma-level-fill-outcome §3.2) ───────────────────────


def _fill(target=None, stop=None, source=FillSource.GATE) -> FillLevels:
    return FillLevels(
        None if target is None else D(target),
        None if stop is None else D(stop),
        None,
        source,
    )


def test_no_fill_leaves_the_fill_reach_empty():
    out = _measure(_with(3, high=110), days=DAYS[:21], subject=_subject(stop="90"))
    assert (out.fill_reach, out.fill_reach_date) == (None, None)


@pytest.mark.parametrize(
    ("bars", "expected", "day"),
    [
        (_with(3, high=110), Reach.TARGET, DAYS[3]),
        (_with(3, low=90), Reach.STOP, DAYS[3]),
        (_with(3, high=120, low=80), Reach.BOTH, DAYS[3]),
        (_with(0, high=120, low=80), Reach.NONE, None),
    ],
)
def test_filled_target_with_the_verdict_stop(bars, expected, day):
    out = measure(
        _subject(stop="90"),
        base=BASE,
        factor=D(1),
        bars=bars,
        index_closes=None,
        trading_days=DAYS[:21],
        fill=_fill(target="110"),
    )
    assert out.reach is None  # 판단 값으로는 판정할 수 없다
    assert (out.fill_reach, out.fill_reach_date) == (expected, day)


def test_filled_stop_with_the_verdict_target():
    out = measure(
        _subject(target="110"),
        base=BASE,
        factor=D(1),
        bars=_with(4, low=88),
        index_closes=None,
        trading_days=DAYS[:21],
        fill=_fill(stop="90"),
    )
    assert (out.fill_reach, out.fill_reach_date) == (Reach.STOP, DAYS[4])


@pytest.mark.parametrize(
    ("subject", "fill"),
    [
        (_subject(), _fill(target="110")),  # 조합해도 손절가가 없다
        (_subject(stop="90"), _fill(target="100")),  # 채운 목표가가 판단가와 같다
        (_subject(target="110"), _fill(stop="105")),  # 채운 손절가가 판단가보다 높다
    ],
)
def test_fill_that_cannot_be_judged_stays_empty(subject, fill):
    out = measure(
        subject,
        base=BASE,
        factor=D(1),
        bars=_with(3, high=500, low=1),
        index_closes=None,
        trading_days=DAYS[:21],
        fill=fill,
    )
    assert out.fill_reach is None


def test_fill_reach_is_open_until_twenty_days():
    days = DAYS[:20]
    out = measure(
        _subject(stop="90"),
        base=BASE,
        factor=D(1),
        bars=[_bar(d, 100) for d in days],
        index_closes=None,
        trading_days=days,
        fill=_fill(target="110"),
    )
    assert out.fill_reach is None


def test_adjust_factor_applies_to_the_filled_price():
    """1/2 액면분할 — 채운 목표가 220 은 보정 뒤 110 이다."""
    out = measure(
        _subject(price="200", stop="180"),
        base=BASE,
        factor=D("0.5"),
        bars=_with(3, high=110),
        index_closes=None,
        trading_days=DAYS[:21],
        fill=_fill(target="220"),
    )
    assert (out.fill_reach, out.fill_reach_date) == (Reach.TARGET, DAYS[3])


def test_applied_fill_matches_the_verdict_reach():
    """live 로 적용된 판단 — 채움 값이 판단 값과 같아 두 결과가 같다."""
    out = measure(
        _subject(target="110", stop="90"),
        base=BASE,
        factor=D(1),
        bars=_with(3, high=110),
        index_closes=None,
        trading_days=DAYS[:21],
        fill=_fill(target="110"),
    )
    assert (out.fill_reach, out.fill_reach_date) == (out.reach, out.reach_date)


def test_fill_does_not_change_the_other_values():
    bars = _with(3, high=110)
    subject = _subject(target="105", stop="90")
    plain = _measure(bars, days=DAYS[:21], subject=subject)
    filled = measure(
        subject,
        base=BASE,
        factor=D(1),
        bars=bars,
        index_closes=None,
        trading_days=DAYS[:21],
        fill=_fill(stop="95"),
    )
    assert (filled.horizons, filled.reach, filled.reach_date, filled.done) == (
        plain.horizons,
        plain.reach,
        plain.reach_date,
        plain.done,
    )


# ── M8 초과 수익률 ─────────────────────────────────────────────────────────


def test_excess_uses_index_base_close_m8():
    bars = [_bar(d, 100 + 2 * i) for i, d in enumerate(DAYS[:6])]
    index = {d: D(2500) + 25 * i for i, d in enumerate(DAYS[:6])}
    assert _measure(bars, days=DAYS[:6], index=index).horizons[5].excess == D(5)


@pytest.mark.parametrize("index", [None, {}, {DAYS[0]: D(2500)}])
def test_unknown_index_leaves_only_excess_empty_m8(index):
    bars = [_bar(d, 101) for d in DAYS[:6]]
    r = _measure(bars, days=DAYS[:6], index=index).horizons[5]
    assert (r.ret, r.excess) == (D(1), None)


def test_percentages_keep_four_decimals():
    bars = [_bar(d, "100") for d in DAYS[:6]]
    out = _measure(bars, days=DAYS[:6], subject=_subject(price="300"))
    assert out.horizons[5].ret == D("-66.6667")
