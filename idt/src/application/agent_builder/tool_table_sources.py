"""도구 결과 표 → raw 원천 항목 (excel-report-pivot-sources Design §3.7).

react 워커 래퍼(ToolMessage)와 collect 노드(도구 원문)가 호출한다. 도구 이름을 모르는
일반 규약 — 결과에 표가 있으면 엑셀 생성기가 `raw:` 시트로 코드 계산할 수 있다.

항목 형태는 기존 엑셀 원천(ExcelData.to_dict)과 같은 `excel` dict를 재사용해
엑셀 생성기·대화 분석 스냅샷 코드를 바꾸지 않는다. 로그에는 개수만 남긴다(행 값 금지).
"""

import re
from typing import Any

from src.application.agent_builder.tool_result_raw import raw_tool_text
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tabular_source.table_extract_policy import (
    TOOL_TABLE_SOURCE_TYPE,
    ExtractedTable,
    extract_tables_with_rejects,
)

MAX_TABLE_SOURCES_PER_TURN = 20  # 워커 1회 실행에서 올리는 표(시트) 상한
__all__ = [
    "MAX_TABLE_SOURCES_PER_TURN",
    "TOOL_TABLE_SOURCE_TYPE",
    "table_sources_from_messages",
    "table_sources_from_text",
]

# wiki_read 출력 첫 줄 형식(wiki_read_tool.py) — 시트 이름 표시용 힌트일 뿐
_TITLE_RE = re.compile(r"^\s*\[위키 문서:\s*(.+?)\]\s*$", re.MULTILINE)


def table_sources_from_text(
    text: str,
    *,
    origin: str,
    tool_name: str,
    logger: LoggerInterface | None = None,
) -> list[dict]:
    """도구 결과 텍스트 1건 → raw_source 항목(0개 또는 1개, 표마다 시트)."""
    tables, rejected = extract_tables_with_rejects(text)
    if logger is not None:
        _warn_rejected(rejected, origin, logger)
    return _entries(tables, text, origin, tool_name)


def _warn_rejected(rejected: int, origin: str, logger: LoggerInterface) -> None:
    """Analysis G-7 / Design §6.1 #7: 표준 표처럼 보였지만 형식이 어긋나 버린 표."""
    if rejected:
        logger.warning(
            "tool table skipped",
            worker_id=origin,
            rejected_count=rejected,
            reason="columns/rows 형식 불일치",
        )


def _entries(
    tables: list[ExtractedTable],
    text: str,
    origin: str,
    tool_name: str,
) -> list[dict]:
    if not tables:
        return []
    label = _title(text) or tool_name or "tool"
    sheets = {f"{label} 표{n}": _sheet(t) for n, t in enumerate(tables, start=1)}
    return [
        {
            "origin": origin,
            "kind": "raw_source",
            "source_type": TOOL_TABLE_SOURCE_TYPE,
            "excel": {"filename": tool_name or "tool", "sheets": sheets},
        }
    ]


def table_sources_from_messages(
    messages: list,
    *,
    origin: str,
    logger: LoggerInterface,
) -> list[dict]:
    """react 워커 트레이스의 ToolMessage만 본다(사용자·AI 메시지 속 표는 원천 아님).

    Design §6.1 #8: 추출 실패가 워커 흐름을 막지 않는다 — 경고 후 원천 없이 진행.
    """
    try:
        return _from_messages(messages, origin, logger)
    except Exception as e:  # noqa: BLE001 — 보조 단계, 그래프 비중단
        logger.warning("tool table sources failed", worker_id=origin, exception=e)
        return []


def _from_messages(messages: list, origin: str, logger: LoggerInterface) -> list[dict]:
    entries: list[dict] = []
    remaining = MAX_TABLE_SOURCES_PER_TURN
    capped = False
    rejected = 0
    for msg in messages or []:
        if getattr(msg, "type", None) != "tool":
            continue
        # agent-stream-noise-fix §4.4 (SC-3): 워커 LLM이 본 요약본이 아니라
        # 도구가 돌려준 원문 전체 — 엑셀 숫자는 여기서 나온다.
        text = raw_tool_text(msg)
        tables, bad = extract_tables_with_rejects(text)
        rejected += bad
        capped = capped or len(tables) > remaining
        used = tables[: max(remaining, 0)]
        entries.extend(_entries(used, text, origin, getattr(msg, "name", "") or "tool"))
        remaining -= len(used)
    _warn_rejected(rejected, origin, logger)
    _log(entries, origin, capped, logger)
    return entries


def _sheet(table: ExtractedTable) -> dict:
    return {
        "sheet_name": "",
        "columns": list(table.columns),
        "data": [dict(zip(table.columns, row)) for row in table.rows],
        "dtypes": {},
        "row_count": len(table.rows),
        "column_count": len(table.columns),
        "truncated": table.truncated,
        "total": table.total,
    }


def _title(text: str) -> str:
    match = _TITLE_RE.search(text or "")
    return match.group(1).strip() if match else ""


def _log(
    entries: list[dict], origin: str, capped: bool, logger: LoggerInterface
) -> None:
    if capped:
        logger.warning(
            "tool table sources capped",
            worker_id=origin,
            limit=MAX_TABLE_SOURCES_PER_TURN,
        )
    if not entries:
        return
    sheets: list[dict[str, Any]] = [
        s for e in entries for s in e["excel"]["sheets"].values()
    ]
    logger.info(
        "tool table sources extracted",
        worker_id=origin,
        tool_names=[e["excel"]["filename"] for e in entries],
        table_count=len(sheets),
        row_counts=[s["row_count"] for s in sheets],
        truncated=any(s["truncated"] for s in sheets),
    )
