"""StyledExcelExporter 테스트 (excel-generator-spec-ops Design §3.3, §8.4).

핵심 검증:
- column_types 없는 요청은 PandasExcelExporter와 같은 값·구성, 서식 없음 (Plan SC-4)
- column_types 시트는 값 변환 + number_format + 틀 고정·자동 필터·헤더 서식 (Plan SC-3)
- 서식 실패는 값만 기록하고 warning (Design §6.1 #7)
"""
import datetime
import io
from unittest.mock import MagicMock

from openpyxl import load_workbook
from src.domain.excel_export.schemas import ExcelExportRequest, ExcelSheetData
from src.infrastructure.excel.preview_reader import ExcelPreviewReader
from src.infrastructure.excel_export import styled_excel_exporter
from src.infrastructure.excel_export.pandas_excel_exporter import PandasExcelExporter
from src.infrastructure.excel_export.styled_excel_exporter import StyledExcelExporter


def _request(*sheets: ExcelSheetData) -> ExcelExportRequest:
    return ExcelExportRequest(
        filename="out.xlsx", sheets=list(sheets), request_id="req-1", user_id="u",
    )


def _typed_sheet() -> ExcelSheetData:
    return ExcelSheetData(
        sheet_name="연체",
        columns=["고객명", "잔액", "비율", "기준일", "메모"],
        rows=[
            ["가나다라마바사아자차카타파하 주식회사", "1,234원", "12.5%", "2026.11.19", "N/A"],
            ["b", 500, 0.3, "2026-01-02", "x"],
        ],
        column_types={
            "잔액": "currency", "비율": "percent", "기준일": "date", "메모": "number",
        },
    )


def _workbook(exporter: StyledExcelExporter, request: ExcelExportRequest):
    result = exporter.export(request)
    return result, load_workbook(io.BytesIO(result.excel_bytes))


def _values(ws) -> list[tuple]:
    return list(ws.iter_rows(values_only=True))


class TestWithoutColumnTypes:
    def test_same_values_as_pandas_exporter(self):  # X1
        sheets = [
            ExcelSheetData(sheet_name="A", columns=["n", "v"], rows=[["x", 1], ["y", None]]),
            ExcelSheetData(sheet_name="B", columns=["k"], rows=[["1,234"]]),
        ]
        _, styled = _workbook(StyledExcelExporter(MagicMock()), _request(*sheets))
        plain = load_workbook(io.BytesIO(PandasExcelExporter().export(_request(*sheets)).excel_bytes))
        assert styled.sheetnames == plain.sheetnames
        for name in styled.sheetnames:
            assert _values(styled[name]) == _values(plain[name])
            assert styled[name].freeze_panes is None
            assert styled[name].auto_filter.ref is None

    def test_result_metadata(self):
        result, _ = _workbook(
            StyledExcelExporter(MagicMock()),
            _request(ExcelSheetData(columns=["a"], rows=[[1]])),
        )
        assert result.sheet_count == 1
        assert result.size_bytes == len(result.excel_bytes)
        assert result.exporter_used == "styled+openpyxl"


class TestWithColumnTypes:
    def test_currency_converted_and_formatted(self):  # X2
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        ws = wb["연체"]
        assert ws["B2"].value == 1234
        assert ws["B3"].value == 500
        assert ws["B2"].number_format == "#,##0"

    def test_percent_and_date(self):  # X3
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        ws = wb["연체"]
        assert ws["C2"].value == 0.125
        assert ws["C2"].number_format == "0.0%"
        assert ws["D2"].value == datetime.datetime(2026, 11, 19)
        assert ws["D2"].number_format == "yyyy-mm-dd"

    def test_unconvertible_kept_as_original(self):
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        assert wb["연체"]["E2"].value == "N/A"

    def test_table_format(self):  # X4
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        ws = wb["연체"]
        assert ws.freeze_panes == "A2"
        assert ws.auto_filter.ref == "A1:E3"
        assert ws["A1"].font.bold is True

    def test_column_width(self):  # X5
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        ws = wb["연체"]
        long_width = ws.column_dimensions["A"].width
        short_width = ws.column_dimensions["C"].width
        assert long_width > short_width
        assert long_width <= 50

    def test_only_typed_sheet_formatted(self):
        plain = ExcelSheetData(sheet_name="plain", columns=["a"], rows=[["1,234"]])
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet(), plain))
        assert wb["plain"].freeze_panes is None
        assert wb["plain"]["A2"].value == "1,234"


class TestFailures:
    def test_format_failure_keeps_values_and_warns(self, monkeypatch):  # X6
        def _boom(*args, **kwargs):
            raise ValueError("format boom")

        monkeypatch.setattr(styled_excel_exporter, "_apply_table_format", _boom)
        logger = MagicMock()
        _, wb = _workbook(StyledExcelExporter(logger), _request(_typed_sheet()))
        assert wb["연체"]["B2"].value == 1234  # 값 변환은 유지
        assert wb["연체"].freeze_panes is None
        logger.warning.assert_called_once()
        assert logger.warning.call_args.kwargs["request_id"] == "req-1"
        assert isinstance(logger.warning.call_args.kwargs["exception"], ValueError)


class TestPreviewCompatibility:
    def test_preview_reader_reads_styled_file(self, tmp_path):  # X7
        result = StyledExcelExporter(MagicMock()).export(_request(_typed_sheet()))
        path = tmp_path / "out.xlsx"
        path.write_bytes(result.excel_bytes)
        sheets = ExcelPreviewReader().read(str(path), max_rows=10, max_cols=10)
        assert sheets[0].columns == ["고객명", "잔액", "비율", "기준일", "메모"]
        # excel-number-format: currency 서식(#,##0)을 미리보기도 적용
        assert sheets[0].rows[0][1] == "1,234"
        assert sheets[0].rows[0][2] == "12.5%"
        assert sheets[0].rows[0][3].startswith("2026-11-19")


# ── excel-report-pivot-sources Design §3.3·§3.4, §8.2 C3·C4 — totals ─────────
def _report_sheet(totals=None, column_types=None) -> ExcelSheetData:
    return ExcelSheetData(
        sheet_name="인건비",
        columns=["부서", "2026-01", "2026-02", "2026-03"],
        rows=[["A팀", 100, 200, None], ["B팀", "1,000", 20, 30], ["C팀", 5, 5, 5]],
        column_types=column_types if column_types is not None
        else {"부서": "text", "*": "currency"},
        totals=totals,
    )


class TestTotals:
    def test_row_and_column_formulas(self):  # C3
        exporter = StyledExcelExporter(MagicMock())
        sheet = _report_sheet({"row": {"label": "합계"}, "column": {"label": "분기합계"}})
        _, wb = _workbook(exporter, _request(sheet))
        ws = wb["인건비"]
        assert ws["E1"].value == "분기합계"
        assert [ws[f"E{r}"].value for r in (2, 3, 4)] == [
            "=SUM(B2:D2)", "=SUM(B3:D3)", "=SUM(B4:D4)",
        ]
        assert [c.value for c in ws[5]] == [
            "합계", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)", "=SUM(E2:E4)",
        ]
        assert ws["B3"].value == 1000  # currency 변환은 그대로

    def test_totals_format_and_filter_range(self):
        exporter = StyledExcelExporter(MagicMock())
        _, wb = _workbook(exporter, _request(_report_sheet({"row": {}, "column": {}})))
        ws = wb["인건비"]
        assert ws["A5"].value == "합계"
        assert ws["B5"].font.bold and ws["E5"].font.bold and ws["E1"].font.bold
        assert ws["B5"].number_format == "#,##0"
        assert ws["E2"].number_format == "#,##0"
        assert ws.auto_filter.ref == "A1:D4"  # 합계 행·열 제외

    def test_noncontiguous_numeric_columns(self):
        exporter = StyledExcelExporter(MagicMock())
        sheet = ExcelSheetData(
            sheet_name="s", columns=["a", "이름", "b"], rows=[[1, "x", 2], [3, "y", 4]],
            totals={"column": {}},
        )
        _, wb = _workbook(exporter, _request(sheet))
        assert wb["s"]["D2"].value == "=SUM(A2,C2)"

    def test_row_only_without_label_column(self):
        exporter = StyledExcelExporter(MagicMock())
        sheet = ExcelSheetData(
            sheet_name="s", columns=["a", "b"], rows=[[1, 2]], totals={"row": {}},
        )
        _, wb = _workbook(exporter, _request(sheet))
        assert [c.value for c in wb["s"][3]] == ["=SUM(A2:A2)", "=SUM(B2:B2)"]

    def test_no_numeric_columns_skips_with_warning(self):
        logger = MagicMock()
        sheet = ExcelSheetData(
            sheet_name="s", columns=["a"], rows=[["x"]], totals={"row": {}},
        )
        _, wb = _workbook(StyledExcelExporter(logger), _request(sheet))
        assert wb["s"].max_row == 2
        assert logger.warning.call_args.args[0] == "StyledExcelExporter totals skipped"

    def test_no_rows_skips(self):
        sheet = ExcelSheetData(sheet_name="s", columns=["a"], rows=[], totals={"row": {}})
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(sheet))
        assert wb["s"].max_row == 1

    def test_without_totals_unchanged(self):  # C4
        exporter = StyledExcelExporter(MagicMock())
        _, with_none = _workbook(exporter, _request(_report_sheet(None)))
        assert with_none["인건비"].max_row == 4
        assert with_none["인건비"].max_column == 4

    def test_wildcard_column_types_formats_unlisted_columns(self):
        exporter = StyledExcelExporter(MagicMock())
        _, wb = _workbook(exporter, _request(_report_sheet(None)))
        ws = wb["인건비"]
        assert ws["C2"].number_format == "#,##0"
        assert ws["A2"].number_format == "General"


# ── excel-number-format Design §4.2, T-6·T-7 — 자릿수 표기 ──────────────────
class TestDecimalColumnTypes:
    def _sheet(self):
        return ExcelSheetData(
            sheet_name="rate",
            columns=["branch", "rate", "amount"],
            rows=[["A", 107.7046783625731, "1,234"], ["B", "92.85", 20]],
            column_types={"branch": "text", "rate": "number:1", "amount": "currency:0"},
            totals={"row": {"label": "sum"}},
        )

    def test_format_value_and_totals(self):  # T-6
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(self._sheet()))
        ws = wb["rate"]
        assert ws["B2"].number_format == "#,##0.0"
        assert ws["B2"].value == 107.7046783625731  # 값은 반올림하지 않는다
        assert ws["B3"].value == 92.85  # coerce_cell(number) 적용
        assert ws["C2"].value == 1234 and ws["C2"].number_format == "#,##0"
        assert ws["A4"].value == "sum"
        assert ws["B4"].value == "=SUM(B2:B3)"
        assert ws["B4"].number_format == "#,##0.0"

    def test_plain_types_unchanged(self):  # T-7
        _, wb = _workbook(StyledExcelExporter(MagicMock()), _request(_typed_sheet()))
        ws = wb["연체"]
        assert ws["B2"].number_format == "#,##0"
        assert ws["C2"].number_format == "0.0%"
        assert ws["D2"].number_format == "yyyy-mm-dd"
        assert ws["E2"].number_format == "#,##0.00"
