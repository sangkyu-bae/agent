"""셀 서식(number_format) → 미리보기 표시 문자열 (excel-number-format Design §3.2).

엑셀이 보여 주는 모양(천 단위·고정 소수·%·날짜)만 흉내 낸다. 지원하지 않는 서식이나
값이면 None — 호출자가 기존 원값 직렬화(serialize_cell)를 쓴다.
반올림은 엑셀과 같은 half-up. ⚠️ 외부 의존 금지 — 순수 로직만.
"""
import datetime
import math
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

MAX_FORMAT_LEN = 64

# 고정 소수/천 단위: "0", "0.00", "#,##0", "#,##0.0" (선택적 % 접미)
_NUMBER_RE = re.compile(r"(#,##)?0(\.(0+))?(%)?")
# 날짜: yyyy, mm, dd 를 같은 구분자로 (시간·요일 등은 미지원)
_DATE_RE = re.compile(r"yyyy([-/.])mm\1dd", re.IGNORECASE)


def format_for_display(value: Any, number_format: str | None) -> str | None:
    """엑셀이 보여 줄 문자열. 지원하지 않는 서식·값이면 None."""
    if not number_format or len(number_format) > MAX_FORMAT_LEN:
        return None
    section = number_format.split(";", 1)[0].strip()
    date_match = _DATE_RE.fullmatch(section)
    if date_match:
        return _format_date(value, date_match.group(1))
    number_match = _NUMBER_RE.fullmatch(section)
    if number_match:
        return _format_number(value, number_match)
    return None


def _format_date(value: Any, sep: str) -> str | None:
    if not isinstance(value, (datetime.date, datetime.datetime)):
        return None
    return value.strftime(f"%Y{sep}%m{sep}%d")


def _format_number(value: Any, match: re.Match) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    grouping = bool(match.group(1))
    decimals = len(match.group(3) or "")
    percent = bool(match.group(4))
    number = Decimal(str(value)) * (100 if percent else 1)
    try:
        rounded = number.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    except InvalidOperation:  # Analysis G-1: 28자리 정밀도 초과 — 원값 표시 (§6 E-2)
        return None
    if rounded.is_zero():
        rounded = abs(rounded)  # 엑셀은 -0.0 을 0.0 으로 보인다
    text = f"{rounded:,.{decimals}f}" if grouping else f"{rounded:.{decimals}f}"
    return text + ("%" if percent else "")
