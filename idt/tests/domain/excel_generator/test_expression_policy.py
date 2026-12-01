"""derive 계산식 정책 테스트 (excel-report-pivot-sources Design §3.1, §8.2 U1~U3).

식은 토큰 배열로만 받는다 — 문자열 eval 없음. 우선순위 `* /` > `+ -`, 괄호, 왼쪽 결합.
빈칸 규칙: 덧·뺄셈에서 한쪽만 빈칸이면 0, 양쪽 빈칸이면 빈칸. 곱·나눗셈은 빈칸 전파,
0 나누기는 빈칸. 식이 참조하는 컬럼 값이 전부 빈칸이면 결과도 빈칸.
"""
import pytest
from src.domain.excel_generator.expression_policy import (
    MAX_EXPR_TOKENS,
    compile_expression,
    evaluate_expression,
    referenced_columns,
)

COLS = ["a", "b", "c", "d"]


def _eval(tokens, row, columns=COLS):
    errors, rpn = compile_expression(tokens, columns)
    assert errors == []
    return evaluate_expression(rpn, row)


class TestCompileValid:
    def test_precedence_mul_before_add(self):  # U1
        assert _eval(["a", "+", "b", "*", 2], {"a": 1.0, "b": 3.0}) == 7

    def test_parentheses_override(self):
        assert _eval(["(", "a", "+", "b", ")", "*", 2], {"a": 1.0, "b": 3.0}) == 8

    def test_left_associative_subtraction(self):
        assert _eval(["a", "-", "b", "-", "c"], {"a": 10.0, "b": 3.0, "c": 2.0}) == 5

    def test_left_associative_division(self):
        assert _eval(["a", "/", "b", "/", "c"], {"a": 12.0, "b": 2.0, "c": 3.0}) == 2

    def test_nested_parentheses(self):
        tokens = ["(", "(", "a", "+", "b", ")", "-", "c", ")", "/", "d"]
        assert _eval(tokens, {"a": 6.0, "b": 4.0, "c": 2.0, "d": 4.0}) == 2

    def test_constant_float(self):
        assert _eval(["a", "*", 1.5], {"a": 4.0}) == 6

    def test_referenced_columns_in_order_without_duplicates(self):
        _, rpn = compile_expression(["a", "+", "b", "*", "a"], COLS)
        assert referenced_columns(rpn) == ["a", "b"]


class TestCompileErrors:  # U2
    @pytest.mark.parametrize(
        "tokens",
        [
            ["a", "+", "+", "b"],  # 연속 연산자
            ["a", "b"],            # 연속 피연산자
            ["(", "a", "+", "b"],  # 닫는 괄호 없음
            ["a", "+", "b", ")"],  # 여는 괄호 없음
            ["a", "+"],            # 연산자로 끝남
            ["+", "a"],            # 단항 연산자 미지원
            ["(", ")"],            # 빈 괄호
        ],
    )
    def test_syntax_errors(self, tokens):
        errors, rpn = compile_expression(tokens, COLS)
        assert errors
        assert rpn == []

    def test_empty_expression(self):
        errors, _ = compile_expression([], COLS)
        assert any("1개 이상" in e for e in errors)

    def test_not_a_list(self):
        errors, _ = compile_expression("a + b", COLS)
        assert any("배열" in e for e in errors)

    def test_too_many_tokens(self):
        tokens = ["a"] + ["+", "a"] * MAX_EXPR_TOKENS
        errors, _ = compile_expression(tokens, COLS)
        assert any(str(MAX_EXPR_TOKENS) in e for e in errors)

    def test_bool_token_rejected(self):
        errors, _ = compile_expression(["a", "+", True], COLS)
        assert any("토큰" in e for e in errors)

    def test_nan_constant_rejected(self):
        errors, _ = compile_expression(["a", "+", float("nan")], COLS)
        assert errors

    def test_unknown_column(self):
        errors, _ = compile_expression(["a", "+", "없는컬럼"], COLS)
        assert any("없는컬럼" in e for e in errors)

    def test_unknown_column_allowed_with_wildcard(self):  # Design §3.5
        tokens = ["a", "+", "2026-01"]
        errors, rpn = compile_expression(tokens, COLS, allow_unknown=True)
        assert errors == []
        assert referenced_columns(rpn) == ["a", "2026-01"]


class TestBlankRules:  # U3 — Design §3.1 빈칸 표
    def test_add_one_blank_treated_as_zero(self):
        assert _eval(["a", "+", "b"], {"a": 5.0, "b": None}) == 5

    def test_sub_one_blank_treated_as_zero(self):
        assert _eval(["a", "-", "b"], {"a": None, "b": 3.0}) == -3

    def test_add_both_blank_is_blank(self):
        assert _eval(["a", "+", "b"], {"a": None, "b": None}) is None

    def test_mul_any_blank_is_blank(self):
        assert _eval(["a", "*", "b"], {"a": 5.0, "b": None}) is None

    def test_div_any_blank_is_blank(self):
        assert _eval(["a", "/", "b"], {"a": None, "b": 2.0}) is None

    def test_div_by_zero_is_blank(self):
        assert _eval(["a", "/", "b"], {"a": 5.0, "b": 0.0}) is None

    def test_all_columns_blank_with_constant_is_blank(self):
        assert _eval(["a", "+", 100], {"a": None}) is None

    def test_blank_propagates_through_parentheses(self):
        # (a + b) * c — a,b 빈칸 → 괄호 결과 빈칸 → 곱 빈칸
        tokens = ["(", "a", "+", "b", ")", "*", "c"]
        assert _eval(tokens, {"a": None, "b": None, "c": 2.0}) is None

    def test_integer_result_returned_as_int(self):
        result = _eval(["a", "+", "b"], {"a": 52000000.0, "b": 4300000.0})
        assert result == 56300000
        assert isinstance(result, int)

    def test_fractional_result_stays_float(self):
        result = _eval(["a", "/", "b"], {"a": 1.0, "b": 4.0})
        assert result == 0.25
        assert isinstance(result, float)
