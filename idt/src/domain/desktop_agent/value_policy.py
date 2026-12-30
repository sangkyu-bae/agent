"""입력값 검사. Design Ref: windows-desktop-agent §3.1 — LLM 이 낸 값은 추측일 수 있다."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from src.domain.desktop_agent.entities import CheckedValue, ParamSpec

MISSING = "missing"
INVALID_FORMAT = "invalid_format"
NOT_IN_REQUEST = "not_in_request"
MAX_LENGTH = 500

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def check_values(
    params: list[ParamSpec], values: dict[str, str | None], request_text: str
) -> list[CheckedValue]:
    """절차가 선언한 입력값만 돌려준다. 문제가 있는 값은 비워 직원이 입력하게 한다."""
    checked = []
    for spec in params:
        value = (values.get(spec.name) or "").strip() or None
        problem = check_value(spec, value, request_text)
        checked.append(CheckedValue(spec.name, None if problem else value, problem))
    return checked


def check_value(spec: ParamSpec, value: str | None, request_text: str) -> str | None:
    if value is None or not value.strip():
        return MISSING if spec.required else None
    if len(value) > MAX_LENGTH or any(unicodedata.category(c) == "Cc" for c in value):
        return INVALID_FORMAT
    if not _matches_type(spec, value):
        return INVALID_FORMAT
    if spec.pattern is not None and not re.fullmatch(spec.pattern, value):
        return INVALID_FORMAT
    if spec.must_appear and not _appears(value, request_text):
        return NOT_IN_REQUEST
    return None


def _matches_type(spec: ParamSpec, value: str) -> bool:
    if spec.type == "enum":
        return value in spec.options
    if spec.type != "date":
        return True
    if not _DATE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _appears(value: str, text: str) -> bool:
    """글자와 숫자만 비교한다. 더 긴 번호의 일부(C10234 속의 C1023)는 같은 값이 아니다."""
    chars = [c for c in _normalize(value) if c.isalnum()]
    if not chars:
        return False
    body = r"[\W_]*".join(re.escape(c) for c in chars)
    before = r"(?<![0-9])" if chars[0].isdigit() else ""
    after = r"(?![0-9])" if chars[-1].isdigit() else ""
    return re.search(before + body + after, _normalize(text)) is not None


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()
