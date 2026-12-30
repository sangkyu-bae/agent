"""요청문 → 절차와 입력값. Design Ref: windows-desktop-agent §2.2, §4.2, §7.1."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from src.application.desktop_agent.run_use_case import utc_now
from src.domain.desktop_agent.entities import (
    CheckedValue,
    DesktopProcedure,
    DesktopRun,
    Interpretation,
)
from src.domain.desktop_agent.errors import (
    ExternalLlmBlockedError,
    LlmInterpretError,
    LlmNotConfiguredError,
)
from src.domain.desktop_agent.interfaces import (
    LlmConnection,
    LlmConnector,
    ProcedureRepositoryInterface,
    RunRepositoryInterface,
)
from src.domain.desktop_agent.llm_boundary import (
    Boundary,
    decide_boundary,
    ensure_allowed,
)
from src.domain.desktop_agent.run_policy import RunStatus
from src.domain.desktop_agent.value_policy import check_values
from src.domain.llm_model.entity import LlmModel
from src.domain.llm_model.interfaces import LlmModelRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface

_KST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class LlmPolicy:
    model_id: str
    internal_hosts: frozenset[str]
    test_devices: frozenset[str]


@dataclass(frozen=True)
class LlmStatus:
    boundary: str
    model: str | None
    allowed: bool


@dataclass(frozen=True)
class InterpretResult:
    outcome: str
    run_id: str | None = None
    procedure: DesktopProcedure | None = None
    values: list[CheckedValue] = field(default_factory=list)


class InterpretUseCase:
    def __init__(
        self,
        *,
        procedures: ProcedureRepositoryInterface,
        runs: RunRepositoryInterface,
        llm_models: LlmModelRepositoryInterface,
        connector: LlmConnector,
        policy: LlmPolicy,
        logger: LoggerInterface,
    ) -> None:
        self._procedures = procedures
        self._runs = runs
        self._llm_models = llm_models
        self._connector = connector
        self._policy = policy
        self._logger = logger

    async def status(self, *, user_id: str, device_id: str) -> LlmStatus:
        try:
            model, _, boundary = await self._connect()
            self._ensure_allowed(boundary, user_id, device_id, pc_allows_external=True)
        except LlmNotConfiguredError:
            return LlmStatus("none", None, False)
        except ExternalLlmBlockedError:
            return LlmStatus(boundary.value, model.display_name, False)
        return LlmStatus(boundary.value, model.display_name, True)

    async def interpret(
        self, *, text: str, user_id: str, device_id: str, allow_external: bool
    ) -> InterpretResult:
        model, connection, boundary = await self._connect()
        # Plan SC: SC-6 — 요청문을 보내기 전에 검사한다
        self._ensure_allowed(
            boundary, user_id, device_id, pc_allows_external=allow_external
        )
        procedures = await self._procedures.list_active()
        if not procedures:
            return InterpretResult("no_procedure")
        answer = await self._ask(connection, text, procedures)
        procedure = next((p for p in procedures if p.id == answer.procedure_id), None)
        if procedure is None:
            return InterpretResult("no_procedure")
        values = check_values(procedure.params, answer.values, text)
        run = DesktopRun(
            id=str(uuid.uuid4()),
            user_id=user_id,
            device_id=device_id,
            procedure_id=procedure.id,
            source="llm",
            status=RunStatus.PREPARED.value,
            created_at=utc_now(),
            llm_model_id=model.id,
            llm_boundary=boundary.value,
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
        )
        await self._runs.add(run)
        outcome = "needs_input" if any(v.problem for v in values) else "matched"
        return InterpretResult(outcome, run.id, procedure, values)

    async def _connect(self) -> tuple[LlmModel, LlmConnection, Boundary]:
        model_id = self._policy.model_id
        model = (
            await self._llm_models.find_by_id(model_id, "desktop_agent")
            if model_id
            else None
        )
        if model is None or not model.is_active or not model.is_chat_model:
            raise LlmNotConfiguredError()
        connection = self._connector.connect(model)
        return (
            model,
            connection,
            decide_boundary(connection.host, self._policy.internal_hosts),
        )

    def _ensure_allowed(
        self,
        boundary: Boundary,
        user_id: str,
        device_id: str,
        *,
        pc_allows_external: bool,
    ) -> None:
        ensure_allowed(
            boundary,
            user_id=user_id,
            device_id=device_id,
            pc_allows_external=pc_allows_external,
            test_devices=self._policy.test_devices,
        )

    async def _ask(
        self, connection: LlmConnection, text: str, procedures: list[DesktopProcedure]
    ) -> Interpretation:
        try:
            return await connection.interpret(
                text, procedures, datetime.now(_KST).date()
            )
        except LlmInterpretError as e:
            # §6.2 — 스택과 원래 메시지에는 요청문이 섞일 수 있어 종류만 남긴다
            self._logger.warning("desktop_agent interpret failed", cause=e.cause)
            raise
