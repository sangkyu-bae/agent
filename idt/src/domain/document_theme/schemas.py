"""document_theme 도메인 스키마 (Design §3.1).

⚠️ 외부 의존(DB·파일 I/O) 금지 — 순수 값/규칙만.
ThemeSpec은 저장 시 to_dict() → JSON, 조회 시 from_dict()로 복원한다.
from_dict는 알 수 없는 키를 무시하고 없는 키를 기본값으로 채운다(이후 항목 추가 대비).
값 검증은 ThemeSpecPolicy가 맡는다(여기서는 형태만 복원).
"""
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from enum import Enum
from typing import Any

THEME_STATUS_ACTIVE = "active"
THEME_STATUS_DELETED = "deleted"
THEME_SCHEMA_VERSION = 1


class ThemeVisibility(str, Enum):
    PRIVATE = "private"
    DEPARTMENT = "department"
    PUBLIC = "public"


@dataclass(frozen=True)
class HeadingSpec:
    size_pt: float
    bold: bool


@dataclass(frozen=True)
class MarginSpec:
    top: float
    bottom: float
    left: float
    right: float


@dataclass(frozen=True)
class ThemeSpec:
    """테마 항목 값 (spec JSON, schema_version=1)."""

    schema_version: int
    font: str
    body_size_pt: float
    line_height: float
    h1: HeadingSpec
    h2: HeadingSpec
    h3: HeadingSpec
    color_heading: str
    color_accent: str
    table_header_bg: str
    table_header_fg: str
    page_size: str
    orientation: str
    margin_mm: MarginSpec
    header_text: str
    logo_position: str
    footer_text: str
    page_number: bool

    @classmethod
    def default(cls) -> "ThemeSpec":
        return cls(
            schema_version=THEME_SCHEMA_VERSION,
            font="pretendard",
            body_size_pt=10.5,
            line_height=1.6,
            h1=HeadingSpec(size_pt=20, bold=True),
            h2=HeadingSpec(size_pt=14, bold=True),
            h3=HeadingSpec(size_pt=12, bold=True),
            color_heading="#1F3864",
            color_accent="#C00000",
            table_header_bg="#D9E2F3",
            table_header_fg="#1F3864",
            page_size="A4",
            orientation="portrait",
            margin_mm=MarginSpec(top=25, bottom=25, left=20, right=20),
            header_text="",
            logo_position="left",
            footer_text="",
            page_number=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "ThemeSpec":
        default = cls.default()
        if not isinstance(data, dict):
            return default
        values: dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            raw = data[f.name]
            current = getattr(default, f.name)
            if isinstance(current, (HeadingSpec, MarginSpec)):
                values[f.name] = _merge_nested(current, raw)
            else:
                values[f.name] = raw
        return replace(default, **values)


def _merge_nested(current, raw):
    if not isinstance(raw, dict):
        return raw  # 형태 오류는 ThemeSpecPolicy가 거부한다
    known = {f.name for f in fields(current)}
    return replace(current, **{k: v for k, v in raw.items() if k in known})


@dataclass
class DocumentTheme:
    """문서 테마 (document_theme 테이블 1 row)."""

    id: str
    user_id: str
    name: str
    description: str
    spec: ThemeSpec
    logo: bytes | None
    logo_mime: str | None
    visibility: ThemeVisibility
    department_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if self.visibility == ThemeVisibility.DEPARTMENT and self.department_id is None:
            raise ValueError("department visibility requires department_id")

    @property
    def is_active(self) -> bool:
        return self.status == THEME_STATUS_ACTIVE

    @property
    def has_logo(self) -> bool:
        """목록 조회는 로고 바이트를 읽지 않고 mime만 채우므로 mime으로 판정한다."""
        return self.logo_mime is not None

    def apply_update(
        self,
        name: str | None = None,
        description: str | None = None,
        spec: ThemeSpec | None = None,
        visibility: ThemeVisibility | None = None,
        department_id: str | None = None,
    ) -> None:
        """부분 수정. None이 아닌 필드만 갱신 후 불변식 재검증."""
        if name is not None:
            self.name = name
        if description is not None:
            self.description = description
        if spec is not None:
            self.spec = spec
        if visibility is not None:
            self.visibility = visibility
        if department_id is not None:
            self.department_id = department_id
        self.__post_init__()

    def set_logo(self, logo: bytes | None, mime: str | None) -> None:
        self.logo = logo
        self.logo_mime = mime if logo is not None else None

    def soft_delete(self) -> None:
        self.status = THEME_STATUS_DELETED
