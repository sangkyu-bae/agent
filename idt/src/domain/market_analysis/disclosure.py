"""보유 중 공시 — 중대 공시 판별과 조회 기간.

Design Ref: ma-sell-disclosures §3 — 판별은 코드(보고서명 키워드)가 하고 표시만 한다.
청산 규칙(ExitPolicy)은 바꾸지 않는다. 매도 여부는 매도 판단 에이전트가 정한다.
키워드 표는 DART 보고서명 형식을 보고 새로 정했다(prism-insight 표를 옮기지 않음).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from src.domain.market_analysis.round import RoundSchedulePolicy


class DisclosureCategory(StrEnum):
    DELISTING = "delisting"
    TRADING_HALT = "trading_halt"
    ADMIN_ISSUE = "admin_issue"
    TENDER_OFFER = "tender_offer"
    AUDIT_OPINION = "audit_opinion"
    INSOLVENCY = "insolvency"
    DEFAULT = "default"
    MISCONDUCT = "misconduct"
    UNFAITHFUL = "unfaithful"


# 매도 참고 자료 블록 제목 — 지침(default_prompts)이 같은 이름으로 가리킨다
CRITICAL_HEADER = "[중대 공시 — 서버 판별]"

CATEGORY_LABEL: dict[DisclosureCategory, str] = {
    DisclosureCategory.DELISTING: "상장폐지",
    DisclosureCategory.TRADING_HALT: "매매거래정지",
    DisclosureCategory.ADMIN_ISSUE: "관리종목·투자주의환기",
    DisclosureCategory.TENDER_OFFER: "공개매수",
    DisclosureCategory.AUDIT_OPINION: "감사의견 비적정",
    DisclosureCategory.INSOLVENCY: "회생·파산",
    DisclosureCategory.DEFAULT: "부도·거래정지(은행)·영업정지",
    DisclosureCategory.MISCONDUCT: "횡령·배임",
    DisclosureCategory.UNFAITHFUL: "불성실공시법인",
}

# 위에서부터 첫 일치. 제목은 공백을 지운 뒤 부분 일치로 본다.
_KEYWORDS: tuple[tuple[DisclosureCategory, tuple[str, ...]], ...] = (
    (DisclosureCategory.DELISTING, ("상장폐지",)),
    (DisclosureCategory.TRADING_HALT, ("매매거래정지", "거래정지")),
    (DisclosureCategory.ADMIN_ISSUE, ("관리종목", "투자주의환기종목")),
    (DisclosureCategory.TENDER_OFFER, ("공개매수",)),
    (
        DisclosureCategory.AUDIT_OPINION,
        ("의견거절", "부적정의견", "한정의견", "감사의견비적정"),
    ),
    (DisclosureCategory.INSOLVENCY, ("회생절차", "파산")),
    (
        DisclosureCategory.DEFAULT,
        ("부도", "은행거래정지", "당좌거래정지", "영업정지"),
    ),
    (DisclosureCategory.MISCONDUCT, ("횡령", "배임")),
    (DisclosureCategory.UNFAITHFUL, ("불성실공시법인",)),
)
# 은행·당좌 거래정지는 부도 범주다 — 매매거래정지로 읽지 않는다
_NOT_TRADING_HALT = ("은행거래정지", "당좌거래정지")
# 사유가 풀리거나 끝난 공시는 일반 (analysis G4: 철회·종결·종료 추가)
_RELEASE_WORDS = ("해제", "해소", "재개", "철회", "종결", "종료")
_PREFIX = re.compile(r"^\s*(\[[^\]]*\]\s*)+")


@dataclass(frozen=True)
class DisclosureItem:
    date: date
    title: str
    filer: str
    rcept_no: str


@dataclass(frozen=True)
class Flagged:
    item: DisclosureItem
    category: DisclosureCategory
    corrected: bool


class DisclosureStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    FAILED = "failed"
    OFF = "off"


@dataclass(frozen=True)
class DisclosureCheck:
    status: DisclosureStatus
    since: date | None = None
    items: tuple[DisclosureItem, ...] = ()
    critical: tuple[Flagged, ...] = ()
    truncated: bool = False
    error_code: str | None = None

    def to_gate(self) -> dict:
        """§3.3 — ma_decision.gate["disclosures"]."""
        return {
            "status": self.status.value,
            "since": self.since.isoformat() if self.since else None,
            "count": len(self.items),
            "truncated": self.truncated,
            "error": self.error_code,
            "critical": [
                {
                    "date": f.item.date.isoformat(),
                    "category": f.category.value,
                    "title": f.item.title,
                    "rcept_no": f.item.rcept_no,
                    "corrected": f.corrected,
                }
                for f in self.critical
            ],
        }


class DisclosureAlertPolicy:
    MAX_DAYS = 30

    @staticmethod
    def entry_day(entry_at: datetime) -> date:
        return RoundSchedulePolicy.to_kst(entry_at).date()

    @staticmethod
    def window_days(entry_at: datetime, now: datetime) -> int:
        """DART 조회 일수 — 시작일 = 서울 오늘 − days. 1~30."""
        today = RoundSchedulePolicy.to_kst(now).date()
        elapsed = (today - DisclosureAlertPolicy.entry_day(entry_at)).days
        return max(1, min(DisclosureAlertPolicy.MAX_DAYS, elapsed))

    @staticmethod
    def since_entry(
        items: Iterable[DisclosureItem], entry_at: datetime
    ) -> tuple[DisclosureItem, ...]:
        """진입일(KST, 당일 포함) 이전 공시를 뺀다. 순서는 유지한다."""
        day = DisclosureAlertPolicy.entry_day(entry_at)
        return tuple(i for i in items if i.date >= day)

    @staticmethod
    def classify(title: str) -> tuple[DisclosureCategory | None, bool]:
        """(중대 범주 또는 None, 정정 접두어 여부)."""
        corrected = bool(_PREFIX.match(title))
        text = "".join(_PREFIX.sub("", title).split())  # 모든 유니코드 공백 제거
        if any(word in text for word in _RELEASE_WORDS):
            return None, corrected
        for category, words in _KEYWORDS:
            if _matches(category, text, words):
                return category, corrected
        return None, corrected

    @staticmethod
    def flag_all(items: Iterable[DisclosureItem]) -> tuple[Flagged, ...]:
        flagged = []
        for item in items:
            category, corrected = DisclosureAlertPolicy.classify(item.title)
            if category is not None:
                flagged.append(Flagged(item, category, corrected))
        return tuple(flagged)


def _matches(category: DisclosureCategory, text: str, words: tuple[str, ...]) -> bool:
    if category is DisclosureCategory.TRADING_HALT:
        for other in _NOT_TRADING_HALT:
            text = text.replace(other, "")
    return any(word in text for word in words)
