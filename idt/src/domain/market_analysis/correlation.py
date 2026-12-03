"""보유 종목 가격 동반 등락 — 섹터 이름이 아니라 실제 가격 움직임으로 보유 집중을 잰다.

Design Ref: ma-correlation-guard §3.1 — 계산·판정은 순수 함수(표준 라이브러리).
매수 대상과 보유 종목의 같은 날짜 일간 수익률 중 최근 window 개로 피어슨 상관을
구한다. 겹치는 날이 min_overlap 미만이거나 분산이 0 이면 판정하지 않는다.
모드(off/shadow/live)는 판단 시점에 적용한다.
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

Closes = tuple[tuple[str, float], ...]
"""(YYYY-MM-DD, 종가) — 날짜 오름차순, 확정 봉만."""

INSUFFICIENT = "insufficient"
BARS_UNAVAILABLE = "bars_unavailable"
_EPS = 1e-9


class CorrelationMode(StrEnum):
    """ma_setting.correlation_mode — off 판정 안 함 · shadow 기록만 · live 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class PairCorrelation:
    symbol: str
    corr: float | None
    """소수 2자리. 판정 불가면 None."""
    overlap: int
    note: str | None


@dataclass(frozen=True)
class CorrelationAssessment:
    pairs: tuple[PairCorrelation, ...]
    correlated: tuple[str, ...]
    would_block: bool
    reason: str | None


def daily_returns(closes: Closes) -> dict[str, float]:
    """날짜 → 전 봉 대비 수익률. 전 봉 종가가 0 이하면 그 날은 뺀다."""
    out: dict[str, float] = {}
    for (_, prev), (day, close) in zip(closes, closes[1:], strict=False):
        if prev > 0:
            out[day] = close / prev - 1
    return out


def pair_correlation(
    target: Closes, held: Closes | None, *, window: int, min_overlap: int
) -> tuple[float | None, int, str | None]:
    """(상관, 겹친 수익률 수, 판정 불가 사유)."""
    if held is None:
        return None, 0, BARS_UNAVAILABLE
    a, b = daily_returns(target), daily_returns(held)
    days = sorted(set(a) & set(b))[-window:]
    if len(days) < min_overlap:
        return None, len(days), INSUFFICIENT
    try:
        corr = statistics.correlation([a[d] for d in days], [b[d] for d in days])
    except statistics.StatisticsError:
        return None, len(days), INSUFFICIENT
    return corr, len(days), None


def assess_correlation(
    target: Closes,
    held: Mapping[str, Closes | None],
    *,
    window: int,
    threshold: float,
    max_held: int,
) -> CorrelationAssessment:
    """보유 종목별 상관 → 묶음(상관 ≥ 문턱)·막힘(묶음 수 ≥ 한도)·사유."""
    min_overlap = window * 2 // 3
    raw: list[tuple[str, float | None, int, str | None]] = [
        (
            symbol,
            *pair_correlation(target, closes, window=window, min_overlap=min_overlap),
        )
        for symbol, closes in held.items()
    ]
    raw.sort(key=lambda r: (r[1] is None, -(r[1] or 0.0), r[0]))
    # 문턱 포함 — 부동소수 오차(1.0 이 0.9999…)로 경계가 빠지지 않게 여유를 둔다
    correlated = tuple(
        s for s, c, _, _ in raw if c is not None and c >= threshold - _EPS
    )
    pairs = tuple(
        PairCorrelation(s, None if c is None else round(c, 2), n, note)
        for s, c, n, note in raw
    )
    would_block = len(correlated) >= max_held
    return CorrelationAssessment(
        pairs=pairs,
        correlated=correlated,
        would_block=would_block,
        reason=_reason(pairs, correlated) if would_block else None,
    )


def _reason(pairs: tuple[PairCorrelation, ...], correlated: tuple[str, ...]) -> str:
    picked = [p for p in pairs if p.symbol in correlated]
    body = ", ".join(f"{p.symbol} {p.corr:.2f}" for p in picked)
    return f"CORRELATION_LIMIT({body})"
