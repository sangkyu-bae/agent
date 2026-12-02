"""약세장 재무 미달 진입 게이트 — 재무 필터를 LLM 점수표에만 맡기지 않는다.

Design Ref: ma-fundamental-gate §3.1 — 판정은 순수 함수. 약세·강한 하락 체제에서
reconcile 후 재무 확인(F1~F4)의 fail 수가 체제별 허용 수를 넘으면 막는다.
no_data 는 세지 않는다. 모드(off/shadow/live)는 판단 시점에 적용한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.value_objects import Regime

GATED_REGIMES = (Regime.BEAR, Regime.STRONG_BEAR)


class FundamentalGateMode(StrEnum):
    """ma_setting.fundamental_gate_mode — off 판정 안 함 · shadow 기록만 · live 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class FundamentalGateAssessment:
    applies: bool
    fails: tuple[str, ...] | None
    """fail 항목 키(정렬). 재무 확인이 없으면 None — 판정 불가."""
    max_fails: int | None
    blocked: bool


def assess_fundamental_gate(
    regime: Regime,
    check: Any,
    max_fails: Mapping[Regime, int],
) -> FundamentalGateAssessment:
    if regime not in GATED_REGIMES:
        return FundamentalGateAssessment(False, None, None, False)
    allowed = max_fails.get(regime, 0)
    if not isinstance(check, Mapping) or not check:
        return FundamentalGateAssessment(True, None, allowed, False)
    fails = tuple(sorted(k for k, v in check.items() if _is_fail(v)))
    return FundamentalGateAssessment(True, fails, allowed, len(fails) > allowed)


def fundamental_gate_reason(a: FundamentalGateAssessment, regime: Regime) -> str:
    """'FUNDAMENTAL_GATE(F2·F3, strong_bear)'."""
    return f"FUNDAMENTAL_GATE({'·'.join(a.fails or ())}, {regime.value})"


def _is_fail(item: Any) -> bool:
    return isinstance(item, Mapping) and item.get("result") == "fail"
