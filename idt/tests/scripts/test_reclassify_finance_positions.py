"""ma-finance-sector-split §5·§8.4 — 열린 '금융' 포지션 일회성 보정 스크립트."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal

import pytest
from scripts.reclassify_finance_positions import find_corp, plan_changes, run
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.infrastructure.market_analysis.models import MaPositionModel
from src.infrastructure.persistence.models.base import Base

NOW = datetime(2026, 12, 6, 1, 0, 0)

# 가짜 DART — 종목 코드 → find_corp 응답 (없으면 CORP_NOT_FOUND)
CORPS = {
    "003550": {"industry_code": "64992", "corp_name": "(주)LG"},
    "105560": {"industry_code": "64992", "corp_name": "(주)KB금융지주"},
    "445970": {"industry_code": "66199", "corp_name": "케이비제32호기업인수목적(주)"},
}


class FakeDart:
    def __init__(self, corps: dict[str, dict], fail: frozenset[str] = frozenset()):
        self._corps, self._fail = corps, fail
        self.calls: list[str] = []

    async def __call__(self, symbol: str) -> dict | None:
        self.calls.append(symbol)
        if symbol in self._fail:
            raise RuntimeError("dart down")
        return self._corps.get(symbol)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(c, tables=[MaPositionModel.__table__])
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _position(pid: int, symbol: str, sector: str | None, status: str = "open"):
    price = Decimal("1000")
    return MaPositionModel(
        id=pid,
        symbol=symbol,
        name=f"종목{pid}",
        sector=sector,
        status=status,
        entry_price=price,
        entry_at=NOW,
        target_price=price,
        stop_loss=price,
        created_at=NOW,
        updated_at=NOW,
    )


async def _seed(factory) -> None:
    async with factory() as session:
        session.add_all(
            [
                _position(1, "003550", "금융"),  # LG → 지주회사
                _position(2, "003555", "금융"),  # LG우 → 보통주 재조회 → 지주회사
                _position(3, "105560", "금융"),  # KB금융 → 금융 그대로
                _position(4, "445970", "금융"),  # 스팩
                _position(5, "999990", "금융"),  # DART 없음 → 건너뜀
                _position(6, "000660", "전기·전자"),  # 대상 아님
                _position(7, "003550", "금융", status="closed"),  # 청산 → 대상 아님
            ]
        )
        await session.commit()


async def _sectors(factory) -> dict[int, str | None]:
    async with factory() as session:
        rows = (await session.execute(select(MaPositionModel))).scalars().all()
        return {row.id: row.sector for row in rows}


async def test_find_corp_retries_with_common_share_code():
    dart = FakeDart(CORPS)
    assert (await find_corp("003555", dart))["corp_name"] == "(주)LG"
    assert dart.calls == ["003555", "003550"]


async def test_find_corp_failure_is_none():
    dart = FakeDart(CORPS, fail=frozenset({"003550"}))
    assert await find_corp("003550", dart) is None


async def test_plan_lists_only_open_finance_positions(factory):
    await _seed(factory)
    async with factory() as session:
        changes = await plan_changes(session, FakeDart(CORPS))
    got = {c.position_id: (c.new_sector, c.rule) for c in changes}
    assert got == {
        1: ("지주회사", "holding"),
        2: ("지주회사", "holding"),
        3: ("금융", "finance_name"),
        4: ("스팩", "spac_name"),
        5: (None, None),
    }


async def test_dry_run_changes_nothing(factory):
    await _seed(factory)
    before = await _sectors(factory)
    changes, updated = await run(factory, FakeDart(CORPS), apply=False)
    assert updated == 0 and len(changes) == 5
    assert await _sectors(factory) == before


async def test_apply_updates_refined_rows_only(factory):
    await _seed(factory)
    _, updated = await run(factory, FakeDart(CORPS), apply=True)
    assert updated == 3
    assert await _sectors(factory) == {
        1: "지주회사",
        2: "지주회사",
        3: "금융",
        4: "스팩",
        5: "금융",
        6: "전기·전자",
        7: "금융",
    }


async def test_rerun_after_apply_finds_nothing_to_change(factory):
    await _seed(factory)
    await run(factory, FakeDart(CORPS), apply=True)
    changes, updated = await run(factory, FakeDart(CORPS), apply=True)
    assert updated == 0
    assert all(c.new_sector in (None, "금융") for c in changes)


async def test_dart_failure_skips_symbol_and_applies_the_rest(factory):
    await _seed(factory)
    dart = FakeDart(CORPS, fail=frozenset({"445970"}))
    changes, updated = await run(factory, dart, apply=True)
    skipped = [c.position_id for c in changes if c.new_sector is None]
    assert sorted(skipped) == [4, 5] and updated == 2
    assert (await _sectors(factory))[4] == "금융"
