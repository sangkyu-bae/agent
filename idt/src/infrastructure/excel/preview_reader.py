"""openpyxl 기반 .xlsx 프리뷰 리더 (excel-preview Design §4.3).

read_only + data_only 스트리밍 — 상위 max_rows행에서 중단해 대용량 파일에서도
빠르다 (Plan RISK: 대용량 파싱). total_rows/total_cols는 ws.max_row/max_column
메타 사용, 메타가 None인 비정형 파일만 읽은 행 수를 하한값으로 쓴다 (Design §3.4).

excel-report-pivot-sources Design §3.4·FR-06: 캐시값 없는 수식 셀(openpyxl 산출)은
값 모드·수식 모드 워크북을 나란히 읽어 창 안 셀로 계산하고, 계산 불가면 수식 원문을
보여 준다. 엑셀이 저장한 캐시값은 그대로 쓴다.
"""
from openpyxl import load_workbook

from src.domain.excel_preview.exceptions import PreviewParseFailedError
from src.domain.excel_preview.number_format_policy import format_for_display
from src.domain.excel_preview.policies import serialize_cell
from src.domain.excel_preview.value_objects import ExcelSheetData
from src.infrastructure.excel.formula_cache_filler import FormulaGrid, merge_cell


class ExcelPreviewReader:
    """동기 리더 — 호출자(유스케이스)가 asyncio.to_thread로 감싼다 (FR-07)."""

    def read(
        self, file_path: str, max_rows: int, max_cols: int
    ) -> list[ExcelSheetData]:
        try:
            wb = load_workbook(file_path, read_only=True, data_only=True)
            wb_formula = load_workbook(file_path, read_only=True, data_only=False)
        except Exception as e:
            raise PreviewParseFailedError(f"워크북을 열 수 없습니다: {e}") from e
        try:
            return [
                _read_sheet(ws, ws_f, max_rows, max_cols)
                for ws, ws_f in zip(wb.worksheets, wb_formula.worksheets)
            ]
        except Exception as e:
            raise PreviewParseFailedError(f"시트를 읽을 수 없습니다: {e}") from e
        finally:
            wb.close()
            wb_formula.close()


class _SheetScan:
    """시트 1회 스트리밍 결과 — _read_sheet와 _stream_rows 사이 운반용."""

    __slots__ = (
        "header", "rows", "seen_rows", "max_raw_width", "hit_limit", "formats",
    )

    def __init__(self) -> None:
        self.header: list | None = None  # 직렬화 전 원값 (수식 계산 후 직렬화)
        self.rows: list[list] = []
        self.seen_rows = 0      # 실제로 만난 행 수 (헤더 포함)
        self.max_raw_width = 0  # 실제로 만난 최대 열 수 (메타 없음 폴백용)
        self.hit_limit = False
        # excel-number-format §4.4: (열, 행) → General 이 아닌 셀 서식 (1부터)
        self.formats: dict[tuple[int, int], str] = {}


def _stream_rows(
    ws, ws_f, max_col_arg: int | None, max_rows: int, max_cols: int,
) -> _SheetScan:
    """상한까지 행을 스트리밍한다. 상한 도달 시 즉시 중단 (Plan RISK).

    값 모드(ws)와 수식 모드(ws_f)를 같은 순서로 읽어 셀마다 캐시값 또는
    PendingFormula를 남긴다 — 계산·직렬화는 창을 다 읽은 뒤(_resolve_cells).
    """
    scan = _SheetScan()
    pairs = zip(
        # excel-number-format §4.4: 값 모드만 셀 객체로 읽어 서식을 함께 모은다
        ws.iter_rows(max_col=max_col_arg, values_only=False),
        ws_f.iter_rows(max_col=max_col_arg, values_only=True),
    )
    for row_cells, raw_f in pairs:
        raw = [getattr(c, "value", None) for c in row_cells]
        scan.max_raw_width = max(scan.max_raw_width, len(raw))
        _collect_formats(scan, row_cells[:max_cols])
        cells = [
            merge_cell(v, raw_f[i] if i < len(raw_f) else None)
            for i, v in enumerate(raw[:max_cols])
        ]
        scan.seen_rows += 1
        if scan.header is None:
            scan.header = cells
            continue
        if len(scan.rows) >= max_rows:
            scan.hit_limit = True
            break
        scan.rows.append(cells)
    return scan


def _collect_formats(scan: _SheetScan, row_cells) -> None:
    """이번 행(scan.seen_rows + 1번째)의 General 이 아닌 셀 서식을 기록한다."""
    row = scan.seen_rows + 1
    for col, cell in enumerate(row_cells, start=1):
        fmt = getattr(cell, "number_format", None)
        if fmt and fmt != "General":
            scan.formats[(col, row)] = fmt


def _display_text(value, fmt: str | None) -> str:
    """셀 서식이 해석되면 엑셀 표시 모양, 아니면 기존 원값 직렬화 (§3.2, E-2)."""
    text = format_for_display(value, fmt) if fmt else None
    return text if text is not None else serialize_cell(value)


def _resolve_cells(
    header: list, rows: list[list], formats: dict[tuple[int, int], str] | None = None,
) -> tuple[list[str], list[list[str]]]:
    """창 안 셀로 수식을 계산하고 직렬화한다 (창 밖 참조는 계산 불가 → 원문)."""
    formats = formats or {}
    grid_rows = [header] + rows
    width = max(len(r) for r in grid_rows)
    cells = {
        (c + 1, r + 1): value
        for r, row in enumerate(grid_rows)
        for c, value in enumerate(row)
    }
    grid = FormulaGrid(cells, max_row=len(grid_rows), max_col=width)
    serialized = [
        [
            _display_text(grid.display(c + 1, r + 1), formats.get((c + 1, r + 1)))
            for c in range(len(row))
        ]
        for r, row in enumerate(grid_rows)
    ]
    return serialized[0], serialized[1:]


def _read_sheet(ws, ws_f, max_rows: int, max_cols: int) -> ExcelSheetData:
    # 메타는 iter 전에 캡처 — dimensions 없는 파일(write_only 산출 등)은
    # 읽는 만큼 max_row가 갱신되는 lazy 값이라 iter 후엔 신뢰 불가 (Design §3.4)
    meta_rows = ws.max_row
    meta_cols = ws.max_column
    # max_col을 그대로 주면 openpyxl이 모든 행을 상한 폭까지 None 패딩한다
    # → 실제 폭(메타)과 상한의 min으로 요청하고, 메타 None이면 수동 슬라이스
    max_col_arg = min(max_cols, meta_cols) if meta_cols else None

    scan = _stream_rows(ws, ws_f, max_col_arg, max_rows, max_cols)
    header = scan.header
    rows = scan.rows
    seen_rows, max_raw_width, hit_limit = (
        scan.seen_rows, scan.max_raw_width, scan.hit_limit
    )

    if header is None:  # 빈 시트 (FR-04)
        return ExcelSheetData(
            name=ws.title, columns=[], rows=[],
            total_rows=0, total_cols=0, truncated=False,
        )

    header, rows = _pad_to_grid(*_resolve_cells(header, rows, scan.formats))
    total_rows = _resolve_total_rows(meta_rows, seen_rows, hit_limit)
    total_cols = meta_cols if meta_cols is not None else max_raw_width
    truncated = (
        hit_limit or total_rows - 1 > len(rows) or total_cols > max_cols
    )
    return ExcelSheetData(
        name=ws.title, columns=header, rows=rows,
        total_rows=total_rows, total_cols=total_cols, truncated=truncated,
    )


def _resolve_total_rows(
    meta_rows: int | None, seen_rows: int, hit_limit: bool
) -> int:
    """전체 행 수 산출 (Design §3.4).

    상한 전에 끝까지 읽었다면 seen_rows가 정확하다. 상한에서 중단했다면 메타를
    쓰되, 메타가 없거나 읽은 수보다 작으면(신뢰 불가) 읽은 수를 하한값으로 쓴다.
    """
    if not hit_limit:
        return seen_rows
    if meta_rows is not None and meta_rows >= seen_rows:
        return meta_rows
    return seen_rows


def _pad_to_grid(
    header: list[str], rows: list[list[str]]
) -> tuple[list[str], list[list[str]]]:
    """헤더·행을 동일 폭으로 패딩한다 — 그리드 렌더 일관성 (Design §3.1)."""
    width = max([len(header)] + [len(r) for r in rows])
    pad = lambda r: r + [""] * (width - len(r))  # noqa: E731
    return pad(header), [pad(r) for r in rows]
