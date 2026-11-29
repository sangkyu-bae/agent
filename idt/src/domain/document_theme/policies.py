"""document_theme 도메인 규칙 (Design §3.4·§6·§7).

- ThemeSpecPolicy: spec 값 범위·형식 검증 + 정규화(색 대문자)
- ThemeMetaPolicy: 이름·설명·공개 범위
- ThemeLogoPolicy: 로고 data URL 파싱·검증
- ThemeVisibilityPolicy: 열람·수정·삭제 권한 (스킬과 같은 규칙, 도메인 격리를 위해 복사)
"""
import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass, fields, replace

from src.domain.document_theme.exceptions import (
    InvalidThemeLogoError,
    InvalidThemeSpecError,
)
from src.domain.document_theme.fonts import THEME_FONTS
from src.domain.document_theme.schemas import (
    THEME_SCHEMA_VERSION,
    HeadingSpec,
    MarginSpec,
    ThemeSpec,
)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fail(field: str, reason: str) -> None:
    raise InvalidThemeSpecError(f"{field}: {reason}")


class ThemeSpecPolicy:
    """spec 값 검증. 범위는 모두 양끝 포함."""

    BODY_SIZE_RANGE = (8, 14)
    LINE_HEIGHT_RANGE = (1.0, 2.5)
    HEADING_SIZE_RANGE = (10, 32)
    MARGIN_RANGE = (5, 50)
    MAX_MARGIN_TEXT = 60
    PAGE_SIZES = ("A4", "LETTER")
    ORIENTATIONS = ("portrait", "landscape")
    LOGO_POSITIONS = ("left", "right", "none")
    COLOR_FIELDS = ("color_heading", "color_accent", "table_header_bg", "table_header_fg")

    @classmethod
    def clean(cls, spec: ThemeSpec) -> ThemeSpec:
        """검증 후 정규화된 spec 반환. 위반 시 InvalidThemeSpecError('<항목>: <사유>')."""
        if spec.schema_version != THEME_SCHEMA_VERSION:
            _fail("schema_version", f"지원하지 않는 버전입니다 ({spec.schema_version!r})")
        if spec.font not in THEME_FONTS:
            _fail("font", f"허용되지 않은 글꼴입니다 ({spec.font!r})")
        cls._range("body_size_pt", spec.body_size_pt, cls.BODY_SIZE_RANGE)
        cls._range("line_height", spec.line_height, cls.LINE_HEIGHT_RANGE)
        for name in ("h1", "h2", "h3"):
            cls._heading(name, getattr(spec, name))
        colors = {name: cls._color(name, getattr(spec, name)) for name in cls.COLOR_FIELDS}
        cls._choice("page_size", spec.page_size, cls.PAGE_SIZES)
        cls._choice("orientation", spec.orientation, cls.ORIENTATIONS)
        cls._margin(spec.margin_mm)
        cls._text("header_text", spec.header_text)
        cls._text("footer_text", spec.footer_text)
        cls._choice("logo_position", spec.logo_position, cls.LOGO_POSITIONS)
        if not isinstance(spec.page_number, bool):
            _fail("page_number", "true/false 값이어야 합니다")
        return replace(spec, **colors)

    @staticmethod
    def _range(field: str, value, bounds: tuple[float, float]) -> None:
        low, high = bounds
        if not _is_number(value) or not (low <= value <= high):
            _fail(field, f"{low}~{high} 사이 숫자여야 합니다 ({value!r})")

    @classmethod
    def _heading(cls, field: str, value) -> None:
        if not isinstance(value, HeadingSpec):
            _fail(field, "size_pt·bold 객체여야 합니다")
        cls._range(field, value.size_pt, cls.HEADING_SIZE_RANGE)
        if not isinstance(value.bold, bool):
            _fail(field, "bold는 true/false 값이어야 합니다")

    @classmethod
    def _margin(cls, value) -> None:
        if not isinstance(value, MarginSpec):
            _fail("margin_mm", "top·bottom·left·right 객체여야 합니다")
        for f in fields(MarginSpec):
            cls._range("margin_mm", getattr(value, f.name), cls.MARGIN_RANGE)

    @staticmethod
    def _color(field: str, value) -> str:
        if not isinstance(value, str) or not _HEX_COLOR_RE.match(value):
            _fail(field, f"#RRGGBB 형식이어야 합니다 ({value!r})")
        return value.upper()

    @staticmethod
    def _choice(field: str, value, allowed: tuple[str, ...]) -> None:
        if value not in allowed:
            _fail(field, f"{', '.join(allowed)} 중 하나여야 합니다 ({value!r})")

    @classmethod
    def _text(cls, field: str, value) -> None:
        if not isinstance(value, str):
            _fail(field, "문자열이어야 합니다")
        if len(value) > cls.MAX_MARGIN_TEXT:
            _fail(field, f"{cls.MAX_MARGIN_TEXT}자를 넘을 수 없습니다")
        if any(unicodedata.category(ch) == "Cc" for ch in value):
            _fail(field, "줄바꿈·탭 같은 제어 문자는 쓸 수 없습니다")


class ThemeMetaPolicy:
    """이름·설명·공개 범위."""

    MAX_NAME_LENGTH = 100
    MAX_DESCRIPTION_LENGTH = 500
    ALLOWED_VISIBILITY = ("private", "department", "public")

    @classmethod
    def validate_name(cls, name: str) -> None:
        if not name or not name.strip():
            raise ValueError("name: 비어 있을 수 없습니다")
        if len(name) > cls.MAX_NAME_LENGTH:
            raise ValueError(f"name: {cls.MAX_NAME_LENGTH}자를 넘을 수 없습니다")

    @classmethod
    def validate_description(cls, description: str) -> None:
        if len(description) > cls.MAX_DESCRIPTION_LENGTH:
            raise ValueError(
                f"description: {cls.MAX_DESCRIPTION_LENGTH}자를 넘을 수 없습니다"
            )

    @classmethod
    def validate_visibility(cls, visibility: str, department_id: str | None) -> None:
        if visibility not in cls.ALLOWED_VISIBILITY:
            raise ValueError(f"visibility: 허용되지 않은 값입니다 ({visibility!r})")
        if visibility == "department" and not department_id:
            raise ValueError("visibility: 부서 공개는 department_id가 필요합니다")


class ThemeLogoPolicy:
    """로고 data URL ↔ (bytes, mime). PNG/JPEG만, MIME과 매직 바이트 일치 필수."""

    _MAGIC = {
        "image/png": b"\x89PNG\r\n\x1a\n",
        "image/jpeg": b"\xff\xd8\xff",
    }
    _DATA_URL_RE = re.compile(r"^data:(image/(?:png|jpeg));base64,(.*)$", re.S)

    @classmethod
    def parse_data_url(cls, data_url: str, max_kb: int) -> tuple[bytes, str]:
        match = cls._DATA_URL_RE.match(data_url or "")
        if not match:
            raise InvalidThemeLogoError(
                "logo: PNG 또는 JPEG data URL(data:image/png;base64,...)이어야 합니다"
            )
        mime, payload = match.group(1), match.group(2)
        try:
            data = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError) as e:
            raise InvalidThemeLogoError("logo: base64 디코딩에 실패했습니다") from e
        if not data.startswith(cls._MAGIC[mime]):
            raise InvalidThemeLogoError(f"logo: 파일 내용이 {mime} 형식이 아닙니다")
        if len(data) > max_kb * 1024:
            raise InvalidThemeLogoError(f"logo: {max_kb}KB를 넘을 수 없습니다")
        return data, mime

    @staticmethod
    def to_data_url(data: bytes, mime: str) -> str:
        return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


@dataclass(frozen=True)
class ThemeAccessInput:
    owner_id: str
    visibility: str
    department_id: str | None
    viewer_user_id: str
    viewer_department_ids: list[str]
    viewer_role: str


class ThemeVisibilityPolicy:
    """열람: 소유자·public·같은 부서 / 수정: 소유자 / 삭제: 소유자·admin."""

    @staticmethod
    def can_access(ctx: ThemeAccessInput) -> bool:
        if ctx.owner_id == ctx.viewer_user_id:
            return True
        if ctx.visibility == "public":
            return True
        if ctx.visibility == "department":
            return (
                ctx.department_id is not None
                and ctx.department_id in ctx.viewer_department_ids
            )
        return False

    @staticmethod
    def can_edit(ctx: ThemeAccessInput) -> bool:
        return ctx.owner_id == ctx.viewer_user_id

    @staticmethod
    def can_delete(ctx: ThemeAccessInput) -> bool:
        return ctx.owner_id == ctx.viewer_user_id or ctx.viewer_role == "admin"
