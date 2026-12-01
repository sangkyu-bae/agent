"""엑셀 시트 명세 정책 테스트 (excel-generator-spec-ops Design §3.2~§3.5, §8.2).

ops 검증은 연산 순서대로 컬럼 집합을 추적한다 — select로 빠진 컬럼은 이후 참조 불가,
groupby 결과 컬럼은 이후 참조 가능. 셀 변환은 실패 시 원값을 돌려준다.
"""
import datetime

import pytest

from src.domain.excel_generator.spec_policies import (
    MAX_OPS_PER_SHEET,
    NUMBER_FORMATS,
    SEMANTIC_TYPES,
    agg_output_name,
    clean_numeric_text,
    coerce_cell,
    parse_date_text,
    validate_column_types,
    validate_ops,
)

COLS = ["고객명", "지점", "잔액", "연체일수"]


class TestValidateOpsBasics:
    def test_valid_chain_returns_no_violation(self):
        ops = [
            {"op": "filter", "col": "연체일수", "cmp": ">", "value": 0},
            {"op": "sort", "by": [{"col": "연체일수", "desc": True}]},
            {"op": "top", "n": 20},
            {"op": "select", "columns": ["고객명", "잔액"]},
        ]
        violations, result = validate_ops(ops, COLS)
        assert violations == []
        assert result == ["고객명", "잔액"]

    def test_unknown_op_is_violation(self):  # D1
        violations, _ = validate_ops([{"op": "eval", "expr": "1"}], COLS)
        assert any("eval" in v for v in violations)

    def test_non_dict_op_is_violation(self):
        violations, _ = validate_ops(["filter"], COLS)
        assert violations

    def test_ops_not_list_is_violation(self):
        violations, _ = validate_ops({"op": "top", "n": 1}, COLS)
        assert violations

    def test_too_many_ops_is_violation(self):  # D8
        ops = [{"op": "top", "n": 5}] * (MAX_OPS_PER_SHEET + 1)
        violations, _ = validate_ops(ops, COLS)
        assert any(str(MAX_OPS_PER_SHEET) in v for v in violations)


class TestValidateOpsColumns:
    def test_filter_unknown_column(self):  # D2
        violations, _ = validate_ops(
            [{"op": "filter", "col": "없는컬럼", "cmp": "==", "value": 1}], COLS
        )
        assert any("없는컬럼" in v for v in violations)

    def test_sort_on_column_removed_by_select(self):  # D3
        ops = [
            {"op": "select", "columns": ["고객명"]},
            {"op": "sort", "by": [{"col": "잔액"}]},
        ]
        violations, _ = validate_ops(ops, COLS)
        assert any("잔액" in v for v in violations)

    def test_select_unknown_column(self):
        violations, _ = validate_ops([{"op": "select", "columns": ["x"]}], COLS)
        assert violations

    def test_select_empty_columns(self):
        violations, _ = validate_ops([{"op": "select", "columns": []}], COLS)
        assert violations

    def test_sort_on_groupby_alias(self):  # D4
        ops = [
            {"op": "groupby", "by": ["지점"],
             "agg": [{"col": "잔액", "fn": "sum", "as": "잔액 합계"}]},
            {"op": "sort", "by": [{"col": "잔액 합계", "desc": True}]},
        ]
        violations, result = validate_ops(ops, COLS)
        assert violations == []
        assert result == ["지점", "잔액 합계"]

    def test_groupby_default_name(self):  # D5
        ops = [
            {"op": "groupby", "by": ["지점"], "agg": [{"col": "잔액", "fn": "sum"}]},
            {"op": "select", "columns": ["잔액_sum"]},
        ]
        violations, result = validate_ops(ops, COLS)
        assert violations == []
        assert result == ["잔액_sum"]

    def test_groupby_removes_non_key_columns(self):
        ops = [
            {"op": "groupby", "by": ["지점"], "agg": [{"col": "잔액", "fn": "sum"}]},
            {"op": "filter", "col": "고객명", "cmp": "==", "value": "a"},
        ]
        violations, _ = validate_ops(ops, COLS)
        assert any("고객명" in v for v in violations)


class TestValidateOpsFields:
    def test_top_invalid_n(self):  # D6
        for n in (0, -1, "5", None, True):
            violations, _ = validate_ops([{"op": "top", "n": n}], COLS)
            assert violations, n

    def test_in_requires_list_value(self):  # D7
        violations, _ = validate_ops(
            [{"op": "filter", "col": "지점", "cmp": "in", "value": "강남"}], COLS
        )
        assert violations

    def test_contains_requires_str_value(self):
        violations, _ = validate_ops(
            [{"op": "filter", "col": "지점", "cmp": "contains", "value": 1}], COLS
        )
        assert violations

    def test_unknown_cmp(self):
        violations, _ = validate_ops(
            [{"op": "filter", "col": "잔액", "cmp": "~=", "value": 1}], COLS
        )
        assert violations

    def test_sort_requires_entries(self):
        violations, _ = validate_ops([{"op": "sort", "by": []}], COLS)
        assert violations

    def test_unknown_agg_fn(self):
        violations, _ = validate_ops(
            [{"op": "groupby", "by": ["지점"], "agg": [{"col": "잔액", "fn": "median"}]}],
            COLS,
        )
        assert any("median" in v for v in violations)

    def test_groupby_requires_by_and_agg(self):
        assert validate_ops([{"op": "groupby", "by": [], "agg": [
            {"col": "잔액", "fn": "sum"}]}], COLS)[0]
        assert validate_ops([{"op": "groupby", "by": ["지점"], "agg": []}], COLS)[0]

    def test_groupby_duplicate_output_names(self):
        ops = [{"op": "groupby", "by": ["지점"], "agg": [
            {"col": "잔액", "fn": "sum", "as": "x"},
            {"col": "연체일수", "fn": "sum", "as": "x"},
        ]}]
        violations, _ = validate_ops(ops, COLS)
        assert violations


class TestAggOutputName:
    def test_alias_wins(self):
        assert agg_output_name({"col": "잔액", "fn": "sum", "as": "합계"}) == "합계"

    def test_default(self):
        assert agg_output_name({"col": "잔액", "fn": "mean"}) == "잔액_mean"

    def test_blank_alias_falls_back(self):
        assert agg_output_name({"col": "잔액", "fn": "sum", "as": " "}) == "잔액_sum"


class TestValidateColumnTypes:  # D10
    def test_valid(self):
        assert validate_column_types({"잔액": "currency", "연체일수": "integer"}, COLS) == []

    def test_unknown_type(self):
        violations = validate_column_types({"잔액": "money"}, COLS)
        assert any("money" in v for v in violations)

    def test_unknown_column(self):
        violations = validate_column_types({"없음": "text"}, COLS)
        assert any("없음" in v for v in violations)

    def test_not_dict(self):
        assert validate_column_types(["잔액"], COLS)

    def test_formats_cover_all_types(self):
        assert set(NUMBER_FORMATS) == set(SEMANTIC_TYPES)


class TestCleanNumericText:
    def test_variants(self):
        assert clean_numeric_text("1,234") == 1234.0
        assert clean_numeric_text(" ₩1,234 ") == 1234.0
        assert clean_numeric_text("1,234원") == 1234.0
        assert clean_numeric_text("$-5.5") == -5.5
        assert clean_numeric_text(12) == 12.0
        assert clean_numeric_text(1.5) == 1.5

    def test_failures(self):
        assert clean_numeric_text("N/A") is None
        assert clean_numeric_text("") is None
        assert clean_numeric_text(None) is None
        assert clean_numeric_text("(1,234)") is None
        assert clean_numeric_text(True) is None


class TestParseDateText:
    def test_variants(self):
        expected = datetime.datetime(2026, 11, 19)
        assert parse_date_text("2026-11-19") == expected
        assert parse_date_text("2026.11.19") == expected
        assert parse_date_text("2026/11/19") == expected
        assert parse_date_text("2026-11-19T10:30:00") == datetime.datetime(2026, 11, 19, 10, 30)

    def test_objects(self):
        assert parse_date_text(datetime.date(2026, 1, 2)) == datetime.datetime(2026, 1, 2)
        dt = datetime.datetime(2026, 1, 2, 3, 4)
        assert parse_date_text(dt) == dt

    def test_failures(self):
        assert parse_date_text("어제") is None
        assert parse_date_text("2026-13-01") is None
        assert parse_date_text(20261119) is None


class TestCoerceCell:
    def test_currency_and_integer(self):  # D11
        assert coerce_cell("1,234원", "currency") == 1234
        assert coerce_cell("₩-5", "integer") == -5
        assert isinstance(coerce_cell("1,234", "integer"), int)

    def test_integer_keeps_fraction(self):
        assert coerce_cell("1.5", "integer") == 1.5

    def test_number(self):
        assert coerce_cell("1,234.5", "number") == 1234.5

    def test_percent(self):  # D12
        assert coerce_cell("12.5%", "percent") == 0.125
        assert coerce_cell(0.3, "percent") == 0.3
        assert coerce_cell("0.3", "percent") == 0.3

    def test_date(self):  # D13
        assert coerce_cell("2026.11.19", "date") == datetime.datetime(2026, 11, 19)

    def test_failure_keeps_original(self):  # D14
        assert coerce_cell("N/A", "number") == "N/A"
        assert coerce_cell("어제", "date") == "어제"

    def test_text_unchanged(self):
        assert coerce_cell(123, "text") == 123
        assert coerce_cell("0012", "text") == "0012"

    def test_empty_becomes_none(self):
        assert coerce_cell("", "number") is None
        assert coerce_cell("  ", "date") is None
        assert coerce_cell(None, "currency") is None

    def test_unknown_type_unchanged(self):
        assert coerce_cell("1,234", "money") == "1,234"


class TestAct1Validation:
    """Check M-2·M-3·M-4 (analysis §3)."""

    def test_sort_desc_must_be_bool(self):  # M-2
        violations, _ = validate_ops(
            [{"op": "sort", "by": [{"col": "잔액", "desc": "false"}]}], COLS
        )
        assert any("desc" in v for v in violations)

    def test_sort_desc_optional(self):
        violations, _ = validate_ops([{"op": "sort", "by": [{"col": "잔액"}]}], COLS)
        assert violations == []

    def test_compare_requires_value(self):  # M-3
        for op in (
            {"op": "filter", "col": "잔액", "cmp": ">"},
            {"op": "filter", "col": "잔액", "cmp": "==", "value": None},
            {"op": "filter", "col": "잔액", "cmp": "!=", "value": None},
        ):
            violations, _ = validate_ops([op], COLS)
            assert any("value" in v for v in violations), op

    def test_select_duplicate_columns(self):  # M-4
        violations, _ = validate_ops(
            [{"op": "select", "columns": ["잔액", "잔액"]}], COLS
        )
        assert any("중복" in v for v in violations)


class TestPercentText:
    """claude-agent-e2e-fixes Design §4.3 (D8·D9): 퍼센트 문자열은 비율로 읽는다."""

    def test_percent_suffix_is_ratio(self):  # D8
        assert clean_numeric_text("8.9%") == pytest.approx(0.089)
        assert clean_numeric_text("-5%") == pytest.approx(-0.05)
        assert clean_numeric_text(" 1,234.5% ") == pytest.approx(12.345)

    def test_bare_percent_is_none(self):
        assert clean_numeric_text("%") is None
        assert clean_numeric_text("abc%") is None

    def test_coerce_percent_unchanged(self):  # D9
        assert coerce_cell("12.5%", "percent") == pytest.approx(0.125)
        assert coerce_cell(0.3, "percent") == 0.3


# ── excel-report-pivot-sources Design §3.1~§3.5, §8.2 U2·U4~U6 ───────────────
from src.domain.excel_generator.spec_policies import (  # noqa: E402
    MAX_PIVOT_COLUMNS,
    PIVOT_WILDCARD,
    pivot_label,
    sort_pivot_labels,
)

LONG = ["부서", "기간", "계정", "금액"]


class TestValidateDerive:
    def test_valid_derive_adds_column(self):
        ops = [{"op": "derive", "as": "합", "expr": ["금액", "*", 2]}]
        violations, result = validate_ops(ops, LONG)
        assert violations == []
        assert result == LONG + ["합"]

    def test_derived_column_referable_later(self):
        ops = [
            {"op": "derive", "as": "합", "expr": ["금액", "+", 1]},
            {"op": "sort", "by": [{"col": "합", "desc": True}]},
        ]
        assert validate_ops(ops, LONG)[0] == []

    def test_as_missing_or_blank(self):
        for op in ({"op": "derive", "expr": ["금액"]},
                   {"op": "derive", "as": "  ", "expr": ["금액"]}):
            violations, _ = validate_ops([op], LONG)
            assert any("derive.as" in v for v in violations)

    def test_as_duplicate_is_violation(self):
        violations, _ = validate_ops(
            [{"op": "derive", "as": "금액", "expr": ["금액", "*", 2]}], LONG
        )
        assert any("중복" in v for v in violations)

    def test_expr_errors_propagate(self):
        violations, _ = validate_ops(
            [{"op": "derive", "as": "x", "expr": ["없는컬럼", "+", "+"]}], LONG
        )
        assert violations


class TestValidatePivot:  # U4
    def _pivot(self, **kw):
        op = {"op": "pivot", "index": ["부서", "기간"], "columns": "계정", "values": "금액"}
        op.update(kw)
        return op

    def test_valid_pivot_result_has_wildcard(self):
        violations, result = validate_ops([self._pivot()], LONG)
        assert violations == []
        assert result == ["부서", "기간", PIVOT_WILDCARD]

    @pytest.mark.parametrize(
        "kw, needle",
        [
            ({"index": []}, "pivot.index"),
            ({"index": ["없음"]}, "없음"),
            ({"columns": ["계정"]}, "pivot.columns"),
            ({"columns": "부서"}, "index"),
            ({"values": "부서"}, "pivot.values"),
            ({"values": "계정"}, "pivot.values"),
            ({"fn": "median"}, "median"),
            ({"order": "random"}, "order"),
        ],
    )
    def test_invalid_pivot(self, kw, needle):
        violations, _ = validate_ops([self._pivot(**kw)], LONG)
        assert any(needle in v for v in violations), violations

    def test_count_fn_and_source_order_allowed(self):
        violations, _ = validate_ops([self._pivot(fn="count", order="source")], LONG)
        assert violations == []


class TestWildcardTracking:  # U5 — Design §3.5
    def test_ops_after_pivot_skip_missing_check(self):
        ops = [
            {"op": "pivot", "index": ["부서", "기간"], "columns": "계정", "values": "금액"},
            {"op": "derive", "as": "인건비", "expr": ["급여", "+", "퇴직급여"]},
            {"op": "pivot", "index": ["부서"], "columns": "기간", "values": "인건비"},
            {"op": "sort", "by": [{"col": "2026-01", "desc": True}]},
        ]
        violations, result = validate_ops(ops, LONG)
        assert violations == []
        assert result == ["부서", PIVOT_WILDCARD]

    def test_format_errors_still_checked_after_pivot(self):
        ops = [
            {"op": "pivot", "index": ["부서"], "columns": "계정", "values": "금액"},
            {"op": "top", "n": 0},
        ]
        violations, _ = validate_ops(ops, LONG)
        assert any("top.n" in v for v in violations)

    def test_select_resumes_normal_tracking(self):
        ops = [
            {"op": "pivot", "index": ["부서"], "columns": "계정", "values": "금액"},
            {"op": "select", "columns": ["부서", "급여"]},
            {"op": "sort", "by": [{"col": "경비"}]},
        ]
        violations, result = validate_ops(ops, LONG)
        assert any("경비" in v for v in violations)

    def test_column_types_skip_missing_with_wildcard(self):
        assert validate_column_types({"2026-01": "currency"}, ["부서", PIVOT_WILDCARD]) == []


class TestPivotLabels:  # U6 — 자연 정렬 (사용자 결정 Q4)
    def test_korean_months_natural(self):
        labels = ["10월", "2월", "1월", "12월", "11월", "3월"]
        assert sort_pivot_labels(labels, "natural") == ["1월", "2월", "3월", "10월", "11월", "12월"]

    def test_year_month_strings(self):
        labels = ["2026-10", "2026-02", "2026-01"]
        assert sort_pivot_labels(labels, "natural") == ["2026-01", "2026-02", "2026-10"]

    def test_dates_chronological(self):
        labels = [datetime.date(2026, 3, 1), datetime.date(2025, 12, 1), datetime.date(2026, 1, 1)]
        assert sort_pivot_labels(labels, "natural") == [
            datetime.date(2025, 12, 1), datetime.date(2026, 1, 1), datetime.date(2026, 3, 1)
        ]

    def test_quarters(self):
        assert sort_pivot_labels(["Q3", "Q1", "Q4", "Q2"], "natural") == ["Q1", "Q2", "Q3", "Q4"]

    def test_numbers(self):
        assert sort_pivot_labels([10, 2, 1], "natural") == [1, 2, 10]

    def test_mixed_text_numbers_and_none_last(self):
        result = sort_pivot_labels([None, "b", "a2", "a10"], "natural")
        assert result == ["a2", "a10", "b", None]

    def test_source_order_keeps_input(self):
        labels = ["10월", "1월", "2월"]
        assert sort_pivot_labels(labels, "source") == labels

    def test_pivot_label_formats(self):
        assert pivot_label(None) == "(빈값)"
        assert pivot_label(datetime.datetime(2026, 1, 1)) == "2026-01-01"
        assert pivot_label(datetime.datetime(2026, 1, 1, 9, 30)) == "2026-01-01T09:30:00"
        assert pivot_label(datetime.date(2026, 1, 1)) == "2026-01-01"
        assert pivot_label(3.0) == "3"
        assert pivot_label(3.5) == "3.5"
        assert pivot_label("1월") == "1월"

    def test_max_pivot_columns_constant(self):
        assert MAX_PIVOT_COLUMNS == 100


# ── excel-report-pivot-sources Design §3.3·§3.4, §8.2 U9 — totals ─────────────
from src.domain.excel_generator.spec_policies import (  # noqa: E402
    DEFAULT_TOTAL_LABEL,
    resolve_column_type,
    resolve_total_columns,
    total_label,
    validate_totals,
)


class TestValidateTotals:
    def test_valid_shapes(self):
        assert validate_totals({"row": {}}) == []
        assert validate_totals({"column": {"label": "연간합계"}}) == []
        assert validate_totals({"row": {"label": "합계"}, "column": {}}) == []

    @pytest.mark.parametrize(
        "totals, needle",
        [
            ([], "객체"),
            ({}, "row 또는 column"),
            ({"rows": {}}, "rows"),
            ({"row": "합계"}, "row"),
            ({"row": {"label": ""}}, "label"),
            ({"row": {"label": "x" * 31}}, "30"),
            ({"column": {"label": 3}}, "label"),
        ],
    )
    def test_invalid(self, totals, needle):
        errors = validate_totals(totals)
        assert any(needle in e for e in errors), errors

    def test_labels(self):
        assert total_label({"row": {}}, "row") == DEFAULT_TOTAL_LABEL
        assert total_label({"column": {"label": " 연간합계 "}}, "column") == "연간합계"


class TestColumnTypesWildcard:  # Design §3.3
    def test_wildcard_key_accepted(self):
        assert validate_column_types({"부서": "text", "*": "currency"}, ["부서", "1월"]) == []

    def test_wildcard_type_still_checked(self):
        errors = validate_column_types({"*": "money"}, ["부서"])
        assert any("money" in e for e in errors)

    def test_resolve_explicit_then_wildcard(self):
        types = {"부서": "text", "*": "currency"}
        assert resolve_column_type("부서", types) == "text"
        assert resolve_column_type("1월", types) == "currency"
        assert resolve_column_type("1월", {"부서": "text"}) is None
        assert resolve_column_type("1월", None) is None


class TestResolveTotalColumns:  # U9
    COLS = ["부서", "1월", "2월", "비율", "메모"]
    ROWS = [["A", 1, 2.5, 0.1, "x"], ["B", None, 3, 0.2, 5]]

    def test_by_column_types_percent_excluded(self):
        types = {"부서": "text", "비율": "percent", "메모": "text", "*": "currency"}
        assert resolve_total_columns(self.COLS, self.ROWS, types) == [1, 2]

    def test_untyped_numeric_inference(self):
        # 메모는 문자열 섞임 → 제외, 비율은 무타입 숫자 → 포함
        assert resolve_total_columns(self.COLS, self.ROWS, None) == [1, 2, 3]

    def test_bool_and_all_blank_not_numeric(self):
        cols = ["a", "b", "c"]
        rows = [[True, None, "1,000"], [False, None, "2,000"]]
        assert resolve_total_columns(cols, rows, None) == []

    def test_typed_text_overrides_numeric_values(self):
        assert resolve_total_columns(["코드", "값"], [[1, 2]], {"코드": "text"}) == [1]
