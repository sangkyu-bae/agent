"""desktop_run 저장소. commit/rollback 은 get_session 이 맡는다(DB-001)."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.desktop_agent.entities import DesktopRun
from src.infrastructure.desktop_agent.models import DesktopRunModel as Row

_FIELDS = tuple(DesktopRun.__dataclass_fields__)
_MUTABLE = ("status", "stopped_step", "values_edited", "started_at", "finished_at")


class RunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, run: DesktopRun) -> None:
        self._session.add(Row(**{f: getattr(run, f) for f in _FIELDS}))
        await self._session.flush()

    async def find_for_update(self, run_id: str) -> DesktopRun | None:
        row = await self._session.scalar(
            select(Row).where(Row.id == run_id).with_for_update()
        )
        return DesktopRun(**{f: getattr(row, f) for f in _FIELDS}) if row else None

    async def update(self, run: DesktopRun) -> None:
        await self._session.execute(
            update(Row)
            .where(Row.id == run.id)
            .values({f: getattr(run, f) for f in _MUTABLE})
        )
