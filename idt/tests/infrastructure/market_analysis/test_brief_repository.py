"""시장 브리프 저장소 (SQLite 실제 세션) — 저장 · 회차별 조회 · 최신 1건.

Design Ref: macro-sector-brief §3.4, §9.2 BriefStore (I1).
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import (
    MarketBrief,
    RiskEvent,
    SectorStrength,
    Theme,
)
from src.infrastructure.market_analysis.brief_repository import BriefRepository
from src.infrastructure.market_analysis.models import MaMarketBriefModel
from src.infrastructure.persistence.models.base import Base

D = Decimal
DAY = date(2026, 12, 1)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(c, tables=[MaMarketBriefModel.__table__])
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _brief(round_id: int = 213, **kw) -> MarketBrief:
    base = dict(
        id=None,
        round_id=round_id,
        trade_date=DAY,
        provisional=True,
        bars=20,
        board_change={"kospi": D("2.31"), "kosdaq": None},
        strengths=(
            SectorStrength(
                board="kospi",
                sector="전기·전자",
                code="0013",
                change_pct=D("6.43"),
                rel_pct=D("4.12"),
                rank=1,
                rel_median_pct=D("1.50"),
                status=EvidenceStatus.PROVISIONAL,
            ),
            SectorStrength(
                board="kosdaq",
                sector="제약",
                code="1024",
                change_pct=None,
                rel_pct=None,
                rank=None,
                status=EvidenceStatus.SOURCE_UNAVAILABLE,
            ),
        ),
        risk_events=(
            RiskEvent(
                title="화학 규제",
                severity="high",
                affected_sectors=("화학",),
                source_date=date(2026, 11, 30),
                source="연합",
            ),
        ),
        themes=(Theme(name="수출", sectors=("전기·전자",), source_date=None),),
        summary="요약",
        llm_status=EvidenceStatus.OK,
        research_status=EvidenceStatus.OK,
        dropped={"sector": 1, "severity": 0, "date": 2},
        basis="median",
    )
    base.update(kw)
    return MarketBrief(**base)


def _repo(factory) -> BriefRepository:
    return BriefRepository(factory, MagicMock())


async def test_save_and_load_by_round(factory):
    repo = _repo(factory)
    brief = _brief()
    brief_id = await repo.save(
        brief, run_id="run-1", tokens=1200, cost_usd=D("0.0123"), request_id="r"
    )
    assert brief_id is not None
    assert await repo.by_round(213, "r") == replace(brief, id=brief_id)


async def test_missing_round_is_none(factory):
    assert await _repo(factory).by_round(999, "r") is None
    assert await _repo(factory).latest("r") is None


async def test_latest_is_the_newest_row(factory):
    repo = _repo(factory)
    await repo.save(_brief(1), run_id=None, tokens=0, cost_usd=D("0"), request_id="r")
    newest = await repo.save(
        _brief(2, summary="두 번째"),
        run_id=None,
        tokens=0,
        cost_usd=D("0"),
        request_id="r",
    )
    latest = await repo.latest("r")
    assert latest is not None and (latest.id, latest.summary) == (newest, "두 번째")


async def test_saving_the_same_round_again_overwrites(factory):
    repo = _repo(factory)
    first = await repo.save(
        _brief(), run_id=None, tokens=0, cost_usd=D("0"), request_id="r"
    )
    second = await repo.save(
        _brief(summary="다시"),
        run_id="run-2",
        tokens=5,
        cost_usd=D("0"),
        request_id="r",
    )
    assert first == second
    async with factory() as session:
        count = await session.scalar(select(func.count(MaMarketBriefModel.id)))
        row = await session.get(MaMarketBriefModel, first)
    assert count == 1 and row.summary == "다시" and row.run_id == "run-2"


async def test_cost_and_tokens_are_stored(factory):
    repo = _repo(factory)
    brief_id = await repo.save(
        _brief(), run_id="run-1", tokens=1200, cost_usd=D("0.0123"), request_id="r"
    )
    async with factory() as session:
        row = await session.get(MaMarketBriefModel, brief_id)
    assert (row.tokens, row.cost_usd, row.llm_status) == (1200, D("0.0123"), "OK")


async def test_save_failure_is_logged_and_raised(factory):
    logger = MagicMock()
    repo = BriefRepository(lambda: (_ for _ in ()).throw(RuntimeError("db")), logger)
    with pytest.raises(RuntimeError):
        await repo.save(
            _brief(), run_id=None, tokens=0, cost_usd=D("0"), request_id="r"
        )
    assert logger.error.called


# ── macro-brief-high-scope §3.2·§3.4 ──────────────────────────────────────


async def test_verified_event_fields_and_research_text_round_trip(factory):
    repo = _repo(factory)
    event = RiskEvent(
        title="금리 인상",
        severity="medium",
        affected_sectors=("금융", "보험", "부동산"),
        source_date=date(2026, 11, 30),
        source="연합",
        raw_severity="high",
        downgrade="TOO_MANY_SECTORS",
        evidence="기준금리를 3.25%로 인상했다",
        confirmed_sectors=(),
    )
    brief = _brief(risk_events=(event,))
    brief_id = await repo.save(
        brief,
        run_id=None,
        tokens=0,
        cost_usd=D("0"),
        request_id="r",
        research_text="검색 원문 " * 10,
    )
    assert await repo.by_round(213, "r") == replace(brief, id=brief_id)
    async with factory() as session:
        row = await session.get(MaMarketBriefModel, brief_id)
    assert row.research_text == "검색 원문 " * 10


async def test_research_text_defaults_to_null(factory):
    brief_id = await _repo(factory).save(
        _brief(), run_id=None, tokens=0, cost_usd=D("0"), request_id="r"
    )
    async with factory() as session:
        row = await session.get(MaMarketBriefModel, brief_id)
    assert row.research_text is None


async def test_rows_written_before_verification_restore_with_old_meaning(factory):
    """V109 이전 행 — 이벤트 JSON 에 새 키가 없다."""
    repo = _repo(factory)
    brief_id = await repo.save(
        _brief(), run_id=None, tokens=0, cost_usd=D("0"), request_id="r"
    )
    async with factory() as session, session.begin():
        row = await session.get(MaMarketBriefModel, brief_id)
        row.risk_events = [
            {
                "title": "화학 규제",
                "severity": "high",
                "affected_sectors": ["화학"],
                "source_date": "2026-11-30",
                "source": None,
            }
        ]
    (event,) = (await repo.by_round(213, "r")).risk_events
    assert (event.raw_severity, event.downgrade, event.evidence) == (None, None, None)
    assert event.confirmed_sectors is None
    assert event.penalized_sectors == ("화학",)
