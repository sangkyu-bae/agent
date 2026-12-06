"""열린 '금융' 포지션의 업종을 지주회사·스팩·증권·보험·금융으로 다시 나눈다 (일회성).

Design Ref: ma-finance-sector-split §5 — 포지션은 진입 때 확정한 업종을 그대로 쓴다.
재분류 배포 전에 '금융'으로 들어간 열린 포지션만 한 번 보정한다
(사용자 결정: 배포 때 1회).
- 기본은 dry-run(표만 출력). --apply 일 때만 한 트랜잭션으로 UPDATE.
- DART 실패·회사 없음 종목은 건너뛴다(그대로 '금융'). 재실행해도 결과가 같다.
- DB 는 앱과 같은 DATABASE_URL, DART 는 MCP SSE URL(기본 로컬 8011).

    cd idt
    uv run python -m scripts.reclassify_finance_positions                 # dry-run
    uv run python -m scripts.reclassify_finance_positions --apply
    uv run python -m scripts.reclassify_finance_positions --dart-url http://host:8011/sse
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.finance_sector import (
    FINANCE,
    classify_finance,
    common_share_code,
)
from src.infrastructure.market_analysis.models import MaPositionModel

logger = logging.getLogger("reclassify_finance_positions")

# 종목 코드 → DART find_corp 응답(dict) 또는 None
CorpLookup = Callable[[str], Awaitable[dict[str, Any] | None]]


@dataclass(frozen=True)
class Change:
    position_id: int
    symbol: str
    name: str | None
    new_sector: str | None  # None = DART 로 가리지 못해 건너뜀
    rule: str | None

    @property
    def changes_row(self) -> bool:
        return self.new_sector is not None and self.new_sector != FINANCE


async def find_corp(symbol: str, lookup: CorpLookup) -> dict[str, Any] | None:
    """find_corp — 못 찾으면(우선주 등) 보통주 코드로 한 번 더. 실패는 None."""
    for code in (symbol, common_share_code(symbol)):
        if code is None:
            continue
        try:
            payload = await lookup(code)
        except Exception as exc:  # noqa: BLE001 — 종목 하나 실패로 전체를 멈추지 않는다
            logger.warning("dart lookup failed symbol=%s error=%s", code, exc)
            continue
        if payload and (payload.get("industry_code") or payload.get("corp_name")):
            return payload
    return None


async def _classify(row: MaPositionModel, lookup: CorpLookup) -> Change:
    payload = await find_corp(row.symbol, lookup)
    found = None
    if payload is not None:
        ksic, corp = payload.get("industry_code"), payload.get("corp_name")
        found = classify_finance(
            ksic if isinstance(ksic, str) else None,
            corp if isinstance(corp, str) else None,
        )
    return Change(
        position_id=row.id,
        symbol=row.symbol,
        name=row.name,
        new_sector=None if found is None else found.name,
        rule=None if found is None else found.rule.value,
    )


async def plan_changes(session: AsyncSession, lookup: CorpLookup) -> list[Change]:
    """열린 포지션 중 업종이 '금융' 인 것만 — 종목마다 DART 로 다시 가린다."""
    stmt = (
        select(MaPositionModel)
        .where(MaPositionModel.status == "open", MaPositionModel.sector == FINANCE)
        .order_by(MaPositionModel.id)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [await _classify(row, lookup) for row in rows]


async def run(
    factory: async_sessionmaker, lookup: CorpLookup, *, apply: bool
) -> tuple[list[Change], int]:
    """(변경 목록, 실제로 바꾼 행 수). dry-run 이면 0."""
    async with factory() as session:
        changes = await plan_changes(session, lookup)
        targets = [c for c in changes if c.changes_row]
        if not apply or not targets:
            return changes, 0
        # 조회가 연 트랜잭션 하나에서 모두 바꾸고 한 번에 commit
        for c in targets:
            await session.execute(
                update(MaPositionModel)
                .where(
                    MaPositionModel.id == c.position_id,
                    MaPositionModel.sector == FINANCE,
                )
                .values(sector=c.new_sector)
            )
        await session.commit()
        return changes, len(targets)


@asynccontextmanager
async def dart_lookup(url: str) -> AsyncIterator[CorpLookup]:
    """DART MCP(SSE) find_corp 호출기."""
    from mcp import ClientSession
    from mcp.client.sse import sse_client

    async with sse_client(url) as (read, write), ClientSession(read, write) as mcp:
        await mcp.initialize()

        async def lookup(symbol: str) -> dict[str, Any] | None:
            res = await mcp.call_tool("find_corp", {"symbol": symbol})
            text = "".join(getattr(c, "text", "") for c in res.content)
            payload = json.loads(text) if text.strip().startswith("{") else None
            if res.isError or not isinstance(payload, dict) or payload.get("error"):
                return None
            return payload

        yield lookup


def _print(changes: list[Change], updated: int, *, apply: bool) -> None:
    print("id\tsymbol\tname\t금융 →\trule")
    for c in changes:
        new = c.new_sector or "(건너뜀: DART 없음)"
        print(f"{c.position_id}\t{c.symbol}\t{c.name or ''}\t{new}\t{c.rule or ''}")
    moving = sum(c.changes_row for c in changes)
    skipped = sum(c.new_sector is None for c in changes)
    mode = f"적용 {updated}행" if apply else f"dry-run (바꿀 행 {moving})"
    print(f"\n대상 {len(changes)} · 바뀜 {moving} · 건너뜀 {skipped} · {mode}")


async def _main(args: argparse.Namespace) -> None:
    from src.config import settings

    engine = create_async_engine(settings.database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with dart_lookup(args.dart_url) as lookup:
            changes, updated = await run(factory, lookup, apply=args.apply)
        _print(changes, updated, apply=args.apply)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="실제로 UPDATE")
    parser.add_argument("--dart-url", default="http://localhost:8011/sse")
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_main(parser.parse_args()))
