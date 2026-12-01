"""재진입 냉각 — 매수 판단에서 쓰는 조립 (판정 규칙은 domain.reentry).

Design Ref: ma-reentry-guard §2.1·§3.4·§3.5 — 청산 이력 조회 결과 하나로
참고 자료 블록과 게이트 기록을 함께 만든다. 모드는 여기서만 적용한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from src.application.market_analysis.facts import judgement_params
from src.domain.market_analysis.reentry import (
    EXIT_LABELS,
    RecentExit,
    ReentryMode,
    assess_reentry,
    kst_day,
    reentry_reason,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

HISTORY_MAX = 3
LOOKUP_FAILED = "청산 이력 조회 실패"
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class ReentryCheck:
    """게이트에 넘길 사유(live 만)와 gate.reentry 기록(off 면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = field(default=None)

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"reentry": self.record}


def check_reentry(
    exits: Sequence[RecentExit] | None,
    setting: MarketAnalysisSetting,
    now: datetime,
) -> ReentryCheck:
    """exits 가 None 이면 조회 실패 — 판정하지 않는다 (Design §6)."""
    mode = setting.reentry_mode
    if mode == ReentryMode.OFF:
        return ReentryCheck()
    if exits is None:
        return ReentryCheck(record={"mode": mode, "error": LOOKUP_FAILED})
    params = judgement_params(setting)
    a = assess_reentry(
        exits,
        now,
        cooldown_days=params.reentry_cooldown_days,
        max_losses=params.reentry_max_losses,
    )
    record = {
        "mode": mode,
        "losses": a.losses,
        "last_loss_at": a.last_loss_at.isoformat() if a.last_loss_at else None,
        "days_left": a.days_left,
        "cooldown_days": params.reentry_cooldown_days,
        "max_losses": params.reentry_max_losses,
        "would_block": a.blocked,
        "exits": [_exit_dict(e) for e in exits[:HISTORY_MAX]],
    }
    live = a.blocked and mode == ReentryMode.LIVE
    return ReentryCheck((reentry_reason(a),) if live else (), record)


def render_exit_history(
    exits: Sequence[RecentExit] | None, cooldown_days: int
) -> str:
    """§3.5 참고 자료 블록 — 모드와 무관. 없거나 조회 실패면 빈 문자열."""
    if not exits:
        return ""
    head = f"[최근 청산 이력 — 서버 기록. 같은 종목, 최근 {cooldown_days}일]"
    return "\n".join([head, *(_line(e) for e in exits[:HISTORY_MAX])])


def _line(e: RecentExit) -> str:
    label = EXIT_LABELS.get(e.reason or "", e.reason or "사유 없음")
    rate = "—" if e.profit_rate is None else f"{e.profit_rate.quantize(_CENT)}%"
    days = "—" if e.holding_days is None else f"{e.holding_days}일"
    day = kst_day(e.exit_at)
    return f"- {day} 청산 · {label} · 수익률 {rate} · 보유 {days}"


def _exit_dict(e: RecentExit) -> dict[str, Any]:
    return {
        "exit_at": e.exit_at.isoformat(),
        "reason": e.reason,
        "profit_rate": None
        if e.profit_rate is None
        else str(e.profit_rate.quantize(_CENT)),
    }
