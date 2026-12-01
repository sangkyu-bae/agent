"""서식 적용 Excel 생성기 (excel-generator-spec-ops Design §3.3, §2.1).

엑셀 생성 노드 전용. column_types가 있는 시트만 값 변환과 표 서식을 적용하고,
없는 시트는 PandasExcelExporter와 같은 방식으로 값만 기록한다 (Plan SC-4).
공용 PandasExcelExporter(REST·ExcelExportTool 경로)는 건드리지 않는다.

excel-report-pivot-sources Design §3.3·§3.4: column_types "*" 와일드카드, totals 시트는
합계 행·열을 =SUM 수식으로 쓴다. 수식 셀은 계산값이 저장되지 않으므로 미리보기·파서가
domain formula_policy로 계산한다 (Plan D-3).
"""
import datetime
import io
import unicodedata
from typing import Any

import pandas as pd
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.domain.excel_export.interfaces import ExcelExporterInterface
from src.domain.excel_export.schemas import (
    ExcelExportRequest,
    ExcelExportResult,
    ExcelSheetData,
)
from src.domain.excel_generator.spec_policies import (
    NUMBER_FORMATS,
    coerce_cell,
    resolve_column_type,
    resolve_total_columns,
    total_label,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface

_TOTAL_FONT = Font(bold=True)
_TOTAL_BORDER = Border(top=Side(style="thin"))
_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill(fill_type="solid", start_color="F2F2F2", end_color="F2F2F2")
_MAX_COLUMN_WIDTH = 50
_MIN_COLUMN_WIDTH = 8
_WIDTH_SAMPLE_ROWS = 200  # 열 너비 계산에 쓰는 앞쪽 행 수 (대용량 시트 비용 상한)


class StyledExcelExporter(ExcelExporterInterface):
    """column_types 시트에 값 변환·number_format·표 서식을 적용하는 생성기."""

    def __init__(self, logger: LoggerInterface) -> None:
        self._logger = logger

    def export(self, request: ExcelExportRequest) -> ExcelExportResult:
        try:
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                for sheet in request.sheets:
                    self._write_sheet(writer, sheet, request.request_id)
            excel_bytes = output.getvalue()
        except Exception as exc:
            raise RuntimeError(f"Excel 생성 중 오류가 발생했습니다: {exc}") from exc
        return ExcelExportResult(
            filename=request.filename,
            user_id=request.user_id,
            request_id=request.request_id,
            excel_bytes=excel_bytes,
            size_bytes=len(excel_bytes),
            sheet_count=len(request.sheets),
            exporter_used=self.get_exporter_name(),
        )

    def get_exporter_name(self) -> str:
        return "styled+openpyxl"

    def _write_sheet(self, writer, sheet: ExcelSheetData, request_id: str) -> None:
        types = sheet.column_types or {}
        rows = _coerce_rows(sheet.columns, sheet.rows, types) if types else sheet.rows
        df = pd.DataFrame(rows, columns=sheet.columns)
        df.to_excel(writer, sheet_name=sheet.sheet_name, index=False)
        ws = writer.sheets[sheet.sheet_name]
        if types:
            try:
                _apply_table_format(ws, sheet.columns, rows, types)
            except Exception as e:  # noqa: BLE001 — Design §6.1 #7: 서식 실패는 값만 기록
                self._logger.warning(
                    "StyledExcelExporter format skipped",
                    request_id=request_id,
                    sheet_name=sheet.sheet_name,
                    exception=e,
                )
        if sheet.totals:
            self._write_totals(ws, sheet, rows, types, request_id)

    def _write_totals(
        self, ws, sheet: ExcelSheetData, rows: list[list[Any]],
        types: dict[str, str], request_id: str,
    ) -> None:
        """Design §3.4 / §6.1 #4·#5 — 대상 없으면 무시, 실패해도 값은 유지."""
        try:
            written = _apply_totals(ws, sheet.columns, rows, types, sheet.totals or {})
        except Exception as e:  # noqa: BLE001 — 합계 실패가 파일 생성을 막지 않는다
            self._logger.warning(
                "StyledExcelExporter totals failed",
                request_id=request_id, sheet_name=sheet.sheet_name, exception=e,
            )
            return
        if not written:
            self._logger.warning(
                "StyledExcelExporter totals skipped",
                request_id=request_id, sheet_name=sheet.sheet_name,
                reason="no numeric columns or rows",
            )


# ── totals (excel-report-pivot-sources Design §3.4) ─────────────────────────
def _apply_totals(
    ws, columns: list[str], rows: list[list[Any]], types: dict[str, str], totals: dict,
) -> bool:
    numeric = resolve_total_columns(columns, rows, types)
    if not rows or not numeric:
        return False
    last = len(rows) + 1
    fmt = _total_format(columns[numeric[0]], types)
    if "column" in totals:
        _write_total_column(
            ws, len(columns) + 1, numeric, last, totals, fmt, bool(types)
        )
    if "row" in totals:
        _write_total_row(ws, columns, numeric, last, totals, types)
    return True


def _total_format(column: str, types: dict[str, str]) -> str:
    return NUMBER_FORMATS.get(resolve_column_type(column, types) or "text", "General")


def _sum_formula(positions: list[int], row: int) -> str:
    """연속 컬럼은 범위(B2:D2), 불연속은 셀 목록(A2,C2). positions는 0부터."""
    letters = [get_column_letter(p + 1) for p in positions]
    if positions == list(range(positions[0], positions[-1] + 1)):
        return f"=SUM({letters[0]}{row}:{letters[-1]}{row})"
    return "=SUM(" + ",".join(f"{c}{row}" for c in letters) + ")"


def _write_total_column(
    ws, col: int, numeric: list[int], last: int, totals: dict, fmt: str, styled: bool,
) -> None:
    header = ws.cell(row=1, column=col, value=total_label(totals, "column"))
    header.font = _TOTAL_FONT
    if styled:
        header.fill = _HEADER_FILL
    for r in range(2, last + 1):
        cell = ws.cell(row=r, column=col, value=_sum_formula(numeric, r))
        cell.font = _TOTAL_FONT
        cell.number_format = fmt
    width = _display_width(total_label(totals, "column")) + 4
    ws.column_dimensions[get_column_letter(col)].width = float(
        min(max(width, _MIN_COLUMN_WIDTH + 4), _MAX_COLUMN_WIDTH)
    )


def _write_total_row(
    ws, columns: list[str], numeric: list[int], last: int, totals: dict,
    types: dict[str, str],
) -> None:
    row = last + 1
    label_pos = next((p for p in range(len(columns)) if p not in numeric), None)
    if label_pos is not None:
        label = ws.cell(row=row, column=label_pos + 1, value=total_label(totals, "row"))
        label.font = _TOTAL_FONT
        label.border = _TOTAL_BORDER
    targets = [(p, _total_format(columns[p], types)) for p in numeric]
    if "column" in totals:  # 모서리 셀 = 합계 열의 세로 합
        targets.append((len(columns), _total_format(columns[numeric[0]], types)))
    for pos, fmt in targets:
        letter = get_column_letter(pos + 1)
        cell = ws.cell(row=row, column=pos + 1, value=f"=SUM({letter}2:{letter}{last})")
        cell.font = _TOTAL_FONT
        cell.border = _TOTAL_BORDER
        cell.number_format = fmt


def _coerce_rows(
    columns: list[str], rows: list[list[Any]], types: dict[str, str],
) -> list[list[Any]]:
    """의미 타입 컬럼만 coerce_cell로 변환 (실패 셀은 원값, Design §3.3).

    excel-report-pivot-sources Design §3.3: "*"는 명시되지 않은 나머지 컬럼 타입.
    """
    col_types = [resolve_column_type(c, types) for c in columns]
    return [
        [v if t is None else coerce_cell(v, t) for v, t in zip(row, col_types)]
        for row in rows
    ]


def _apply_table_format(
    ws, columns: list[str], rows: list[list[Any]], types: dict[str, str],
) -> None:
    """헤더 서식·number_format·열 너비·틀 고정·자동 필터 (Plan SC-3)."""
    last_row = len(rows) + 1
    for idx, column in enumerate(columns, start=1):
        header = ws.cell(row=1, column=idx)
        header.font = _HEADER_FONT
        header.fill = _HEADER_FILL
        _apply_number_format(ws, idx, last_row, resolve_column_type(column, types))
        letter = get_column_letter(idx)
        ws.column_dimensions[letter].width = _column_width(column, rows, idx - 1)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{last_row}"


def _apply_number_format(
    ws, col_idx: int, last_row: int, semantic_type: str | None,
) -> None:
    number_format = NUMBER_FORMATS.get(semantic_type or "text", "General")
    if number_format == "General":
        return
    for (cell,) in ws.iter_rows(
        min_row=2, max_row=last_row, min_col=col_idx, max_col=col_idx
    ):
        cell.number_format = number_format


def _column_width(header: str, rows: list[list[Any]], pos: int) -> float:
    widths = [_display_width(header)]
    widths.extend(
        _display_width(row[pos]) for row in rows[:_WIDTH_SAMPLE_ROWS] if pos < len(row)
    )
    return float(min(max(max(widths) + 2, _MIN_COLUMN_WIDTH), _MAX_COLUMN_WIDTH))


def _display_width(value: Any) -> int:
    """화면 폭 근사 — 한글 등 전각 문자는 2칸, 날짜는 yyyy-mm-dd 10칸."""
    if value is None:
        return 0
    if isinstance(value, (datetime.date, datetime.datetime)):
        return 10
    return sum(
        2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        for ch in str(value)
    )
