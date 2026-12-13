"""join 키 정규화·결과 행 상한 정책 (excel-multi-source-join Design §3.5·§3.6).

엑셀에서 같은 키가 숫자(1)·문자("001")·날짜 형식으로 섞여 들어와도 같은 값으로
비교되게 맞춘다. ⚠️ 외부 의존(pandas·openpyxl·LangChain) 금지 — 순수 로직만.

알려진 한계: 정수 문자열은 앞자리 0을 지우므로 "001"과 "01"은 같은 키가 된다.
"""
import datetime
import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from src.domain.excel_generator.spec_policies import parse_date_text

# Design §3.6: join 결과 행 수 / 왼쪽 행 수 상한 기본값 (설정으로 덮어씀)
JOIN_MAX_ROW_RATIO = 2

# 쉼표 없는 순수 숫자 문자열만 숫자로 본다 — "1,000"은 코드값일 수 있어 문자 그대로
_PLAIN_NUMBER_RE = re.compile(r"[+-]?\d+(\.\d+)?")
_DATE_ONLY_RE = re.compile(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}")


def normalize_key(value: Any) -> str | None:
    """키 값 → 비교용 문자열. 빈 키(None·공백·NaN)는 None(어떤 키와도 연결 안 함)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return _number_key(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return _date_key(value)
    return _text_key(str(value))


def normalize_key_tuple(values: list[Any]) -> tuple[str, ...] | None:
    """복합 키 → 정규화 튜플. 하나라도 빈 키면 None."""
    keys = tuple(normalize_key(v) for v in values)
    return None if any(k is None for k in keys) else keys


def join_row_limit(left_rows: int, ratio: int) -> int:
    """join 결과 행 상한 — 왼쪽×배수, 단 1:1 연결은 막지 않게 최소 왼쪽+1."""
    return max(left_rows * ratio, left_rows + 1)


def _number_key(value: int | float) -> str | None:
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            return str(value)
    return _decimal_text(Decimal(str(value)))


def _decimal_text(number: Decimal) -> str:
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _date_key(value: datetime.date) -> str:
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0, 0):
            return value.date().isoformat()
        return value.isoformat()
    return value.isoformat()


def _text_key(raw: str) -> str | None:
    text = raw.strip()
    if not text:
        return None
    if _PLAIN_NUMBER_RE.fullmatch(text):
        try:
            return _decimal_text(Decimal(text))
        except InvalidOperation:
            return text
    if _DATE_ONLY_RE.fullmatch(text):
        parsed = parse_date_text(text)
        if parsed is not None:
            return parsed.date().isoformat()
    return text
