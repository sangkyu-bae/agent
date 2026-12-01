"""허용 수식 계산 정책 (excel-report-pivot-sources Design §3.4, §6.1 #6, D-10).

openpyxl로 쓴 수식 셀은 계산값(캐시)이 저장되지 않아 data_only 로드에서 None이다.
미리보기 리더·첨부 파서가 이 함수로 직접 계산한다. 허용 범위:
  - SUM(범위 | 셀 | 식, ...) — 범위 안 텍스트·빈칸은 무시(엑셀 SUM과 같음)
  - 셀·숫자의 + - * / , 괄호, 단항 -  — 빈칸은 0, 텍스트는 계산 불가
그 밖(다른 함수·시트 참조·문자열 연결·지수 표기)은 None. 문자열 eval은 쓰지 않는다.
⚠️ 외부 의존(openpyxl 등) 금지 — 순수 로직만.
"""
import math
import re
from collections.abc import Callable
from typing import Any

# lookup이 "아직 모르는 셀"(읽지 않은 범위)에 돌려주는 표식 — 결과도 모름(None)
UNKNOWN = object()
MAX_RANGE_CELLS = 100_000

Lookup = Callable[[int, int], Any]  # (열 번호 1부터, 행 번호 1부터) → 값

_TOKEN_RE = re.compile(
    r"\s*(?:"
    r"(?P<num>\d+(?:\.\d+)?)(?![\w.$])"
    r"|(?P<ref>\$?[A-Za-z]{1,3}\$?\d+)(?![\w.!])"
    r"|(?P<func>[A-Za-z]+)(?=\()"
    r"|(?P<op>[-+*/(),:])"
    r")"
)
_REF_RE = re.compile(r"\$?([A-Za-z]{1,3})\$?(\d+)")


class _UnsupportedError(Exception):
    """허용 밖 수식 — 결과 None."""


class _UnknownError(Exception):
    """참조 셀 값을 모름 — 결과 None."""


def evaluate_formula(formula: Any, lookup: Lookup) -> int | float | None:
    """'=...' 수식을 계산. 허용 밖·모르는 셀·0 나누기·텍스트 연산은 None."""
    if not isinstance(formula, str) or not formula.startswith("="):
        return None
    try:
        tokens = _tokenize(formula[1:])
        value = _Parser(tokens, lookup).parse()
    except (_UnsupportedError, _UnknownError, ZeroDivisionError):
        return None
    if value is None or not math.isfinite(value):
        return None
    return int(value) if float(value).is_integer() else value


def column_index(letters: str) -> int:
    """'A' → 1, 'Z' → 26, 'AA' → 27."""
    index = 0
    for ch in letters.upper():
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return index


def _tokenize(text: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if match is None or match.end() == pos:
            raise _UnsupportedError(text[pos:])
        kind = match.lastgroup or ""
        tokens.append((kind, match.group(kind)))
        pos = match.end()
    if not tokens:
        raise _UnsupportedError("빈 수식")
    return tokens


def _parse_ref(text: str) -> tuple[int, int]:
    match = _REF_RE.fullmatch(text)
    if match is None:
        raise _UnsupportedError(text)
    return column_index(match.group(1)), int(match.group(2))


class _Parser:
    """재귀 하강: expr := term (+|- term)*, term := factor (*|/ factor)*."""

    def __init__(self, tokens: list[tuple[str, str]], lookup: Lookup) -> None:
        self._tokens = tokens
        self._pos = 0
        self._lookup = lookup

    def parse(self) -> float:
        value = self._expr()
        if self._pos != len(self._tokens):
            raise _UnsupportedError("남은 토큰")
        return value

    # ── 토큰 이동 ──
    def _peek(self) -> tuple[str, str] | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _take(self, kind: str, value: str | None = None) -> str:
        token = self._peek()
        mismatch = value is not None and token is not None and token[1] != value
        if token is None or token[0] != kind or mismatch:
            raise _UnsupportedError(f"기대한 토큰 아님: {token}")
        self._pos += 1
        return token[1]

    def _is_op(self, *values: str) -> bool:
        token = self._peek()
        return token is not None and token[0] == "op" and token[1] in values

    # ── 문법 ──
    def _expr(self) -> float:
        value = self._term()
        while self._is_op("+", "-"):
            op = self._take("op")
            right = self._term()
            value = value + right if op == "+" else value - right
        return value

    def _term(self) -> float:
        value = self._factor()
        while self._is_op("*", "/"):
            op = self._take("op")
            right = self._factor()
            value = value * right if op == "*" else value / right
        return value

    def _factor(self) -> float:
        token = self._peek()
        if token is None:
            raise _UnsupportedError("식이 끝남")
        kind, text = token
        if kind == "op" and text == "-":
            self._pos += 1
            return -self._factor()
        if kind == "op" and text == "(":
            self._pos += 1
            value = self._expr()
            self._take("op", ")")
            return value
        if kind == "num":
            self._pos += 1
            return float(text)
        if kind == "ref":
            self._pos += 1
            return self._cell_number(*_parse_ref(text))
        if kind == "func":
            return self._function()
        raise _UnsupportedError(text)

    def _function(self) -> float:
        name = self._take("func").upper()
        if name != "SUM":
            raise _UnsupportedError(name)
        self._take("op", "(")
        total = self._sum_arg()
        while self._is_op(","):
            self._pos += 1
            total += self._sum_arg()
        self._take("op", ")")
        return total

    def _sum_arg(self) -> float:
        token = self._peek()
        nxt = self._tokens[self._pos + 1] if self._pos + 1 < len(self._tokens) else None
        if token is not None and token[0] == "ref" and nxt == ("op", ":"):
            start = _parse_ref(self._take("ref"))
            self._take("op", ":")
            end = _parse_ref(self._take("ref"))
            return self._sum_range(start, end)
        if token is not None and token[0] == "ref":
            self._pos += 1
            return self._sum_value(self._cell(*_parse_ref(token[1])))
        return self._expr()

    # ── 셀 값 ──
    def _cell(self, col: int, row: int) -> Any:
        value = self._lookup(col, row)
        if value is UNKNOWN:
            raise _UnknownError(f"{col},{row}")
        return value

    def _cell_number(self, col: int, row: int) -> float:
        """사칙연산 피연산자 — 빈칸 0, 숫자만 허용(텍스트·bool은 계산 불가)."""
        value = self._cell(col, row)
        if value is None:
            return 0.0
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _UnsupportedError("숫자가 아닌 셀")
        return float(value)

    @staticmethod
    def _sum_value(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0.0  # SUM은 텍스트·빈칸 무시
        return float(value)

    def _sum_range(self, start: tuple[int, int], end: tuple[int, int]) -> float:
        (c1, r1), (c2, r2) = start, end
        cols = range(min(c1, c2), max(c1, c2) + 1)
        rows = range(min(r1, r2), max(r1, r2) + 1)
        if len(cols) * len(rows) > MAX_RANGE_CELLS:
            raise _UnsupportedError("범위가 너무 큼")
        return sum(self._sum_value(self._cell(c, r)) for r in rows for c in cols)
