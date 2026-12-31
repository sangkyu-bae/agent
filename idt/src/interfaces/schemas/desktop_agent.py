"""PC 작업 API 요청·응답. Design Ref: windows-desktop-agent §4.2."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.domain.desktop_agent.procedure_policy import MAX_STEPS

DeviceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,36}$")]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterProcedureBody(_Body):
    procedure_key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,99}$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    definition: dict[str, Any]


class ProcedureResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    procedure_key: str
    version: int
    name: str
    description: str
    definition: dict[str, Any]


class ProcedureListResponse(BaseModel):
    procedures: list[ProcedureResponse]


class LlmStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    boundary: Literal["internal", "external", "none"]
    model: str | None
    allowed: bool


class StatusResponse(BaseModel):
    llm: LlmStatusResponse


class InterpretBody(_Body):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    device_id: DeviceId
    allow_external: bool


class ValueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    value: str | None
    problem: Literal["missing", "invalid_format", "not_in_request"] | None


class InterpretResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    outcome: Literal["matched", "needs_input", "no_procedure"]
    run_id: str | None
    procedure: ProcedureResponse | None
    values: list[ValueResponse]


class CreateRunBody(_Body):
    procedure_id: str = Field(min_length=1, max_length=36)
    device_id: DeviceId


class CreateRunResponse(BaseModel):
    run_id: str


class UpdateRunBody(_Body):
    status: Literal[
        "running",
        "done",
        "stopped_by_user",
        "denied_by_user",
        "blocked_by_policy",
        "target_not_found",
        "verify_failed",
        "result_unknown",
        "failed",
    ]
    stopped_step: int | None = Field(default=None, ge=1, le=MAX_STEPS)
    values_edited: bool = False


class RunResponse(BaseModel):
    run_id: str
    status: str
