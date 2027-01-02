"""절차 등록·조회·비활성화. Design Ref: windows-desktop-agent §4.1."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from src.domain.desktop_agent.entities import DesktopProcedure
from src.domain.desktop_agent.errors import (
    InvalidProcedureError,
    ProcedureNotFoundError,
)
from src.domain.desktop_agent.interfaces import ProcedureRepositoryInterface
from src.domain.desktop_agent.procedure_policy import validate_procedure


class ProcedureUseCase:
    def __init__(self, procedures: ProcedureRepositoryInterface) -> None:
        self._procedures = procedures

    async def list_active(self) -> list[DesktopProcedure]:
        return await self._procedures.list_active()

    async def register(
        self,
        *,
        procedure_key: str,
        name: str,
        description: str,
        definition: Any,
        user_id: str,
    ) -> DesktopProcedure:
        violations = validate_procedure(definition)
        if violations:
            raise InvalidProcedureError(
                details={"violations": [asdict(v) for v in violations]}
            )
        version = await self._procedures.latest_version(procedure_key) + 1
        await self._procedures.deactivate_key(procedure_key)
        procedure = DesktopProcedure(
            id=str(uuid.uuid4()),
            procedure_key=procedure_key,
            version=version,
            name=name,
            description=description,
            definition=definition,
            is_active=True,
            created_by=user_id,
            created_at=datetime.now(UTC).replace(tzinfo=None),
        )
        await self._procedures.add(procedure)
        return procedure

    async def deactivate(self, procedure_id: str) -> None:
        procedure = await self._procedures.find_active(procedure_id)
        if procedure is None:
            raise ProcedureNotFoundError()
        await self._procedures.deactivate_key(procedure.procedure_key)
