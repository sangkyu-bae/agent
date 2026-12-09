"""도구 입력 인자 요약 — wizard-tool-dependencies Design §3.1 (Plan FR-07).

MCP 서버가 공개한 도구별 JSON Schema(inputSchema)를 프롬프트 한 줄로 줄인다.
프롬프트 생성기가 "종목명으로 조회"처럼 틀린 인자를 안내하던 문제(A-4)를
실제 인자 이름·설명으로 막는다. 순수 함수 — I/O 없음.

Check I-1 (Act-1): KIS·DART 처럼 인자 설명을 docstring ``Args:`` 절에만 둔
서버는 FastMCP 가 그 설명을 inputSchema 로 옮기지 않아 요약이 타입뿐이었다.
스키마에 설명이 없는 인자는 도구 설명의 ``Args:`` 절로 보충한다.
"""

import re
from collections.abc import Mapping

MAX_ARGS = 6
MAX_CHARS = 300
DOC_ARG_MAX_CHARS = 80
"""docstring 에서 가져온 인자 설명 1개의 상한 — 한 인자가 줄 전체를 먹지 않게."""

_SEPARATOR = "; "
_WHITESPACE = re.compile(r"\s+")
_ARGS_HEADER = re.compile(r"^(\s*)(Args|Arguments|Parameters)\s*:\s*$")
_SECTION_HEADER = re.compile(r"^\s*[A-Z][A-Za-z ]*:\s*$")
_ARG_LINE = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:\s*(.*)$")


def summarize_input_schema(schema: object, doc: str | None = None) -> str | None:
    """``properties`` → ``symbol — 6자리 종목코드 (필수); start_date — 시작일``.

    properties 가 없거나 비정형이면 None(→ 프롬프트는 지금처럼).
    설명 우선순위: 스키마 description → ``doc`` 의 Args: 절 → type → 이름만.
    """
    if not isinstance(schema, Mapping):
        return None
    properties = schema.get("properties")
    if not isinstance(properties, Mapping) or not properties:
        return None
    raw_required = schema.get("required")
    required = set(raw_required) if isinstance(raw_required, list) else set()
    doc_args = parse_doc_args(doc)
    parts = [
        _describe(str(name), spec, str(name) in required, doc_args.get(str(name)))
        for name, spec in list(properties.items())[:MAX_ARGS]
    ]
    return _clamp(_SEPARATOR.join(parts), MAX_CHARS)


def parse_doc_args(doc: str | None) -> dict[str, str]:
    """Google 형식 ``Args:`` 절 → {인자: 한 줄 설명}. 절이 없으면 빈 dict.

    ``name: 설명`` / ``name (type): 설명`` 을 받고, 더 깊게 들여 쓴 이어지는 줄은
    앞 인자 설명에 붙인다. 다음 절 머리(``Returns:`` 등)나 Args 들여쓰기 이하의
    줄에서 끝난다.
    """
    if not doc:
        return {}
    lines = doc.splitlines()
    start = next((i for i, line in enumerate(lines) if _ARGS_HEADER.match(line)), None)
    if start is None:
        return {}
    header_indent = len(_ARGS_HEADER.match(lines[start]).group(1))
    result: dict[str, list[str]] = {}
    current: str | None = None
    arg_indent: int | None = None
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= header_indent or _SECTION_HEADER.match(line) and (
            arg_indent is None or indent <= arg_indent
        ):
            break
        match = _ARG_LINE.match(line)
        if match and (arg_indent is None or indent == arg_indent):
            arg_indent = indent
            current = match.group(2)
            result[current] = [match.group(3)]
        elif current is not None:
            result[current].append(line.strip())
    return {
        name: _clamp(_flatten(" ".join(parts)), DOC_ARG_MAX_CHARS)
        for name, parts in result.items()
        if _flatten(" ".join(parts))
    }


def _describe(name: str, spec: object, required: bool, doc_text: str | None) -> str:
    detail = ""
    if isinstance(spec, Mapping):
        text = spec.get("description") or doc_text or spec.get("type") or ""
        detail = _flatten(str(text))
    elif doc_text:
        detail = doc_text
    line = f"{name} — {detail}" if detail else name
    return f"{line} (필수)" if required else line


def _flatten(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def _clamp(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"
