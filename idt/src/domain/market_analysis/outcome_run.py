"""사후 성과 갱신 작업의 값 타입과 시작 시각 규칙.

Design Ref: ma-outcome-tracking §2.2, §3.4, §10
- 19:00(KST)은 KIS 일봉이 18:00 에 확정되고 기본 마지막 회차가 그 직후라 정했다.
- 휴장일은 모른다 — 평일이면 시작하고, 새 봉이 없으면 종목 조회 없이 끝난다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum

from src.domain.market_analysis.level_fill import FillLevels
from src.domain.market_analysis.outcome import Outcome, OutcomeStatus, Subject
from src.domain.market_analysis.round import RoundSchedulePolicy

AUTO_FROM = time(19, 0)


class RunTrigger(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"


class RunStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"
    ABANDONED = "abandoned"


@dataclass(frozen=True)
class TrackTarget:
    """측정할 판단 + 지금까지 저장된 값. 첫 측정이면 base_date 가 None."""

    subject: Subject
    board: str | None = None
    base_date: date | None = None
    raw_close: Decimal | None = None
    last_day: date | None = None
    fill: FillLevels | None = None
    """서버가 채웠을 가격 (ma-level-fill-outcome §3.4). 없으면 채움 측정을 안 한다."""
    fill_last_day: date | None = None


@dataclass(frozen=True)
class OutcomeDraft:
    """저장할 결과 한 건."""

    decision_id: int
    symbol: str
    base_price: Decimal
    board: str | None
    raw_close: Decimal | None
    last_day: date
    outcome: Outcome
    status: OutcomeStatus
    status_reason: str | None = None
    fill: FillLevels | None = None


@dataclass(frozen=True)
class RunResult:
    status: RunStatus
    last_day: date | None = None
    targets: int = 0
    saved: int = 0
    failures: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None


def auto_date_at(now_utc: datetime) -> date | None:
    """지금 자동 실행할 날짜(KST). 주말·19:00 전이면 None."""
    kst = RoundSchedulePolicy.to_kst(now_utc)
    if RoundSchedulePolicy.is_weekend(kst.date()) or kst.time() < AUTO_FROM:
        return None
    return kst.date()
