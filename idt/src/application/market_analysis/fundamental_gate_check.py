"""약세장 재무 미달 게이트 — 매수 판단 조립 (판정 규칙은 domain.fundamental_gate).

Design Ref: ma-fundamental-gate §3.5 — reconcile 후 재무 확인으로 판정하고,
모드는 여기서만 적용한다. 재진입 냉각(reentry_check)과 같은 모양.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.application.market_analysis.facts import judgement_params
from src.domain.market_analysis.fundamental_gate import (
    FundamentalGateMode,
    assess_fundamental_gate,
    fundamental_gate_reason,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime


@dataclass(frozen=True)
class FundamentalGateCheck:
    """게이트에 넘길 사유(live 만)와 gate.fundamental_gate 기록(off 면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"fundamental_gate": self.record}


def check_fundamental_gate(
    check: Any, regime: Regime, setting: MarketAnalysisSetting
) -> FundamentalGateCheck:
    mode = setting.fundamental_gate_mode
    if mode == FundamentalGateMode.OFF:
        return FundamentalGateCheck()
    params = judgement_params(setting)
    allowed = {
        Regime.BEAR: params.fundamental_max_fails_bear,
        Regime.STRONG_BEAR: params.fundamental_max_fails_strong_bear,
    }
    a = assess_fundamental_gate(regime, check, allowed)
    record = {
        "mode": mode,
        "regime": regime.value,
        "applies": a.applies,
        "fails": None if a.fails is None else list(a.fails),
        "max_fails": a.max_fails,
        "would_block": a.blocked,
    }
    live = a.blocked and mode == FundamentalGateMode.LIVE
    return FundamentalGateCheck(
        (fundamental_gate_reason(a, regime),) if live else (), record
    )
