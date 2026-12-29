"""고점 대비 위치 — 최근 고점에서 크게 내려온 종목인지 판정한다.

Design Ref: ma-high-position §3.1 — 판정은 순수 함수. 판단 시점 현재가를 최근 250봉
장중 고가 최고와 비교한다. 기준(%)은 체제별이고, 기준이 없는 체제는 판정하지 않는다.
모드(off/shadow/live)와 최소 봉 수는 application 이 적용한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum

_HUNDRED = Decimal(100)
_CENT = Decimal("0.01")


class HighPositionMode(StrEnum):
    """ma_setting.high_position_mode — off 판정 안 함 · shadow 기록만 · live 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class HighPosition:
    pct: Decimal
    """소수 둘째 자리에서 버린 비율 — 69.996 이 '70.00 인데 막힘'으로 보이지 않게."""
    would_block: bool
    """버리기 전 비율이 기준보다 낮음. 같으면 통과."""


def threshold_for(
    regime: str | None, by_regime: Mapping[str, Decimal]
) -> Decimal | None:
    """체제의 최소 비율(%). None 이면 판정하지 않는다."""
    return by_regime.get(regime) if regime else None


def assess_high_position(
    price: Decimal, high: Decimal, threshold: Decimal
) -> HighPosition:
    """high 는 0 보다 커야 한다 — 부르는 쪽이 확인한다."""
    pct = price / high * _HUNDRED
    return HighPosition(
        pct=pct.quantize(_CENT, rounding=ROUND_DOWN), would_block=pct < threshold
    )


def high_position_reason(pct: Decimal, threshold: Decimal) -> str:
    return f"HIGH_POSITION({pct}<{threshold.normalize():f})"
