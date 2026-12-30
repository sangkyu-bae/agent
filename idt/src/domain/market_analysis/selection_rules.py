"""종목 선별 규칙과 특징 — 회차가 신호 종목 중 무엇을 분석할지 정하는 순서의 비교.

Design Ref: ma-candidate-selection §3.2, §3.3
- '지금 순서'는 실제 정책(RoundCapPolicy)을 그대로 부른다. 정렬을 두 벌 만들지 않는다.
- 규칙은 선별 시점에 알 수 있던 값만 본다: 그때의 가격과 전날까지의 확정 봉.
- 경계값은 2026-12-29 에 고정했다 (Plan §4.2). 바꾸면 확인 기간을 다시 센다.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.round import RoundCapPolicy, SignaledCandidate

MA_DAYS = 20
ATR_DAYS = 14
PRICE_LIMIT_PCT = Decimal("31")
"""하루 가격제한폭(30%)보다 크게 다르면 수정주가 기준이 다른 값으로 본다."""
SEED = 20261229
"""무작위 규칙과 재표집이 함께 쓰는 난수 시드."""
_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class StudyBar:
    """확정 일봉 (수정주가)."""

    day: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True)
class Features:
    """선별 시점에 알 수 있던 값(%). 재료가 없으면 None."""

    ma20_gap_pct: Decimal | None
    change_pct: Decimal | None
    atr_pct: Decimal | None


NO_FEATURES = Features(None, None, None)


@dataclass(frozen=True)
class PoolItem:
    candidate: SignaledCandidate
    features: Features


class SelectionRule(StrEnum):
    CURRENT = "current"
    NO_OVERHEAT = "no_overheat"
    NO_SURGE = "no_surge"
    NO_VOLATILE = "no_volatile"
    FEWEST = "fewest"
    RANDOM = "random"


# 규칙 → (특징 이름, 이 값을 넘으면 뺀다)
LIMITS: Mapping[SelectionRule, tuple[str, Decimal]] = {
    SelectionRule.NO_OVERHEAT: ("ma20_gap_pct", Decimal("15")),
    SelectionRule.NO_SURGE: ("change_pct", Decimal("8")),
    SelectionRule.NO_VOLATILE: ("atr_pct", Decimal("8")),
}
CANDIDATES = tuple(LIMITS)
"""합격 여부를 판정하는 규칙. 나머지는 기준선과 대조군이다."""


def select(
    rule: SelectionRule,
    pool: Sequence[PoolItem],
    k: int,
    *,
    taken: set[str],
    rng: random.Random,
) -> list[str]:
    """고른 종목 코드(고른 순서). 거른 뒤 k 개가 안 되면 있는 만큼만."""
    if rule is SelectionRule.FEWEST:
        rest = [p.candidate for p in pool if p.candidate.symbol not in taken]
        rest.sort(key=lambda c: (len(c.signals), -(c.volume or 0), c.symbol))
        return [c.symbol for c in rest[:k]]
    if rule is SelectionRule.RANDOM:
        symbols = sorted({p.candidate.symbol for p in pool} - taken)
        return rng.sample(symbols, min(k, len(symbols)))
    kept = [p.candidate for p in pool if _keeps(rule, p.features)]
    return _current(kept, k, taken)


def _keeps(rule: SelectionRule, features: Features) -> bool:
    """경계값과 같으면 남긴다. 특징을 모르면 거르지 않는다."""
    if rule not in LIMITS:
        return True
    name, limit = LIMITS[rule]
    value = getattr(features, name)
    return value is None or value <= limit


def _current(candidates: list[SignaledCandidate], k: int, taken: set[str]) -> list[str]:
    """Plan SC-2 — k 는 이미 실제 상한의 결과라 하루 상한이 다시 걸리지 않게 한다."""
    decision = RoundCapPolicy.decide(
        candidates,
        analyzed_today=taken,
        held=set(),
        max_per_round=k,
        max_per_day=len(taken) + k,
    )
    return [c.symbol for c in decision.selected]


# ── 특징 (§3.3) ─────────────────────────────────────────────────────────────


def scan_price(
    signals: Sequence[Mapping[str, Any]], prev_close: Decimal | None
) -> Decimal | None:
    """저장된 신호 값에서 선별 시점 가격을 되살린다. 못 하면 None.

    prev_close 는 지금 받은 일봉의 전일 종가다. 회차 뒤에 무상증자·분할이 있으면
    저장된 가격과 기준이 다르므로, 함께 저장된 전일 종가와의 비율로 맞춘다.
    """
    price = _first(signals, "close")
    stored = _first(signals, "prev_close")
    if price is not None and prev_close and stored and stored != prev_close:
        price = price * prev_close / stored
    if price is None and prev_close is not None:
        change = _first(signals, "change_pct")
        if change is not None:
            price = prev_close * (1 + change / _HUNDRED)
    if price is None or price <= 0:
        return None
    if prev_close and abs(price / prev_close - 1) * _HUNDRED > PRICE_LIMIT_PCT:
        return None
    return price


def _first(signals: Sequence[Mapping[str, Any]], key: str) -> Decimal | None:
    for signal in signals:
        value = _number((signal.get("values") or {}).get(key))
        if value is not None:
            return value
    return None


def _number(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def features_of(price: Decimal | None, prior: Sequence[StudyBar]) -> Features:
    """prior 는 판단일 전날까지의 봉(오래된 순). 판단일 봉은 받지 않는다."""
    if price is None or not prior:
        return NO_FEATURES
    return Features(
        ma20_gap_pct=_ma_gap(price, prior),
        change_pct=(price / prior[-1].close - 1) * _HUNDRED,
        atr_pct=_atr(price, prior),
    )


def _ma_gap(price: Decimal, prior: Sequence[StudyBar]) -> Decimal | None:
    if len(prior) < MA_DAYS - 1:
        return None
    total = sum((b.close for b in prior[-(MA_DAYS - 1) :]), price)
    return (price / (total / MA_DAYS) - 1) * _HUNDRED


def _atr(price: Decimal, prior: Sequence[StudyBar]) -> Decimal | None:
    if len(prior) < ATR_DAYS + 1:
        return None
    window = prior[-(ATR_DAYS + 1) :]
    ranges = [
        max(b.high, a.close) - min(b.low, a.close) for a, b in zip(window, window[1:])
    ]
    return sum(ranges, Decimal(0)) / ATR_DAYS / price * _HUNDRED
