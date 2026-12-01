"""손실 청산 후 재진입 냉각 — 같은 종목에 곧바로 다시 들어가 또 잃는 것을 막는다.

Design Ref: ma-reentry-guard §3.1 — 판정은 순수 함수. 청산 사유와 무관하게
실현 손실이면 센다. 모드(off/shadow/live)는 판단 시점에 적용한다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from src.domain.market_analysis.round import KST_OFFSET

EXIT_LABELS = {
    "stop": "손절가 도달",
    "trail": "트레일링 스톱",
    "trend": "추세 약화",
    "judge": "매도 판단",
    "target": "목표가 도달",
}
_DAY = timedelta(days=1)


class ReentryMode(StrEnum):
    """ma_setting.reentry_mode — off 판정 안 함 · shadow 기록만 · live 게이트 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class RecentExit:
    exit_at: datetime
    reason: str | None
    profit_rate: Decimal | None
    holding_days: int | None
    entry_price: Decimal
    exit_price: Decimal | None

    @property
    def is_loss(self) -> bool:
        """Plan FR-01 — 수익률 < 0, 수익률이 없으면 청산가 < 진입가."""
        if self.profit_rate is not None:
            return self.profit_rate < 0
        return self.exit_price is not None and self.exit_price < self.entry_price


@dataclass(frozen=True)
class ReentryAssessment:
    losses: int
    last_loss_at: datetime | None
    days_left: int | None
    blocked: bool


def assess_reentry(
    exits: Sequence[RecentExit],
    now: datetime,
    *,
    cooldown_days: int,
    max_losses: int,
) -> ReentryAssessment:
    """냉각 기간(경계 포함) 안의 손실 청산이 max_losses 회 이상이면 막는다."""
    window = cooldown_days * _DAY
    losses = [e.exit_at for e in exits if e.is_loss and now - e.exit_at <= window]
    if not losses:
        return ReentryAssessment(0, None, None, False)
    last = max(losses)
    if len(losses) < max_losses:
        return ReentryAssessment(len(losses), last, None, False)
    left = max(math.ceil((last + window - now) / _DAY), 1)
    return ReentryAssessment(len(losses), last, left, True)


def kst_day(at: datetime) -> str:
    """표시용 한국 날짜 — 저장·비교는 naive UTC 그대로 (Analysis G-1)."""
    return (at + KST_OFFSET).date().isoformat()


def reentry_reason(a: ReentryAssessment) -> str:
    """'RECENT_LOSS_EXIT(1회, 마지막 2026-11-26, 11일 남음)' — 날짜는 KST."""
    last = kst_day(a.last_loss_at) if a.last_loss_at else "-"
    return f"RECENT_LOSS_EXIT({a.losses}회, 마지막 {last}, {a.days_left}일 남음)"
