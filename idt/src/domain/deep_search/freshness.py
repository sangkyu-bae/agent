"""현재 값의 최신성 판정 (web-search-freshness Design §3.2).

LLM은 값과 기준일을 뽑기만 하고, 어느 값이 최신인지는 이 순수 규칙이 정한다.
외부 라이브러리와 infrastructure를 참조하지 않는다.
"""
from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from src.domain.deep_search.schemas import (
    MAX_EVIDENCE_PER_REQUIREMENT,
    Evidence,
    Requirement,
)

# 워커 메시지 additional_kwargs 키 — 최종 답변의 기준일 보정이 읽는다 (Design §3.4)
FRESHNESS_NOTES_KEY = "freshness_notes"

_AS_OF = re.compile(
    r"(\d{4})(?:\s*[-./년]\s*(\d{1,2})(?:\s*[-./월]\s*(\d{1,2}))?)?\s*[.년월일]?"
)
_DATE_IN_TEXT = re.compile(
    r"(?<!\d)(\d{4})(?:\s*[-./년]\s*(\d{1,2})(?!\d)(?:\s*[-./월]\s*(\d{1,2})(?!\d))?)?"
)
# 숫자와 바로 뒤 단위. 범위 표기("3.50-3.75")의 하이픈은 음수 부호로 보지 않는다.
_NUMBER = re.compile(r"((?:(?<!\d)-)?\d[\d,]*(?:\.\d+)?)\s*(%p|%|[^\W\d_]*)")
_NON_WORD = re.compile(r"[\W_]+")
_UNIT_ALIASES = {"퍼센트": "%", "프로": "%"}
_PERCENT_WORD = re.compile(r"퍼센트(?!\s*포인트)")
_ORDINAL = re.compile(r"제\s*\d+\s*[대차회기]")
# 값에 섞인 날짜 ("3.25%(2026.11.26)").
# "1350.4원"을 날짜로 보지 않게 연·월·일을 요구한다.
_DATE_IN_VALUE = re.compile(
    r"(?<!\d)\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}(?!\d)"
    r"|(?<!\d)\d{4}\s*년(?:\s*\d{1,2}\s*월)?(?:\s*\d{1,2}\s*일)?"
    r"|(?<!\d)\d{1,2}\s*월\s*\d{1,2}\s*일"
    r"|\(\s*\d{1,2}[./]\d{1,2}\.?\s*\)"
)
# "3억 원" = "3억원", "2천억" = "2,000억"
_CURRENCY_GAP = re.compile(r"(?<=[만억조천])\s+(?=원|달러|엔|유로|위안)")
_SMALL_SCALES = {"천": 1000, "백": 100}
_OTHER_CURRENCY = re.compile(r"달러|엔|유로|위안")
# 이 이상이면 소수점 아래를 반올림한 표기를 같은 값으로 본다 (1,350.4원 = 1,350원)
_ROUNDABLE_FROM = 100
# 값의 뜻을 바꾸지 않는 수식어 ("연 3.00%" = "3.0%")
_FILLERS = frozenset({"연", "약", "현재"})


@dataclass(frozen=True)
class FreshnessResult:
    """현재 값 요구 하나의 판정 결과."""

    requirement_id: str
    adopted: tuple[Evidence, ...] = ()
    value: str = ""
    as_of: str = ""          # YYYY-MM-DD | YYYY-MM | YYYY | ""(확인 불가)
    confirmed: bool = False  # 최근 검색이 선택한 값을 뒷받침하는가
    omitted: int = 0         # 다른 값을 말해 본문에서 뺀 근거 수


@dataclass(frozen=True)
class _Dated:
    evidence: Evidence
    on: date | None     # 기간 첫날
    until: date | None  # 기간 마지막 날 — 일 단위면 on과 같다
    label: str

    def same_value(self, other: _Dated) -> bool:
        return _same_value(self.evidence.value, other.evidence.value)


def _parse_as_of(raw: str) -> tuple[date | None, date | None, str]:
    """기준일 문자열 → (기간 첫날, 기간 마지막 날, 표준 표기)."""
    match = _AS_OF.fullmatch(raw.strip())
    if match is None:
        return None, None, ""
    parts = [int(p) for p in match.groups() if p]
    try:
        first = date(*(parts + [1, 1])[:3])
    except ValueError:
        return None, None, ""
    last = first
    if len(parts) < 3:
        month = first.month if len(parts) == 2 else 12
        last = date(first.year, month, monthrange(first.year, month)[1])
    return first, last, first.isoformat()[: (4, 7, 10)[len(parts) - 1]]


def _without_dates(value: str) -> str:
    """값에 섞인 날짜를 뺀다. 값 자체가 날짜면 그대로 둔다."""
    stripped = _DATE_IN_VALUE.sub(" ", value)
    return stripped if _NUMBER.search(stripped) else value


def _number_key(number: str, unit: str) -> tuple[Decimal, str]:
    amount = Decimal(number.replace(",", ""))
    if unit[:1] in _SMALL_SCALES and unit[1:2] in tuple("만억조원"):
        amount, unit = amount * _SMALL_SCALES[unit[0]], unit[1:]
    return amount, _UNIT_ALIASES.get(unit, unit.lower())


def _value_key(value: str) -> tuple[tuple[tuple[Decimal, str], ...], str]:
    """값 → (숫자·단위 목록, 숫자를 뺀 나머지 글자)."""
    value = _CURRENCY_GAP.sub("", value)
    numbers = tuple(_number_key(*found) for found in _NUMBER.findall(value))
    words = _NON_WORD.sub(" ", _NUMBER.sub(" ", value)).lower().split()
    return numbers, "".join(w for w in words if w not in _FILLERS)


def _same_value(left: str, right: str) -> bool:
    """표기만 다른 같은 값인가 (3.0% = 연 3.00%). 빈 값은 비교하지 않는다."""
    if not left.strip() or not right.strip():
        return False
    left_numbers, left_text = _value_key(_without_dates(left))
    right_numbers, right_text = _value_key(_without_dates(right))
    if left_numbers != right_numbers:
        return False
    if not left_numbers:
        return left_text == right_text
    # 숫자가 같아도 "제22대 A"와 "제22대 B"는 다른 값이다.
    return left_text in right_text or right_text in left_text


def value_units(value: str) -> tuple[str, ...]:
    """값에 쓰인 단위 목록. 같은 종류의 값인지 볼 때 쓴다 (3.00% ≠ 0.25%p)."""
    return tuple(unit for _, unit in _value_key(_without_dates(value))[0])


def mentions_value(text: str, value: str) -> bool:
    """글이 이 값을 말하는가. 숫자가 있으면 숫자와 단위로만 본다 (3억 ≠ 3조)."""
    # "제22대 홍길동"의 22는 값이 아니라 순번이므로 비교에서 뺀다.
    value = _without_dates(_ORDINAL.sub(" ", value))
    numbers, _ = _value_key(value)
    if numbers:
        stated = _value_key(text)[0]
        return all(
            any(_same_number(n, number) and _same_unit(u, unit) for n, u in stated)
            for number, unit in numbers
        )
    words = [w for w in _NON_WORD.sub(" ", value).lower().split() if w not in _FILLERS]
    joined = _NON_WORD.sub("", text).lower()
    return bool(words) and all(w in joined for w in words)


def _same_number(stated: Decimal, number: Decimal) -> bool:
    """글의 숫자가 같은 값인가. 큰 수는 소수점 아래를 반올림한 표기도 인정한다."""
    if stated == number:
        return True
    if abs(number) < _ROUNDABLE_FROM:
        return False
    places = Decimal(1).scaleb(min(int(stated.as_tuple().exponent), 0))
    return stated == number.quantize(places, ROUND_HALF_UP)


def _same_unit(stated: str, unit: str) -> bool:
    """글의 단위에는 조사가 붙을 수 있다 ("원입니다"). %와 %p는 다른 단위다."""
    if unit == "%":
        return stated == "%" or _PERCENT_WORD.match(stated) is not None
    if unit in ("만원", "억원", "조원"):  # "3억입니다"처럼 '원'을 빼고 쓰기도 한다
        return stated.startswith(unit[0]) and not _OTHER_CURRENCY.match(stated[1:])
    return stated.startswith(unit)


def mentions_date(text: str, as_of: str) -> bool:
    """글에 기준일이 적혀 있는가. 기준일보다 거친 표기(연도만 등)는 치지 않는다."""
    target = tuple(int(p) for p in as_of.split("-"))
    return any(
        tuple(int(p) for p in found if p)[: len(target)] == target
        for found in _DATE_IN_TEXT.findall(text)
    )


class FreshnessPolicy:
    """현재 값 요구에 쓸 근거를 고르고 최신 여부를 판정한다."""

    @staticmethod
    def resolve(
        requirement: Requirement, evidence: list[Evidence], today: date,
    ) -> FreshnessResult:
        """가장 최근 기준일의 값을 고른다. 미래 시점의 전망은 제외한다."""
        dated = [
            _Dated(ev, *_parse_as_of(ev.as_of))
            for ev in evidence if ev.requirement_id == requirement.id
        ]
        usable = [d for d in dated if d.on is None or d.on <= today]
        if not usable:
            return FreshnessResult(requirement_id=requirement.id)

        # 값이 없는 새 글이 값이 있는 근거를 밀어내지 않게 한다.
        usable = [d for d in usable if d.evidence.value.strip()] or usable
        best = max(usable, key=lambda d: (d.on or date.min, d.evidence.confidence))
        adopted = FreshnessPolicy._supporting(best, usable)
        return FreshnessResult(
            requirement_id=requirement.id,
            adopted=adopted,
            value=best.evidence.value.strip(),
            as_of=best.label,
            confirmed=(
                any(ev.recent for ev in adopted)
                and not FreshnessPolicy._disputed(best, usable)
            ),
            omitted=sum(
                bool(d.evidence.value.strip()) and not d.same_value(best)
                for d in usable
            ),
        )

    @staticmethod
    def _disputed(best: _Dated, usable: list[_Dated]) -> bool:
        """선택한 값이 최신인지 알 수 없는가.

        최근 자료가 다른 값을 말하는데 기준일이 없거나 기간이 겹치면 어느 쪽이 새 값인지
        알 수 없다. 그 값이 바로 앞의 값이면 옛 값을 언급한 자료로 보고 넘어간다.
        """
        if best.on is None:
            return True
        others = [
            d for d in usable
            if d is not best and d.evidence.value.strip() and not d.same_value(best)
        ]
        earlier = [d for d in others if d.until and d.until < best.on]
        previous = max(earlier, key=lambda d: d.on or date.min, default=None)
        return any(
            d.evidence.recent and not (previous and d.same_value(previous))
            for d in others if d not in earlier
        )

    @staticmethod
    def _supporting(best: _Dated, usable: list[_Dated]) -> tuple[Evidence, ...]:
        """선택한 값과 같은 값의 근거.

        다른 값이 유효했던 시점보다 앞선 기록은 값이 우연히 같은 과거 자료이므로 뺀다.
        """
        same = [d for d in usable if d.same_value(best)]
        changed_on = max(
            (d.on for d in usable if d.on and d is not best and d not in same),
            default=date.min,
        )
        support = [
            d for d in usable
            if d is best or (d in same and (d.on is None or d.on >= changed_on))
        ]
        ranked = sorted(
            support, reverse=True,
            key=lambda d: (d is best, d.evidence.recent, d.evidence.confidence),
        )[:MAX_EVIDENCE_PER_REQUIREMENT]
        return tuple(d.evidence for d in support if d in ranked)
