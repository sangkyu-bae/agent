"""종목 선별 비교 — 회차 기록과 일봉을 규칙별 결과로 조립한다.

Design Ref: ma-candidate-selection §2.2, §5 — 읽기와 KIS 조회는 부르는 쪽이 끝내고,
여기서는 계산만 한다. 규칙과 판정 기준은 domain 에만 있다.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from src.domain.market_analysis.outcome import HORIZONS
from src.domain.market_analysis.selection_rules import SelectionRule, StudyBar
from src.domain.market_analysis.selection_study import (
    DailyValues,
    ExitAssumption,
    Market,
    MatchRate,
    Picks,
    PriceMode,
    RoundPool,
    StudyRound,
    actual_picks,
    build_pool,
    daily_values,
    match_rate,
    picked_count,
    pool_medians,
    replay,
)
from src.domain.market_analysis.selection_verdict import (
    Comparison,
    Judgement,
    blockers,
    compare,
    judge,
)

UNKNOWN = "unknown"
Metric = int | str
_Values = Mapping[Metric, DailyValues]


@dataclass(frozen=True)
class StudyInput:
    since: date
    """요청한 시작일. 확인 기간의 첫날일 때만 판정한다."""
    rounds: Sequence[StudyRound]
    regimes: Mapping[date, str]
    bars: Mapping[str, Sequence[StudyBar]]
    price_mode: PriceMode
    assume: ExitAssumption
    failed: tuple[str, ...]
    """일봉을 받지 못한 종목. 후보에는 남기고 수익률 평균에서만 빠진다."""


@dataclass(frozen=True)
class MetricLine:
    days: int
    mean: float | None
    vs_pool: float | None
    """그날 후보 중앙값과의 차이의 평균. 청산 근사에는 없다."""
    median: float | None
    pending: int
    halted: int


@dataclass(frozen=True)
class RuleLine:
    rule: SelectionRule | None
    """None 은 실제로 분석한 종목이다."""
    picked: float
    metrics: Mapping[Metric, MetricLine]


@dataclass(frozen=True)
class StudyReport:
    first_day: date
    last_day: date
    rounds: int
    days: int
    regime_days: Mapping[str, int]
    price_mode: PriceMode
    candidates: int
    symbols: int
    price_fallback: int
    no_features: int
    volume_fallback_rounds: int
    failed: tuple[str, ...]
    match: MatchRate
    lines: tuple[RuleLine, ...]
    comparisons: tuple[Comparison, ...]
    judgements: Mapping[SelectionRule, Judgement]


def build_report(data: StudyInput) -> StudyReport:
    """분석을 한 회차가 하나도 없으면 ValueError."""
    market = Market(data.bars)
    built = (build_pool(r, market, data.price_mode) for r in data.rounds)
    pools = [p for p in built if p.k]
    if not pools:
        raise ValueError("분석한 회차가 없습니다")
    medians = pool_medians(pools, market)

    picks: dict[SelectionRule | None, Picks] = {None: actual_picks(pools)}
    picks |= {rule: replay(pools, rule) for rule in SelectionRule}
    values = {
        rule: daily_values(p, market, data.regimes, data.assume)
        for rule, p in picks.items()
    }
    lines = tuple(
        _line(rule, picked_count(picks[rule]), v, medians) for rule, v in values.items()
    )
    return _report(data, pools, lines, _compare(values, data.regimes))


def _report(
    data: StudyInput,
    pools: list[RoundPool],
    lines: tuple[RuleLine, ...],
    comparisons: tuple[Comparison, ...],
) -> StudyReport:
    days = sorted({p.day for p in pools})
    symbols = {i.candidate.symbol for p in pools for i in p.items}
    failed = tuple(sorted(symbols & set(data.failed)))
    reasons = blockers(
        since=data.since,
        scan_price=data.price_mode is PriceMode.SCAN,
        failed_ratio=len(failed) / len(symbols),
    )
    return StudyReport(
        first_day=days[0],
        last_day=days[-1],
        rounds=len(pools),
        days=len(days),
        regime_days=Counter(data.regimes.get(d, UNKNOWN) for d in days),
        price_mode=data.price_mode,
        candidates=sum(len(p.items) for p in pools),
        symbols=len(symbols),
        price_fallback=sum(p.price_fallback for p in pools),
        no_features=sum(p.no_features for p in pools),
        volume_fallback_rounds=sum(1 for p in pools if not p.volume_recorded),
        failed=failed,
        match=match_rate(pools),
        lines=lines,
        comparisons=comparisons,
        judgements=judge(comparisons, blockers=reasons),
    )


def _compare(
    values: Mapping[SelectionRule | None, _Values], regimes: Mapping[date, str]
) -> tuple[Comparison, ...]:
    by_day = {r: {h: v[h].by_day for h in HORIZONS} for r, v in values.items()}
    current = by_day[SelectionRule.CURRENT]
    return tuple(
        compare(rule, by_day[rule], current, regimes)
        for rule in SelectionRule
        if rule is not SelectionRule.CURRENT
    )


def _line(
    rule: SelectionRule | None,
    picked: float,
    values: _Values,
    medians: Mapping[int, Mapping[date, float]],
) -> RuleLine:
    metrics = {m: _metric(v, medians.get(m)) for m, v in values.items()}
    return RuleLine(rule, picked, metrics)


def _metric(values: DailyValues, medians: Mapping[date, float] | None) -> MetricLine:
    by_day = values.by_day
    gaps = [v - medians[d] for d, v in by_day.items()] if medians else []
    return MetricLine(
        days=len(by_day),
        mean=statistics.fmean(by_day.values()) if by_day else None,
        vs_pool=statistics.fmean(gaps) if gaps else None,
        median=values.median,
        pending=values.pending,
        halted=values.halted,
    )


# ── 일봉 읽기 ───────────────────────────────────────────────────────────────


def parse_bars(rows: Any) -> list[StudyBar]:
    """get_price_history 의 bars → 확정 봉(오래된 순). 값이 이상한 봉은 버린다."""
    found = [_bar(r) for r in rows] if isinstance(rows, list) else []
    return sorted((b for b in found if b is not None), key=lambda b: b.day)


def _bar(row: Any) -> StudyBar | None:
    if not isinstance(row, dict) or row.get("provisional"):
        return None
    try:
        day = date.fromisoformat(str(row.get("ts") or "")[:10])
        prices = [Decimal(str(row.get(k))) for k in ("open", "high", "low", "close")]
    except (ValueError, InvalidOperation):
        return None
    if not all(p.is_finite() and p > 0 for p in prices):
        return None
    return StudyBar(day, *prices, int(row.get("volume") or 0))
