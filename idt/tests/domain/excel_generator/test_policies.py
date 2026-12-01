"""excel_generator 도메인 정책 테스트 (excel-generator-node Design §3.2)."""
from src.domain.excel_generator.policies import (
    MAX_LLM_STRUCTURED_ROWS,
    MAX_SHEETS,
    parse_raw_index,
    validate_plan,
)
from src.domain.excel_generator.schemas import SheetPlanItem


def _llm_item(rows=None, columns=None, name="정리"):
    return SheetPlanItem(
        source="llm", sheet_name=name,
        columns=columns if columns is not None else ["a"],
        rows=rows if rows is not None else [["v"]],
    )


class TestParseRawIndex:
    def test_valid(self):
        assert parse_raw_index("raw:0") == 0
        assert parse_raw_index("raw:12") == 12

    def test_non_raw_returns_none(self):
        assert parse_raw_index("llm") is None
        assert parse_raw_index("raw:abc") is None
        assert parse_raw_index("") is None


class TestValidatePlan:
    def test_empty_plan_is_violation(self):
        assert validate_plan([], catalog_size=0) != []

    def test_valid_raw_and_llm_mix(self):
        items = [SheetPlanItem(source="raw:0", sheet_name="원본"), _llm_item()]
        assert validate_plan(items, catalog_size=1) == []

    def test_raw_index_out_of_range(self):
        items = [SheetPlanItem(source="raw:3", sheet_name="원본")]
        violations = validate_plan(items, catalog_size=1)
        assert any("raw" in v for v in violations)

    def test_unknown_source(self):
        items = [SheetPlanItem(source="magic", sheet_name="x")]
        assert validate_plan(items, catalog_size=0) != []

    def test_llm_item_without_columns_is_violation(self):
        items = [SheetPlanItem(source="llm", sheet_name="x")]
        assert validate_plan(items, catalog_size=0) != []

    def test_sheet_count_over_max_is_violation(self):
        items = [_llm_item(name=f"s{i}") for i in range(MAX_SHEETS + 1)]
        violations = validate_plan(items, catalog_size=0)
        assert any("시트 수" in v for v in violations)

    def test_llm_rows_over_cap_is_not_violation(self):
        # 행 상한 초과는 위반이 아니라 절단 대상 (Design §6.1 #4)
        items = [_llm_item(rows=[["v"]] * (MAX_LLM_STRUCTURED_ROWS + 50))]
        assert validate_plan(items, catalog_size=0) == []


class TestValidatePlanSpecs:
    """excel-generator-spec-ops Design §3.5 — ops·column_types 검증 위임."""

    CATALOG = [["지점", "잔액"]]

    def test_raw_ops_valid(self):
        items = [SheetPlanItem(
            source="raw:0", sheet_name="합계",
            ops=[{"op": "groupby", "by": ["지점"],
                  "agg": [{"col": "잔액", "fn": "sum", "as": "합계"}]}],
            column_types={"합계": "currency"},
        )]
        assert validate_plan(items, 1, catalog_columns=self.CATALOG) == []

    def test_raw_ops_unknown_column_mentions_sheet(self):
        items = [SheetPlanItem(
            source="raw:0", sheet_name="상위",
            ops=[{"op": "sort", "by": [{"col": "없음"}]}],
        )]
        violations = validate_plan(items, 1, catalog_columns=self.CATALOG)
        assert any("상위" in v and "없음" in v for v in violations)

    def test_column_types_checked_against_ops_result(self):
        # groupby 이후 '잔액'은 사라지고 '합계'만 남는다
        items = [SheetPlanItem(
            source="raw:0", sheet_name="합계",
            ops=[{"op": "groupby", "by": ["지점"],
                  "agg": [{"col": "잔액", "fn": "sum", "as": "합계"}]}],
            column_types={"잔액": "currency"},
        )]
        assert validate_plan(items, 1, catalog_columns=self.CATALOG) != []

    def test_raw_column_types_without_ops(self):
        items = [SheetPlanItem(
            source="raw:0", sheet_name="원본", column_types={"잔액": "money"},
        )]
        assert validate_plan(items, 1, catalog_columns=self.CATALOG) != []

    def test_llm_sheet_with_ops_is_violation(self):  # D9
        items = [SheetPlanItem(
            source="llm", sheet_name="정리", columns=["a"], rows=[["v"]],
            ops=[{"op": "top", "n": 1}],
        )]
        violations = validate_plan(items, 0, catalog_columns=[])
        assert any("ops" in v for v in violations)

    def test_llm_column_types_checked_against_columns(self):
        ok = [SheetPlanItem(
            source="llm", sheet_name="정리", columns=["a"], rows=[["1"]],
            column_types={"a": "integer"},
        )]
        bad = [SheetPlanItem(
            source="llm", sheet_name="정리", columns=["a"], rows=[["1"]],
            column_types={"b": "integer"},
        )]
        assert validate_plan(ok, 0, catalog_columns=[]) == []
        assert validate_plan(bad, 0, catalog_columns=[]) != []

    def test_specs_without_catalog_columns_is_violation(self):
        items = [SheetPlanItem(
            source="raw:0", sheet_name="상위", ops=[{"op": "top", "n": 1}],
        )]
        assert validate_plan(items, 1) != []

    def test_legacy_plan_without_catalog_columns_unchanged(self):  # D15
        items = [SheetPlanItem(source="raw:0", sheet_name="원본"), _llm_item()]
        assert validate_plan(items, 1) == []

    def test_out_of_range_raw_with_ops_reports_index_only(self):
        items = [SheetPlanItem(
            source="raw:5", sheet_name="x", ops=[{"op": "top", "n": 1}],
        )]
        violations = validate_plan(items, 1, catalog_columns=self.CATALOG)
        assert len(violations) == 1 and "raw" in violations[0]


# ── excel-report-pivot-sources Design §3.5 — pivot 뒤 column_types ────────────
def test_plan_column_types_after_pivot_pass_static_check():
    from src.domain.excel_generator.policies import validate_plan
    from src.domain.excel_generator.schemas import SheetPlanItem

    item = SheetPlanItem(
        source="raw:0", sheet_name="월별",
        ops=[{"op": "pivot", "index": ["부서"], "columns": "기간", "values": "금액"}],
        column_types={"부서": "text", "2026-01": "currency"},
    )
    assert validate_plan([item], 1, [["부서", "기간", "금액"]]) == []


def test_plan_pivot_static_error_reported_with_sheet():
    from src.domain.excel_generator.policies import validate_plan
    from src.domain.excel_generator.schemas import SheetPlanItem

    item = SheetPlanItem(
        source="raw:0", sheet_name="월별",
        ops=[{"op": "pivot", "index": ["부서"], "columns": "부서", "values": "금액"}],
    )
    violations = validate_plan([item], 1, [["부서", "기간", "금액"]])
    assert violations and violations[0].startswith("시트 '월별'")


def test_plan_totals_validated_for_raw_and_llm():
    from src.domain.excel_generator.policies import validate_plan
    from src.domain.excel_generator.schemas import SheetPlanItem

    good_llm = SheetPlanItem(
        source="llm", sheet_name="표", columns=["a", "b"], rows=[["x", 1]],
        totals={"row": {"label": "합계"}},
    )
    bad_raw = SheetPlanItem(source="raw:0", sheet_name="원본", totals={"rows": {}})
    assert validate_plan([good_llm], 1, [["a"]]) == []
    violations = validate_plan([bad_raw], 1, [["a"]])
    assert violations and violations[0].startswith("시트 '원본'")
