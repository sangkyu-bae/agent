"""union op 검증 테스트 (excel-multi-source-join Design §3.3, §8.2 U1~U4).

union 은 다른 원천을 번호로 참조하므로 원천별 컬럼 목록(catalog_columns)과
현재 시트의 원천 번호(self_idx)가 있어야 검증할 수 있다.
"""
from src.domain.excel_generator.multi_source_policy import (
    MAX_UNION_SOURCES,
    parse_raw_index,
    union_columns,
)
from src.domain.excel_generator.policies import validate_plan
from src.domain.excel_generator.schemas import SheetPlanItem
from src.domain.excel_generator.spec_policies import ALLOWED_OPS, validate_ops

CATALOG = [
    ["구분", "월", "금액"],
    ["구분", "월", "금액"],
    ["구분", "월", "금액", "비고"],
    ["코드", "등급"],
]


def _union(**kw) -> dict:
    return {"op": "union", "sources": ["raw:1", "raw:2"], **kw}


def _validate(ops, idx=0, catalog=CATALOG):
    return validate_ops(ops, list(catalog[idx]), catalog_columns=catalog, self_idx=idx)


class TestParseRawIndex:
    def test_moved_parser_still_reexported(self):
        from src.domain.excel_generator import policies

        assert policies.parse_raw_index is parse_raw_index
        assert parse_raw_index("raw:3") == 3
        assert parse_raw_index("raw:x") is None
        assert parse_raw_index("llm") is None


class TestUnionColumns:
    def test_ordered_union_first_source_first(self):
        assert union_columns([["a", "b"], ["b", "c"], ["d", "a"]]) == ["a", "b", "c", "d"]

    def test_names_compared_after_strip(self):
        assert union_columns([["a "], [" a", "b"]]) == ["a", "b"]


class TestValidateUnion:
    def test_union_is_allowed_op(self):
        assert "union" in ALLOWED_OPS

    def test_valid_union_result_columns_are_union(self):
        violations, cols = _validate([_union()])
        assert violations == []
        assert cols == ["구분", "월", "금액", "비고"]

    def test_label_column_prepended(self):
        violations, cols = _validate(
            [_union(label_column="출처", labels=["1월", "2월", "3월"])]
        )
        assert violations == []
        assert cols == ["출처", "구분", "월", "금액", "비고"]

    def test_union_then_existing_ops(self):
        ops = [
            _union(label_column="출처"),
            {"op": "groupby", "by": ["출처"], "agg": [{"col": "금액", "fn": "sum"}]},
        ]
        violations, cols = _validate(ops)
        assert violations == []
        assert cols == ["출처", "금액_sum"]

    def test_union_must_be_first(self):  # U4
        ops = [{"op": "top", "n": 3}, _union()]
        violations, _ = _validate(ops)
        assert any("첫 연산" in v for v in violations)

    def test_label_column_conflict(self):
        violations, _ = _validate([_union(label_column="금액")])
        assert any("label_column" in v for v in violations)

    def test_labels_length_mismatch(self):  # U3
        violations, _ = _validate([_union(label_column="출처", labels=["1월"])])
        assert any("labels" in v for v in violations)

    def test_labels_without_label_column(self):
        violations, _ = _validate([_union(labels=["a", "b", "c"])])
        assert any("label_column" in v for v in violations)

    def test_sources_required(self):
        violations, _ = _validate([{"op": "union"}])
        assert any("sources" in v for v in violations)

    def test_sources_bad_format_and_range(self):
        violations, _ = _validate([{"op": "union", "sources": ["llm", "raw:9"]}])
        assert any("'llm'" in v for v in violations)
        assert any("raw:9" in v for v in violations)

    def test_self_and_duplicate_sources(self):
        violations, _ = _validate([{"op": "union", "sources": ["raw:0", "raw:1", "raw:1"]}])
        assert any("자기 자신" in v for v in violations)
        assert any("중복" in v for v in violations)

    def test_too_many_sources(self):
        catalog = [["a"]] * (MAX_UNION_SOURCES + 2)
        sources = [f"raw:{i}" for i in range(1, MAX_UNION_SOURCES + 2)]
        violations, _ = validate_ops(
            [{"op": "union", "sources": sources}], ["a"],
            catalog_columns=catalog, self_idx=0,
        )
        assert any(str(MAX_UNION_SOURCES) in v for v in violations)

    def test_without_catalog_is_violation(self):
        violations, _ = validate_ops([_union()], ["구분", "월", "금액"])
        assert any("카탈로그" in v for v in violations)


class TestValidatePlanPassesCatalog:
    def test_plan_with_union_is_valid(self):
        item = SheetPlanItem(source="raw:0", sheet_name="합본", ops=[_union()])
        assert validate_plan([item], len(CATALOG), CATALOG) == []

    def test_plan_union_column_types_use_union_columns(self):
        item = SheetPlanItem(
            source="raw:0", sheet_name="합본", ops=[_union()],
            column_types={"비고": "text"},
        )
        assert validate_plan([item], len(CATALOG), CATALOG) == []

    def test_existing_ops_unchanged(self):  # U15
        item = SheetPlanItem(
            source="raw:3", sheet_name="s", ops=[{"op": "top", "n": 1}],
        )
        assert validate_plan([item], len(CATALOG), CATALOG) == []
