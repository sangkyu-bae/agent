"""서버 채움 값 소급 저장소 — 후보 판단 조회와 채움 값 저장.

Design Ref: ma-level-fill-outcome §2.3·§3.7
- 판단 기록(`ma_decision`)은 읽기만 한다. 쓰는 곳은 사후 추적 행의 채움 열뿐이다.
- 이미 채움 값이 있는 행은 다시 쓰지 않는다 — 다시 실행해도 결과가 같다 (Plan FR-06).
- application 을 import 하지 않는다 (값 타입은 domain).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select, update

from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.level_fill import (
    BackfillCandidate,
    FillLevels,
    FillSource,
)
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaEvidenceModel,
)

PRICE_HISTORY = "get_price_history"
LEVEL_CANDIDATES = "level_candidates"


class LevelFillBackfillRepository:
    def __init__(
        self, session_factory: Callable[[], Any], logger: LoggerInterface
    ) -> None:
        self._sf = session_factory
        self._logger = logger

    async def candidates(
        self, since: datetime, request_id: str
    ) -> list[BackfillCandidate]:
        """since(UTC) 이후, 가격이 비었고 후보 기록이 없는 매수 판단."""
        d, o = MaDecisionModel, MaDecisionOutcomeModel
        stmt = (
            select(d, o)
            .outerjoin(o, o.decision_id == d.id)
            .where(
                d.kind == "buy",
                d.price_at_decision > 0,
                d.created_at >= since,
                or_(d.target_price.is_(None), d.stop_loss.is_(None)),
            )
            .order_by(d.id)
        )
        async with self._sf() as session:
            rows = (await session.execute(stmt)).all()
            rows = [(dec, out) for dec, out in rows if not _recorded(dec.gate)]
            bars = await self._bars(session, [dec for dec, _ in rows])
        return [_candidate(dec, out, bars.get(int(dec.id))) for dec, out in rows]

    async def _bars(self, session: Any, decisions: list[Any]) -> dict[int, Any]:
        """판단 ID → 판단 당시 일봉 응답. 같은 리포트의 그 종목 근거만 쓴다."""
        report_ids = {d.report_id for d in decisions if d.report_id is not None}
        if not report_ids:
            return {}
        e = MaEvidenceModel
        stmt = (
            select(e.report_id, e.args, e.payload)
            .where(
                e.report_id.in_(report_ids),
                e.tool == PRICE_HISTORY,
                e.is_error.is_(False),
            )
            .order_by(e.id)
        )
        found: dict[tuple[int, str], Any] = {}
        for report_id, args, payload in (await session.execute(stmt)).all():
            symbol = args.get("symbol") if isinstance(args, dict) else None
            parsed = _json(payload)
            if symbol and parsed is not None:
                found[(int(report_id), str(symbol))] = parsed
        return {
            int(d.id): found[(int(d.report_id), d.symbol)]
            for d in decisions
            if d.report_id is not None and (int(d.report_id), d.symbol) in found
        }

    async def save_fills(
        self, fills: Mapping[int, FillLevels], now: datetime, request_id: str
    ) -> int:
        """채움 값만 넣고 측정 열은 비운다 — 다음 갱신이 측정한다."""
        o = MaDecisionOutcomeModel
        saved = 0
        async with self._sf() as session, session.begin():
            for decision_id, fill in fills.items():
                stmt = (
                    update(o)
                    .where(o.decision_id == decision_id, o.fill_source.is_(None))
                    .values(
                        fill_target=fill.target,
                        fill_stop=fill.stop,
                        fill_price_ok=fill.price_ok,
                        fill_source=FillSource.BACKFILL.value,
                        fill_reach=None,
                        fill_reach_date=None,
                        fill_last_day=None,
                        updated_at=now,
                    )
                )
                saved += (await session.execute(stmt)).rowcount
        self._logger.info(
            "market_analysis level fills backfilled",
            request_id=request_id,
            requested=len(fills),
            saved=saved,
        )
        return saved


def _recorded(gate: Any) -> bool:
    """판단 당시 후보 기록이 있으면 소급 대상이 아니다 (오류 기록도 당시 사실이다)."""
    return isinstance(gate, dict) and LEVEL_CANDIDATES in gate


def _candidate(
    d: MaDecisionModel, o: MaDecisionOutcomeModel | None, bars: Any
) -> BackfillCandidate:
    return BackfillCandidate(
        decision_id=int(d.id),
        symbol=d.symbol,
        score=d.score,
        regime=d.regime,
        price=Decimal(str(d.price_at_decision)),
        target=_dec(d.target_price),
        stop=_dec(d.stop_loss),
        has_outcome=o is not None,
        already_filled=o is not None and o.fill_source is not None,
        bars_payload=bars,
    )


def _json(payload: Any) -> Any:
    if isinstance(payload, dict):
        return payload
    try:
        parsed = json.loads(payload) if isinstance(payload, str) else None
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))
