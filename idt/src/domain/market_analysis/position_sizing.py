"""진입 비중 정책 — 게이트를 통과한 진입을 몇 슬롯으로 열지 정한다.

Design Ref: ma-position-sizing §3.1 — 진입 여부(EntryGatePolicy)와 진입 크기를 나눈다.
약세 체제이거나 점수가 최소 점수(+여유) 이하이면 설정 비중으로 줄인다.
사유가 여러 개여도 더 줄이지 않는다 (Plan FR-03).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

FULL_WEIGHT = Decimal("1.000")
_WEIGHT_Q = Decimal("0.001")  # ma_position.slot_weight NUMERIC(4,3)
WEAK_REGIMES = frozenset({Regime.BEAR, Regime.STRONG_BEAR})
REGIME_WEAK = "REGIME_WEAK"
SCORE_BOUNDARY = "SCORE_BOUNDARY"


class SizingMode(StrEnum):
    """ma_setting.position_sizing_mode — off 안 함 · shadow 기록만 · live 적용."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class SizingResult:
    weight: Decimal
    """정책이 정한 비중 (소수 3자리)."""
    reasons: tuple[str, ...]
    score: int
    """게이트가 쓴 보정 점수."""
    min_score: int


def decide_slot_weight(
    *, regime: Regime, score: int, setting: MarketAnalysisSetting
) -> SizingResult:
    """Plan FR-01~03 — 약세 체제 또는 score <= 최소 + 여유 이면 축소 비중."""
    minimum = setting.min_score(regime.value)
    reasons: list[str] = []
    if regime in WEAK_REGIMES:
        reasons.append(REGIME_WEAK)
    if score <= minimum + setting.sizing_score_margin:
        reasons.append(SCORE_BOUNDARY)
    weight = setting.reduced_slot_weight if reasons else FULL_WEIGHT
    return SizingResult(weight.quantize(_WEIGHT_Q), tuple(reasons), score, minimum)


def applied_weight(result: SizingResult, mode: str) -> Decimal:
    """live 만 정책 비중을 쓴다 — off·shadow 는 1슬롯 (Plan FR-04)."""
    return result.weight if mode == SizingMode.LIVE else FULL_WEIGHT


def sizing_record(result: SizingResult, mode: str, *, margin: int) -> dict[str, Any]:
    """ma_decision.gate.sizing (Design §3.4) — 숫자는 문자열."""
    return {
        "mode": mode,
        "weight": str(result.weight),
        "applied": str(applied_weight(result, mode)),
        "reasons": list(result.reasons),
        "score": result.score,
        "min_score": result.min_score,
        "margin": margin,
    }
