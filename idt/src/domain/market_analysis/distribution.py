"""시장 분산일 — 지수가 거래량을 늘리며 내린 날을 세어 신규 매수를 멈춘다.

Design Ref: ma-distribution-days §3.1 — 판정은 순수 함수. 확정 봉끼리 비교해
종가가 전일 대비 decline_pct% 이상 내리고 거래량이 전일보다 많은 날을 최근
window 개 봉에서 센다. 장중 잠정 봉은 거래량이 확정되지 않아 뺀다.
모드(off/shadow/live)와 기준은 판단 시점에 적용한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

INSUFFICIENT_BARS = "insufficient_bars"
_HUNDRED = Decimal(100)


class DistributionMode(StrEnum):
    """ma_setting.distribution_mode — off 판정 안 함 · shadow 기록만 · live 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class IndexBar:
    day: str
    """YYYY-MM-DD."""
    close: Decimal
    volume: int | None
    """없거나 0 이하면 None."""
    provisional: bool


IndexBars = tuple[IndexBar, ...]
"""날짜 오름차순."""


@dataclass(frozen=True)
class DistributionAssessment:
    count: int | None
    """판정 불가면 None."""
    days: tuple[str, ...]
    would_block: bool
    reason_code: str | None


def _is_distribution(prev: IndexBar, bar: IndexBar, decline_pct: Decimal) -> bool:
    if prev.volume is None or bar.volume is None or prev.close <= 0:
        return False
    change = (bar.close / prev.close - 1) * _HUNDRED
    return change <= -decline_pct and bar.volume > prev.volume


def distribution_days(
    bars: IndexBars, *, window: int, decline_pct: Decimal
) -> tuple[str, ...] | None:
    """최근 window 개 확정 봉 중 분산일 날짜. 확정 봉이 window+1 개 미만이면 None."""
    confirmed = [b for b in bars if not b.provisional]
    if len(confirmed) < window + 1:
        return None
    recent = confirmed[-(window + 1) :]
    return tuple(
        bar.day
        for prev, bar in zip(recent, recent[1:], strict=False)
        if _is_distribution(prev, bar, decline_pct)
    )


def assess_distribution(
    bars: IndexBars, *, window: int, decline_pct: Decimal, threshold: int
) -> DistributionAssessment:
    days = distribution_days(bars, window=window, decline_pct=decline_pct)
    if days is None:
        return DistributionAssessment(None, (), False, INSUFFICIENT_BARS)
    return DistributionAssessment(len(days), days, len(days) >= threshold, None)


def distribution_reason(index: str, count: int, window: int) -> str:
    return f"DISTRIBUTION_DAYS({index} {count}/{window})"


def index_for_board(board: str | None) -> str:
    """매수 대상 시장 → 셀 지수. 코스닥만 KOSDAQ, 그 밖(코스피·모름)은 KOSPI."""
    return "KOSDAQ" if board == "kosdaq" else "KOSPI"
