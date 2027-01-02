"""서버 채움 값 소급 저장소 (SQLite 실제 세션) — ma-level-fill-outcome §2.3·§3.7."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.infrastructure.market_analysis.level_fill_backfill_repository import (
    LevelFillBackfillRepository,
)
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaEvidenceModel,
)
from src.infrastructure.persistence.models.base import Base

D = Decimal
NOW = datetime(2026, 12, 10, 1, 0)
SINCE = datetime(2026, 11, 30, 15, 0)
BARS = {"bars": [{"ts": "2026-12-01", "high": "110", "low": "90"}]}


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    models = (MaDecisionModel, MaDecisionOutcomeModel, MaEvidenceModel)
    tables = [m.__table__ for m in models]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _repo(factory) -> LevelFillBackfillRepository:
    return LevelFillBackfillRepository(factory, MagicMock())


async def _add(factory, *rows):
    async with factory() as s, s.begin():
        s.add_all(rows)


def _decision(decision_id, **over) -> MaDecisionModel:
    base = {
        "id": decision_id,
        "kind": "buy",
        "symbol": "005930",
        "decision": "skip",
        "score": 6,
        "regime": "neutral",
        "price_at_decision": D("100"),
        "target_price": None,
        "stop_loss": D("92"),
        "report_id": 7,
        "provisional": False,
        "created_at": NOW,
    }
    return MaDecisionModel(**{**base, **over})


def _outcome(decision_id, **over) -> MaDecisionOutcomeModel:
    base = {
        "decision_id": decision_id,
        "symbol": "005930",
        "base_date": date(2026, 12, 10),
        "base_price": D("100"),
        "adjust_factor": D("1"),
        "last_day": date(2026, 12, 24),
        "fill_last_day": date(2026, 12, 24),
        "status": "tracking",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return MaDecisionOutcomeModel(**{**base, **over})


def _evidence(report_id=7, symbol="005930", payload=BARS, **over) -> MaEvidenceModel:
    base = {
        "report_id": report_id,
        "source": "kis",
        "tool": "get_price_history",
        "args": {"symbol": symbol, "interval": "D"},
        "payload": payload if isinstance(payload, str) else json.dumps(payload),
        "is_error": False,
        "fetched_at": NOW,
    }
    return MaEvidenceModel(**{**base, **over})


async def test_candidate_carries_the_decision_and_its_stored_bars(factory):
    await _add(factory, _decision(1), _outcome(1), _evidence())
    (c,) = await _repo(factory).candidates(SINCE, "r")
    assert (c.decision_id, c.symbol, c.score, c.regime) == (1, "005930", 6, "neutral")
    assert (c.price, c.target, c.stop) == (D(100), None, D(92))
    assert (c.has_outcome, c.already_filled) == (True, False)
    assert c.bars_payload == BARS


async def test_only_priced_buys_with_an_empty_level_since_the_date(factory):
    await _add(
        factory,
        _decision(1),
        _decision(2, target_price=D("110")),  # 둘 다 있다
        _decision(3, kind="sell"),
        _decision(4, price_at_decision=None),
        _decision(5, created_at=SINCE - timedelta(seconds=1)),
        _decision(6, target_price=D("110"), stop_loss=None),
        _decision(7, target_price=None, stop_loss=None),
    )
    found = await _repo(factory).candidates(SINCE, "r")
    assert [c.decision_id for c in found] == [1, 6, 7]


@pytest.mark.parametrize(
    "gate",
    [
        {"level_candidates": {"mode": "shadow", "fill": None}},
        {"level_candidates": {"mode": "shadow", "error": "판정 실패"}},
    ],
)
async def test_decision_with_a_recorded_check_is_not_a_candidate(factory, gate):
    await _add(factory, _decision(1, gate=gate), _decision(2, gate={"reasons": []}))
    found = await _repo(factory).candidates(SINCE, "r")
    assert [c.decision_id for c in found] == [2]


async def test_outcome_state_is_reported(factory):
    await _add(
        factory,
        _decision(1),
        _decision(2),
        _outcome(2, fill_source="backfill", fill_target=D("120")),
    )
    first, second = await _repo(factory).candidates(SINCE, "r")
    assert (first.has_outcome, first.already_filled) == (False, False)
    assert (second.has_outcome, second.already_filled) == (True, True)


async def test_bars_come_from_the_same_report_and_symbol(factory):
    other = {"bars": [{"ts": "2026-12-01", "high": "1", "low": "1"}]}
    await _add(
        factory,
        _decision(1),
        _evidence(symbol="000660", payload=other),
        _evidence(report_id=8, payload=other),
        _evidence(tool="get_quote", payload=other),
        _evidence(is_error=True, payload=other),
        _evidence(),
    )
    (c,) = await _repo(factory).candidates(SINCE, "r")
    assert c.bars_payload == BARS


@pytest.mark.parametrize("payload", ["not json", "[1, 2]", None])
async def test_unreadable_bars_are_reported_as_missing(factory, payload):
    await _add(factory, _decision(1), _evidence(payload=payload or "null"))
    (c,) = await _repo(factory).candidates(SINCE, "r")
    assert c.bars_payload is None


async def test_decision_without_a_report_has_no_bars(factory):
    await _add(factory, _decision(1, report_id=None), _evidence())
    (c,) = await _repo(factory).candidates(SINCE, "r")
    assert c.bars_payload is None


async def _row(factory, decision_id):
    async with factory() as s:
        stmt = select(MaDecisionOutcomeModel).where(
            MaDecisionOutcomeModel.decision_id == decision_id
        )
        return (await s.execute(stmt)).scalar_one()


async def test_save_fills_sets_the_values_and_clears_the_measurement(factory):
    await _add(factory, _decision(1), _outcome(1, reach="stop", ret_5=D("3")))
    fill = FillLevels(D("120"), None, True, FillSource.BACKFILL)
    later = NOW + timedelta(days=1)
    assert await _repo(factory).save_fills({1: fill}, later, "r") == 1
    row = await _row(factory, 1)
    assert (row.fill_target, row.fill_stop, row.fill_source) == (
        D(120),
        None,
        "backfill",
    )
    assert row.fill_price_ok is True
    assert (row.fill_reach, row.fill_reach_date, row.fill_last_day) == (None,) * 3
    assert (row.reach, row.ret_5, row.last_day) == ("stop", D(3), date(2026, 12, 24))
    assert row.updated_at == later


async def test_save_fills_never_overwrites_an_existing_fill(factory):
    await _add(
        factory,
        _decision(1),
        _outcome(1, fill_source="gate", fill_target=D("130"), fill_reach="target"),
    )
    fill = FillLevels(D("120"), None, None, FillSource.BACKFILL)
    repo = _repo(factory)
    assert await repo.save_fills({1: fill, 99: fill}, NOW, "r") == 0
    row = await _row(factory, 1)
    assert (row.fill_target, row.fill_source, row.fill_reach) == (
        D(130),
        "gate",
        "target",
    )


async def test_saving_twice_changes_one_row_once(factory):
    await _add(factory, _decision(1), _outcome(1))
    fill = FillLevels(None, D("90"), False, FillSource.BACKFILL)
    repo = _repo(factory)
    assert await repo.save_fills({1: fill}, NOW, "r") == 1
    assert await repo.save_fills({1: fill}, NOW, "r") == 0
