"""매수 판단 신호 점검 명령 — 읽기 전용 집계 (ma-entry-signal-review.md)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import date, datetime
from decimal import Decimal

import pytest
from scripts.review_entry_signals import (
    HYPOTHESES,
    Row,
    check,
    load,
    permutation_p,
    render,
    spearman,
    summarize,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaReportModel,
)
from src.infrastructure.persistence.models.base import Base

D = Decimal
NOW = datetime(2026, 12, 10, 1, 0)


def _row(excess: float | None, **facts: object) -> Row:
    regime = str(facts.pop("regime", "neutral"))
    rules = frozenset(facts.pop("rules", ()))  # type: ignore[arg-type]
    return Row(1, "005930", regime, 6, True, excess, rules, dict(facts))


# ── 순수 계산 ────────────────────────────────────────────────────────────────


def test_spearman_is_one_for_same_order_and_minus_one_for_reverse() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)


def test_spearman_handles_ties_and_constant_input() -> None:
    assert spearman([1, 1, 2, 2], [1, 1, 2, 2]) == pytest.approx(1.0)
    assert spearman([5, 5, 5], [1, 2, 3]) == 0.0


def test_summarize_reports_count_median_and_win_rate() -> None:
    rows = [_row(4.0), _row(-2.0), _row(1.0), _row(None)]
    s = summarize(rows)
    assert (s.n, s.measured) == (4, 3)
    assert s.median == pytest.approx(1.0)
    assert s.win_rate == pytest.approx(2 / 3)


def test_summarize_of_nothing_measured_has_no_numbers() -> None:
    s = summarize([_row(None)])
    assert (s.n, s.measured, s.median, s.win_rate) == (1, 0, None, None)


def test_permutation_p_is_small_for_separated_groups_and_repeatable() -> None:
    good, bad = [5.0] * 12, [-5.0] * 12
    p = permutation_p(good, bad)
    assert p < 0.01
    assert p == permutation_p(good, bad)  # 시드 고정


def test_permutation_p_is_large_when_groups_look_alike() -> None:
    assert permutation_p([1.0, -1.0] * 6, [1.0, -1.0] * 6) > 0.4


# ── 미리 적어 둔 가설 ─────────────────────────────────────────────────────────


def test_three_hypotheses_are_fixed() -> None:
    assert [h.key for h in HYPOTHESES] == ["H1", "H2", "H3"]


def test_h1_splits_on_foreign_streak() -> None:
    h1 = HYPOTHESES[0]
    rows = [_row(3.0, foreign_streak=2), _row(-3.0, foreign_streak=-1)]
    rows.append(_row(9.0, foreign_streak=0))  # 가운데는 어느 쪽도 아님
    result = check(h1, rows)
    assert (result.good.n, result.bad.n) == (1, 1)
    assert result.diff == pytest.approx(6.0)


def test_h2_and_h3_only_look_at_neutral_regime() -> None:
    h2, h3 = HYPOTHESES[1], HYPOTHESES[2]
    rows = [
        _row(5.0, near_high_pct=80),
        _row(-5.0, near_high_pct=50),
        _row(-9.0, near_high_pct=90, regime="strong_bear"),
        _row(1.0, rules=("ma_cross",)),
    ]
    assert (check(h2, rows).good.n, check(h2, rows).bad.n) == (1, 1)
    r3 = check(h3, rows)
    assert (r3.good.n, r3.bad.n) == (2, 1)  # 좋은 쪽 = 교차 신호 없음


def test_check_marks_small_groups_as_not_enough() -> None:
    result = check(HYPOTHESES[0], [_row(3.0, foreign_streak=2)])
    assert result.enough is False
    assert result.p is None


def test_render_names_each_hypothesis_and_warns_on_small_sample() -> None:
    text = render([_row(3.0, foreign_streak=2), _row(-3.0, foreign_streak=-1)], 10)
    assert "H1" in text and "H2" in text and "H3" in text
    assert "표본 부족" in text


# ── DB 읽기 ──────────────────────────────────────────────────────────────────


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    models = (MaDecisionModel, MaDecisionOutcomeModel, MaReportModel)
    tables = [m.__table__ for m in models]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


async def _seed(
    factory, decision_id, *, base=date(2026, 12, 10), excess=D("3.5"), symbol="005930"
):
    facts = {
        "signals": [{"rule": "ma_cross"}],
        "judgement_facts": {"foreign_streak": 3, "near_high_pct": "81.5"},
    }
    async with factory() as s, s.begin():
        s.add(
            MaReportModel(
                id=decision_id,
                symbol=symbol,
                trade_date=base,
                provisional=False,
                signals=[],
                header_facts=facts,
                status="done",
                tokens=0,
                cost_usd=D("0"),
                created_at=NOW,
            )
        )
        s.add(
            MaDecisionModel(
                id=decision_id,
                kind="buy",
                symbol=symbol,
                decision="skip",
                score=6,
                regime="neutral",
                price_at_decision=D("100"),
                report_id=decision_id,
                provisional=False,
                created_at=NOW,
            )
        )
        s.add(
            MaDecisionOutcomeModel(
                decision_id=decision_id,
                symbol=symbol,
                base_date=base,
                base_price=D("100"),
                adjust_factor=D("1"),
                excess_10=excess,
                status="tracking",
                created_at=NOW,
                updated_at=NOW,
            )
        )


async def test_load_reads_facts_rules_and_excess(factory) -> None:
    await _seed(factory, 1)
    (row,) = await load(factory, date(2026, 12, 1), date(2026, 12, 31), horizon=10)
    assert row.excess == pytest.approx(3.5)
    assert row.rules == frozenset({"ma_cross"})
    assert row.facts["foreign_streak"] == 3
    assert row.facts["near_high_pct"] == pytest.approx(81.5)
    assert row.score_ok is True


async def test_load_keeps_one_row_per_symbol_and_base_date(factory) -> None:
    await _seed(factory, 1)
    await _seed(factory, 2)  # 같은 종목·기준일 — 마지막 판단만
    await _seed(factory, 3, symbol="000660")
    rows = await load(factory, date(2026, 12, 1), date(2026, 12, 31), horizon=10)
    assert sorted(r.decision_id for r in rows) == [2, 3]


async def test_load_filters_by_base_date(factory) -> None:
    await _seed(factory, 1, base=date(2026, 12, 10))
    await _seed(factory, 2, base=date(2026, 12, 24), symbol="000660")
    rows = await load(factory, date(2026, 12, 24), date(2026, 12, 31), horizon=10)
    assert [r.decision_id for r in rows] == [2]
