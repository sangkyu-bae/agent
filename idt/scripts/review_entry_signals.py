"""매수 판단의 점수·신호가 이후 성적을 가려내는지 점검한다 (읽기 전용).

근거 문서: docs/research/ma-entry-signal-review.md — 2026-12-29 에 본 표와, 그때 적어 둔
가설 3개(H1~H3)를 새 판단으로 다시 확인하기 위한 명령이다.
- DB 만 읽는다. 아무것도 저장하지 않고 KIS 를 호출하지 않는다.
- 성적은 사후 추적이 이미 계산해 둔 'N거래일 지수 대비 수익률'이다. 최신 값을 보려면
  먼저 관심종목 화면에서 '지금 갱신'을 한 번 돌린다.
- 같은 종목·기준일 판단은 마지막 것 하나만 센다.
- 가설은 이 파일에 고정돼 있다. 결과를 보고 기준을 바꾸면 확인의 의미가 없어진다.
- --since/--until 은 사후 추적 기준일(판단 뒤 첫 거래일)이다.

    cd idt
    uv run python -m scripts.review_entry_signals --since 2026-12-24
    uv run python -m scripts.review_entry_signals --since 2026-11-26 --until 2026-12-23
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import statistics
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaReportModel,
)

MIN_GROUP = 10  # 한쪽이 이보다 적으면 판정하지 않는다
PERMUTATIONS = 10_000
SEED = 20261229
NUMERIC_FACTS = (
    "foreign_streak",
    "smart_streak",
    "institution_streak",
    "near_high_pct",
    "ma20_slope_pct",
    "ma60_slope_pct",
    "rsi14",
    "gap_ma20_pct",
    "volume_ratio",
    "sector_change_20d",
    "board_change_20d",
)


@dataclass(frozen=True)
class Row:
    decision_id: int
    symbol: str
    regime: str
    score: int | None
    score_ok: bool
    excess: float | None  # N거래일 지수 대비 수익률 (%p). 아직 안 나왔으면 None
    rules: frozenset[str]  # 후보 신호 규칙 이름
    facts: dict[str, object]  # 판단 사실 중 숫자 항목


@dataclass(frozen=True)
class Summary:
    n: int
    measured: int
    median: float | None
    win_rate: float | None  # 지수를 이긴 비율


@dataclass(frozen=True)
class Hypothesis:
    key: str
    claim: str
    scope: Callable[[Row], bool]
    good: Callable[[Row], bool]
    bad: Callable[[Row], bool]


@dataclass(frozen=True)
class Check:
    hypothesis: Hypothesis
    good: Summary
    bad: Summary
    diff: float | None  # 좋은 쪽 중앙값 − 나쁜 쪽 중앙값
    enough: bool
    p: float | None  # 한쪽 순열 검정 (평균 차이). 표본이 부족하면 None


def _num(row: Row, key: str) -> float | None:
    value = row.facts.get(key)
    return float(value) if isinstance(value, int | float) else None


def _neutral(row: Row) -> bool:
    return row.regime == "neutral"


def _at_least(key: str, bound: float) -> Callable[[Row], bool]:
    return lambda r: (v := _num(r, key)) is not None and v >= bound


def _below(key: str, bound: float) -> Callable[[Row], bool]:
    return lambda r: (v := _num(r, key)) is not None and v < bound


# 2026-12-29 에 고정. 기준값을 바꾸지 않는다 (문서 §4).
HYPOTHESES: tuple[Hypothesis, ...] = (
    Hypothesis(
        "H1",
        "외국인 연속 순매수(2일 이상)가 연속 순매도(−1일 이하)보다 낫다",
        scope=lambda r: True,
        good=_at_least("foreign_streak", 2),
        bad=_below("foreign_streak", 0),
    ),
    Hypothesis(
        "H2",
        "중립 체제에서 고점의 70% 이상이 70% 미만보다 낫다",
        scope=_neutral,
        good=_at_least("near_high_pct", 70),
        bad=_below("near_high_pct", 70),
    ),
    Hypothesis(
        "H3",
        "중립 체제에서 이동평균 교차 신호가 없는 쪽이 있는 쪽보다 낫다",
        scope=_neutral,
        good=lambda r: "ma_cross" not in r.rules,
        bad=lambda r: "ma_cross" in r.rules,
    ),
)


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float:
    """순위 상관. 한쪽 값이 모두 같으면 0."""
    a, b = _ranks(xs), _ranks(ys)
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    var = sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)
    return cov / var**0.5 if var else 0.0


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for k in range(start, end + 1):
            ranks[order[k]] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def summarize(rows: Sequence[Row]) -> Summary:
    values = [r.excess for r in rows if r.excess is not None]
    if not values:
        return Summary(len(rows), 0, None, None)
    wins = sum(1 for v in values if v > 0)
    return Summary(
        len(rows), len(values), statistics.median(values), wins / len(values)
    )


def permutation_p(good: Sequence[float], bad: Sequence[float]) -> float:
    """'좋은 쪽 평균이 더 크다'의 한쪽 p 값. 시드를 고정해 다시 돌려도 같다."""
    observed = statistics.fmean(good) - statistics.fmean(bad)
    pool, cut = [*good, *bad], len(good)
    rng = random.Random(SEED)
    hits = 0
    for _ in range(PERMUTATIONS):
        rng.shuffle(pool)
        diff = statistics.fmean(pool[:cut]) - statistics.fmean(pool[cut:])
        hits += diff >= observed
    return (hits + 1) / (PERMUTATIONS + 1)


def check(hypothesis: Hypothesis, rows: Sequence[Row]) -> Check:
    scoped = [r for r in rows if hypothesis.scope(r)]
    good = [r for r in scoped if hypothesis.good(r)]
    bad = [r for r in scoped if hypothesis.bad(r)]
    g, b = summarize(good), summarize(bad)
    diff = None if g.median is None or b.median is None else g.median - b.median
    enough = min(g.measured, b.measured) >= MIN_GROUP
    p = None
    if enough:
        p = permutation_p(_values(good), _values(bad))
    return Check(hypothesis, g, b, diff, enough, p)


def _values(rows: Sequence[Row]) -> list[float]:
    return [r.excess for r in rows if r.excess is not None]


def _line(label: str, s: Summary) -> str:
    if s.median is None or s.win_rate is None:
        return f"  {label}: {s.n}건 (측정 0건)"
    return (
        f"  {label}: {s.n}건 (측정 {s.measured}건) · 지수 대비 중앙값 "
        f"{s.median:+.1f}%p · 이긴 비율 {s.win_rate:.0%}"
    )


def _check_lines(c: Check) -> list[str]:
    lines = [f"\n[{c.hypothesis.key}] {c.hypothesis.claim}"]
    lines += [_line("좋다고 본 쪽", c.good), _line("나쁘다고 본 쪽", c.bad)]
    if not c.enough:
        lines.append(f"  → 표본 부족 (한쪽 측정 {MIN_GROUP}건 미만) — 판정하지 않음")
        return lines
    side = "가설과 같은 방향" if (c.diff or 0) > 0 else "가설과 반대 방향"
    lines.append(f"  → 차이 {c.diff:+.1f}%p · {side} · p={c.p:.3f} (한쪽 순열 검정)")
    return lines


def _fact_lines(rows: Sequence[Row]) -> list[str]:
    lines = ["\n[참고] 숫자 항목과 성적의 순위 상관 — 새 가설을 고르는 용도가 아니다"]
    for key in NUMERIC_FACTS:
        pairs = [
            (v, r.excess)
            for r in rows
            if (v := _num(r, key)) is not None and r.excess is not None
        ]
        if len(pairs) < MIN_GROUP:
            lines.append(f"  {key}: 측정 {len(pairs)}건 — 표본 부족")
            continue
        xs, ys = zip(*pairs, strict=True)
        lines.append(f"  {key}: {spearman(xs, ys):+.2f} ({len(pairs)}건)")
    return lines


def render(rows: Sequence[Row], horizon: int) -> str:
    lines = [f"매수 판단 {len(rows)}건 (종목·기준일 고유) · {horizon}거래일 지수 대비"]
    lines.append(_line("전체", summarize(rows)))
    lines.append(_line("점수 통과", summarize([r for r in rows if r.score_ok])))
    lines.append(_line("점수 미통과", summarize([r for r in rows if not r.score_ok])))
    scored = [(float(r.score), r.excess) for r in rows if _has_both(r)]
    if len(scored) >= MIN_GROUP:
        xs, ys = zip(*scored, strict=True)
        lines.append(f"  점수와 성적의 순위 상관: {spearman(xs, ys):+.2f}")
    for hypothesis in HYPOTHESES:
        lines += _check_lines(check(hypothesis, rows))
    lines += _fact_lines(rows)
    lines.append("\n가설 3개를 한 번에 보므로 p 는 0.05/3 ≈ 0.017 아래일 때만 본다.")
    return "\n".join(lines)


def _has_both(row: Row) -> bool:
    return row.score is not None and row.excess is not None


def _to_row(decision, excess, header_facts, min_score: Callable[[str], int]) -> Row:
    facts = header_facts if isinstance(header_facts, dict) else {}
    judged = facts.get("judgement_facts") or {}
    signals = facts.get("signals") or []
    regime = decision.regime or "neutral"
    return Row(
        decision_id=decision.id,
        symbol=decision.symbol,
        regime=regime,
        score=decision.score,
        score_ok=decision.score is not None and decision.score >= min_score(regime),
        excess=None if excess is None else float(excess),
        rules=frozenset(
            s["rule"] for s in signals if isinstance(s, dict) and "rule" in s
        ),
        facts={
            k: v for k in NUMERIC_FACTS if (v := _as_number(judged.get(k))) is not None
        },
    )


def _as_number(value: object) -> int | float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return value
    try:
        return float(str(value))
    except ValueError:
        return None


async def load(
    factory: async_sessionmaker, since: date, until: date, *, horizon: int
) -> list[Row]:
    """기간 안 매수 판단을 읽는다. 같은 종목·기준일은 마지막 판단만 남긴다."""
    outcome = MaDecisionOutcomeModel
    stmt = (
        select(
            MaDecisionModel,
            getattr(outcome, f"excess_{horizon}"),
            outcome.base_date,
            MaReportModel.header_facts,
        )
        .join(outcome, outcome.decision_id == MaDecisionModel.id)
        .outerjoin(MaReportModel, MaReportModel.id == MaDecisionModel.report_id)
        .where(MaDecisionModel.kind == "buy", MaDecisionModel.price_at_decision > 0)
        .where(outcome.status != "excluded")
        .where(outcome.base_date >= since, outcome.base_date <= until)
        .order_by(MaDecisionModel.id)
    )
    min_score = MarketAnalysisSetting().min_score
    async with factory() as session:
        found = (await session.execute(stmt)).all()
    latest = {
        (d.symbol, base): _to_row(d, ex, hf, min_score) for d, ex, base, hf in found
    }
    return list(latest.values())


@asynccontextmanager
async def _factory() -> AsyncIterator[async_sessionmaker]:
    from src.config import settings

    engine = create_async_engine(settings.database_url)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _main(args: argparse.Namespace) -> None:
    async with _factory() as factory:
        rows = await load(factory, args.since, args.until, horizon=args.horizon)
    print(render(rows, args.horizon))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", required=True, type=date.fromisoformat)
    parser.add_argument("--until", type=date.fromisoformat, default=date.max)
    parser.add_argument("--horizon", type=int, choices=(5, 10, 20), default=10)
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(_main(parser.parse_args()))
