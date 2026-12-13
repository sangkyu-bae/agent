"""여러 첨부 엑셀 병합·분석 프롬프트 요약 (excel-multi-source-join Design §3.2·§6.2).

첨부가 여러 개면 원천 1건으로 묶어 시트 키를 "<파일명> / <시트명>"으로 바꾼다 —
analysis_source 의 "워커 1개 = 원천 1건" 규약(이어받기·reducer)을 그대로 지키기 위함.
파일 1개(제외 파일 없음)는 입력 dict 를 그대로 돌려준다(FR-13, 기존 경로 바이트 동일).

⚠️ 외부 의존 금지 — ExcelData.to_dict() 형태의 dict 만 다룬다.
"""
from pathlib import PurePath
from typing import Any

SHEET_KEY_SEPARATOR = " / "
_MERGED_FILES_KEY = "files"


def merge_excel_data(
    parts: list[tuple[str, dict]], skipped: list[dict] | None = None,
) -> dict:
    """[(파일명, ExcelData.to_dict())] → 병합 dict.

    Raises:
        ValueError: 성공한 파일이 하나도 없을 때
    """
    if not parts:
        raise ValueError("병합할 엑셀이 없습니다")
    skipped = list(skipped or [])
    if len(parts) == 1 and not skipped:
        return parts[0][1]
    names = _unique_names([name for name, _ in parts])
    sheets: dict[str, Any] = {}
    for name, (_, excel) in zip(names, parts):
        for sheet_name, sheet in (excel.get("sheets") or {}).items():
            sheets[f"{name}{SHEET_KEY_SEPARATOR}{sheet_name}"] = sheet
    metadata = dict(parts[0][1].get("metadata") or {})
    metadata.update({_MERGED_FILES_KEY: names, "skipped": skipped})
    return {
        "file_id": "",
        "filename": _display_name(names),
        "sheets": sheets,
        "metadata": metadata,
    }


def skipped_note(file_name: str, reason: str) -> str:
    """읽지 못해 제외한 파일 안내 한 줄 (Design §3.7) — 분석 답변·엑셀 결과 공용."""
    return f"⚠️ 「{file_name}」은 읽지 못해 제외했습니다: {reason}"


def skipped_notes(excel: dict | None) -> list[str]:
    """병합 원천 metadata.skipped → 안내 줄 목록."""
    skipped = ((excel or {}).get("metadata") or {}).get("skipped") or []
    return [skipped_note(s.get("file", ""), s.get("reason", "")) for s in skipped]


def is_merged(excel: dict) -> bool:
    """merge_excel_data 가 묶은 원천인지 (파일 1개 그대로 반환분은 False)."""
    return _MERGED_FILES_KEY in (excel.get("metadata") or {})


def summarize_for_prompt(excel: dict, head_rows: int) -> dict:
    """시트마다 컬럼·타입·행 수·앞 head_rows 행만 남긴 분석 프롬프트용 dict."""
    sheets = {
        name: {
            "columns": sheet.get("columns") or [],
            "dtypes": sheet.get("dtypes") or {},
            "row_count": sheet.get("row_count", len(sheet.get("data") or [])),
            "head": list(sheet.get("data") or [])[:head_rows],
        }
        for name, sheet in (excel.get("sheets") or {}).items()
    }
    return {
        "filename": excel.get("filename", ""),
        "sheets": sheets,
        "metadata": excel.get("metadata") or {},
    }


def select_prompt_view(excel: dict, max_chars: int, head_rows: int) -> dict:
    """병합 원천이 예산을 넘을 때만 요약 — 파일 1개는 기존처럼 전체(Design §6.2)."""
    if not is_merged(excel) or len(str(excel)) <= max_chars:
        return excel
    return summarize_for_prompt(excel, head_rows)


def _unique_names(names: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        candidate, n = name, 2
        while candidate in seen:
            path = PurePath(name)
            candidate = f"{path.stem} ({n}){path.suffix}"
            n += 1
        seen.add(candidate)
        out.append(candidate)
    return out


def _display_name(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{names[0]} 외 {len(names) - 1}개"
