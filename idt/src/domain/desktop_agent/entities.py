"""PC 작업 모듈의 값 객체. Design Ref: windows-desktop-agent §3."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class ParamSpec:
    name: str
    label: str
    type: str
    required: bool
    pattern: str | None = None
    options: tuple[str, ...] = ()
    must_appear: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ParamSpec:
        """등록 규칙을 통과한 정의만 받는다."""
        return cls(
            name=raw["name"],
            label=raw["label"],
            type=raw["type"],
            required=raw["required"],
            pattern=raw.get("pattern"),
            options=tuple(raw.get("options") or ()),
            must_appear=raw.get("must_appear", False),
        )


@dataclass(frozen=True)
class DesktopProcedure:
    id: str
    procedure_key: str
    version: int
    name: str
    description: str
    definition: dict[str, Any]
    is_active: bool
    created_by: str
    created_at: datetime

    @property
    def params(self) -> list[ParamSpec]:
        return [ParamSpec.from_dict(p) for p in self.definition["params"]]


@dataclass
class DesktopRun:
    """실행 기록. 요청문·입력값·화면 값은 필드 자체를 두지 않는다(FR-18)."""

    id: str
    user_id: str
    device_id: str
    procedure_id: str
    source: str
    status: str
    created_at: datetime
    llm_model_id: str | None = None
    llm_boundary: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    values_edited: bool = False
    stopped_step: int | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass(frozen=True)
class Interpretation:
    """LLM 이 고른 결과. 아직 검사하지 않은 값이다."""

    procedure_id: str | None
    values: dict[str, str | None] = field(default_factory=dict)
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class CheckedValue:
    name: str
    value: str | None
    problem: str | None
