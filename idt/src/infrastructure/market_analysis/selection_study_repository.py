"""종목 선별 비교용 읽기 조회 — 회차 종목과 일자별 체제.

Design Ref: ma-candidate-selection §2.1, §7 — SELECT 만 한다. 값 타입은 domain 에 있다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from itertools import groupby
from typing import Any

from sqlalchemy import select

from src.domain.market_analysis.selection_study import StudyRound, StudyRow
from src.domain.market_analysis.value_objects import RoundStatus
from src.infrastructure.market_analysis.models import (
    MaMarketRegimeModel,
    MaRoundItemModel,
    MaRoundModel,
)


class SelectionStudyRepository:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sf = session_factory

    async def rounds(self, since: date, until: date) -> list[StudyRound]:
        """기간 안의 회차(id 순). 진행 중이거나 종목이 없는 회차는 뺀다."""
        item = MaRoundItemModel
        stmt = (
            select(
                MaRoundModel.id,
                MaRoundModel.trade_date,
                item.symbol,
                item.name,
                item.signals,
                item.status,
                item.volume,
            )
            .join(item, item.round_id == MaRoundModel.id)
            .where(MaRoundModel.trade_date.between(since, until))
            .where(MaRoundModel.status != RoundStatus.RUNNING.value)
            .order_by(MaRoundModel.id, item.id)
        )
        async with self._sf() as session:
            found = (await session.execute(stmt)).all()
        return [
            StudyRound(rid, day, tuple(_row(r) for r in rows))
            for (rid, day), rows in groupby(found, key=lambda r: (r[0], r[1]))
        ]

    async def regimes(self, since: date, until: date) -> dict[date, str]:
        stmt = select(MaMarketRegimeModel.trade_date, MaMarketRegimeModel.regime).where(
            MaMarketRegimeModel.trade_date.between(since, until)
        )
        async with self._sf() as session:
            return {day: regime for day, regime in (await session.execute(stmt)).all()}


def _row(r: Any) -> StudyRow:
    return StudyRow(r.symbol, r.name, tuple(r.signals or ()), r.status, r.volume)
