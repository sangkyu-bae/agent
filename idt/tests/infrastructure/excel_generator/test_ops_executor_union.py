"""union 실행 테스트 (excel-multi-source-join Design §3.3, §8.2 U1~U3).

run_ops 는 다른 원천을 lookup(번호 → (컬럼, 행, 라벨))으로 조회한다.
기존 apply_ops 는 lookup 없이 그대로 동작한다(U15).
"""
import pytest

from src.infrastructure.excel_generator.ops_executor import (
    OpsOutcome,
    apply_ops,
    run_ops,
)

SOURCES = {
    0: (["구분", "월", "금액"], [["A", "1월", 10], ["B", "1월", 20]], "1월.xlsx / Sheet1"),
    1: (["구분", "월", "금액"], [["A", "2월", 30]], "2월.xlsx / Sheet1"),
    2: (["구분", "금액", "비고"], [["C", 40, "신규"]], "3월.xlsx / Sheet1"),
}


def _lookup(idx: int):
    return SOURCES[idx]


def _run(ops, idx=0):
    columns, rows, label = SOURCES[idx]
    return run_ops(columns, rows, ops, lookup=_lookup, source_label=label)


class TestUnion:
    def test_rows_appended_in_source_order(self):  # U1
        out = _run([{"op": "union", "sources": ["raw:1"]}])
        assert isinstance(out, OpsOutcome)
        assert out.columns == ["구분", "월", "금액"]
        assert out.rows == [["A", "1월", 10], ["B", "1월", 20], ["A", "2월", 30]]
        assert len(out.rows) == len(SOURCES[0][1]) + len(SOURCES[1][1])
        assert out.truncated is False
        assert out.notes == ()

    def test_columns_union_missing_is_none(self):  # U2
        out = _run([{"op": "union", "sources": ["raw:1", "raw:2"]}])
        assert out.columns == ["구분", "월", "금액", "비고"]
        assert out.rows[-1] == ["C", None, 40, "신규"]
        assert out.rows[0] == ["A", "1월", 10, None]

    def test_label_column_default_labels(self):
        out = _run([{"op": "union", "sources": ["raw:1"], "label_column": "출처"}])
        assert out.columns == ["출처", "구분", "월", "금액"]
        assert [r[0] for r in out.rows] == [
            "1월.xlsx / Sheet1", "1월.xlsx / Sheet1", "2월.xlsx / Sheet1",
        ]

    def test_label_column_given_labels(self):  # U3
        out = _run([{
            "op": "union", "sources": ["raw:1"],
            "label_column": "출처", "labels": ["1월", "2월"],
        }])
        assert [r[0] for r in out.rows] == ["1월", "1월", "2월"]

    def test_union_then_groupby_matches_manual_sum(self):
        out = _run([
            {"op": "union", "sources": ["raw:1", "raw:2"]},
            {"op": "groupby", "by": ["구분"], "agg": [{"col": "금액", "fn": "sum"}]},
        ])
        totals = dict((r[0], r[1]) for r in out.rows)
        assert totals == {"A": 40, "B": 20, "C": 40}

    def test_values_kept_as_source(self):
        out = _run([{"op": "union", "sources": ["raw:2"]}])
        assert out.rows[-1][2] == 40 and isinstance(out.rows[-1][2], int)

    def test_union_without_lookup_raises(self):
        columns, rows, _ = SOURCES[0]
        with pytest.raises(ValueError, match="union"):
            run_ops(columns, rows, [{"op": "union", "sources": ["raw:1"]}])


class TestApplyOpsCompat:
    def test_apply_ops_returns_tuple(self):  # U15
        columns, rows, _ = SOURCES[0]
        result = apply_ops(columns, rows, [{"op": "top", "n": 1}])
        assert result == (["구분", "월", "금액"], [["A", "1월", 10]], False)
