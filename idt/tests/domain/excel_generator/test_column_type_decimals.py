"""컬럼 의미 타입 자릿수 표기 (excel-number-format Design §3.1, §4.1, T-1~T-5).

`number:1`은 서식만 `#,##0.0`이고 값 변환·합계 대상 판정은 `number`와 같다.
"""
import pytest
from src.domain.excel_generator.spec_policies import (
    NUMBER_FORMATS,
    base_column_type,
    number_format_for,
    parse_column_type,
    resolve_total_columns,
    validate_column_types,
)


class TestParseColumnType:  # T-1·T-2
    @pytest.mark.parametrize(
        "spec, expected",
        [
            ("number", ("number", None)),
            ("text", ("text", None)),
            ("number:0", ("number", 0)),
            ("number:6", ("number", 6)),
            ("currency:2", ("currency", 2)),
            ("percent:1", ("percent", 1)),
        ],
    )
    def test_valid(self, spec, expected):
        assert parse_column_type(spec) == expected

    @pytest.mark.parametrize(
        "spec",
        [
            "integer:1", "date:2", "text:0", "number:7", "number:-1", "number:a",
            "number:", ":1", "1", "", "foo", "number:1:2", None, 3, ["number"],
        ],
    )
    def test_invalid(self, spec):
        assert parse_column_type(spec) is None


class TestValidateColumnTypes:  # T-3
    def test_decimal_spec_passes(self):
        types = {"달성률": "number:1", "*": "currency:0"}
        assert validate_column_types(types, ["달성률"]) == []

    def test_invalid_decimal_spec_reports(self):
        errors = validate_column_types({"x": "integer:1"}, ["x"])
        assert len(errors) == 1
        assert "integer:1" in errors[0] and "0~6" in errors[0]


class TestNumberFormatFor:  # T-4
    @pytest.mark.parametrize(
        "spec, fmt",
        [
            ("number", "#,##0.00"),
            ("number:0", "#,##0"),
            ("number:1", "#,##0.0"),
            ("number:3", "#,##0.000"),
            ("currency", "#,##0"),
            ("currency:2", "#,##0.00"),
            ("percent", "0.0%"),
            ("percent:0", "0%"),
            ("percent:2", "0.00%"),
            ("integer", "#,##0"),
            ("date", "yyyy-mm-dd"),
            ("text", "General"),
        ],
    )
    def test_formats(self, spec, fmt):
        assert number_format_for("c", {"c": spec}) == fmt

    def test_plain_types_unchanged_from_table(self):  # 무회귀
        for base, fmt in NUMBER_FORMATS.items():
            assert number_format_for("c", {"c": base}) == fmt

    def test_wildcard_and_missing(self):
        types = {"*": "currency:0", "이름": "text"}
        assert number_format_for("2026-01", types) == "#,##0"
        assert number_format_for("이름", types) == "General"
        assert number_format_for("x", None) == "General"
        assert number_format_for("x", {"x": "bogus"}) == "General"


class TestBaseColumnType:
    def test_base(self):
        types = {"달성률": "number:1", "*": "currency:0", "bad": "integer:1"}
        assert base_column_type("달성률", types) == "number"
        assert base_column_type("2026-01", types) == "currency"
        assert base_column_type("bad", types) is None
        assert base_column_type("x", None) is None


class TestTotalsWithDecimals:  # T-5
    def test_decimal_numeric_types_summed_percent_not(self):
        cols = ["지점", "달성률", "금액", "비율"]
        rows = [["A", 101.5, 10, 0.1]]
        types = {
            "지점": "text", "달성률": "number:1",
            "금액": "currency:0", "비율": "percent:1",
        }
        assert resolve_total_columns(cols, rows, types) == [1, 2]

    def test_invalid_spec_is_not_summed(self):
        assert resolve_total_columns(["x"], [[1]], {"x": "integer:1"}) == []


@pytest.mark.parametrize("spec", ["number:²", "number:¹", "percent:٣"])
def test_non_ascii_digits_rejected_without_error(spec):  # Analysis G-2
    assert parse_column_type(spec) is None
    assert validate_column_types({"x": spec}, ["x"])  # 오류 문구로 재시도 경로
