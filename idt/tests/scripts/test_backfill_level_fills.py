"""ma-level-fill-outcome §2.3·§11.4 — 서버 채움 값 소급 명령 (SQLite 실제 세션)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from scripts.backfill_level_fills import render, run, since_utc
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.application.market_analysis.level_fill_backfill import BackfillItem
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaEvidenceModel,
    MaSettingModel,
)
from src.infrastructure.persistence.models.base import Base

D = Decimal
NOW = datetime(2026, 12, 10, 1, 0)
SINCE = date(2026, 12, 1)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    models = (MaDecisionModel, MaDecisionOutcomeModel, MaEvidenceModel, MaSettingModel)
    tables = [m.__table__ for m in models]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _bars() -> str:
    rows = []
    for i in range(20):
        day = date(2026, 11, 2) + timedelta(days=i)
        high = "120" if i == 10 else "100"
        rows.append({"ts": day.isoformat(), "high": high, "low": "95", "close": "98"})
    return json.dumps({"bars": rows})


async def _seed(factory, decision_id, *, created=NOW, outcome=True):
    async with factory() as s, s.begin():
        s.add(
            MaDecisionModel(
                id=decision_id,
                kind="buy",
                symbol="005930",
                decision="skip",
                score=6,
                regime="neutral",
                price_at_decision=D("100"),
                target_price=None,
                stop_loss=D("92"),
                report_id=decision_id,
                provisional=False,
                created_at=created,
            )
        )
        s.add(
            MaEvidenceModel(
                report_id=decision_id,
                source="kis",
                tool="get_price_history",
                args={"symbol": "005930"},
                payload=_bars(),
                is_error=False,
                fetched_at=created,
            )
        )
        if outcome:
            s.add(
                MaDecisionOutcomeModel(
                    decision_id=decision_id,
                    symbol="005930",
                    base_date=date(2026, 12, 10),
                    base_price=D("100"),
                    adjust_factor=D("1"),
                    last_day=date(2026, 12, 24),
                    fill_last_day=date(2026, 12, 24),
                    status="done",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )


async def _fills(factory):
    async with factory() as s:
        stmt = select(MaDecisionOutcomeModel).order_by(
            MaDecisionOutcomeModel.decision_id
        )
        rows = (await s.execute(stmt)).scalars().all()
    return [
        (r.decision_id, r.fill_target, r.fill_source, r.fill_last_day) for r in rows
    ]


def test_since_is_kst_midnight_in_stored_utc():
    assert since_utc(date(2026, 12, 1)) == datetime(2026, 11, 30, 15, 0)


async def test_preview_writes_nothing(factory):
    await _seed(factory, 1)
    items, saved = await run(factory, SINCE, apply=False)
    assert saved == 0 and [i.decision_id for i in items] == [1]
    assert items[0].fill is not None and items[0].fill.target == D(120)
    assert await _fills(factory) == [(1, None, None, date(2026, 12, 24))]


async def test_apply_stores_the_fill_and_rerun_changes_nothing(factory):
    await _seed(factory, 1)
    await _seed(factory, 2, outcome=False)
    await _seed(factory, 3, created=datetime(2026, 11, 30, 14, 59))  # 11-30 23:59 KST
    items, saved = await run(factory, SINCE, apply=True)
    assert saved == 1
    assert [(i.decision_id, i.skipped) for i in items] == [
        (1, None),
        (2, "NO_OUTCOME_ROW"),
    ]
    stored = await _fills(factory)
    assert stored[0] == (1, D(120), "backfill", None)
    assert stored[1][1:3] == (None, None)  # 범위 밖 판단은 그대로

    again, saved = await run(factory, SINCE, apply=True)
    assert saved == 0 and again[0].skipped == "ALREADY_FILLED"
    assert await _fills(factory) == stored


def test_render_lists_fills_skips_and_the_setting_note():
    fill = FillLevels(D("17340"), None, False, FillSource.BACKFILL)
    items = [
        BackfillItem(95, "007700", fill),
        BackfillItem(96, "025770", skipped="NO_BARS"),
    ]
    text = render(items, 0, apply=False)
    assert "95\t007700\t17,340\t-\t미통과\t" in text
    assert "96\t025770\t-\t-\t-\t판단 당시 일봉 없음" in text
    assert "대상 2 · 채움 1 · 건너뜀 1 · 미리보기 (저장할 행 1)" in text
    assert "지금 설정" in text
    assert "저장 1행" in render(items, 1, apply=True)
