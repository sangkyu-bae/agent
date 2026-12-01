"""수식 계산 정책 테스트 (excel-report-pivot-sources Design §3.4·§6.1 #6, §8.2 U7).

openpyxl로 쓴 수식 셀은 계산값(캐시)이 없다. 미리보기·첨부 파서는 허용된 수식
(SUM(범위·셀 목록), 셀·숫자 사칙연산, 괄호, 단항 -)만 직접 계산하고, 그 밖은 None.
"""
import pytest
from src.domain.excel_preview.formula_policy import UNKNOWN, evaluate_formula

# (열 번호, 행 번호) → 값. B=2, C=3, D=4
GRID = {
    (2, 2): 100, (3, 2): 200, (4, 2): None,
    (2, 3): 1000, (3, 3): 20, (4, 3): 30,
    (2, 4): 5, (3, 4): "텍스트", (4, 4): 5.5,
}


def _lookup(col: int, row: int):
    return GRID.get((col, row), UNKNOWN)


def _eval(formula: str):
    return evaluate_formula(formula, _lookup)


class TestSum:
    def test_column_range(self):
        assert _eval("=SUM(B2:B4)") == 1105

    def test_row_range_skips_blank(self):
        assert _eval("=SUM(B2:D2)") == 300

    def test_text_in_range_ignored(self):  # 엑셀 SUM과 같음
        assert _eval("=SUM(C2:C4)") == 220

    def test_cell_list_and_mixed_args(self):
        assert _eval("=SUM(B2,D3:D4)") == 135.5

    def test_absolute_refs_and_lowercase(self):
        assert _eval("=sum($B$2:B$3)") == 1100

    def test_reversed_range(self):
        assert _eval("=SUM(B4:B2)") == 1105

    def test_unknown_cell_makes_result_unknown(self):
        assert _eval("=SUM(B2:B9)") is None


class TestArithmetic:
    def test_precedence(self):
        assert _eval("=B2+C2*2") == 500

    def test_parentheses_and_division(self):
        assert _eval("=(B3-C3)/D3") == pytest.approx(32.666666, rel=1e-5)

    def test_blank_cell_is_zero(self):
        assert _eval("=B2+D2") == 100

    def test_unary_minus(self):
        assert _eval("=-B2+C2") == 100

    def test_division_by_zero(self):
        assert _eval("=B2/D2") is None

    def test_text_operand_is_none(self):
        assert _eval("=C4+1") is None

    def test_sum_inside_arithmetic(self):
        assert _eval("=SUM(B2:B3)/2") == 550

    def test_integer_result_is_int(self):
        result = _eval("=B2+C2")
        assert result == 300 and isinstance(result, int)


class TestUnsupported:
    @pytest.mark.parametrize(
        "formula",
        [
            "=VLOOKUP(B2,C2:D4,2)",
            "='급여'!B2",
            "=Sheet2!B2+1",
            "=B2&C2",
            "=SUM(B2:B3",
            "=",
            "B2+C2",       # = 없음
            "=SUM()",
            "=1E3+B2",
            "=B2:B3",      # SUM 밖 범위
        ],
    )
    def test_returns_none(self, formula):
        assert _eval(formula) is None

    def test_non_string(self):
        assert evaluate_formula(None, _lookup) is None

    def test_huge_range_rejected(self):
        assert evaluate_formula("=SUM(A1:Z100000)", lambda c, r: 1) is None
