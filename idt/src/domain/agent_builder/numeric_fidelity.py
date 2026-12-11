"""NumericFidelityPolicy: 요약에 원문에 없는 수치가 생겼는지 본다.

Design Ref: sub-agent-handoff-quality §3.2 — 하위 결과를 LLM 으로 요약할 때
수치를 바꾸거나 지어내면 요약을 버리고 결정적 자르기로 대체한다.

- 날짜형(2026-12-10, 2026.12.10, 2026/12/10, 20261210)은 YYYY-MM-DD 한 덩어리로 본다.
- 원문 날짜의 연·월·일 조각은 아는 수치로 친다 — 요약이 '12-09', '2026년 11월'
  처럼 줄여 써도 통과(Analysis G-1, Act-1).
- 숫자는 쉼표를 지우고, 소수의 끝 0 을 정리한다(3.50 → 3.5).
- '%' 유무는 같은 값으로 본다(원문 2.52 ↔ 요약 2.52%).
- 한 자리 정수(목록 번호·개수)는 보지 않는다.
- 단위 변환(억↔조)은 하지 않는다 — 바꾼 표기는 원문에 없는 수치로 본다(안전 쪽).

domain 순수 모듈 — 문자열만 다룬다.
"""
import re

_DATE_RE = re.compile(
    r"(?<!\d)(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?!\d)"
    r"|(?<!\d)((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)"
)
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?%?")


class NumericFidelityPolicy:
    @staticmethod
    def _normalize(raw: str) -> str | None:
        percent = raw.endswith("%")
        token = raw.rstrip("%").replace(",", "").strip(",")
        if not token:
            return None
        if "." in token:
            token = token.rstrip("0").rstrip(".")
        elif len(token) == 1 and not percent:
            return None
        return f"{token}%" if percent else token

    @staticmethod
    def _date_parts(match: re.Match) -> tuple[str, str, str]:
        groups = [g for g in match.groups() if g is not None]
        year, month, day = groups
        return year, month.zfill(2), day.zfill(2)

    @classmethod
    def _dates(cls, text: str) -> list[tuple[str, str, str]]:
        return [cls._date_parts(m) for m in _DATE_RE.finditer(text)]

    @classmethod
    def _ordered(cls, text: str) -> list[str]:
        found: list[str] = [f"{y}-{m}-{d}" for y, m, d in cls._dates(text)]
        for raw in _NUMBER_RE.findall(_DATE_RE.sub(" ", text)):
            token = cls._normalize(raw)
            if token is not None:
                found.append(token)
        return found

    @classmethod
    def numbers(cls, text: str) -> set[str]:
        """비교 대상 수치 집합(정규화 후)."""
        return set(cls._ordered(text))

    @classmethod
    def _known(cls, source: str) -> set[str]:
        known = cls.numbers(source)
        for year, month, day in cls._dates(source):
            # G-1: 원문 날짜 조각 — 0 을 채운 형태(09)와 안 채운 형태(9) 모두
            known.update({year, month, day, month.lstrip("0"), day.lstrip("0")})
        return {token.rstrip("%") for token in known}

    @classmethod
    def invented(cls, source: str, summary: str) -> list[str]:
        """요약에만 있는 수치 — 요약에 나온 순서, 중복 제거."""
        known = cls._known(source)
        result: list[str] = []
        for token in cls._ordered(summary):
            if token.rstrip("%") not in known and token not in result:
                result.append(token)
        return result
