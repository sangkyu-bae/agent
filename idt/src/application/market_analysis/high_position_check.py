"""고점 대비 위치 게이트 — 매수 판단 조립 (판정 규칙은 domain.high_position).

Design Ref: ma-high-position §3.4·§6 — 판단 시점 시세와 이미 계산된 고점만 쓴다.
새 조회는 없다. 사유는 live 만, 기록은 off 가 아니고 그 체제에 기준이 있을 때.
시세·고점을 모르거나 봉이 모자라면 막지 않고 오류만 기록한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from src.application.market_analysis.facts import judgement_params
from src.domain.market_analysis.high_position import (
    HighPositionMode,
    assess_high_position,
    high_position_reason,
    threshold_for,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

NO_QUOTE = "시세 없음"
NO_HIGH = "고점 없음"
BARS_SHORT = "봉 부족"
CHECK_FAILED = "판정 실패"


@dataclass(frozen=True)
class HighPositionCheck:
    """게이트에 넘길 사유(live 만)와 gate.high_position 기록(없으면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"high_position": self.record}


def high_position_mode(setting: MarketAnalysisSetting) -> HighPositionMode:
    try:
        return HighPositionMode(setting.high_position_mode)
    except ValueError:
        return HighPositionMode.OFF


def check_high_position(
    regime: str,
    price: Decimal | None,
    high: Decimal | None,
    bars: int | None,
    setting: MarketAnalysisSetting,
) -> HighPositionCheck:
    mode = high_position_mode(setting)
    threshold = threshold_for(regime, setting.high_position_by_regime)
    if mode is HighPositionMode.OFF or threshold is None:
        return HighPositionCheck()
    if price is None:
        return _error(mode, regime, NO_QUOTE, bars)
    if high is None or high <= 0:
        return _error(mode, regime, NO_HIGH, bars)
    if bars is None or bars < judgement_params(setting).high_position_min_bars:
        return _error(mode, regime, BARS_SHORT, bars)
    result = assess_high_position(price, high, threshold)
    live = mode is HighPositionMode.LIVE and result.would_block
    return HighPositionCheck(
        reasons=(high_position_reason(result.pct, threshold),) if live else (),
        # 정상 기록에는 error 키를 두지 않는다 — 판단 장치 표가 키 존재로 오류를 센다
        record={
            "mode": mode.value,
            "regime": regime,
            "pct": float(result.pct),
            "high": str(high),
            "bars": bars,
            "threshold": float(threshold),
            "would_block": result.would_block,
        },
    )


def failed_check(regime: str, setting: MarketAnalysisSetting) -> HighPositionCheck:
    """판정 중 예상 밖 예외 — 막지 않고 오류만 기록한다."""
    mode = high_position_mode(setting)
    if (
        mode is HighPositionMode.OFF
        or threshold_for(regime, setting.high_position_by_regime) is None
    ):
        return HighPositionCheck()
    return _error(mode, regime, CHECK_FAILED, None)


def _error(
    mode: HighPositionMode, regime: str, error: str, bars: int | None
) -> HighPositionCheck:
    record: dict[str, Any] = {"mode": mode.value, "regime": regime}
    if bars is not None:
        record["bars"] = bars
    return HighPositionCheck(record={**record, "error": error})
