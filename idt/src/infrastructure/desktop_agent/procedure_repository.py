"""desktop_procedure 저장소. commit/rollback 은 get_session 이 맡는다(DB-001)."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.desktop_agent.entities import DesktopProcedure
from src.infrastructure.desktop_agent.models import DesktopProcedureModel as Row

_FIELDS = tuple(DesktopProcedure.__dataclass_fields__)


class ProcedureRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_active(self) -> list[DesktopProcedure]:
        rows = await self._session.scalars(
            select(Row).where(Row.is_active.is_(True)).order_by(Row.name, Row.id)
        )
        return [_to_domain(r) for r in rows]

    async def find_active(self, procedure_id: str) -> DesktopProcedure | None:
        row = await self._session.scalar(
            select(Row).where(Row.id == procedure_id, Row.is_active.is_(True))
        )
        return _to_domain(row) if row else None

    async def latest_version(self, procedure_key: str) -> int:
        version = await self._session.scalar(
            select(Row.version)
            .where(Row.procedure_key == procedure_key)
            .order_by(Row.version.desc())
            .limit(1)
            .with_for_update()
        )
        return version or 0

    async def deactivate_key(self, procedure_key: str) -> None:
        await self._session.execute(
            update(Row)
            .where(Row.procedure_key == procedure_key, Row.is_active.is_(True))
            .values(is_active=False)
        )

    async def add(self, procedure: DesktopProcedure) -> None:
        self._session.add(Row(**{f: getattr(procedure, f) for f in _FIELDS}))
        await self._session.flush()


def _to_domain(row: Row) -> DesktopProcedure:
    return DesktopProcedure(**{f: getattr(row, f) for f in _FIELDS})
