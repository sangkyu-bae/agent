"""선별 규칙의 회차 재현과 이후 수익률.

Design Ref: ma-candidate-selection §3.4~§3.6
- 규칙마다 자신이 같은 날 앞 회차에서 고른 종목만 뺀다. 실제 분석 기록으로 빼지 않는다.
- 하루를 표본 하나로 센다. 여기서는 하루 값까지 만들고 비교는 selection_verdict 가 한다.
- 모르는 값은 평균에서 빼고 건수로 남긴다.
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.outcome import HORIZONS
from src.domain.market_analysis.round import SignaledCandidate
from src.domain.market_analysis.selection_rules import (
    NO_FEATURES,
    SEED,
    PoolItem,
    SelectionRule,
    StudyBar,
    features_of,
    scan_price,
    select,
)
from src.domain.market_analysis.value_objects import ItemStatus

COST_PCT = Decimal("0.25")
STOP_PCT = Decimal("7")
"""청산 근사의 가정 — 분석하지 않은 종목은 손절가가 없다."""
EXIT_DAYS = 20
EXIT = "exit"
RANDOM_DRAWS = 200
_HUNDRED = Decimal("100")
_BULL = frozenset({"bull", "strong_bull"})
_ANALYZED = (ItemStatus.DONE.value, ItemStatus.FAILED.value)

Picks = Mapping[date, tuple[tuple[str, ...], ...]]
"""날짜 → 추출별 고른 종목. 무작위가 아니면 추출은 하나다."""


class PriceMode(StrEnum):
    SCAN = "scan"
    CLOSE = "close"


class RetState(StrEnum):
    OK = "ok"
    PENDING = "pending"
    HALTED = "halted"


@dataclass(frozen=True)
class Ret:
    state: RetState
    value: Decimal | None = None


_PENDING, _HALTED = Ret(RetState.PENDING), Ret(RetState.HALTED)


@dataclass(frozen=True)
class StudyRow:
    """ma_round_item 한 행."""

    symbol: str
    name: str
    signals: tuple[dict[str, Any], ...]
    status: str
    volume: int | None


@dataclass(frozen=True)
class StudyRound:
    round_id: int
    day: date
    rows: tuple[StudyRow, ...]


@dataclass(frozen=True)
class ExitAssumption:
    """설정의 트레일링 값(%)."""

    activation_pct: Decimal
    trail_pct_bull: Decimal
    trail_pct_other: Decimal


class Market:
    """종목별 확정 봉과 거래일. 거래일은 받은 봉 날짜의 합집합이다."""

    def __init__(self, bars: Mapping[str, Sequence[StudyBar]]) -> None:
        self._bars = {s: {b.day: b for b in rows} for s, rows in bars.items() if rows}
        self.calendar = sorted({d for rows in self._bars.values() for d in rows})

    def bar(self, symbol: str, day: date) -> StudyBar | None:
        return self._bars.get(symbol, {}).get(day)

    def traded(self, symbol: str, day: date) -> StudyBar | None:
        bar = self.bar(symbol, day)
        return bar if bar is not None and bar.volume > 0 else None

    def before(self, symbol: str, day: date) -> list[StudyBar]:
        rows = self._bars.get(symbol, {})
        return [rows[d] for d in sorted(rows) if d < day]

    def after(self, day: date, count: int) -> list[date]:
        return [d for d in self.calendar if d > day][:count]


# ── 후보 만들기 (§3.3 · §3.4) ───────────────────────────────────────────────


@dataclass(frozen=True)
class RoundPool:
    round_id: int
    day: date
    items: tuple[PoolItem, ...]
    actual: tuple[str, ...]
    duplicate: frozenset[str]
    volume_recorded: bool
    price_fallback: int
    no_features: int

    @property
    def k(self) -> int:
        return len(self.actual)


def build_pool(round_: StudyRound, market: Market, mode: PriceMode) -> RoundPool:
    rows = [r for r in round_.rows if r.status != ItemStatus.HELD.value]
    recorded = any(r.volume is not None for r in round_.rows)
    built = [_item(r, round_.day, market, mode, recorded) for r in rows]
    items = tuple(item for item, _ in built)
    return RoundPool(
        round_id=round_.round_id,
        day=round_.day,
        items=items,
        actual=tuple(r.symbol for r in rows if r.status in _ANALYZED),
        duplicate=frozenset(
            r.symbol for r in rows if r.status == ItemStatus.DUPLICATE.value
        ),
        volume_recorded=recorded,
        price_fallback=sum(1 for _, fallback in built if fallback),
        no_features=sum(1 for i in items if None in _values(i)),
    )


def _values(item: PoolItem) -> tuple[Decimal | None, ...]:
    f = item.features
    return (f.ma20_gap_pct, f.change_pct, f.atr_pct)


def _item(
    row: StudyRow, day: date, market: Market, mode: PriceMode, recorded: bool
) -> tuple[PoolItem, bool]:
    """(후보, 가격을 당일 종가로 대신했는가)."""
    today = market.bar(row.symbol, day)
    volume = row.volume if recorded else (today.volume if today else None)
    candidate = SignaledCandidate(row.symbol, row.name, volume, row.signals)
    prior = market.before(row.symbol, day)
    price = None
    if mode is PriceMode.SCAN:
        price = scan_price(row.signals, prior[-1].close if prior else None)
    fallback = mode is PriceMode.SCAN and price is None and today is not None
    if price is None and today is not None:
        price = today.close
    features = features_of(price, prior) if prior else NO_FEATURES
    return PoolItem(candidate, features), fallback


# ── 재현 (§3.5) ─────────────────────────────────────────────────────────────


def replay(pools: Iterable[RoundPool], rule: SelectionRule) -> Picks:
    rng = random.Random(SEED)
    draws = RANDOM_DRAWS if rule is SelectionRule.RANDOM else 1
    return {
        day: tuple(_replay_day(rounds, rule, rng) for _ in range(draws))
        for day, rounds in _by_day(pools).items()
    }


def _by_day(pools: Iterable[RoundPool]) -> dict[date, list[RoundPool]]:
    days: dict[date, list[RoundPool]] = defaultdict(list)
    for pool in sorted(pools, key=lambda p: (p.day, p.round_id)):
        if pool.k:
            days[pool.day].append(pool)
    return dict(days)


def _replay_day(
    rounds: list[RoundPool], rule: SelectionRule, rng: random.Random
) -> tuple[str, ...]:
    picked: list[str] = []
    for pool in rounds:
        picked += select(rule, pool.items, pool.k, taken=set(picked), rng=rng)
    return tuple(picked)


def actual_picks(pools: Iterable[RoundPool]) -> Picks:
    """실제 분석한 종목 — 두 번째 기준선."""
    return {
        day: (tuple(dict.fromkeys(s for p in rounds for s in p.actual)),)
        for day, rounds in _by_day(pools).items()
    }


def picked_count(picks: Picks) -> float:
    """고른 종목 수의 합. 여러 번 뽑은 규칙은 추출별 평균이다."""
    return sum(
        statistics.fmean(len(draw) for draw in draws) for draws in picks.values()
    )


@dataclass(frozen=True)
class MatchRate:
    """(같은 종목 수, 고른 종목 수) — 거래량을 저장한 회차와 대체한 회차."""

    recorded: tuple[int, int] = (0, 0)
    fallback: tuple[int, int] = (0, 0)


def match_rate(pools: Iterable[RoundPool]) -> MatchRate:
    """지금 순서의 재현이 실제 선택과 얼마나 같은가.

    그 회차가 실제로 뺀 종목(duplicate)만 뺀다. 앞 회차의 차이가 이어지지 않는다.
    """
    rng = random.Random(SEED)
    out = MatchRate()
    for p in pools:
        got = select(
            SelectionRule.CURRENT, p.items, p.k, taken=set(p.duplicate), rng=rng
        )
        name = "recorded" if p.volume_recorded else "fallback"
        same, total = getattr(out, name)
        same += len(set(got) & set(p.actual))
        out = replace(out, **{name: (same, total + p.k)})
    return out


# ── 수익률 (§3.6) ───────────────────────────────────────────────────────────


def horizon_return(market: Market, symbol: str, day: date, horizon: int) -> Ret:
    after = market.after(day, horizon)
    if len(after) < horizon:
        return _PENDING
    base, last = market.traded(symbol, day), market.traded(symbol, after[-1])
    if base is None or last is None:
        return _HALTED
    return _ret(last.close, base.close)


def _ret(price: Decimal, base: Decimal) -> Ret:
    return Ret(RetState.OK, (price / base - 1) * _HUNDRED - COST_PCT)


def exit_return(
    market: Market,
    symbol: str,
    day: date,
    regime: str | None,
    assume: ExitAssumption,
) -> Ret:
    """손절 7% 고정과 지금 트레일링을 일봉으로 근사한 손익 (참고용).

    20거래일이 지나지 않은 날은 이미 청산된 종목도 세지 않는다. 먼저 끝난 것만
    세면 최근 날짜가 한쪽으로 치우친다.
    """
    after = market.after(day, EXIT_DAYS)
    if len(after) < EXIT_DAYS:
        return _PENDING
    base = market.traded(symbol, day)
    bars = [b for d in after if (b := market.traded(symbol, d)) is not None]
    if base is None or not bars:
        return _HALTED
    band = assume.trail_pct_bull if regime in _BULL else assume.trail_pct_other
    return _ret(_exit_price(base.close, bars, band, assume.activation_pct), base.close)


def _exit_price(
    entry: Decimal, bars: list[StudyBar], band: Decimal, activation: Decimal
) -> Decimal:
    stop = entry * (1 - STOP_PCT / _HUNDRED)
    active = entry * (1 + activation / _HUNDRED)
    peak = entry
    for bar in bars:
        if bar.open <= stop:
            return bar.open
        if bar.low <= stop:
            return stop
        peak = max(peak, bar.high)
        if peak >= active and bar.close <= peak * (1 - band / _HUNDRED):
            return bar.close
    return bars[-1].close


# ── 하루 값 ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DailyValues:
    by_day: Mapping[date, float]
    median: float | None
    """고른 종목을 모두 합친 중앙값."""
    pending: int
    halted: int


def daily_values(
    picks: Picks,
    market: Market,
    regimes: Mapping[date, str],
    assume: ExitAssumption,
) -> dict[int | str, DailyValues]:
    out: dict[int | str, DailyValues] = {}
    for metric in (*HORIZONS, EXIT):
        known: dict[tuple[date, str], Ret] = {}
        for day, draws in picks.items():
            for symbol in {s for draw in draws for s in draw}:
                known[day, symbol] = (
                    exit_return(market, symbol, day, regimes.get(day), assume)
                    if metric == EXIT
                    else horizon_return(market, symbol, day, int(metric))
                )
        out[metric] = _daily(picks, known)
    return out


def _daily(picks: Picks, known: Mapping[tuple[date, str], Ret]) -> DailyValues:
    by_day: dict[date, float] = {}
    everything: list[float] = []
    for day, draws in picks.items():
        means = []
        for draw in draws:
            values = [float(v) for s in draw if (v := known[day, s].value) is not None]
            everything += values
            if values:
                means.append(statistics.fmean(values))
        if means:
            by_day[day] = statistics.fmean(means)
    states = [r.state for r in known.values()]
    return DailyValues(
        by_day=by_day,
        median=statistics.median(everything) if everything else None,
        pending=states.count(RetState.PENDING),
        halted=states.count(RetState.HALTED),
    )


def pool_medians(
    pools: Iterable[RoundPool], market: Market
) -> dict[int, dict[date, float]]:
    """그날 후보 전체의 중앙값. 같은 종목은 하루에 한 번만 센다."""
    symbols: dict[date, set[str]] = defaultdict(set)
    for pool in pools:
        symbols[pool.day] |= {i.candidate.symbol for i in pool.items}
    out: dict[int, dict[date, float]] = {h: {} for h in HORIZONS}
    for h in HORIZONS:
        for day, names in symbols.items():
            rets = (horizon_return(market, s, day, h).value for s in names)
            values = [float(v) for v in rets if v is not None]
            if values:
                out[h][day] = statistics.median(values)
    return out
