"""실행 기록. Design Ref: windows-desktop-agent §3.4, §4.2."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from src.domain.desktop_agent.entities import DesktopRun
from src.domain.desktop_agent.errors import (
    NotRunOwnerError,
    ProcedureNotFoundError,
    RunNotFoundError,
)
from src.domain.desktop_agent.interfaces import (
    ProcedureRepositoryInterface,
    RunRepositoryInterface,
)
from src.domain.desktop_agent.run_policy import FINAL, RunStatus, ensure_transition


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class RunUseCase:
    def __init__(
        self, runs: RunRepositoryInterface, procedures: ProcedureRepositoryInterface
    ) -> None:
        self._runs = runs
        self._procedures = procedures

    async def create_manual(
        self, *, procedure_id: str, user_id: str, device_id: str
    ) -> DesktopRun:
        if await self._procedures.find_active(procedure_id) is None:
            raise ProcedureNotFoundError()
        run = DesktopRun(
            id=str(uuid.uuid4()),
            user_id=user_id,
            device_id=device_id,
            procedure_id=procedure_id,
            source="manual",
            status=RunStatus.PREPARED.value,
            created_at=utc_now(),
        )
        await self._runs.add(run)
        return run

    async def update(
        self,
        *,
        run_id: str,
        user_id: str,
        status: RunStatus,
        stopped_step: int | None,
        values_edited: bool,
    ) -> DesktopRun:
        run = await self._runs.find_for_update(run_id)
        if run is None:
            raise RunNotFoundError()
        if run.user_id != user_id:
            raise NotRunOwnerError()
        if run.status == status.value:  # 응답을 받지 못한 앱의 재전송
            return run
        ensure_transition(RunStatus(run.status), status)
        run.status = status.value
        run.values_edited = run.values_edited or values_edited
        if status in FINAL:
            run.stopped_step = None if status is RunStatus.DONE else stopped_step
            run.finished_at = utc_now()
        else:
            run.started_at = utc_now()
        await self._runs.update(run)
        return run
