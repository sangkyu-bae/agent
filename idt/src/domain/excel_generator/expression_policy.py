"""derive 계산식 정책 (excel-report-pivot-sources Design §3.1).

LLM이 쓴 토큰 배열(컬럼명·숫자·연산자·괄호)을 검증해 후위식(RPN)으로 바꾸고,
행 값으로 평가한다. 문자열 eval은 쓰지 않는다 (Design §1.2).
⚠️ 외부 의존(pandas·openpyxl·LangChain) 금지 — 순수 로직만.

평가 입력 값은 호출자가 이미 숫자(float) 또는 None(빈칸·해석 불가)으로 바꿔 넘긴다
— 숫자 해석 규칙(clean_numeric_text)은 spec_policies가 단일 출처다.
"""
import math
from collections.abc import Mapping
from typing import Any

MAX_EXPR_TOKENS = 50
OPERATORS = ("+", "-", "*", "/")
_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}
_OPEN, _CLOSE = "(", ")"

# RPN 항목: ("col", 컬럼명) | ("num", 상수) | ("op", 연산자)
RpnItem = tuple[str, Any]


def compile_expression(
    tokens: Any, columns: list[str], *, allow_unknown: bool = False,
) -> tuple[list[str], list[RpnItem]]:
    """(위반 사유, RPN). 위반이 있으면 RPN은 빈 리스트.

    allow_unknown: pivot 뒤처럼 열 이름을 정적으로 모를 때 없는 컬럼 검사를 건너뛴다
    (Design §3.5 — 실제 존재 여부는 dry-run이 잡는다).
    """
    if not isinstance(tokens, list):
        return ["expr는 토큰 배열이어야 합니다"], []
    if not tokens:
        return ["expr는 1개 이상의 토큰이어야 합니다"], []
    if len(tokens) > MAX_EXPR_TOKENS:
        return [f"expr 토큰 수가 상한({MAX_EXPR_TOKENS}개)을 초과했습니다"], []
    errors = _token_errors(tokens, columns, allow_unknown)
    if errors:
        return errors, []
    return _to_rpn(tokens)


def referenced_columns(rpn: list[RpnItem]) -> list[str]:
    """식이 참조하는 컬럼 (등장 순서, 중복 제거)."""
    seen: list[str] = []
    for kind, value in rpn:
        if kind == "col" and value not in seen:
            seen.append(value)
    return seen


def evaluate_expression(
    rpn: list[RpnItem], values: Mapping[str, float | None],
) -> int | float | None:
    """RPN 평가. values는 {컬럼명: float | None}. 빈칸 규칙은 Design §3.1."""
    refs = referenced_columns(rpn)
    if refs and all(values.get(c) is None for c in refs):
        return None
    stack: list[float | None] = []
    for kind, value in rpn:
        if kind == "op":
            right, left = stack.pop(), stack.pop()
            stack.append(_apply(value, left, right))
        elif kind == "col":
            stack.append(values.get(value))
        else:
            stack.append(float(value))
    return _normalize(stack[0]) if stack else None


# ── 토큰 검증 ────────────────────────────────────────────────────────────────
def _is_number(token: Any) -> bool:
    if isinstance(token, bool) or not isinstance(token, (int, float)):
        return False
    return math.isfinite(token)


def _kind(token: Any) -> str | None:
    if _is_number(token):
        return "num"
    if not isinstance(token, str):
        return None
    if token in OPERATORS:
        return "op"
    if token in (_OPEN, _CLOSE):
        return token
    return "col"


def _token_errors(tokens: list, columns: list[str], allow_unknown: bool) -> list[str]:
    """토큰 종류·컬럼 존재·문법(피연산자/연산자 교대, 괄호 짝) 검사."""
    errors: list[str] = []
    expect_operand, depth = True, 0
    for i, token in enumerate(tokens):
        kind = _kind(token)
        if kind is None:
            return [f"expr[{i}] 허용되지 않는 토큰: {token!r}"]
        if kind == "col" and not allow_unknown and token not in columns:
            errors.append(f"없는 컬럼: {token!r}")
        is_operand_start = kind in ("num", "col", _OPEN)
        if is_operand_start != expect_operand:
            return [f"expr[{i}] 식 문법 오류: {token!r} 위치가 맞지 않습니다"]
        depth += {_OPEN: 1, _CLOSE: -1}.get(kind, 0)
        if depth < 0:
            return [f"expr[{i}] 여는 괄호 없이 닫는 괄호가 있습니다"]
        expect_operand = kind in ("op", _OPEN)
    if depth != 0:
        errors.append("괄호 짝이 맞지 않습니다")
    if expect_operand:
        errors.append("식이 연산자나 여는 괄호로 끝났습니다")
    return errors


def _to_rpn(tokens: list) -> tuple[list[str], list[RpnItem]]:
    """shunting-yard — 문법 검사를 통과한 토큰만 받는다."""
    output: list[RpnItem] = []
    ops: list[str] = []
    for token in tokens:
        kind = _kind(token)
        if kind in ("num", "col"):
            output.append((kind, token))
        elif kind == _OPEN:
            ops.append(token)
        elif kind == _CLOSE:
            while ops[-1] != _OPEN:
                output.append(("op", ops.pop()))
            ops.pop()
        else:
            while ops and ops[-1] != _OPEN and _binds_first(ops[-1], token):
                output.append(("op", ops.pop()))
            ops.append(token)
    output.extend(("op", op) for op in reversed(ops))
    return [], output


def _binds_first(stacked: str, incoming: str) -> bool:
    """스택의 연산자를 먼저 내보낼지 — 우선순위가 같으면 왼쪽 결합."""
    return _PRECEDENCE[stacked] >= _PRECEDENCE[incoming]


# ── 평가 ────────────────────────────────────────────────────────────────────
def _apply(op: str, left: float | None, right: float | None) -> float | None:
    if op in ("+", "-"):
        if left is None and right is None:
            return None
        left, right = left or 0.0, right or 0.0
        return left + right if op == "+" else left - right
    if left is None or right is None:
        return None
    if op == "*":
        return left * right
    return None if right == 0 else left / right


def _normalize(value: float | None) -> int | float | None:
    if value is None or not math.isfinite(value):
        return None
    return int(value) if value.is_integer() else value
