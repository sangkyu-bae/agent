"""정기보고서 선택 규칙 — 날짜로 재무 근거에 쓸 (연도, 보고서)를 정한다.

Design Ref: dart-latest-financials §3.1 — 종목 분석은 전년 사업보고서만 불러
12월에도 11개월 지난 재무로 판단했다. 최신 정기보고서를 함께 쓰되,
어느 보고서인지는 코드가 정한다.

- 12월 결산 법인의 법정 제출 기한 다음 날부터 그 보고서를 쓴다
  (사업보고서 3/31, 1분기 5/15, 반기 8/14, 3분기 11/14). 법정 기한이라 설정값이 아니다.
- 기한 직후 미제출 종목이 있으므로 최신·연간 모두 바로 앞 보고서로 한 번 내려갈 수 있다.
- 최신이 연간과 같으면(4/1~5/15) 최신 근거를 따로 부르지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class FilingKind(StrEnum):
    """DART MCP get_financials 의 report 값과 같다."""

    ANNUAL = "annual"
    Q1 = "q1"
    HALF = "half"
    Q3 = "q3"


_ORDER = (FilingKind.Q1, FilingKind.HALF, FilingKind.Q3)

_PERIOD_END = {
    FilingKind.Q1: (3, 31),
    FilingKind.HALF: (6, 30),
    FilingKind.Q3: (9, 30),
    FilingKind.ANNUAL: (12, 31),
}

_LABEL = {
    FilingKind.Q1: "1분기보고서 (1~3월)",
    FilingKind.HALF: "반기보고서 (1~6월 누적)",
    FilingKind.Q3: "3분기보고서 (1~9월 누적)",
    FilingKind.ANNUAL: "사업보고서 (연간)",
}

# (월, 일) 이 날부터 그 해의 해당 보고서를 쓴다 — 늦은 것부터 본다
_AVAILABLE_FROM = (
    ((11, 15), FilingKind.Q3),
    ((8, 15), FilingKind.HALF),
    ((5, 16), FilingKind.Q1),
)
_ANNUAL_FROM = (4, 1)


@dataclass(frozen=True)
class FilingPeriod:
    year: int
    kind: FilingKind

    @property
    def is_interim(self) -> bool:
        """분기·반기 보고서 — 손익을 누적 대 전년 같은 기간 누적으로 비교한다."""
        return self.kind is not FilingKind.ANNUAL

    def previous(self) -> FilingPeriod:
        """바로 앞 정기보고서. 1분기·사업보고서 앞은 전년 사업보고서."""
        if self.kind is FilingKind.ANNUAL or self.kind is FilingKind.Q1:
            return FilingPeriod(self.year - 1, FilingKind.ANNUAL)
        return FilingPeriod(self.year, _ORDER[_ORDER.index(self.kind) - 1])

    def period_end(self) -> date:
        """재무상태표 기준일 — 결산월이 다른 법인을 걸러 낼 때 쓴다."""
        month, day = _PERIOD_END[self.kind]
        return date(self.year, month, day)

    def label(self) -> str:
        return f"{self.year} {_LABEL[self.kind]}"

    def tool_args(self, symbol: str) -> dict[str, str | int]:
        return {"symbol": symbol, "year": self.year, "report": self.kind.value}


@dataclass(frozen=True)
class FilingTargets:
    annual: FilingPeriod
    annual_fallback: FilingPeriod
    latest: FilingPeriod | None
    """연간과 같으면 None — 따로 부르지 않는다."""
    latest_fallback: FilingPeriod | None
    """내려간 보고서가 연간과 같으면 None."""


def _latest_available(today: date) -> FilingPeriod:
    month_day = (today.month, today.day)
    for start, kind in _AVAILABLE_FROM:
        if month_day >= start:
            return FilingPeriod(today.year, kind)
    if month_day >= _ANNUAL_FROM:
        return FilingPeriod(today.year - 1, FilingKind.ANNUAL)
    return FilingPeriod(today.year - 1, FilingKind.Q3)


def _unless(period: FilingPeriod, same_as: FilingPeriod) -> FilingPeriod | None:
    return None if period == same_as else period


def filing_targets(today: date) -> FilingTargets:
    """today(KST 거래일) 기준 연간·최신 근거의 조회 대상과 한 단계 앞 보고서."""
    annual = FilingPeriod(today.year - 1, FilingKind.ANNUAL)
    latest = _unless(_latest_available(today), annual)
    return FilingTargets(
        annual=annual,
        annual_fallback=annual.previous(),
        latest=latest,
        latest_fallback=_unless(latest.previous(), annual) if latest else None,
    )
