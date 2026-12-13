"""join op 검증 테스트 (excel-multi-source-join Design §3.4, §8.2 U9).

검증기가 계산한 결과 컬럼(겹치는 이름은 _2 접미사)은 실행기 결과와 같아야 한다.
"""
from src.domain.excel_generator.multi_source_policy import (
    MAX_JOIN_KEYS,
    join_result_columns,
)
from src.domain.excel_generator.policies import validate_plan
from src.domain.excel_generator.schemas import SheetPlanItem
from src.domain.excel_generator.spec_policies import ALLOWED_OPS, validate_ops

CATALOG = [
    ["코드", "월", "금액"],          # 0 거래
    ["코드", "등급", "금액"],        # 1 기준 (금액 겹침)
    ["번호", "등급"],                # 2 키 이름 다름
]


def _join(**kw) -> dict:
    return {"op": "join", "source": "raw:1", "on": ["코드"], **kw}


def _validate(ops, idx=0, columns=None):
    cols = list(CATALOG[idx]) if columns is None else columns
    return validate_ops(ops, cols, catalog_columns=CATALOG, self_idx=idx)


class TestJoinResultColumns:
    def test_no_conflict(self):
        assert join_result_columns(["a", "b"], ["c"]) == ["a", "b", "c"]

    def test_conflict_gets_suffix(self):
        assert join_result_columns(["a", "b"], ["b"]) == ["a", "b", "b_2"]

    def test_suffix_skips_existing(self):
        assert join_result_columns(["b", "b_2"], ["b"]) == ["b", "b_2", "b_3"]


class TestValidateJoin:
    def test_join_is_allowed_op(self):
        assert "join" in ALLOWED_OPS

    def test_default_brings_all_non_key_columns(self):
        violations, cols = _validate([_join()])
        assert violations == []
        assert cols == ["코드", "월", "금액", "등급", "금액_2"]

    def test_columns_limits_brought_columns(self):
        violations, cols = _validate([_join(columns=["등급"])])
        assert violations == []
        assert cols == ["코드", "월", "금액", "등급"]

    def test_left_on_right_on(self):
        op = {"op": "join", "source": "raw:2", "left_on": ["코드"], "right_on": ["번호"]}
        violations, cols = _validate([op])
        assert violations == []
        assert cols == ["코드", "월", "금액", "등급"]

    def test_join_can_follow_other_ops(self):
        ops = [{"op": "filter", "col": "금액", "cmp": ">", "value": 0}, _join(columns=["등급"])]
        violations, _ = _validate(ops)
        assert violations == []

    def test_then_groupby_on_brought_column(self):
        ops = [
            _join(columns=["등급"]),
            {"op": "groupby", "by": ["등급"], "agg": [{"col": "금액", "fn": "sum"}]},
        ]
        violations, cols = _validate(ops)
        assert violations == []
        assert cols == ["등급", "금액_sum"]

    def test_missing_left_key(self):
        violations, _ = _validate([{"op": "join", "source": "raw:1", "on": ["없음"]}])
        assert any("없음" in v for v in violations)

    def test_missing_right_key(self):
        op = {"op": "join", "source": "raw:2", "on": ["코드"]}
        violations, _ = _validate([op])
        assert any("오른쪽" in v and "코드" in v for v in violations)

    def test_on_and_left_on_together(self):
        violations, _ = _validate([_join(left_on=["코드"], right_on=["코드"])])
        assert any("on" in v for v in violations)

    def test_key_lists_length_mismatch(self):
        op = {"op": "join", "source": "raw:1", "left_on": ["코드", "월"], "right_on": ["코드"]}
        violations, _ = _validate([op])
        assert any("길이" in v for v in violations)

    def test_too_many_keys(self):
        keys = ["코드"] * (MAX_JOIN_KEYS + 1)
        violations, _ = _validate([_join(on=keys)])
        assert any(str(MAX_JOIN_KEYS) in v for v in violations)

    def test_keys_required(self):
        violations, _ = _validate([{"op": "join", "source": "raw:1"}])
        assert any("on" in v for v in violations)

    def test_bad_how(self):
        violations, _ = _validate([_join(how="outer")])
        assert any("how" in v for v in violations)

    def test_columns_must_exist_and_not_be_key(self):
        violations, _ = _validate([_join(columns=["없음", "코드"])])
        assert any("없음" in v for v in violations)
        assert any("키" in v for v in violations)

    def test_bad_source_and_self(self):
        violations, _ = _validate([_join(source="raw:0")])
        assert any("자기 자신" in v for v in violations)
        violations, _ = _validate([_join(source="raw:7")])
        assert any("raw:7" in v for v in violations)

    def test_without_catalog_is_violation(self):
        violations, _ = validate_ops([_join()], list(CATALOG[0]))
        assert any("카탈로그" in v for v in violations)

    def test_after_pivot_wildcard_left_keys_not_checked(self):
        violations, _ = _validate([_join(on=["코드"])], columns=["코드", "*"])
        assert violations == []


class TestValidatePlanWithJoin:
    def test_plan_with_join_column_types(self):
        item = SheetPlanItem(
            source="raw:0", sheet_name="연결", ops=[_join(columns=["등급"])],
            column_types={"등급": "text"},
        )
        assert validate_plan([item], len(CATALOG), CATALOG) == []
