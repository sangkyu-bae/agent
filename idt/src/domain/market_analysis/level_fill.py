"""서버 가격 후보가 채웠을 목표가·손절가 — 사후 추적이 읽는 값.

Design Ref: ma-level-fill-outcome §3.1
- 판단 기록(`gate.level_candidates`)은 읽기만 한다. 형식이 다르면 값이 없는 것이다.
- 채우지 않은 쪽은 None 이다. 조합은 채운 쪽만 바꾼다 (Plan FR-02).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum


class FillSource(StrEnum):
    GATE = "gate"
    """판단 당시 서버가 남긴 기록."""
    BACKFILL = "backfill"
    """나중에 저장된 일봉으로 계산한 값."""


@dataclass(frozen=True)
class FillLevels:
    """서버가 채웠을 가격. 채우지 않은 쪽은 None."""

    target: Decimal | None
    stop: Decimal | None
    price_ok: bool | None
    source: FillSource


def fill_from_record(record: object) -> FillLevels | None:
    """gate.level_candidates → 채움 값. 기록이 없거나 오류거나 채운 쪽이 없으면 None."""
    if not isinstance(record, dict) or "error" in record:
        return None
    fill = record.get("fill")
    if not isinstance(fill, dict):
        return None
    target, stop = _price(fill.get("target")), _price(fill.get("stop"))
    if target is None and stop is None:
        return None
    ok = record.get("price_ok")
    return FillLevels(
        target, stop, ok if isinstance(ok, bool) else None, FillSource.GATE
    )


def combine(
    target: Decimal | None, stop: Decimal | None, fill: FillLevels
) -> tuple[Decimal | None, Decimal | None]:
    """채운 쪽은 채움 값, 나머지는 판단이 정한 값."""
    return (
        target if fill.target is None else fill.target,
        stop if fill.stop is None else fill.stop,
    )


def _price(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool) or not isinstance(value, str | int):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


@dataclass(frozen=True)
class BackfillCandidate:
    """가격이 비었고 후보 기록이 없는 과거 매수 판단 (§3.7)."""

    decision_id: int
    symbol: str
    score: int | None
    regime: str | None
    price: Decimal
    target: Decimal | None
    stop: Decimal | None
    has_outcome: bool
    already_filled: bool
    bars_payload: object | None = None
    """판단 당시 저장된 get_price_history 응답. 없거나 읽을 수 없으면 None."""
