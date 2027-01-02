"""매수 판단의 사후 성과 측정 — 기준일 · 수정주가 보정 · 5/10/20거래일 결과.

Design Ref: ma-outcome-tracking §3.1 — 수익률 정의는 이 파일 한 곳에만 둔다.
- 확정 일봉만 받는다 (호출자가 장중 봉을 걸러서 넘긴다, Plan FR-02).
- 거래일은 지수 일봉 날짜로 센다. 종목 봉이 없는 날은 거래정지이고 값을 비운다.
- 모르는 값은 None 이다. 0 으로 채우지 않는다 (Plan FR-03).

Design Ref: ma-level-fill-outcome §3.2 — 서버가 채웠을 가격으로 도달을 한 번 더 본다.
판정 규칙은 하나다. 가격만 바꿔 같은 함수를 부른다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from src.domain.market_analysis.level_fill import FillLevels, combine
from src.domain.market_analysis.round import KST_OFFSET

HORIZONS = (5, 10, 20)
LAST_HORIZON = HORIZONS[-1]
MARKET_OPEN = time(9, 0)
_Q = Decimal("0.0001")
_HUNDRED = Decimal("100")


class HorizonState(StrEnum):
    """아직 그 거래일이 확정되지 않았으면 상태 자체가 None 이다."""

    OK = "ok"
    HALTED = "halted"


class Reach(StrEnum):
    TARGET = "target"
    STOP = "stop"
    BOTH = "both"
    """같은 날 둘 다 닿아 순서를 알 수 없다."""
    NONE = "none"


class OutcomeStatus(StrEnum):
    TRACKING = "tracking"
    DONE = "done"
    EXCLUDED = "excluded"


@dataclass(frozen=True)
class DayBar:
    """종목 확정 일봉 (수정주가)."""

    day: date
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None = None


@dataclass(frozen=True)
class Subject:
    """측정 대상 판단."""

    decision_id: int
    symbol: str
    decided_at: datetime
    price: Decimal
    target: Decimal | None = None
    stop: Decimal | None = None


@dataclass(frozen=True)
class HorizonResult:
    """% 값, 소수 4자리."""

    state: HorizonState | None = None
    ret: Decimal | None = None
    excess: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None


@dataclass(frozen=True)
class Outcome:
    base_date: date
    factor: Decimal = Decimal("1")
    horizons: Mapping[int, HorizonResult] = field(default_factory=dict)
    reach: Reach | None = None
    reach_date: date | None = None
    done: bool = False
    fill_reach: Reach | None = None
    """채운 가격 기준 — 채움 값이 없거나 조합해도 판정할 수 없으면 None."""
    fill_reach_date: date | None = None


def base_date(decided_at_utc: datetime, trading_days: Sequence[date]) -> date | None:
    """기준 거래일 D0. 아직 정할 수 없으면 None.

    09:00 전 판단의 가격은 직전 거래일 종가라 하루 앞당긴다 (design D-1).
    거래일 목록이 판단일에 못 미치면 오늘 봉이 확정되기 전이므로 기다린다.
    """
    kst = decided_at_utc + KST_OFFSET
    day = kst.date()
    if kst.time() < MARKET_OPEN:
        day -= timedelta(days=1)
    if not trading_days or trading_days[-1] < day:
        return None
    return max((d for d in trading_days if d <= day), default=None)


def adjust_factor(*, adjusted_close: Decimal, raw_close: Decimal) -> Decimal:
    """D0 수정 종가 ÷ D0 원주가 종가 — 액면분할이 없으면 1 (Plan FR-04)."""
    return adjusted_close / raw_close


def measure(
    subject: Subject,
    *,
    base: date,
    factor: Decimal,
    bars: Sequence[DayBar],
    index_closes: Mapping[date, Decimal] | None,
    trading_days: Sequence[date],
    fill: FillLevels | None = None,
) -> Outcome:
    price = subject.price * factor
    after = [d for d in trading_days if d > base][:LAST_HORIZON]
    traded = {b.day: b for b in bars if b.volume is None or b.volume > 0}
    horizons = {
        h: _horizon(price, base, after[:h], traded, index_closes)
        if len(after) >= h
        else HorizonResult()
        for h in HORIZONS
    }
    done = horizons[LAST_HORIZON].state is not None
    levels = _Levels(subject.price, subject.target, subject.stop)
    reach, reach_date = _reach(levels, factor, after, traded, done)
    fill_reach, fill_date = None, None
    if fill is not None:
        filled = _Levels(subject.price, *combine(subject.target, subject.stop, fill))
        fill_reach, fill_date = _reach(filled, factor, after, traded, done)
    return Outcome(
        base, factor, horizons, reach, reach_date, done, fill_reach, fill_date
    )


@dataclass(frozen=True)
class _Levels:
    price: Decimal
    target: Decimal | None
    stop: Decimal | None


def _horizon(
    price: Decimal,
    base: date,
    window: Sequence[date],
    traded: Mapping[date, DayBar],
    index_closes: Mapping[date, Decimal] | None,
) -> HorizonResult:
    last = traded.get(window[-1])
    if last is None:
        return HorizonResult(HorizonState.HALTED)
    bars = [traded[d] for d in window if d in traded]
    ret = _pct(last.close, price)
    index_ret = _index_return(index_closes, base, window[-1])
    return HorizonResult(
        HorizonState.OK,
        ret=ret,
        excess=None if index_ret is None else ret - index_ret,
        high=_pct(max(b.high for b in bars), price),
        low=_pct(min(b.low for b in bars), price),
    )


def _index_return(
    closes: Mapping[date, Decimal] | None, base: date, day: date
) -> Decimal | None:
    start, end = (closes or {}).get(base), (closes or {}).get(day)
    return None if start is None or end is None else _pct(end, start)


def _reach(
    levels: _Levels,
    factor: Decimal,
    after: Sequence[date],
    traded: Mapping[date, DayBar],
    done: bool,
) -> tuple[Reach | None, date | None]:
    """D0 다음 날부터 먼저 닿은 쪽. 가격 순서가 어긋난 판단은 판정하지 않는다."""
    if not has_levels(levels.price, levels.target, levels.stop):
        return None, None
    target, stop = levels.target * factor, levels.stop * factor  # type: ignore[operator]
    for day in after:
        bar = traded.get(day)
        if bar is None:
            continue
        hit = _touched(bar, target, stop)
        if hit is not None:
            return hit, day
    return (Reach.NONE if done else None), None


def has_levels(
    price: Decimal | None, target: Decimal | None, stop: Decimal | None
) -> bool:
    """목표가 > 판단가 > 손절가."""
    if price is None or target is None or stop is None:
        return False
    return target > price > stop


def _touched(bar: DayBar, target: Decimal, stop: Decimal) -> Reach | None:
    up, down = bar.high >= target, bar.low <= stop
    if up and down:
        return Reach.BOTH
    if up:
        return Reach.TARGET
    return Reach.STOP if down else None


def _pct(value: Decimal, base: Decimal) -> Decimal:
    return ((value / base - 1) * _HUNDRED).quantize(_Q, rounding=ROUND_HALF_UP)
