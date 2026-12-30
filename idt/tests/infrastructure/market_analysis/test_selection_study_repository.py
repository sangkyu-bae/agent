"""ma-candidate-selection §8.3 R3 — 측정용 읽기 조회 (SQLite 실제 세션)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import date, datetime

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.infrastructure.market_analysis.models import (
    MaMarketRegimeModel,
    MaRoundItemModel,
    MaRoundModel,
)
from src.infrastructure.market_analysis.selection_study_repository import (
    SelectionStudyRepository,
)
from src.infrastructure.persistence.models.base import Base

NOW = datetime(2026, 12, 1, 1, 0)
D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)
SQL: list[str] = []


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    tables = [
        m.__table__ for m in (MaRoundModel, MaRoundItemModel, MaMarketRegimeModel)
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    made = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    await _seed(made)
    SQL.clear()
    event.listen(
        engine.sync_engine,
        "before_cursor_execute",
        lambda _c, _cur, sql, *_: SQL.append(sql),
    )
    try:
        yield made
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _round(rid, day, status="done"):
    return MaRoundModel(
        id=rid,
        trade_date=day,
        slot=f"{rid:02d}:00",
        kind="intraday",
        run_trigger="auto",
        status=status,
        started_at=NOW,
    )


def _item(rid, symbol, status, signals=None, volume=None):
    return MaRoundItemModel(
        round_id=rid,
        symbol=symbol,
        name=symbol,
        signals=signals or [],
        status=status,
        volume=volume,
        created_at=NOW,
    )


async def _seed(made):
    async with made() as s, s.begin():
        s.add_all([_round(9, D1), _round(2, D2, "failed"), _round(3, D2)])
        s.add_all([_round(4, D2, "running"), _round(5, D3), _round(6, D2, "skipped")])
        await s.flush()
        signal = {"rule": "gap", "values": {"close": 100}}
        s.add_all(
            [
                _item(3, "B", "done", [signal], 7),
                _item(3, "A", "over_cap"),
                _item(2, "C", "failed"),
                _item(4, "RUN", "analyzing"),
                _item(9, "OLD", "done"),
                _item(5, "NEW", "done"),
            ]
        )
        s.add_all(
            MaMarketRegimeModel(trade_date=d, regime=r, created_at=NOW)
            for d, r in ((D1, "bear"), (D2, "neutral"), (D3, "bull"))
        )


async def test_rounds_in_period_ordered_without_running_or_empty(factory):
    rounds = await SelectionStudyRepository(factory).rounds(D2, D2)
    assert [(r.round_id, r.day) for r in rounds] == [(2, D2), (3, D2)]
    first, second = rounds[1].rows
    assert (first.symbol, first.status, first.volume) == ("B", "done", 7)
    assert first.signals == ({"rule": "gap", "values": {"close": 100}},)
    assert (second.symbol, second.signals, second.volume) == ("A", (), None)


async def test_regimes_in_period(factory):
    assert await SelectionStudyRepository(factory).regimes(D1, D2) == {
        D1: "bear",
        D2: "neutral",
    }


async def test_repository_only_reads(factory):
    repo = SelectionStudyRepository(factory)
    await repo.rounds(D1, D3)
    await repo.regimes(D1, D3)
    assert SQL and all(q.lstrip().upper().startswith("SELECT") for q in SQL)
