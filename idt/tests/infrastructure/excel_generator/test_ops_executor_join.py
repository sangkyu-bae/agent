"""join 실행 테스트 (excel-multi-source-join Design §3.4~§3.7, §8.2 U5~U10).

pandas merge 와 같은 값을 내되, 키는 정규화해서 비교하고(“001”=1),
결과 행이 상한을 넘을 입력은 실행 전에 거부한다.
"""
import pandas as pd
import pytest

from src.infrastructure.excel_generator.ops_executor import run_ops

LEFT = (
    ["코드", "월", "금액"],
    [["1", "1월", 100], ["2", "1월", 200], ["3", "2월", 300], ["1", "2월", 50]],
    "거래.xlsx / Sheet1",
)
SOURCES = {
    0: LEFT,
    1: (["코드", "등급", "금액"], [[1, "A", 9], [2, "B", 8]], "기준.xlsx / Sheet1"),
    2: (["번호", "등급"], [["001", "A"], [" 2 ", "B"]], "번호.xlsx / Sheet1"),
    3: (["코드", "등급"], [[1, "A"], [1, "A2"], [1, "A3"], [2, "B"]], "중복.xlsx / Sheet1"),
    4: (["코드", "등급"], [["x", "Z"]], "무관.xlsx / Sheet1"),
}


def _run(ops, idx=0, ratio=2):
    cols, rows, label = SOURCES[idx]
    return run_ops(
        cols, rows, ops, lookup=SOURCES.__getitem__, source_label=label,
        join_max_row_ratio=ratio,
    )


class TestJoinBasics:
    def test_left_join_matches_pandas(self):  # U5
        out = _run([{"op": "join", "source": "raw:1", "on": ["코드"], "columns": ["등급"]}])
        left = pd.DataFrame(LEFT[1], columns=LEFT[0])
        right = pd.DataFrame([["1", "A"], ["2", "B"]], columns=["코드", "등급"])
        expected = left.merge(right, on="코드", how="left")
        expected = expected.astype(object).where(expected.notna(), None)
        assert out.columns == list(expected.columns)
        assert out.rows == expected.values.tolist()

    def test_name_conflict_suffix(self):  # U9
        out = _run([{"op": "join", "source": "raw:1", "on": ["코드"]}])
        assert out.columns == ["코드", "월", "금액", "등급", "금액_2"]
        assert out.rows[0] == ["1", "1월", 100, "A", 9]

    def test_left_keeps_unmatched_with_none_and_note(self):
        out = _run([{"op": "join", "source": "raw:1", "on": ["코드"], "columns": ["등급"]}])
        assert out.rows[2] == ["3", "2월", 300, None]
        assert len(out.notes) == 1
        assert "4행 중 1행" in out.notes[0]
        assert "기준.xlsx / Sheet1" in out.notes[0]

    def test_inner_drops_unmatched_with_note(self):
        out = _run([{
            "op": "join", "source": "raw:1", "on": ["코드"],
            "how": "inner", "columns": ["등급"],
        }])
        assert [r[0] for r in out.rows] == ["1", "2", "1"]
        assert any("1행이 빠졌습니다" in n for n in out.notes)

    def test_all_matched_no_note(self):
        cols, rows, label = LEFT
        out = run_ops(
            cols, rows[:2],
            [{"op": "join", "source": "raw:1", "on": ["코드"], "columns": ["등급"]}],
            lookup=SOURCES.__getitem__, source_label=label,
        )
        assert out.notes == ()


class TestJoinKeys:
    def test_normalized_keys_and_left_on_right_on(self):  # U6
        out = _run([{"op": "join", "source": "raw:2", "left_on": ["코드"], "right_on": ["번호"]}])
        assert [r[-1] for r in out.rows] == ["A", "B", None, "A"]

    def test_empty_key_never_matches(self):  # U7
        cols, _, label = LEFT
        rows = [[None, "1월", 1], ["", "1월", 2]]
        right = {1: (["코드", "등급"], [[None, "N"], ["", "E"]], "r")}
        out = run_ops(
            cols, rows, [{"op": "join", "source": "raw:1", "on": ["코드"]}],
            lookup=right.__getitem__, source_label=label,
        )
        assert [r[-1] for r in out.rows] == [None, None]

    def test_zero_matches_warns(self):
        out = _run([{"op": "join", "source": "raw:4", "on": ["코드"]}])
        assert any("연결된 행이 없습니다" in n for n in out.notes)

    def test_composite_key(self):
        right = {1: (["코드", "월", "목표"], [["1", "1월", 10], ["1", "2월", 20]], "r")}
        cols, rows, label = LEFT
        out = run_ops(
            cols, rows, [{"op": "join", "source": "raw:1", "on": ["코드", "월"]}],
            lookup=right.__getitem__, source_label=label,
        )
        assert [r[-1] for r in out.rows] == [10, None, None, 20]


class TestJoinLimit:
    def test_duplicate_keys_over_limit_rejected(self):  # U8
        # 왼쪽 4행 × 2 = 8 상한, 키 "1"이 3배로 불어나 3+1+1+3 = 8 → 통과
        out = _run([{"op": "join", "source": "raw:3", "on": ["코드"]}])
        assert len(out.rows) == 8
        with pytest.raises(ValueError) as exc:
            _run([{"op": "join", "source": "raw:3", "on": ["코드"]}], ratio=1)
        message = str(exc.value)
        assert "8행" in message and "상한 5행" in message
        assert "'1' 3건" in message

    def test_limit_checked_before_building_rows(self, monkeypatch):
        from src.infrastructure.excel_generator import ops_executor

        def _boom(*a, **k):
            raise AssertionError("상한 초과인데 행을 만들었습니다")

        monkeypatch.setattr(ops_executor, "_join_rows", _boom)
        with pytest.raises(ValueError):
            _run([{"op": "join", "source": "raw:3", "on": ["코드"]}], ratio=1)


class TestJoinChain:
    def test_join_then_groupby_matches_pandas(self):  # U10
        out = _run([
            {"op": "join", "source": "raw:1", "on": ["코드"], "columns": ["등급"]},
            {"op": "filter", "col": "등급", "cmp": "!=", "value": "Z"},
            {"op": "groupby", "by": ["등급"], "agg": [{"col": "금액", "fn": "sum"}]},
        ])
        totals = {r[0]: r[1] for r in out.rows}
        assert totals["A"] == 150 and totals["B"] == 200

    def test_join_without_lookup_raises(self):
        cols, rows, _ = LEFT
        with pytest.raises(ValueError, match="join"):
            run_ops(cols, rows, [{"op": "join", "source": "raw:1", "on": ["코드"]}])


class TestRejection:
    """excel-join-reject-surface §3.1: 상한 초과는 계획 실수와 구분되는 전용 예외."""

    def test_join_limit_raises_op_rejected(self):  # T1
        from src.infrastructure.excel_generator.ops_executor import OpRejectedError

        with pytest.raises(OpRejectedError) as exc:
            _run([{"op": "join", "source": "raw:3", "on": ["코드"]}], ratio=1)
        err = exc.value
        # 재요청용 원문은 그대로 — LLM 이 고칠 방법까지 읽는다
        assert "원천 raw:3의 키 ['코드']가 중복됩니다" in str(err)
        assert "키를 더 지정하거나" in str(err)
        # 답변용 사유 — 지시문 없음
        assert err.ref == "raw:3"
        assert "8행" in err.reason and "상한 5행" in err.reason
        assert "raw:3" in err.reason and "'1' 3건" in err.reason
        assert "키를 더 지정" not in err.reason
        # attachment-force-once 분석 G-1: 답변이 해결 방법을 지어내지 않도록 사유가 말한다.
        assert "요청으로 늘릴 수 없습니다" in err.reason
        assert "raw:3에서 같은 키가 한 행만 남도록" in err.reason

    def test_pivot_column_limit_raises_op_rejected(self):  # T2
        from src.domain.excel_generator.spec_policies import MAX_PIVOT_COLUMNS
        from src.infrastructure.excel_generator.ops_executor import OpRejectedError

        n = MAX_PIVOT_COLUMNS + 1
        rows = [["a", f"c{i}", 1] for i in range(n)]
        with pytest.raises(OpRejectedError) as exc:
            run_ops(
                ["부서", "계정", "금액"], rows,
                [{
                    "op": "pivot", "index": ["부서"],
                    "columns": "계정", "values": "금액",
                }],
            )
        assert str(exc.value).startswith("pivot 펼친 열이 상한(")
        assert f"{n}개" in exc.value.reason and exc.value.ref == ""

    def test_plan_mistake_is_plain_value_error(self):
        from src.infrastructure.excel_generator.ops_executor import OpRejectedError

        with pytest.raises(ValueError) as exc:
            _run([{"op": "없는연산"}])
        assert not isinstance(exc.value, OpRejectedError)
