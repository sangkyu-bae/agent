"""도구 결과 속 큰 표를 LLM용 요약으로 바꾼다 (agent-stream-noise-fix Design §3).

배경(2026-12-01 화면 시연): react 워커 LLM이 원장 358행을 받아 답변에 다시 옮겨 써서
채팅 스트림이 길어지고 출력 토큰 12k를 썼다. LLM에는 컬럼·앞 N행·행 수만 보여 주고,
숫자 계산(엑셀)은 호출자가 따로 보관한 원문 전체 표로 한다.

판별 규칙은 table_extract_policy 와 같다:
  1. 표준 JSON 표 {"columns","rows",...} — 텍스트 전체 또는 ```json 코드펜스,
     최상위와 1단계(객체의 값·배열 원소)까지
  2. 마크다운 표 — 헤더 줄 + 구분선 + 데이터 행
`min_rows` 이하인 표는 건드리지 않는다. 바꾼 표가 없으면 입력 객체를 그대로 돌려준다.
⚠️ 외부 의존 금지 — 순수 로직만.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

# 같은 패키지의 판별 규칙을 공유한다 — 추출과 요약이 같은 것을 "표"로 본다.
from src.domain.tabular_source.table_extract_policy import (
    _cells,
    _is_separator,
    _looks_like_table,
)

TABLE_SUMMARY_NOTE_TEMPLATE = (
    "전체 {total}행 중 앞 {shown}행만 표시했다. 전체 표는 다음 단계(엑셀 생성 등)의 "
    "원천으로 그대로 전달된다. 특정 값이 필요하면 조건을 좁혀 다시 조회하라."
)

_FENCE_BLOCK_RE = re.compile(r"(```(?:json)?[ \t]*\n)(.*?)(```)", re.DOTALL)


@dataclass(frozen=True)
class TableSummaryPolicy:
    min_rows: int = 50  # 이 행 수를 "초과"한 표만 요약
    sample_rows: int = 5  # 요약에 남길 앞 행 수

    def __post_init__(self) -> None:
        if self.min_rows < 1:
            raise ValueError(f"min_rows must be >= 1: {self.min_rows}")
        if not 0 <= self.sample_rows <= self.min_rows:
            raise ValueError(
                f"sample_rows must be within 0..min_rows: {self.sample_rows}"
            )


@dataclass(frozen=True)
class TableSummaryResult:
    text: Any  # LLM에 보일 텍스트 (요약하지 않았으면 입력 그대로)
    summarized: bool = False
    tables: int = 0  # 요약한 표 수
    rows_total: int = 0  # 요약한 표들의 원래 행 수 합


@dataclass
class _Counter:
    tables: int = 0
    rows: int = 0

    def add(self, rows: int) -> None:
        self.tables += 1
        self.rows += rows


def table_summary_note(total: int, shown: int) -> str:
    return TABLE_SUMMARY_NOTE_TEMPLATE.format(total=total, shown=shown)


def summarize_large_tables(text: Any, policy: TableSummaryPolicy) -> TableSummaryResult:
    """텍스트 속 큰 표만 요약본으로 바꾼다. 표가 없거나 작으면 입력 그대로."""
    if not isinstance(text, str) or not text.strip():
        return TableSummaryResult(text)
    counter = _Counter()
    stripped = text.strip()
    if stripped.startswith(("{", "[")):
        replaced = _summarize_json_text(stripped, policy, counter)
        if replaced is not None:
            return _result(text, replaced, counter)
    out = _FENCE_BLOCK_RE.sub(lambda m: _fence(m, policy, counter), text)
    out = _summarize_markdown(out, policy, counter)
    return _result(text, out, counter)


def _result(original: str, out: str, counter: _Counter) -> TableSummaryResult:
    if counter.tables == 0:
        return TableSummaryResult(original)
    return TableSummaryResult(out, True, counter.tables, counter.rows)


# ── JSON ────────────────────────────────────────────────────────────────────
def _summarize_json_text(
    text: str, policy: TableSummaryPolicy, counter: _Counter,
) -> str | None:
    """JSON으로 읽히면 요약 문자열(바꾼 표가 없어도 문자열), 아니면 None."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    before = counter.tables
    new_data = _summarize_data(data, policy, counter)
    if counter.tables == before:
        return text
    return json.dumps(new_data, ensure_ascii=False)


def _fence(match: re.Match, policy: TableSummaryPolicy, counter: _Counter) -> str:
    opening, body, closing = match.group(1), match.group(2), match.group(3)
    stripped = body.strip()
    if not stripped.startswith(("{", "[")):
        return match.group(0)
    before = counter.tables
    replaced = _summarize_json_text(stripped, policy, counter)
    if replaced is None or counter.tables == before:
        return match.group(0)
    return f"{opening}{replaced}\n{closing}"


def _summarize_data(data: Any, policy: TableSummaryPolicy, counter: _Counter) -> Any:
    """최상위 → 1단계까지만 (table_extract_policy._tables_in 과 같은 깊이)."""
    if _looks_like_table(data):
        return _summarize_table(data, policy, counter)
    if isinstance(data, dict):
        return {
            k: _summarize_table(v, policy, counter) if _looks_like_table(v) else v
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [
            _summarize_table(v, policy, counter) if _looks_like_table(v) else v
            for v in data
        ]
    return data


def _summarize_table(
    table: dict, policy: TableSummaryPolicy, counter: _Counter,
) -> dict:
    rows = table.get("rows")
    if not isinstance(rows, list) or len(rows) <= policy.min_rows:
        return table
    counter.add(len(rows))
    shown = policy.sample_rows
    return {
        **table,
        "rows": rows[:shown],
        "summary": {
            "shown_rows": shown,
            "total_rows": len(rows),
            "note": table_summary_note(len(rows), shown),
        },
    }


# ── 마크다운 ─────────────────────────────────────────────────────────────────
def _summarize_markdown(
    text: str, policy: TableSummaryPolicy, counter: _Counter,
) -> str:
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        end = _table_end(lines, i)
        if end is None:
            out.append(lines[i])
            i += 1
            continue
        out.extend(_markdown_block(lines[i:end], policy, counter))
        i = end
    return "\n".join(out)


def _table_end(lines: list[str], start: int) -> int | None:
    """start 에서 시작하는 마크다운 표의 끝(제외) 인덱스. 표가 아니면 None."""
    if start + 2 >= len(lines):  # 헤더·구분선·데이터 1행 이상
        return None
    if "|" not in lines[start] or len(_cells(lines[start])) < 2:
        return None
    if not _is_separator(lines[start + 1]):
        return None
    end = start + 2
    while end < len(lines) and "|" in lines[end]:
        end += 1
    return end if end > start + 2 else None


def _markdown_block(
    block: list[str], policy: TableSummaryPolicy, counter: _Counter,
) -> list[str]:
    data_rows = len(block) - 2
    if data_rows <= policy.min_rows:
        return block
    counter.add(data_rows)
    shown = policy.sample_rows
    return [*block[: 2 + shown], f"> {table_summary_note(data_rows, shown)}"]
