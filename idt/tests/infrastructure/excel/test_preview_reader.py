"""ExcelPreviewReader 테스트 (excel-preview Design §4.3, §8.2 #2~5).

픽스처는 테스트 내 openpyxl 생성 (바이너리 커밋 금지 — Design §8.5).
"""
import datetime
import time

import pytest
from openpyxl import Workbook

from src.domain.excel_preview.exceptions import PreviewParseFailedError
from src.infrastructure.excel.preview_reader import ExcelPreviewReader

MAX_ROWS = 100
MAX_COLS = 50


@pytest.fixture
def reader() -> ExcelPreviewReader:
    return ExcelPreviewReader()


@pytest.fixture
def multi_sheet_path(tmp_path):
    """시트 3개: 일반 / 빈 시트 / 날짜·숫자 혼합."""
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "일반"
    ws1.append(["지점", "매출", "비고"])
    ws1.append(["서울", 1200, None])
    ws1.append(["부산", 900.5, "비수기"])

    wb.create_sheet("빈시트")

    ws3 = wb.create_sheet("혼합")
    ws3.append(["날짜", "정수형실수", "불리언"])
    ws3.append([datetime.datetime(2026, 10, 1, 9, 0, 0), 1.0, True])

    path = tmp_path / "multi.xlsx"
    wb.save(path)
    return str(path)


class TestReadMultiSheet:
    def test_sheet_order_and_names(self, reader, multi_sheet_path):
        sheets = reader.read(multi_sheet_path, MAX_ROWS, MAX_COLS)
        assert [s.name for s in sheets] == ["일반", "빈시트", "혼합"]

    def test_header_and_rows_serialized(self, reader, multi_sheet_path):
        s = reader.read(multi_sheet_path, MAX_ROWS, MAX_COLS)[0]
        assert s.columns == ["지점", "매출", "비고"]
        assert s.rows == [["서울", "1200", ""], ["부산", "900.5", "비수기"]]
        assert s.total_rows == 3
        assert s.total_cols == 3
        assert s.truncated is False

    def test_empty_sheet(self, reader, multi_sheet_path):
        s = reader.read(multi_sheet_path, MAX_ROWS, MAX_COLS)[1]
        assert s.columns == []
        assert s.rows == []
        assert s.total_rows == 0
        assert s.total_cols == 0
        assert s.truncated is False

    def test_datetime_float_bool_cells(self, reader, multi_sheet_path):
        s = reader.read(multi_sheet_path, MAX_ROWS, MAX_COLS)[2]
        assert s.rows == [["2026-10-01T09:00:00", "1", "true"]]


def _write_only_xlsx(path, n_rows: int, n_cols: int) -> None:
    """write_only 저장 — 빠르지만 dimensions 메타가 기록되지 않는다."""
    from openpyxl import Workbook as WB

    wb = WB(write_only=True)
    ws = wb.create_sheet("big")
    ws.append([f"c{i}" for i in range(n_cols)])
    for r in range(n_rows):
        ws.append([r] * n_cols)  # 숫자 셀 — shared string 비대 방지
    wb.save(path)


def _inject_dimension(path, ref: str) -> None:
    """sheet1.xml에 dimension 메타 주입 — 산출 노드(pandas 일반 모드)와 동일 구조.

    dimensions 없는 파일은 openpyxl load_workbook이 전체 시트 XML을 스캔하므로
    (openpyxl 3.1 _get_size → parse_dimensions), 대용량 픽스처는 메타가 있어야
    프로덕션과 같은 성능 특성을 가진다.
    """
    import os
    import zipfile

    tmp = str(path) + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(
        tmp, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(
                    b"<sheetData>",
                    f'<dimension ref="{ref}"/><sheetData>'.encode(),
                    1,
                )
            zout.writestr(item, data)
    os.replace(tmp, path)


@pytest.fixture(scope="module")
def large_path(tmp_path_factory):
    """2만 행 × 60열, dimensions 메타 포함 (산출 노드 동일 조건). 모듈 스코프 1회."""
    path = tmp_path_factory.mktemp("large") / "large.xlsx"
    _write_only_xlsx(path, n_rows=20000, n_cols=60)
    _inject_dimension(path, "A1:BH20001")
    return str(path)


@pytest.fixture(scope="module")
def nodim_path(tmp_path_factory):
    """500행 × 60열, dimensions 메타 없음 — §3.4 폴백 케이스."""
    path = tmp_path_factory.mktemp("nodim") / "nodim.xlsx"
    _write_only_xlsx(path, n_rows=500, n_cols=60)
    return str(path)


class TestLimits:
    def test_row_and_col_limits(self, reader, large_path):
        s = reader.read(large_path, MAX_ROWS, MAX_COLS)[0]
        assert len(s.columns) == MAX_COLS
        assert len(s.rows) == MAX_ROWS
        assert all(len(r) == MAX_COLS for r in s.rows)
        assert s.total_rows == 20001  # 헤더 포함 실제 행 수 (메타)
        assert s.total_cols == 60
        assert s.truncated is True

    def test_no_dimensions_meta_falls_back_to_lower_bound(self, reader, nodim_path):
        """메타 없는 파일(write_only 산출 등): 읽은 행 수를 하한값으로 쓴다 (§3.4)."""
        s = reader.read(nodim_path, MAX_ROWS, MAX_COLS)[0]
        assert len(s.rows) == MAX_ROWS
        assert s.total_rows >= MAX_ROWS + 1  # 하한값 — 헤더 + 상한 + 중단 행
        assert s.truncated is True

    def test_read_elapsed_under_2s(self, reader, large_path):
        # Plan SC: 10MB 프리뷰 응답 2초 이내 — read_only 스트리밍이 상한에서 중단돼야 한다
        start = time.perf_counter()
        reader.read(large_path, MAX_ROWS, MAX_COLS)
        assert time.perf_counter() - start < 2.0

    def test_header_only_sheet_not_truncated(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["h1", "h2"])
        path = tmp_path / "header_only.xlsx"
        wb.save(path)

        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.columns == ["h1", "h2"]
        assert s.rows == []
        assert s.total_rows == 1
        assert s.truncated is False

    def test_rows_padded_to_header_width(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["a", "b", "c"])
        ws.append(["x"])  # 짧은 행 → 헤더 폭으로 패딩
        path = tmp_path / "ragged.xlsx"
        wb.save(path)

        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows == [["x", "", ""]]


class TestFormula:
    def test_formula_without_cache_is_evaluated(self, reader, tmp_path):
        """수식 캐시 없는 셀은 허용 수식이면 계산해 보여 준다.

        excel-report-pivot-sources Design §3.4·FR-06: 이전에는 "" 였다(data_only=True → None).
        """
        wb = Workbook()
        ws = wb.active
        ws.append(["계산"])
        ws.append(["=1+1"])  # openpyxl 직접 저장은 계산 캐시가 없다
        path = tmp_path / "formula.xlsx"
        wb.save(path)

        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows == [["2"]]


class TestCorrupt:
    def test_non_zip_bytes_raises_parse_failed(self, reader, tmp_path):
        path = tmp_path / "corrupt.xlsx"
        path.write_bytes(b"this is not a zip file")
        with pytest.raises(PreviewParseFailedError) as exc_info:
            reader.read(str(path), MAX_ROWS, MAX_COLS)
        assert exc_info.value.__cause__ is not None  # 원인 체이닝 보존


# ── excel-report-pivot-sources Design §3.4, §8.2 C5 — 수식 셀 계산 ───────────
def _inject_cached_value(path, formula_text: str, cached: str) -> None:
    """엑셀이 저장한 파일처럼 수식 셀에 캐시값(<v>)을 넣는다."""
    import re
    import shutil
    import zipfile

    tmp = str(path) + ".tmp"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet"):
                xml = data.decode("utf-8")
                xml = re.sub(
                    r"(<f>" + re.escape(formula_text) + r"</f>)(<v\s*/>|<v></v>)?",
                    r"\g<1><v>" + cached + "</v>", xml,
                )
                data = xml.encode("utf-8")
            dst.writestr(item, data)
    shutil.move(tmp, path)


class TestFormulaEvaluation:
    def test_generated_totals_shown_as_values(self, reader, tmp_path):
        from unittest.mock import MagicMock

        from src.domain.excel_export.schemas import ExcelExportRequest, ExcelSheetData
        from src.infrastructure.excel_export.styled_excel_exporter import (
            StyledExcelExporter,
        )

        sheet = ExcelSheetData(
            sheet_name="인건비",
            columns=["부서", "1월", "2월"],
            rows=[["A", 100, 200], ["B", 1000, None]],
            column_types={"부서": "text", "*": "currency"},
            totals={"row": {"label": "합계"}, "column": {"label": "누계"}},
        )
        result = StyledExcelExporter(MagicMock()).export(ExcelExportRequest(
            filename="r.xlsx", sheets=[sheet], request_id="r", user_id="u",
        ))
        path = tmp_path / "report.xlsx"
        path.write_bytes(result.excel_bytes)

        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.columns == ["부서", "1월", "2월", "누계"]
        # excel-number-format: currency 서식(#,##0) — 미리보기도 엑셀처럼 천 단위
        assert s.rows == [
            ["A", "100", "200", "300"],
            ["B", "1,000", "", "1,000"],
            ["합계", "1,100", "200", "1,300"],
        ]

    def test_unsupported_formula_shows_formula_text(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["a", "b"])
        ws.append([1, "=VLOOKUP(A2,A2:A2,1)"])
        path = tmp_path / "f.xlsx"
        wb.save(path)
        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows == [["1", "=VLOOKUP(A2,A2:A2,1)"]]

    def test_cached_value_kept(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["a", "b"])
        ws.append([1, "=VLOOKUP(A2,A2:A2,1)"])
        path = tmp_path / "cached.xlsx"
        wb.save(path)
        _inject_cached_value(path, "VLOOKUP(A2,A2:A2,1)", "42")
        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows == [["1", "42"]]

    def test_reference_beyond_preview_window_shows_formula(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["v"])
        ws.append(["=SUM(A3:A5)"])
        for v in (1, 2, 3):
            ws.append([v])
        path = tmp_path / "below.xlsx"
        wb.save(path)
        s = reader.read(str(path), 2, MAX_COLS)[0]  # 창 = 데이터 2행 (A2:A3)
        assert s.rows[0] == ["=SUM(A3:A5)"]  # A4·A5는 창 밖 → 계산 불가

    def test_forward_reference_inside_window_evaluated(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["v"])
        ws.append(["=SUM(A3:A5)"])
        for v in (1, 2, 3):
            ws.append([v])
        path = tmp_path / "below_in.xlsx"
        wb.save(path)
        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows[0] == ["6"]

    def test_formula_referencing_formula_and_cycle(self, reader, tmp_path):
        wb = Workbook()
        ws = wb.active
        ws.append(["a", "b", "c"])
        ws.append([1, "=A2*2", "=B2+A2"])
        ws.append(["=A3", 5, 6])  # 자기 참조 → 계산 불가
        path = tmp_path / "chain.xlsx"
        wb.save(path)
        s = reader.read(str(path), MAX_ROWS, MAX_COLS)[0]
        assert s.rows == [["1", "2", "3"], ["=A3", "5", "6"]]


# ── excel-number-format Design §4.4, T-9·T-10 — 셀 서식 적용 ─────────────────
def _formatted_book(path):
    wb = Workbook()
    ws = wb.active
    ws.append(["name", "amount", "rate", "share", "day", "plain"])
    ws.append(["A", 14440, 107.7046783625731, 0.105, datetime.date(2026, 7, 5), 1.5])
    ws.append(["B", 2000, 92.0, 0.2, datetime.date(2026, 7, 6), 2])
    formats = (("B", "#,##0"), ("C", "#,##0.0"), ("D", "0.0%"), ("E", "yyyy-mm-dd"))
    for col, fmt in formats:
        for row in (2, 3):
            ws[f"{col}{row}"].number_format = fmt
    ws["B4"] = "=SUM(B2:B3)"
    ws["B4"].number_format = "#,##0"
    wb.save(path)


def test_cell_number_formats_applied(reader, tmp_path):  # T-9
    path = tmp_path / "fmt.xlsx"
    _formatted_book(path)
    sheet = reader.read(str(path), max_rows=10, max_cols=10)[0]
    assert sheet.columns == ["name", "amount", "rate", "share", "day", "plain"]
    assert sheet.rows[0] == ["A", "14,440", "107.7", "10.5%", "2026-07-05", "1.5"]
    assert sheet.rows[1][1:4] == ["2,000", "92.0", "20.0%"]


def test_formula_cell_without_cache_is_formatted(reader, tmp_path):  # T-10
    path = tmp_path / "fmt.xlsx"
    _formatted_book(path)
    sheet = reader.read(str(path), max_rows=10, max_cols=10)[0]
    assert sheet.rows[2][1] == "16,440"


def test_huge_number_cell_does_not_break_preview(reader, tmp_path):  # Act-1 G-1
    wb = Workbook()
    ws = wb.active
    ws.append(["v"])
    ws.append([1e30])
    ws["A2"].number_format = "#,##0.00"
    path = tmp_path / "huge.xlsx"
    wb.save(path)
    sheet = reader.read(str(path), max_rows=10, max_cols=10)[0]  # 예외 없음
    from src.domain.excel_preview.policies import serialize_cell

    assert sheet.rows[0][0] == serialize_cell(1e30)  # 서식 대신 기존 원값 직렬화


def test_numeric_header_cell_is_formatted(reader, tmp_path):  # Act-1 G-7
    wb = Workbook()
    ws = wb.active
    ws.append([2026, "name"])
    ws["A1"].number_format = "#,##0"
    ws.append([1, "a"])
    path = tmp_path / "head.xlsx"
    wb.save(path)
    sheet = reader.read(str(path), max_rows=10, max_cols=10)[0]
    assert sheet.columns == ["2,026", "name"]
