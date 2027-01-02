"""선별 규칙 비교의 구간과 판정.

Design Ref: ma-candidate-selection §3.7, Plan §4.2
- 표본은 날짜다. 같은 날 종목은 함께 움직여 종목 수만큼 독립이 아니다.
- 합격 기준은 새 기록을 보기 전(2026-12-29)에 정했다. 결과를 본 뒤 바꾸지 않는다.
- 판정은 측정이 끝난 첫 40일, 중간 확인은 첫 20일로만 한다. 언제 다시 실행해도 같은
  날짜를 보므로, 합격이 나올 때까지 되풀이할 수 없다.
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from functools import lru_cache

from src.domain.market_analysis.selection_rules import CANDIDATES, SEED, SelectionRule

CONFIRM_FROM = date(2026, 12, 30)
MIN_DAYS = 40
INTERIM_DAYS = 20
MIN_REGIME_DAYS = 10
MAX_FAILED_RATIO = 0.05
RESAMPLES = 10_000
BLOCK_DAYS = 5
_MAIN, _CHECK = 5, 10
_LEVEL_95 = 0.95
_LEVEL_ADJUSTED = 1 - 0.05 / len(CANDIDATES)
"""후보가 3개라 98.3% 를 쓴다."""

Interval = tuple[float, float]


class Verdict(StrEnum):
    EXPLORE = "explore"
    WAIT = "wait"
    STOP = "stop"
    PASS = "pass"
    FAIL = "fail"


# ── 재표집 ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Bootstrap:
    ci95: Interval
    ci983: Interval
    block95: Interval
    block983: Interval
    """연속 5일 묶음. 5거래일 수익률은 이웃한 날끼리 기간이 겹쳐 함께 움직인다."""


def bootstrap(values: Sequence[float]) -> Bootstrap | None:
    """날짜순 차이의 평균 구간. 시드를 고정해 다시 실행해도 같다."""
    return _bootstrap(tuple(values)) if values else None


@lru_cache(maxsize=64)
def _bootstrap(values: tuple[float, ...]) -> Bootstrap:
    """전체와 첫 40일이 같은 날짜일 때 두 번 계산하지 않는다."""
    single, block = _means(values, 1), _means(values, BLOCK_DAYS)
    return Bootstrap(
        ci95=_interval(single, _LEVEL_95),
        ci983=_interval(single, _LEVEL_ADJUSTED),
        block95=_interval(block, _LEVEL_95),
        block983=_interval(block, _LEVEL_ADJUSTED),
    )


def _means(values: Sequence[float], block: int) -> list[float]:
    rng = random.Random(SEED)
    n = len(values)
    blocks = [[values[(i + j) % n] for j in range(block)] for i in range(n)]
    count = -(-n // block)
    out = []
    for _ in range(RESAMPLES):
        drawn = [v for b in rng.choices(blocks, k=count) for v in b][:n]
        out.append(statistics.fmean(drawn))
    return sorted(out)


def _interval(ordered: list[float], level: float) -> Interval:
    low = int((1 - level) / 2 * len(ordered))
    return ordered[low], ordered[-1 - low]


# ── 지금 순서와의 차이 ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class Difference:
    n: int
    mean: float | None = None
    interval: Bootstrap | None = None
    wins: int = 0
    by_regime: Mapping[str, tuple[int, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class Comparison:
    rule: SelectionRule
    by_horizon: Mapping[int, Difference]
    """값이 있는 모든 날 — 표에만 쓴다."""
    interim: Mapping[int, Difference]
    """측정이 끝난 첫 20일 (중간 확인)."""
    final: Mapping[int, Difference]
    """측정이 끝난 첫 40일 (판정)."""


def compare(
    rule: SelectionRule,
    values: Mapping[int, Mapping[date, float]],
    current: Mapping[int, Mapping[date, float]],
    regimes: Mapping[date, str],
) -> Comparison:
    """규칙과 지금 순서 모두 값이 있는 날만 센다.

    측정이 끝난 날은 5·10거래일 값이 모두 있는 날이다.
    """
    measured = sorted(
        set.intersection(*(set(values[h]) & set(current[h]) for h in (_MAIN, _CHECK)))
    )

    def first(count: int) -> dict[int, Difference]:
        kept = measured[:count]
        return {
            h: _difference({d: values[h][d] for d in kept}, current[h], regimes)
            for h in (_MAIN, _CHECK)
        }

    return Comparison(
        rule=rule,
        by_horizon={h: _difference(values[h], current[h], regimes) for h in values},
        interim=first(INTERIM_DAYS),
        final=first(MIN_DAYS),
    )


def _difference(
    values: Mapping[date, float],
    current: Mapping[date, float],
    regimes: Mapping[date, str],
) -> Difference:
    days = sorted(set(values) & set(current))
    if not days:
        return Difference(0)
    diffs = [values[d] - current[d] for d in days]
    groups: dict[str, list[float]] = defaultdict(list)
    for day, diff in zip(days, diffs):
        groups[regimes.get(day, "unknown")].append(diff)
    return Difference(
        n=len(days),
        mean=statistics.fmean(diffs),
        interval=bootstrap(diffs),
        wins=sum(1 for d in diffs if d > 0),
        by_regime={r: (len(v), statistics.fmean(v)) for r, v in groups.items()},
    )


# ── 판정 ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Judgement:
    verdict: Verdict
    reasons: tuple[str, ...] = ()


def blockers(*, since: date, scan_price: bool, failed_ratio: float) -> tuple[str, ...]:
    """판정하지 않는 이유. 비어 있으면 판정한다.

    시작일은 확인 기간의 첫날이어야 한다. 앞부분을 뺀 기간으로 판정할 수 없다.
    """
    found = []
    if since != CONFIRM_FROM:
        found.append(f"--since 가 확인 기간의 첫날({CONFIRM_FROM})이 아님")
    if not scan_price:
        found.append("선별 시점 가격이 아니라 당일 종가로 계산함")
    if failed_ratio > MAX_FAILED_RATIO:
        found.append(f"일봉 실패 종목이 {MAX_FAILED_RATIO:.0%} 를 넘음")
    return tuple(found)


def judge(
    comparisons: Iterable[Comparison], *, blockers: Sequence[str]
) -> dict[SelectionRule, Judgement]:
    """후보 규칙만 판정한다. 기준선과 대조군은 결과에 넣지 않는다."""
    targets = [c for c in comparisons if c.rule in CANDIDATES]
    if blockers:
        shared = Judgement(Verdict.EXPLORE, tuple(blockers))
    elif _should_stop(targets):
        why = f"첫 {INTERIM_DAYS}일의 {_MAIN}거래일 차이가 세 후보 모두 0 이하"
        shared = Judgement(Verdict.STOP, (why,))
    else:
        return {c.rule: _judge(c) for c in targets}
    return {c.rule: shared for c in targets}


def _should_stop(targets: Sequence[Comparison]) -> bool:
    """중간 확인 — 세 후보 모두 나아진 것이 없으면 그만둔다. 채택에는 쓰지 않는다."""
    main = [c.interim[_MAIN] for c in targets]
    return bool(main) and all(
        d.n == INTERIM_DAYS and d.mean is not None and d.mean <= 0 for d in main
    )


def _judge(comparison: Comparison) -> Judgement:
    main, check = comparison.final[_MAIN], comparison.final[_CHECK]
    if main.n < MIN_DAYS:
        days = f"측정이 끝난 날 {main.n}일 (필요 {MIN_DAYS}일)"
        return Judgement(Verdict.WAIT, (days,))
    unmet = tuple(_unmet(main, check))
    return Judgement(Verdict.FAIL if unmet else Verdict.PASS, unmet)


def _unmet(main: Difference, check: Difference) -> Iterable[str]:
    if main.interval is None or main.interval.ci983[0] <= 0:
        yield f"{_MAIN}거래일 차이의 98.3% 구간 하한이 0 이하"
    if main.interval is None or main.interval.block983[0] <= 0:
        yield f"{_MAIN}거래일 차이의 {BLOCK_DAYS}일 묶음 98.3% 구간 하한이 0 이하"
    if check.mean is None or check.mean < 0:
        yield f"{_CHECK}거래일 차이가 음수"
    for regime, (n, mean) in sorted(main.by_regime.items()):
        if n >= MIN_REGIME_DAYS and mean < 0:
            yield f"{regime} 체제({n}일)의 {_MAIN}거래일 차이가 음수"
