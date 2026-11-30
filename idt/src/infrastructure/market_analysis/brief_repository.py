"""시장 브리프 저장소 (application.ports.BriefStore 구현).

Design Ref: macro-sector-brief §3.4, §9.2.
회차가 요청 밖(ticker)에서 돌기 때문에 세션 팩토리를 받아 동작마다 짧은 트랜잭션을 연다
(report_repository 와 같은 방식). 회차당 1행 — 같은 회차를 다시 저장하면 덮어쓴다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import (
    MarketBrief,
    RiskEvent,
    SectorStrength,
    Theme,
    parse_decimal,
)
from src.infrastructure.market_analysis.models import MaMarketBriefModel

_SUMMARY_MAX = 4_000


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _values(brief: MarketBrief) -> dict[str, Any]:
    return {
        "round_id": brief.round_id,
        "trade_date": brief.trade_date,
        "provisional": brief.provisional,
        "bars": brief.bars,
        "basis": str(brief.basis),
        "board_change": {
            k: None if v is None else float(v) for k, v in brief.board_change.items()
        },
        "strengths": [s.to_dict() for s in brief.strengths],
        "risk_events": [e.to_dict() for e in brief.risk_events],
        "themes": [t.to_dict() for t in brief.themes],
        "summary": (brief.summary or "")[:_SUMMARY_MAX] or None,
        "llm_status": str(brief.llm_status),
        "research_status": str(brief.research_status),
        "dropped": dict(brief.dropped),
    }


def _status(value: Any) -> EvidenceStatus:
    try:
        return EvidenceStatus(str(value))
    except ValueError:
        return EvidenceStatus.NOT_IN_INPUT


def _strength(raw: dict[str, Any]) -> SectorStrength:
    rank = raw.get("rank")
    return SectorStrength(
        board=str(raw.get("board") or ""),
        sector=str(raw.get("sector") or ""),
        code=str(raw.get("code") or ""),
        change_pct=parse_decimal(raw.get("change_pct")),
        rel_pct=parse_decimal(raw.get("rel_pct")),
        rel_median_pct=parse_decimal(raw.get("rel_median_pct")),
        rank=int(rank) if rank is not None else None,
        status=_status(raw.get("status")),
    )


def _event(raw: dict[str, Any]) -> RiskEvent:
    """검증 필드가 없는 행(V109 이전)은 None 으로 복원 — 기존 감점 의미 유지."""
    confirmed = raw.get("confirmed_sectors")
    return RiskEvent(
        title=str(raw.get("title") or ""),
        severity=str(raw.get("severity") or ""),
        affected_sectors=tuple(raw.get("affected_sectors") or ()),
        source_date=date.fromisoformat(str(raw.get("source_date"))),
        source=raw.get("source"),
        raw_severity=raw.get("raw_severity"),
        downgrade=raw.get("downgrade"),
        evidence=raw.get("evidence"),
        confirmed_sectors=None if confirmed is None else tuple(confirmed),
    )


def _theme(raw: dict[str, Any]) -> Theme:
    day = raw.get("source_date")
    return Theme(
        name=str(raw.get("name") or ""),
        sectors=tuple(raw.get("sectors") or ()),
        source_date=date.fromisoformat(str(day)) if day else None,
    )


def _to_brief(row: MaMarketBriefModel) -> MarketBrief:
    return MarketBrief(
        id=int(row.id),
        round_id=int(row.round_id),
        trade_date=row.trade_date,
        provisional=bool(row.provisional),
        bars=row.bars,
        board_change={
            str(k): parse_decimal(v) for k, v in (row.board_change or {}).items()
        },
        strengths=tuple(_strength(s) for s in row.strengths or ()),
        risk_events=tuple(_event(e) for e in row.risk_events or ()),
        themes=tuple(_theme(t) for t in row.themes or ()),
        summary=row.summary,
        llm_status=_status(row.llm_status),
        research_status=_status(row.research_status),
        dropped={str(k): int(v) for k, v in (row.dropped or {}).items()},
        basis=row.basis,
    )


class BriefRepository:
    def __init__(
        self, session_factory: Callable[[], Any], logger: LoggerInterface
    ) -> None:
        self._sf = session_factory
        self._logger = logger

    async def save(
        self,
        brief: MarketBrief,
        *,
        run_id: str | None,
        tokens: int,
        cost_usd: Decimal,
        request_id: str,
        research_text: str | None = None,
    ) -> int:
        values = {
            **_values(brief),
            "research_text": research_text,
            "run_id": run_id,
            "tokens": tokens,
            "cost_usd": cost_usd,
            "created_at": _now(),
        }
        try:
            async with self._sf() as session, session.begin():
                row = await session.scalar(
                    select(MaMarketBriefModel).where(
                        MaMarketBriefModel.round_id == brief.round_id
                    )
                )
                if row is None:
                    row = MaMarketBriefModel(**values)
                    session.add(row)
                for key, value in values.items():
                    setattr(row, key, value)
                await session.flush()
                return int(row.id)
        except Exception as e:
            self._logger.error(
                "market_analysis brief save failed",
                exception=e,
                request_id=request_id,
                round_id=brief.round_id,
            )
            raise

    async def by_round(self, round_id: int, request_id: str) -> MarketBrief | None:
        return await self._one(
            select(MaMarketBriefModel).where(MaMarketBriefModel.round_id == round_id),
            request_id,
        )

    async def latest(self, request_id: str) -> MarketBrief | None:
        return await self._one(
            select(MaMarketBriefModel).order_by(MaMarketBriefModel.id.desc()).limit(1),
            request_id,
        )

    async def _one(self, stmt: Any, request_id: str) -> MarketBrief | None:
        try:
            async with self._sf() as session:
                row = await session.scalar(stmt)
        except Exception as e:
            self._logger.error(
                "market_analysis brief read failed",
                exception=e,
                request_id=request_id,
            )
            raise
        return _to_brief(row) if row is not None else None
