"""PC 작업 API: /api/v1/desktop/*. Design Ref: windows-desktop-agent §4, §6.1.

라우터는 변환과 오류 매핑만 한다. DESKTOP_AGENT_ENABLED=true 일 때만 등록된다(desktop_agent_di).
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from src.application.desktop_agent.interpret_use_case import InterpretUseCase
from src.application.desktop_agent.procedure_use_case import ProcedureUseCase
from src.application.desktop_agent.run_use_case import RunUseCase
from src.domain.auth.entities import User
from src.domain.desktop_agent.errors import DesktopAgentError, InvalidRequestError
from src.domain.desktop_agent.run_policy import RunStatus
from src.interfaces.dependencies.auth import get_current_user, require_role
from src.interfaces.schemas.desktop_agent import (
    CreateRunBody,
    CreateRunResponse,
    DeviceId,
    InterpretBody,
    InterpretResponse,
    LlmStatusResponse,
    ProcedureListResponse,
    ProcedureResponse,
    RegisterProcedureBody,
    RunResponse,
    StatusResponse,
    UpdateRunBody,
)

PREFIX = "/api/v1/desktop"


class _DesktopRoute(APIRoute):
    """이 라우터의 오류만 {"detail": {"code", "message"}} 로 바꾼다.

    FastAPI 기본 검증 오류는 입력값을 응답에 되돌려 주므로 필드 이름만 남긴다.
    예외는 여기까지 올라오며 get_session 의 트랜잭션을 되돌린다.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as e:
                fields = sorted(
                    {str(x["loc"][1]) for x in e.errors() if len(x["loc"]) > 1}
                )
                return _error(InvalidRequestError(details={"fields": fields}))
            except DesktopAgentError as e:
                return _error(e)

        return handler


def _error(e: DesktopAgentError) -> JSONResponse:
    detail: dict[str, Any] = {"code": e.code, "message": str(e)}
    if e.details:
        detail["details"] = e.details
    return JSONResponse(status_code=e.http_status, content={"detail": detail})


router = APIRouter(prefix=PREFIX, tags=["Desktop Agent"], route_class=_DesktopRoute)


# ── DI 플레이스홀더 (desktop_agent_di.wire_desktop_agent 이 override) ──


def get_procedure_use_case() -> ProcedureUseCase:
    raise NotImplementedError


def get_run_use_case() -> RunUseCase:
    raise NotImplementedError


def get_interpret_use_case() -> InterpretUseCase:
    raise NotImplementedError


@router.get("/status", response_model=StatusResponse)
async def get_status(
    device_id: DeviceId = Query(...),
    user: User = Depends(get_current_user),
    use_case: InterpretUseCase = Depends(get_interpret_use_case),
) -> StatusResponse:
    status = await use_case.status(user_id=str(user.id), device_id=device_id)
    return StatusResponse(llm=LlmStatusResponse.model_validate(status))


@router.get("/procedures", response_model=ProcedureListResponse)
async def list_procedures(
    _: User = Depends(get_current_user),
    use_case: ProcedureUseCase = Depends(get_procedure_use_case),
) -> ProcedureListResponse:
    found = await use_case.list_active()
    return ProcedureListResponse(
        procedures=[ProcedureResponse.model_validate(p) for p in found]
    )


@router.post("/procedures", response_model=ProcedureResponse, status_code=201)
async def register_procedure(
    body: RegisterProcedureBody,
    user: User = Depends(require_role("admin")),
    use_case: ProcedureUseCase = Depends(get_procedure_use_case),
) -> ProcedureResponse:
    return ProcedureResponse.model_validate(
        await use_case.register(**body.model_dump(), user_id=str(user.id))
    )


@router.post("/procedures/{procedure_id}/deactivate", status_code=204)
async def deactivate_procedure(
    procedure_id: str,
    _: User = Depends(require_role("admin")),
    use_case: ProcedureUseCase = Depends(get_procedure_use_case),
) -> None:
    await use_case.deactivate(procedure_id)


@router.post("/interpret", response_model=InterpretResponse)
async def interpret(
    body: InterpretBody,
    user: User = Depends(get_current_user),
    use_case: InterpretUseCase = Depends(get_interpret_use_case),
) -> InterpretResponse:
    return InterpretResponse.model_validate(
        await use_case.interpret(**body.model_dump(), user_id=str(user.id))
    )


@router.post("/runs", response_model=CreateRunResponse, status_code=201)
async def create_run(
    body: CreateRunBody,
    user: User = Depends(get_current_user),
    use_case: RunUseCase = Depends(get_run_use_case),
) -> CreateRunResponse:
    run = await use_case.create_manual(**body.model_dump(), user_id=str(user.id))
    return CreateRunResponse(run_id=run.id)


@router.put("/runs/{run_id}", response_model=RunResponse)
async def update_run(
    run_id: str,
    body: UpdateRunBody,
    user: User = Depends(get_current_user),
    use_case: RunUseCase = Depends(get_run_use_case),
) -> RunResponse:
    run = await use_case.update(
        run_id=run_id,
        user_id=str(user.id),
        status=RunStatus(body.status),
        stopped_step=body.stopped_step,
        values_edited=body.values_edited,
    )
    return RunResponse(run_id=run.id, status=run.status)
