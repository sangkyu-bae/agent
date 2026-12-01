"""도구 결과 텍스트에서 표 추출 (excel-report-pivot-sources Design §3.7).

도구가 어떤 것이든(위키·MCP·이후 추가 도구) 결과 텍스트에 표가 있으면 엑셀 생성기가
코드로 계산할 수 있는 raw 원천이 된다 — 특정 도구 이름을 모르는 일반 규약.

인식 형식:
  1. 표준 JSON 표 {"columns": [...], "rows": [[...]], "total"?, "truncated"?}
     — 텍스트 전체, 최상위 객체의 값(1단계), 최상위 배열 원소, ```json 코드펜스
  2. 마크다운 표 — 헤더 줄 + 구분선(---) + 데이터 1행 이상, 컬럼 2개 이상
값은 원문 그대로 둔다(숫자 해석은 엑셀 생성기의 ops·서식 단계 몫).
⚠️ 외부 의존 금지 — 순수 로직만.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

# analysis_source 항목에서 도구 결과 표를 첨부 분석 원천과 구분하는 값
# (Design §3.7·§3.9)
TOOL_TABLE_SOURCE_TYPE = "tool_table"
MAX_TABLES_PER_MESSAGE = 5
MAX_ROWS_PER_TABLE = 20_000

_FENCE_RE = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.DOTALL)
_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
_SEPARATOR_CELL_RE = re.compile(r":?-{3,}:?")


@dataclass(frozen=True)
class ExtractedTable:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool = False  # 상한 절단 또는 원천이 truncated:true
    total: int | None = None  # 원천이 알려 준 전체 행 수


def extract_tables(text: Any) -> list[ExtractedTable]:
    """텍스트 → 표 목록 (최대 MAX_TABLES_PER_MESSAGE개). 표가 없으면 빈 리스트."""
    return extract_tables_with_rejects(text)[0]


def extract_tables_with_rejects(text: Any) -> tuple[list[ExtractedTable], int]:
    """(표 목록, 버린 JSON 표 수).

    버린 표 = `columns`·`rows` 키가 있어 표준 표처럼 보이지만 형식이 어긋난 객체
    (행 폭 불일치·컬럼 중복 등). domain은 로그를 쓰지 않으므로 개수만 돌려주고
    경고는 호출자(application)가 남긴다 (Analysis G-7, Design §6.1 #7).
    """
    if not isinstance(text, str) or not text.strip():
        return [], 0
    json_tables, rejected = _json_tables(text)
    tables = json_tables + _markdown_tables(text)
    return tables[:MAX_TABLES_PER_MESSAGE], rejected


# ── 표준 JSON 표 ─────────────────────────────────────────────────────────────
def _json_tables(text: str) -> tuple[list[ExtractedTable], int]:
    candidates = [text.strip()] + [m.strip() for m in _FENCE_RE.findall(text)]
    tables: list[ExtractedTable] = []
    rejected = 0
    for candidate in candidates:
        if not candidate.startswith(("{", "[")):
            continue
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        found, bad = _tables_in(data)
        tables.extend(found)
        rejected += bad
    return tables, rejected


def _tables_in(data: Any) -> tuple[list[ExtractedTable], int]:
    """전체 → 1단계(객체의 값·배열 원소)까지만 본다. (표, 버린 표 수)."""
    if _looks_like_table(data):
        whole = _as_table(data)
        return ([whole], 0) if whole is not None else ([], 1)
    if isinstance(data, dict):
        children = list(data.values())
    elif isinstance(data, list):
        children = data
    else:
        return [], 0
    candidates = [c for c in children if _looks_like_table(c)]
    found = [t for t in (_as_table(c) for c in candidates) if t is not None]
    return found, len(candidates) - len(found)


def _looks_like_table(obj: Any) -> bool:
    return isinstance(obj, dict) and "columns" in obj and "rows" in obj


def _as_table(obj: Any) -> ExtractedTable | None:
    if not isinstance(obj, dict):
        return None
    columns, rows = obj.get("columns"), obj.get("rows")
    if not _valid_columns(columns) or not isinstance(rows, list) or not rows:
        return None
    width = len(columns)
    if not all(isinstance(r, list) and len(r) == width for r in rows):
        return None
    total = obj.get("total")
    return _capped(
        list(columns),
        [list(r) for r in rows],
        source_truncated=obj.get("truncated") is True,
        total=total if isinstance(total, int) and not isinstance(total, bool) else None,
    )


def _valid_columns(columns: Any) -> bool:
    return (
        isinstance(columns, list)
        and bool(columns)
        and all(isinstance(c, str) and c.strip() for c in columns)
        and len(set(columns)) == len(columns)
    )


def _capped(
    columns: list[str],
    rows: list[list],
    *,
    source_truncated: bool = False,
    total: int | None = None,
) -> ExtractedTable:
    cut = len(rows) > MAX_ROWS_PER_TABLE
    return ExtractedTable(
        columns=columns,
        rows=rows[:MAX_ROWS_PER_TABLE],
        truncated=source_truncated or cut,
        total=total,
    )


# ── 마크다운 표 ──────────────────────────────────────────────────────────────
def _markdown_tables(text: str) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    for block in _pipe_blocks(text.splitlines()):
        table = _parse_markdown_block(block)
        if table is not None:
            tables.append(table)
    return tables


def _pipe_blocks(lines: list[str]) -> list[list[str]]:
    """`|`가 들어간 연속 줄 묶음."""
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if "|" in line:
            current.append(line)
            continue
        if current:
            blocks.append(current)
        current = []
    if current:
        blocks.append(current)
    return blocks


def _parse_markdown_block(block: list[str]) -> ExtractedTable | None:
    if len(block) < 3:
        return None
    header = _cells(block[0])
    if len(header) < 2 or not _is_separator(block[1]):
        return None
    columns = [h if h else f"열{i + 1}" for i, h in enumerate(header)]
    if len(set(columns)) != len(columns):
        return None
    width = len(columns)
    rows = []
    for line in block[2:]:
        cells = [c if c != "" else None for c in _cells(line)][:width]
        rows.append(cells + [None] * (width - len(cells)))
    return _capped(columns, rows)


def _cells(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [c.strip().replace("\\|", "|") for c in _CELL_SPLIT_RE.split(body)]


def _is_separator(line: str) -> bool:
    cells = _cells(line)
    return bool(cells) and all(_SEPARATOR_CELL_RE.fullmatch(c) for c in cells)
