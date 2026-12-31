"""PC 작업 모듈의 포트."""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol

from src.domain.desktop_agent.entities import (
    DesktopProcedure,
    DesktopRun,
    Interpretation,
)


class ProcedureRepositoryInterface(Protocol):
    async def list_active(self) -> list[DesktopProcedure]: ...

    async def find_active(self, procedure_id: str) -> DesktopProcedure | None: ...

    async def latest_version(self, procedure_key: str) -> int:
        """없으면 0. 같은 절차를 동시에 등록하지 못하게 행을 잠근다."""

    async def deactivate_key(self, procedure_key: str) -> None: ...

    async def add(self, procedure: DesktopProcedure) -> None: ...


class RunRepositoryInterface(Protocol):
    async def add(self, run: DesktopRun) -> None: ...

    async def find_for_update(self, run_id: str) -> DesktopRun | None: ...

    async def update(self, run: DesktopRun) -> None: ...


class LlmConnection(Protocol):
    """만들어진 클라이언트 하나. 검사한 주소와 실제로 호출하는 주소가 같도록 묶어 둔다."""

    @property
    def host(self) -> str | None: ...

    async def interpret(
        self, text: str, procedures: list[DesktopProcedure], today: date
    ) -> Interpretation: ...


class LlmConnector(Protocol):
    def connect(self, llm_model: Any) -> LlmConnection:
        """네트워크를 쓰지 않는다. 만들 수 없으면 LlmNotConfiguredError."""
