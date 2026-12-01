"""시장 브리프 high 리스크 검증 — 업종 수 · 원문 인용 · 업종 언급 (순수 규칙).

Design Ref: macro-brief-high-scope §3.1.
LLM 이 매긴 high 는 코드가 검색 원문으로 확인한 경우에만 감점(−1)에 쓴다.
날짜 원문 대조(macro_brief._written_in)와 같은 방식이다.
- 업종이 많으면 시장 전체 사건으로 본다 (실측: 기준금리 인상 → 5개 업종 high).
- 인용은 원문에 그대로 있어야 하고, 인용에 업종명·별칭이 나온 업종만 감점 대상이다.
통과하지 못하면 이벤트는 남기고 심각도만 medium 으로 낮춘다.
별칭·기준 수치는 이 프로젝트에서 새로 정했다(prism-insight 문장·수치를 옮기지 않음).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

AGGREGATE_SECTORS = frozenset({"제조"})
"""하위 업종을 묶은 집계 지수 — 순위·중앙값·high 업종 수에서 뺀다."""

_QUOTES = re.compile(r"[\"'‘’“”「」『』`]")
_SPACES = re.compile(r"\s+")
_ESCAPES = re.compile(r"\\([\"\\/nrtbf])")
_EDGES = " .,;:!?·-–—()[]"
_ASCII = re.compile(r"[a-z0-9 .&-]+")


class DowngradeCode(StrEnum):
    TOO_MANY_SECTORS = "TOO_MANY_SECTORS"
    """집계 지수를 뺀 피해 업종이 상한을 넘음 — 시장 전체 사건."""
    EVIDENCE_MISSING = "EVIDENCE_MISSING"
    """근거 인용이 없거나 조각이 너무 짧음."""
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
    """인용이 검색 원문에 없음."""
    SECTOR_NOT_IN_EVIDENCE = "SECTOR_NOT_IN_EVIDENCE"
    """인용에 피해 업종명·별칭이 하나도 없음."""


@dataclass(frozen=True)
class HighRiskVerdict:
    severity: str
    """최종 심각도 — high 유지 또는 medium."""
    downgrade: DowngradeCode | None
    confirmed_sectors: tuple[str, ...]
    """high 를 유지할 때 인용에서 확인된 업종. 아니면 ()."""


# 업종명 자체(가운뎃점·공백을 뺀 표기 포함)는 자동으로 별칭이다.
SECTOR_ALIASES: dict[str, tuple[str, ...]] = {
    "음식료·담배": ("식품", "음료", "주류", "담배", "food", "beverage", "tobacco"),
    "섬유·의류": ("섬유", "의류", "패션", "textile", "apparel"),
    "종이·목재": ("제지", "종이", "목재", "paper"),
    "화학": (
        "석유화학", "정유", "chemical", "chemicals", "petrochemical",
        "refiner", "refiners",
    ),
    "제약": ("바이오", "의약품", "pharma", "pharmaceutical", "biotech"),
    "비금속": ("시멘트", "유리", "cement"),
    "금속": ("철강", "비철", "steel", "steelmaker", "metal", "metals"),
    "기계·장비": ("기계", "장비", "machinery", "equipment"),
    "전기·전자": (
        "전자", "반도체", "디스플레이", "배터리", "이차전지", "2차전지",
        "semiconductor", "semiconductors", "chip", "chips", "chipmaker", "chipmakers",
        "electronics", "display", "battery", "batteries",
    ),
    "의료·정밀기기": ("의료기기", "정밀기기", "medical device", "medical devices"),
    "운송장비·부품": (
        "자동차", "조선", "운송장비", "자동차부품", "auto", "automaker", "automakers",
        "shipbuilder", "shipbuilders", "shipbuilding",
    ),
    "유통": (
        "소매", "백화점", "편의점", "대형마트", "면세점", "이커머스",
        "retail", "retailer", "retailers", "e-commerce",
    ),
    "전기·가스": (
        "전력", "가스", "한전", "유틸리티", "utility", "utilities", "electricity",
    ),
    "건설": ("건설사", "주택건설", "시공", "construction", "builder", "builders"),
    "운송·창고": (
        "해운", "항공", "물류", "택배", "운송",
        "shipping", "airline", "airlines", "logistics",
    ),
    "통신": ("이동통신", "통신사", "telecom", "telecoms"),
    "금융": ("은행", "금융지주", "bank", "banks", "banking", "lender", "lenders"),
    "증권": ("증권사", "brokerage", "brokerages", "securities"),
    "보험": ("보험사", "insurer", "insurers", "insurance"),
    "일반서비스": (),
    "제조": ("제조업", "manufacturing"),
    "부동산": ("리츠", "주택시장", "real estate", "property", "reit", "reits"),
    "IT 서비스": ("소프트웨어", "인터넷", "플랫폼", "software", "internet"),
    "오락·문화": (
        "엔터", "게임", "콘텐츠", "카지노", "레저", "entertainment", "gaming",
    ),
    "기타제조": (),
    "출판·매체복제": ("출판", "publishing"),
}  # fmt: skip

# 별칭을 찾기 전에 인용에서 지우는 말 — 업종이 아니라 기관·다른 업종을 가리킨다.
SECTOR_EXCLUSIONS: dict[str, tuple[str, ...]] = {
    "금속": ("비금속",),
    "기계·장비": ("운송장비",),
    "운송·창고": ("운송장비",),
    "전기·전자": ("전자담배",),
    "금융": (
        "금융당국", "금융위원회", "금융위", "금융감독원", "금감원",
        "금융시장", "금융통화위원회", "금통위",
    ),
    "증권": ("증권가",),
    "보험": ("건강보험",),
}  # fmt: skip


def _unescape(match: re.Match[str]) -> str:
    char = match.group(1)
    return " " if char in "nrtbf" else char


def unescape_research(text: str | None) -> str:
    """검색 원문의 JSON 이스케이프를 푼다 (analysis G-1).

    검색 결과가 payload 면 원문은 json.dumps 문자열이라 기사 속 따옴표·줄바꿈이
    백슬래시 이스케이프로 남는다. 한 번에 풀어야 이스케이프된 백슬래시 뒤의 글자를
    줄바꿈으로 잘못 읽지 않는다. 인용(evidence)은 LLM JSON 을 파서가 이미 풀었으므로
    원문에만 쓴다.
    """
    return _ESCAPES.sub(_unescape, text or "")


def normalize(text: str | None) -> str:
    """NFKC → 소문자 → 따옴표 제거 → 공백 한 칸 (말줄임 '…' 은 NFKC 로 '...')."""
    folded = unicodedata.normalize("NFKC", text or "").lower()
    return _SPACES.sub(" ", _QUOTES.sub("", folded)).strip()


def quote_pieces(evidence: str | None) -> tuple[str, ...]:
    """말줄임으로 나눈 인용 조각 (양끝 구두점 제거, 빈 조각 제외)."""
    pieces = (p.strip(_EDGES) for p in normalize(evidence).split("..."))
    return tuple(p for p in pieces if p)


def _names(sector: str) -> tuple[str, ...]:
    variants = (sector, sector.replace("·", ""), sector.replace(" ", ""))
    return tuple(normalize(n) for n in (*variants, *SECTOR_ALIASES.get(sector, ())))


def _found(alias: str, text: str) -> bool:
    if _ASCII.fullmatch(alias):
        return (
            re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text) is not None
        )
    return alias in text


def mentioned_sectors(sectors: Sequence[str], evidence: str | None) -> tuple[str, ...]:
    """인용에 이름·별칭이 나온 업종 (입력 순서 유지)."""
    text = normalize(evidence)
    out: list[str] = []
    for sector in sectors:
        cleaned = text
        for word in SECTOR_EXCLUSIONS.get(sector, ()):
            cleaned = cleaned.replace(normalize(word), " ")
        if any(_found(alias, cleaned) for alias in _names(sector)):
            out.append(sector)
    return tuple(out)


class HighRiskPolicy:
    MAX_HIGH_SECTORS = 2
    MIN_QUOTE_CHARS = 15
    EVIDENCE_MAX = 300

    @staticmethod
    def verify(
        *,
        severity: str,
        sectors: Sequence[str],
        evidence: str | None,
        research_text: str,
    ) -> HighRiskVerdict:
        """design §3.1 판정 순서 — 첫 실패에서 medium 으로 낮춘다.

        high 가 아니면 그대로 둔다.
        """
        if severity != "high":
            return HighRiskVerdict(severity, None, ())
        counted = [s for s in sectors if s not in AGGREGATE_SECTORS]
        if len(counted) > HighRiskPolicy.MAX_HIGH_SECTORS:
            return _downgraded(DowngradeCode.TOO_MANY_SECTORS)
        pieces = quote_pieces(evidence)
        if not pieces or any(len(p) < HighRiskPolicy.MIN_QUOTE_CHARS for p in pieces):
            return _downgraded(DowngradeCode.EVIDENCE_MISSING)
        source = normalize(unescape_research(research_text))
        if not all(p in source for p in pieces):
            return _downgraded(DowngradeCode.EVIDENCE_NOT_FOUND)
        confirmed = mentioned_sectors(sectors, evidence)
        if not confirmed:
            return _downgraded(DowngradeCode.SECTOR_NOT_IN_EVIDENCE)
        return HighRiskVerdict("high", None, confirmed)


def _downgraded(code: DowngradeCode) -> HighRiskVerdict:
    return HighRiskVerdict("medium", code, ())
