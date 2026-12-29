"""매수 판단 사후 성과 집계 — 사유 · 신호 · 손익비 · 점수 · 체제 · 판단 장치별.

Design Ref: ma-outcome-tracking §3.2
- 같은 종목·같은 기준일은 마지막 판단 1건으로 센다(`n`). 원래 건수는 `raw_n`.
- 고른 기간의 값이 확정된 행만 그룹에 들어간다. 빈 그룹의 값은 0 이 아니라 None.
- 숫자와 표본 수만 낸다. 기준을 바꾸라는 권장은 하지 않는다.

Design Ref: ma-level-fill-outcome §3.8 — 서버가 가격을 채웠을 판단의 도달과 수익률을
따로 낸다. 기존 도달 줄(`reach`)과 섞지 않는다.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from src.domain.market_analysis.entry_diagnostics import normalize_reason
from src.domain.market_analysis.level_fill import FillLevels, FillSource, combine
from src.domain.market_analysis.outcome import (
    HORIZONS,
    HorizonResult,
    HorizonState,
    OutcomeStatus,
    Reach,
    has_levels,
)
from src.domain.market_analysis.round import KST_OFFSET
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.shadow_review import DEVICES, SAMPLE_MIN, DeviceKind

TOP_N = 5
NONE_KEY = "none"
UNKNOWN = "unknown"
ENTER = "enter"
_AGENT_SKIP = "DECISION_SKIP"
# (이 값 미만, 구간 이름) — 아래쪽 경계를 포함한다
_RR_BUCKETS: tuple[tuple[Decimal, str], ...] = (
    (Decimal("1"), "lt_1"),
    (Decimal("1.5"), "1_1.5"),
    (Decimal("2"), "1.5_2"),
    (Decimal("3"), "2_3"),
)
_RR_TOP = "gte_3"
_RR_ORDER = (NONE_KEY, *(name for _, name in _RR_BUCKETS), _RR_TOP)
_Q2 = Decimal("0.01")
_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class OutcomeRow:
    """매수 판단 + 사후 결과. 결과가 아직 없으면 status·base_date 가 None."""

    decision_id: int
    symbol: str
    name: str | None
    created_at: datetime
    price: Decimal | None
    target: Decimal | None
    stop: Decimal | None
    decision: str
    score: int | None
    regime: str | None
    gate: dict[str, Any] | None
    signals: tuple[str, ...] = ()
    status: str | None = None
    base_date: date | None = None
    horizons: Mapping[int, HorizonResult] = field(default_factory=dict)
    reach: Reach | None = None
    fill: FillLevels | None = None
    """서버가 채웠을 가격 — 판단 당시 기록 또는 소급 값."""
    fill_reach: Reach | None = None


_Keys = Callable[[OutcomeRow], Iterable[str]]


def dedupe(rows: Sequence[OutcomeRow]) -> list[OutcomeRow]:
    """(종목, 기준일)마다 마지막 판단 — 측정 기간이 같은 판단을 한 번만 센다."""
    last: dict[tuple[str, date], OutcomeRow] = {}
    for row in sorted(rows, key=lambda r: (r.created_at, r.decision_id)):
        day = row.base_date or (row.created_at + KST_OFFSET).date()
        last[(row.symbol, day)] = row
    return list(last.values())


def summarize_outcomes(
    rows: Sequence[OutcomeRow],
    *,
    horizon: int,
    setting: MarketAnalysisSetting,
    regime: str | None = None,
) -> dict[str, Any]:
    """§4.2 응답 본문(기간·실행 기록 제외)."""
    every = _View.of([r for r in rows if r.price is not None], horizon)
    picked = [r for r in rows if regime is None or (r.regime or UNKNOWN) == regime]
    priced = [r for r in picked if r.price is not None]
    view = _View.of(priced, horizon)
    skipped = [r for r in view.unique if r.decision != ENTER]
    return {
        "coverage": _coverage(picked, priced, view, horizon),
        "overall": view.group("all", lambda r: True),
        "by_decision": view.split(lambda r: (r.decision,)),
        "by_reason": _by_reason(view),
        "by_signal": view.split(lambda r: set(r.signals)),
        "by_rr": view.split(lambda r: (_rr_bucket(r),), _RR_ORDER.index),
        "by_score": view.split(_score_key, _score_order),
        # 체제 선택지 — 체제 필터를 적용하기 전 기준 (gate-stats 와 같은 방식)
        "by_regime": every.split(lambda r: (r.regime or UNKNOWN,)),
        "devices": _devices(view, setting),
        "reach": _reach_counts(view.unique),
        "level_fill": _level_fill(view),
        "missed": _extremes(skipped, missed=True),
        "avoided": _extremes(skipped, missed=False),
    }


@dataclass(frozen=True)
class _View:
    """한 기간의 집계 대상 — 묶은 행과 원래 행을 같이 들고 다닌다."""

    horizon: int
    unique: list[OutcomeRow]
    measured: list[OutcomeRow]
    raw: list[OutcomeRow]

    @classmethod
    def of(cls, rows: Sequence[OutcomeRow], horizon: int) -> _View:
        unique = dedupe(rows)
        return cls(
            horizon,
            unique,
            [r for r in unique if _state(r, horizon) is HorizonState.OK],
            [r for r in rows if _state(r, horizon) is HorizonState.OK],
        )

    def group(self, key: str, test: Callable[[OutcomeRow], bool]) -> dict[str, Any]:
        hits = [r.horizons[self.horizon] for r in self.measured if test(r)]
        return {
            "key": key,
            "n": len(hits),
            "raw_n": sum(1 for r in self.raw if test(r)),
            **_stats(hits),
            "sample_short": len(hits) < SAMPLE_MIN,
        }

    def split(
        self, keys: _Keys, order: Callable[[str], Any] | None = None
    ) -> list[dict[str, Any]]:
        found = {k for r in self.measured for k in keys(r)}
        groups = [self.group(k, lambda r, k=k: k in keys(r)) for k in found]
        if order is not None:
            return sorted(groups, key=lambda g: order(g["key"]))
        return sorted(groups, key=lambda g: (-g["n"], g["key"]))


def _state(row: OutcomeRow, horizon: int) -> HorizonState | None:
    result = row.horizons.get(horizon)
    if result is None or row.status == OutcomeStatus.EXCLUDED:
        return None
    return result.state


def _stats(hits: Sequence[HorizonResult]) -> dict[str, Any]:
    rets = [h.ret for h in hits if h.ret is not None]
    excess = [h.excess for h in hits if h.excess is not None]
    up = sum(1 for r in rets if r > 0)
    return {
        "avg": _mean(rets),
        "median": _median(rets),
        "up_rate": _f(Decimal(up) / len(rets) * _HUNDRED) if rets else None,
        "excess_n": len(excess),
        "excess_avg": _mean(excess),
        "excess_median": _median(excess),
    }


def _coverage(
    picked: Sequence[OutcomeRow],
    priced: Sequence[OutcomeRow],
    view: _View,
    horizon: int,
) -> dict[str, int]:
    excluded = sum(1 for r in view.unique if r.status == OutcomeStatus.EXCLUDED)
    halted = sum(1 for r in view.unique if _state(r, horizon) is HorizonState.HALTED)
    measured = len(view.measured)
    return {
        "decisions": len(picked),
        "no_price": len(picked) - len(priced),
        "deduped": len(view.unique),
        "measured": measured,
        "waiting": len(view.unique) - measured - halted - excluded,
        "halted": halted,
        "excluded": excluded,
    }


# ── 구분 ───────────────────────────────────────────────────────────────────


def _reasons(row: OutcomeRow) -> frozenset[str]:
    codes = (row.gate or {}).get("reasons")
    if row.decision == ENTER or not isinstance(codes, list):
        return frozenset()
    return frozenset(normalize_reason(str(c)) for c in codes)


def _is_only(row: OutcomeRow, code: str) -> bool:
    """그 사유 하나로 막혔는가 — 에이전트 보류는 다른 사유가 있으면 빼고 본다."""
    codes = _reasons(row)
    return (codes - {_AGENT_SKIP} or codes) == {code}


def _by_reason(view: _View) -> list[dict[str, Any]]:
    return [
        {**g, "only_n": sum(1 for r in view.measured if _is_only(r, g["key"]))}
        for g in view.split(_reasons)
    ]


def _rr_bucket(row: OutcomeRow) -> str:
    rr = _dec((row.gate or {}).get("rr"))
    if rr is None:
        return NONE_KEY
    return next((name for limit, name in _RR_BUCKETS if rr < limit), _RR_TOP)


def _score_key(row: OutcomeRow) -> tuple[str]:
    return (NONE_KEY if row.score is None else str(row.score),)


def _score_order(key: str) -> int:
    return -1 if key == NONE_KEY else int(key)


def _devices(view: _View, setting: MarketAnalysisSetting) -> list[dict[str, Any]]:
    """게이트 장치마다 막힘 대상과 해당 없음의 결과를 나란히 (Plan FR-13)."""
    return [
        {
            "id": d.id,
            "mode": getattr(setting, d.mode_field or ""),
            "blocked": view.group("blocked", lambda r, k=d.key: _block(r, k) is True),
            "clear": view.group("clear", lambda r, k=d.key: _block(r, k) is False),
        }
        for d in DEVICES
        if d.kind is DeviceKind.GATE
    ]


def _block(row: OutcomeRow, key: str) -> bool | None:
    """기록이 없거나 판정 오류면 None — 양쪽 모두에서 뺀다."""
    record = (row.gate or {}).get(key)
    if not isinstance(record, dict) or "error" in record:
        return None
    value = record.get("would_block")
    return value if isinstance(value, bool) else None


def _reach_counts(rows: Sequence[OutcomeRow]) -> dict[str, int]:
    out = {**{r.value: 0 for r in Reach}, "waiting": 0, "no_levels": 0}
    for row in rows:
        if row.status == OutcomeStatus.EXCLUDED:
            continue
        if row.reach is not None:
            out[str(row.reach)] += 1
        elif has_levels(row.price, row.target, row.stop):
            out["waiting"] += 1
        else:
            out["no_levels"] += 1
    return out


# ── 서버 후보로 채웠다면 ───────────────────────────────────────────────────


def _level_fill(view: _View) -> dict[str, Any]:
    """채움 판단의 도달과, 가격 조건 통과·미통과 그룹의 수익률 (Plan FR-08)."""
    rows = [
        r
        for r in view.unique
        if r.fill is not None and r.status != OutcomeStatus.EXCLUDED
    ]
    passed = [r for r in rows if _price_ok(r) is True]
    return {
        "n": len(rows),
        "backfilled": sum(1 for r in rows if _backfilled(r)),
        "reach": _fill_reach(rows),
        "reach_price_ok": _fill_reach(passed),
        "price_ok": view.group("price_ok", lambda r: _price_ok(r) is True),
        "price_fail": view.group("price_fail", lambda r: _price_ok(r) is False),
    }


def _price_ok(row: OutcomeRow) -> bool | None:
    if row.fill is None or row.status == OutcomeStatus.EXCLUDED:
        return None
    return row.fill.price_ok


def _backfilled(row: OutcomeRow) -> bool:
    return row.fill is not None and row.fill.source is FillSource.BACKFILL


def _fill_reach(rows: Sequence[OutcomeRow]) -> dict[str, int]:
    """invalid — 조합해도 한쪽이 비거나 목표가 > 판단가 > 손절가가 아니다."""
    out = {**{r.value: 0 for r in Reach}, "waiting": 0, "invalid": 0}
    for row in rows:
        if row.fill_reach is not None:
            out[str(row.fill_reach)] += 1
        elif _fill_has_levels(row):
            out["waiting"] += 1
        else:
            out["invalid"] += 1
    return out


def _fill_has_levels(row: OutcomeRow) -> bool:
    if row.fill is None:
        return False
    return has_levels(row.price, *combine(row.target, row.stop, row.fill))


# ── 놓친 기회 · 회피한 손실 ────────────────────────────────────────────────


def longest(row: OutcomeRow) -> tuple[int, HorizonResult] | None:
    """값이 확정된 가장 긴 기간."""
    for horizon in reversed(HORIZONS):
        if _state(row, horizon) is HorizonState.OK:
            return horizon, row.horizons[horizon]
    return None


def outcome_view(
    *,
    status: str,
    base_date: date,
    factor: Decimal,
    horizons: Mapping[int, HorizonResult],
    reach: Reach | None,
) -> dict[str, Any]:
    """§4.4 목록 한 줄의 결과 — 값이 확정된 가장 긴 기간.

    halted 는 마지막으로 정해진 기간이 거래정지라는 뜻이다(값이 없으면 화면에 표시).
    """
    usable = {} if status == OutcomeStatus.EXCLUDED else horizons
    known = [(h, usable[h]) for h in HORIZONS if h in usable and usable[h].state]
    ok = [(h, r) for h, r in known if r.state is HorizonState.OK]
    horizon, best = ok[-1] if ok else (None, HorizonResult())
    return {
        "status": str(status),
        "horizon": horizon,
        "return_pct": _f(best.ret),
        "excess_pct": _f(best.excess),
        "high_pct": _f(best.high),
        "low_pct": _f(best.low),
        "reach": None if reach is None else reach.value,
        "base_date": base_date.isoformat(),
        "adjusted": factor != 1,
        "halted": bool(known) and known[-1][1].state is HorizonState.HALTED,
    }


def _extremes(rows: Sequence[OutcomeRow], *, missed: bool) -> list[dict[str, Any]]:
    """보류 종목의 수익률 상위(양수)·하위(음수) 5건 (Plan FR-14)."""
    sign = 1 if missed else -1
    found = [
        (r, h, res)
        for r in rows
        if (best := longest(r)) is not None
        for h, res in (best,)
        if res.ret is not None and res.ret * sign > 0
    ]
    found.sort(key=lambda t: (-(t[2].ret or 0) * sign, t[0].decision_id))
    return [_extreme(*item) for item in found[:TOP_N]]


def _extreme(row: OutcomeRow, horizon: int, res: HorizonResult) -> dict[str, Any]:
    return {
        "decision_id": row.decision_id,
        "symbol": row.symbol,
        "name": row.name,
        "base_date": row.base_date.isoformat() if row.base_date else None,
        "horizon": horizon,
        "return_pct": _f(res.ret),
        "excess_pct": _f(res.excess),
        "reasons": sorted(_reasons(row)),
    }


# ── 값 ─────────────────────────────────────────────────────────────────────


def _mean(values: Sequence[Decimal]) -> float | None:
    return _f(sum(values, Decimal(0)) / len(values)) if values else None


def _median(values: Sequence[Decimal]) -> float | None:
    return _f(statistics.median(values)) if values else None


def _f(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value.quantize(_Q2, rounding=ROUND_HALF_UP))


def _dec(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None
