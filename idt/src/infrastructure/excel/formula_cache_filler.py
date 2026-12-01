"""캐시값 없는 수식 셀 계산 (excel-report-pivot-sources Design §3.4, §6.1 #6, D-10).

openpyxl로 쓴 수식 셀은 계산값이 저장되지 않아 data_only 로드·pandas.read_excel에서
빈값이 된다. 읽은 범위의 셀을 FormulaGrid에 모은 뒤 domain formula_policy로 계산한다.
- 엑셀이 저장한 파일처럼 캐시값이 있으면 그 값을 쓴다(계산하지 않음).
- 수식끼리 참조하면 재귀로 계산(메모), 순환·창 밖 참조·허용 밖 수식은 None.

미리보기 리더와 첨부 파서(PandasExcelParser)가 함께 쓴다.
"""
import io
from dataclasses import dataclass
from typing import Any

import pandas as pd
from openpyxl import load_workbook

from src.domain.excel_preview.formula_policy import UNKNOWN, evaluate_formula
from src.infrastructure.logging import get_logger

logger = get_logger(__name__)

FormulaSource = str | bytes  # 파일 경로 또는 xlsx 바이트


@dataclass(frozen=True)
class PendingFormula:
    """캐시값이 없는 수식 셀 (text는 '='로 시작하는 원문)."""

    text: str


def merge_cell(cached: Any, formula_or_value: Any) -> Any:
    """data_only 값이 있으면 그것, 없고 수식이면 PendingFormula, 아니면 원값."""
    if cached is not None:
        return cached
    if isinstance(formula_or_value, str) and formula_or_value.startswith("="):
        return PendingFormula(formula_or_value)
    return None


class FormulaGrid:
    """읽은 창(1..max_row × 1..max_col)의 셀 값. 창 밖은 UNKNOWN."""

    def __init__(self, cells: dict[tuple[int, int], Any], max_row: int, max_col: int):
        self._cells = cells
        self._max_row = max_row
        self._max_col = max_col
        self._memo: dict[tuple[int, int], Any] = {}
        self._visiting: set[tuple[int, int]] = set()

    def value(self, col: int, row: int) -> Any:
        """계산된 값. 창 밖·순환·계산 불가는 UNKNOWN (수식 결과를 모름)."""
        if not (1 <= row <= self._max_row and 1 <= col <= self._max_col):
            return UNKNOWN
        raw = self._cells.get((col, row))
        if not isinstance(raw, PendingFormula):
            return raw
        key = (col, row)
        if key in self._memo:
            return self._memo[key]
        if key in self._visiting:
            return UNKNOWN
        self._visiting.add(key)
        result = evaluate_formula(raw.text, self.value)
        self._visiting.discard(key)
        self._memo[key] = UNKNOWN if result is None else result
        return self._memo[key]

    def display(self, col: int, row: int) -> Any:
        """보여 줄 값 — 계산 불가 수식은 원문 문자열."""
        raw = self._cells.get((col, row))
        value = self.value(col, row)
        if isinstance(raw, PendingFormula) and value is UNKNOWN:
            return raw.text
        return value


# ── 첨부 파서용 (Design 사용자 결정 Q3) ──────────────────────────────────────
def fill_formula_cells(
    source: FormulaSource, sheet_name: str, df: pd.DataFrame,
) -> pd.DataFrame:
    """read_excel 결과에서 NaN인 수식 셀을 계산값으로 채운다.

    1행 헤더가 df.columns와 같고 데이터 행 수가 같을 때만(셀 위치가 확실할 때만) 채운다.
    그 밖이나 실패 시 원본 df 그대로 — 파싱 흐름을 막지 않는다.
    """
    if df.empty or not df.isna().to_numpy().any():
        return df
    try:
        return _fill(source, sheet_name, df)
    except Exception as e:  # noqa: BLE001 — 보조 단계 실패는 원본 유지
        logger.warning(
            "formula cache fill skipped", sheet_name=sheet_name, exception=e,
        )
        return df


def _fill(source: FormulaSource, sheet_name: str, df: pd.DataFrame) -> pd.DataFrame:
    rows = _formula_rows(source, sheet_name)
    if rows is None or not _aligned(rows, df):
        return df
    grid = _grid_from_frame(df, rows)
    out = df.copy()
    for r_idx, row in enumerate(rows[1 : len(df) + 1]):
        for c_idx, raw in enumerate(row[: len(df.columns)]):
            is_formula = isinstance(raw, str) and raw.startswith("=")
            if is_formula and pd.isna(df.iat[r_idx, c_idx]):
                value = grid.value(c_idx + 1, r_idx + 2)
                if value is not UNKNOWN:
                    out[out.columns[c_idx]] = out[out.columns[c_idx]].astype(object)
                    out.iat[r_idx, c_idx] = value
    return out


def _formula_rows(source: FormulaSource, sheet_name: str) -> list[tuple] | None:
    target = io.BytesIO(source) if isinstance(source, bytes) else source
    wb = load_workbook(target, read_only=True, data_only=False)
    try:
        if sheet_name not in wb.sheetnames:
            return None
        return [tuple(r) for r in wb[sheet_name].iter_rows(values_only=True)]
    finally:
        wb.close()


def _aligned(rows: list[tuple], df: pd.DataFrame) -> bool:
    header = [str(v) for v in rows[0]] if rows else []
    columns = [str(c) for c in df.columns]
    data_rows = [r for r in rows[1:] if any(v is not None for v in r)]
    return header[: len(columns)] == columns and len(data_rows) == len(df)


def _grid_from_frame(df: pd.DataFrame, rows: list[tuple]) -> FormulaGrid:
    cells: dict[tuple[int, int], Any] = {}
    for c_idx, column in enumerate(df.columns):
        cells[(c_idx + 1, 1)] = column
    for r_idx, row in enumerate(rows[1 : len(df) + 1]):
        for c_idx in range(len(df.columns)):
            cached = df.iat[r_idx, c_idx]
            cached = None if pd.isna(cached) else _native(cached)
            raw = row[c_idx] if c_idx < len(row) else None
            cells[(c_idx + 1, r_idx + 2)] = merge_cell(cached, raw)
    return FormulaGrid(cells, max_row=len(rows), max_col=len(df.columns))


def _native(value: Any) -> Any:
    item = getattr(value, "item", None)
    return item() if callable(item) and not isinstance(value, pd.Timestamp) else value
