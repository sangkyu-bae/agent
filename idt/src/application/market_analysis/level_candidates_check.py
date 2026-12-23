"""서버 가격 후보 — 매수 판단 조립 (계산 규칙은 domain.level_candidates).

Design Ref: ma-missing-price-levels §2.2·§3.3 — 사전 수집한 확정 일봉으로 후보를
계산하고 모드는 여기서만 적용한다. 새 조회는 없다.
shadow 는 기록만, live 는 판단이 비운 쪽을 가장 가까운 후보로 채운 verdict 를 돌려준다.
손익비·손절폭은 새로 계산하지 않고 EntryGatePolicy 결과를 읽는다(§9.2).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from src.domain.market_analysis.account import BuyVerdict, GateResult
from src.domain.market_analysis.entry_diagnostics import normalize_reason
from src.domain.market_analysis.level_candidates import (
    Candidate,
    Filled,
    LevelBar,
    LevelCandidatesMode,
    fill_levels,
    find_candidates,
    no_candidate_reasons,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

CHECK_FAILED = "판정 실패"
PRICE_CODES = frozenset(
    {
        "PRICE_LEVELS_MISSING",
        "LEVELS_INVALID",
        "RR_BELOW_MIN",
        "STOP_TOO_WIDE",
        "STOP_TOO_TIGHT",
    }
)
_HUNDRED = Decimal("100")

GateFn = Callable[[BuyVerdict], GateResult]


@dataclass(frozen=True)
class LevelCandidatesCheck:
    """판정에 쓸 verdict(live 면 채운 값) · 게이트 사유(live 만) · gate 기록."""

    verdict: BuyVerdict
    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"level_candidates": self.record}


def level_candidates_mode(setting: MarketAnalysisSetting) -> LevelCandidatesMode:
    try:
        return LevelCandidatesMode(setting.level_candidates_mode)
    except ValueError:
        return LevelCandidatesMode.OFF


def level_bars_from_payload(payload: Any) -> tuple[LevelBar, ...]:
    """get_price_history 응답 → 확정 봉 (날짜, 고가, 저가). 오래된 순."""
    rows = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return ()
    out: dict[str, LevelBar] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("provisional"):
            continue
        day = str(row.get("ts") or row.get("date") or "")[:10]
        high, low = _dec(row.get("high")), _dec(row.get("low"))
        if len(day) == 10 and _positive(high) and _positive(low):
            out[day] = LevelBar(day, high, low)
    return tuple(out[day] for day in sorted(out))


def check_level_candidates(
    verdict: BuyVerdict,
    price: Decimal,
    bars: Sequence[LevelBar],
    setting: MarketAnalysisSetting,
    gate_fn: GateFn,
) -> LevelCandidatesCheck:
    """gate_fn — 채운 verdict 로 게이트 전체를 다시 계산한다(would_pass 용)."""
    mode = level_candidates_mode(setting)
    if mode is LevelCandidatesMode.OFF:
        return LevelCandidatesCheck(verdict)
    target, stop = verdict.target_price, verdict.stop_loss
    found = find_candidates(bars, price)
    filled = fill_levels(target, stop, found)
    none = no_candidate_reasons(target, stop, found)
    candidate = _apply(verdict, filled)
    # 한쪽만 채워져 판정에 쓸 수 없으면 판단 값을 바꾸지 않는다 (analysis G-3)
    applied = mode is LevelCandidatesMode.LIVE and filled.any and _complete(candidate)
    record = {
        "mode": mode.value,
        "resistances": [_item(c, price) for c in found.resistances],
        "supports": [_item(c, price) for c in found.supports],
        "missing": _missing(target, stop),
        "fill": _fill(filled),
        "no_candidate": list(none),
        **_would(candidate, filled, gate_fn),
        "applied": applied,
    }
    return LevelCandidatesCheck(
        verdict=candidate if applied else verdict,
        reasons=none if mode is LevelCandidatesMode.LIVE else (),
        record=record,
    )


def failed_check(
    verdict: BuyVerdict, setting: MarketAnalysisSetting
) -> LevelCandidatesCheck:
    """계산 중 예상 밖 예외 — verdict 는 그대로 두고 오류만 기록한다."""
    mode = level_candidates_mode(setting)
    if mode is LevelCandidatesMode.OFF:
        return LevelCandidatesCheck(verdict)
    return LevelCandidatesCheck(
        verdict, record={"mode": mode.value, "error": CHECK_FAILED}
    )


def _apply(verdict: BuyVerdict, filled: Filled) -> BuyVerdict:
    if not filled.any:
        return verdict
    return replace(
        verdict,
        target_price=verdict.target_price if filled.target is None else filled.target,
        stop_loss=verdict.stop_loss if filled.stop is None else filled.stop,
    )


def _would(candidate: BuyVerdict, filled: Filled, gate_fn: GateFn) -> dict[str, Any]:
    """채운 값으로 다시 본 가격 검사. 채울 것이 없거나 아직 한쪽이 비면 값이 없다."""
    empty = {
        "rr": None,
        "stop_pct": None,
        "reasons": [],
        "price_ok": None,
        "would_pass": None,
    }
    if not filled.any or not _complete(candidate):
        return empty
    result = gate_fn(candidate)
    codes = [normalize_reason(r) for r in result.reasons]
    price_codes = [c for c in codes if c in PRICE_CODES]
    return {
        "rr": None if result.rr is None else str(result.rr),
        "stop_pct": None if result.stop_pct is None else str(result.stop_pct),
        "reasons": price_codes,
        "price_ok": not price_codes,
        "would_pass": result.passed,
    }


def _complete(verdict: BuyVerdict) -> bool:
    return verdict.target_price is not None and verdict.stop_loss is not None


def _positive(value: Decimal | None) -> bool:
    """거래 없는 날의 0원 봉은 후보가 될 수 없다 (analysis G-4)."""
    return value is not None and value > 0


def _missing(target: Decimal | None, stop: Decimal | None) -> str:
    if target is None and stop is None:
        return "both"
    if target is None:
        return "target_only"
    return "stop_only" if stop is None else "none"


def _fill(filled: Filled) -> dict[str, str | None] | None:
    if not filled.any:
        return None
    return {"target": _won(filled.target), "stop": _won(filled.stop)}


def _item(c: Candidate, price: Decimal) -> dict[str, str]:
    pct = (c.price - price) / price * _HUNDRED
    return {
        "price": _won(c.price) or "",
        "date": c.day,
        "pct": str(pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
    }


def _won(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _dec(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None
