"""과거 매수 판단에 서버 채움 값(목표가·손절가)을 소급해 넣는다 (일회성).

Design Ref: ma-level-fill-outcome §2.3·§3.7·§11.4 — 가격 후보 기능 이전에 가격이 비었던
판단을, 판단 당시 저장된 일봉으로 다시 계산해 사후 추적 행에만 넣는다.
- 기본은 미리보기(표만 출력). --apply 일 때만 한 트랜잭션으로 저장한다.
- 판단 기록은 바꾸지 않는다. KIS 를 호출하지 않는다. 다시 실행해도 결과가 같다.
- 도달 측정은 다음 사후 추적 갱신이 한다 — 적용 뒤 '지금 갱신'을 한 번 돌린다.
- '가격 조건'은 지금 설정으로 계산한 값이다. 판단 당시 설정과 다를 수 있다.
- --since 는 KST 날짜다. 그날 00:00 이후 판단만 본다.

    cd idt
    uv run python -m scripts.backfill_level_fills --since 2026-12-01          # 미리보기
    uv run python -m scripts.backfill_level_fills --since 2026-12-01 --apply
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from src.application.market_analysis.level_fill_backfill import (
    BackfillItem,
    LevelFillBackfill,
)
from src.domain.market_analysis.round import KST_OFFSET
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.infrastructure.logging import get_logger
from src.infrastructure.market_analysis.level_fill_backfill_repository import (
    LevelFillBackfillRepository,
)
from src.infrastructure.market_analysis.repositories import SettingRepository

REQUEST_ID = "backfill-level-fills"
SKIP_LABELS = {
    "NO_OUTCOME_ROW": "사후 추적 행 없음 (갱신을 먼저 실행)",
    "NO_BARS": "판단 당시 일봉 없음",
    "NO_FILL": "후보 없음",
    "ALREADY_FILLED": "이미 채움 값 있음",
}
_OK = {True: "통과", False: "미통과", None: "-"}


def since_utc(day: date) -> datetime:
    """KST 날짜의 00:00 을 DB 에 저장된 형식(UTC, 시간대 없음)으로."""
    return datetime.combine(day, time.min) - KST_OFFSET


class _Settings:
    """명령 한 번에 세션 하나 — 앱의 SettingReader 와 같은 모양."""

    def __init__(self, factory: async_sessionmaker) -> None:
        self._factory = factory

    async def get(self, request_id: str) -> MarketAnalysisSetting:
        async with self._factory() as session:
            return await SettingRepository(session, get_logger(__name__)).get(
                request_id
            )


def build(factory: async_sessionmaker) -> LevelFillBackfill:
    return LevelFillBackfill(
        store=LevelFillBackfillRepository(factory, get_logger(__name__)),
        settings=_Settings(factory),
        now_utc=lambda: datetime.now(UTC).replace(tzinfo=None),
    )


async def run(
    factory: async_sessionmaker, since: date, *, apply: bool
) -> tuple[list[BackfillItem], int]:
    """(판단별 결과, 실제로 저장한 행 수). 미리보기면 0."""
    backfill = build(factory)
    items = await backfill.plan(since_utc(since), REQUEST_ID)
    saved = await backfill.apply(items, REQUEST_ID) if apply else 0
    return items, saved


def render(items: list[BackfillItem], saved: int, *, apply: bool) -> str:
    lines = ["판단\t종목\t채움 목표가\t채움 손절가\t가격 조건\t비고"]
    for i in items:
        fill = i.fill
        cells = (
            ("-", "-", "-")
            if fill is None
            else (_won(fill.target), _won(fill.stop), _OK[fill.price_ok])
        )
        note = SKIP_LABELS.get(i.skipped or "", i.skipped or "")
        lines.append("\t".join((str(i.decision_id), i.symbol, *cells, note)))
    ready = sum(1 for i in items if i.skipped is None)
    mode = f"저장 {saved}행" if apply else f"미리보기 (저장할 행 {ready})"
    lines.append(
        f"\n대상 {len(items)} · 채움 {ready} · 건너뜀 {len(items) - ready} · {mode}"
    )
    lines.append("가격 조건은 지금 설정으로 계산한 값입니다.")
    return "\n".join(lines)


def _won(value: object) -> str:
    return "-" if value is None else f"{value:,.0f}"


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
        items, saved = await run(factory, args.since, apply=args.apply)
    print(render(items, saved, apply=args.apply))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--since",
        required=True,
        type=date.fromisoformat,
        help="이 날짜(KST) 이후 판단만 — 예: 2026-12-01",
    )
    parser.add_argument("--apply", action="store_true", help="실제로 저장")
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(_main(parser.parse_args()))
