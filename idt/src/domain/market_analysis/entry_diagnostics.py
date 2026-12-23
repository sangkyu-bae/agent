"""매수 가격 조건 진단 · 미진입 사유 집계.

Design Ref: ma-entry-gate-diagnostics §3·§4 — 진입 판정(EntryGatePolicy)은 그대로다.
진단은 판단 시점 값으로 gate["levels"] 에 shadow 로 남긴다.
집계는 저장된 gate 로만 계산한다.
what-if 는 가격 조건(손익비·손절폭)만 바꾼 근사다 — 판정 재실행이 아니다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from src.domain.market_analysis.setting import PriceLimits

PRICE_RULE_REASONS = frozenset({"RR_BELOW_MIN", "STOP_TOO_WIDE"})
_SKIP = "DECISION_SKIP"
_SCORE = "SCORE_BELOW_MIN"
_MISSING = "PRICE_LEVELS_MISSING"
_NO_GATE_KINDS = ("JUDGE_FAILED", "PARSE_FAILED", "QUOTE_UNAVAILABLE")
_PRICE = re.compile(r"\d[\d,]*원")
_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class Material:
    """매수 판단이 받은 가격 수준 재료(기술적 분석 섹션)."""

    present: bool
    supports: int | None
    resistances: int | None


@dataclass(frozen=True)
class GateRow:
    created_at: datetime
    regime: str | None
    provisional: bool
    decision: str
    skip_reason: str | None
    gate: dict | None
    target: Decimal | None = None
    stop: Decimal | None = None


def read_material(text: str | None) -> Material:
    """'지지:' · '저항:' 줄의 '…원' 가격 개수. 그런 줄이 없으면 개수는 None."""
    if not text:
        return Material(False, None, None)
    counts: dict[str, int] = {}
    for line in text.splitlines():
        head, sep, rest = line.partition(":")
        if not sep:
            continue
        label = "s" if "지지" in head else "r" if "저항" in head else None
        if label:
            counts[label] = counts.get(label, 0) + len(_PRICE.findall(rest))
    return Material(True, counts.get("s"), counts.get("r"))


def diagnose_levels(
    *,
    target: Decimal | None,
    stop: Decimal | None,
    price: Decimal | None,
    min_rr: Decimal,
    high_n: Decimal | None,
    high_n_bars: int | None,
    near_high_pct: Decimal | None,
    near_high_threshold: Decimal,
    material: Material,
) -> dict:
    """§3.2 gate.levels."""
    required = _required_target(price, stop, min_rr)
    return {
        "missing": _missing_kind(target, stop),
        "material": {
            "present": material.present,
            "supports": material.supports,
            "resistances": material.resistances,
        },
        "required_target": _won(required),
        "required_target_pct": _pct(required, price),
        "target_gap_pct": _gap(target, required, price),
        "high_n": _won(high_n),
        "high_n_bars": high_n_bars if high_n is not None else None,
        "breakout_needed": None
        if required is None or high_n is None
        else required > high_n,
        "near_high": None
        if near_high_pct is None
        else near_high_pct >= near_high_threshold,
        "min_rr": str(_q2(min_rr)),
    }


def normalize_reason(code: str) -> str:
    """'RR_BELOW_MIN(0.64<2.00)' → 'RR_BELOW_MIN'."""
    return code.split("(", 1)[0].strip()


def summarize_gates(
    rows: Sequence[GateRow],
    *,
    limits: Callable[[str | None], PriceLimits],
    overrides: dict,
    whatif_min_rr: Decimal | None = None,
    whatif_max_stop_pct: Decimal | None = None,
) -> dict:
    """§4.2 응답 본문(기간·since 제외).

    ma-regime-price-limits §5.4 — 손익비 기준·가격 사유는 각 기록의 체제 값(limits),
    what-if 값이 주어지면 그 값을 모든 체제에 쓴다.
    """
    gated = [(r, codes) for r in rows if (codes := _reasons(r)) is not None]
    base = limits(None)
    return {
        "total": len(rows),
        "entered": sum(1 for r in rows if r.decision == "enter"),
        "with_gate": len(gated),
        "with_levels": sum(1 for r, _ in gated if _levels(r) is not None),
        "by_regime": dict(sorted(Counter(r.regime or "unknown" for r in rows).items())),
        "no_gate": _no_gate(rows),
        "reasons": _reason_counts(gated),
        **_after_score(gated),
        **_missing_counts(gated),
        "level_candidates": _candidate_counts(rows),
        "rr": _rr_stats(
            [(_dec(r.gate.get("rr")), limits(r.regime).min_rr) for r, _ in gated]
        ),
        "thresholds": {
            "min_rr": float(base.min_rr),
            "max_stop_pct": float(base.max_stop_pct),
            "regime_overrides": overrides,
        },
        "whatif": _whatif(gated, limits, whatif_min_rr, whatif_max_stop_pct),
    }


# ── 진단 보조 ──────────────────────────────────────────────────────────────


def _missing_kind(target: Decimal | None, stop: Decimal | None) -> str:
    if target is None and stop is None:
        return "both"
    if target is None:
        return "target_only"
    return "stop_only" if stop is None else "none"


def _required_target(
    price: Decimal | None, stop: Decimal | None, min_rr: Decimal
) -> Decimal | None:
    if price is None or stop is None or stop >= price:
        return None
    return price + min_rr * (price - stop)


def _pct(value: Decimal | None, price: Decimal | None) -> str | None:
    if value is None or not price:
        return None
    return str(_q2((value - price) / price * _HUNDRED))


def _gap(
    target: Decimal | None, required: Decimal | None, price: Decimal | None
) -> str | None:
    if target is None or required is None or not price:
        return None
    return str(_q2((target - required) / price * _HUNDRED))


def _won(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dec(value: object) -> Decimal | None:
    try:
        return None if value in (None, "", "None") else Decimal(str(value))
    except InvalidOperation:
        return None


# ── 집계 보조 ──────────────────────────────────────────────────────────────


def _reasons(row: GateRow) -> frozenset[str] | None:
    gate = row.gate
    if not isinstance(gate, dict) or not isinstance(gate.get("reasons"), list):
        return None
    return frozenset(normalize_reason(str(c)) for c in gate["reasons"])


def _levels(row: GateRow) -> dict | None:
    levels = (row.gate or {}).get("levels")
    return levels if isinstance(levels, dict) else None


def _no_gate(rows: Sequence[GateRow]) -> dict[str, int]:
    out = {kind: 0 for kind in (*_NO_GATE_KINDS, "OTHER")}
    for row in rows:
        if _reasons(row) is not None:
            continue
        text = row.skip_reason or ""
        kind = next((k for k in _NO_GATE_KINDS if k in text), "OTHER")
        out[kind] += 1
    return out


def _reason_counts(gated: list[tuple[GateRow, frozenset[str]]]) -> list[dict]:
    counts = Counter(code for _, codes in gated for code in codes)
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"code": code, "count": n} for code, n in ordered]


def _after_score(gated: list[tuple[GateRow, frozenset[str]]]) -> dict:
    combos: Counter[tuple[str, ...]] = Counter()
    for _, codes in gated:
        if _SCORE in codes:
            continue
        # 에이전트 보류는 다른 사유가 있으면 빼고, 그것만 남으면 따로 센다 (M-3)
        rest = codes - {_SKIP} or codes
        combos[tuple(sorted(rest))] += 1
    ordered = sorted(combos.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "score_passed": sum(combos.values()),
        "after_score": [{"codes": list(c), "count": n} for c, n in ordered],
    }


def _missing_counts(gated: list[tuple[GateRow, frozenset[str]]]) -> dict:
    missing = {"none": 0, "both": 0, "target_only": 0, "stop_only": 0}
    cause = {"material_absent": 0, "material_present": 0, "unknown": 0}
    for row, _ in gated:
        levels = _levels(row)
        kind = (levels or {}).get("missing") or _missing_kind(row.target, row.stop)
        missing[kind] = missing.get(kind, 0) + 1
        if kind == "both":
            cause[_both_cause(levels)] += 1
    return {"missing": missing, "missing_both_cause": cause}


def _candidate_counts(rows: Sequence[GateRow]) -> dict[str, int]:
    """ma-missing-price-levels §4.2 — gate.level_candidates 기록 집계."""
    recs = [
        r
        for row in rows
        if isinstance(r := (row.gate or {}).get("level_candidates"), dict)
    ]

    def lacks(code: str) -> int:
        return sum(code in (r.get("no_candidate") or []) for r in recs)

    return {
        "recorded": len(recs),
        "fillable": sum(r.get("fill") is not None for r in recs),
        "applied": sum(r.get("applied") is True for r in recs),
        "price_ok": sum(r.get("price_ok") is True for r in recs),
        "would_pass": sum(r.get("would_pass") is True for r in recs),
        "no_resistance": lacks("NO_RESISTANCE_ABOVE"),
        "no_support": lacks("NO_SUPPORT_BELOW"),
        "errors": sum("error" in r for r in recs),
    }


def _both_cause(levels: dict | None) -> str:
    material = (levels or {}).get("material")
    if not isinstance(material, dict) or "present" not in material:
        return "unknown"
    return "material_present" if material["present"] else "material_absent"


def _rr_stats(pairs: list[tuple[Decimal | None, Decimal]]) -> dict:
    """(손익비, 그 기록 체제의 기준) — 기준 이상 수는 행별 기준으로 센다."""
    rr = sorted(v for v, _ in pairs if v is not None)
    n = len(rr)

    def at(i: int) -> float | None:
        return float(rr[i]) if n else None

    return {
        "n": n,
        "p25": at(n // 4),
        "median": at(n // 2),
        "p75": at(3 * n // 4),
        "at_or_above_min": sum(1 for v, m in pairs if v is not None and v >= m),
    }


def _whatif(
    gated: list[tuple[GateRow, frozenset[str]]],
    limits: Callable[[str | None], PriceLimits],
    min_rr: Decimal | None,
    max_stop: Decimal | None,
) -> dict:
    cleared = entered = 0
    for row, codes in gated:
        if not codes & PRICE_RULE_REASONS:
            continue
        lim = limits(row.regime)
        rr_min = lim.min_rr if min_rr is None else min_rr
        stop_max = lim.max_stop_pct if max_stop is None else max_stop
        if _price_reasons(row, rr_min, stop_max):
            continue
        cleared += 1
        entered += 0 if codes - PRICE_RULE_REASONS else 1
    base = limits(None)
    return {
        "min_rr": float(base.min_rr if min_rr is None else min_rr),
        "max_stop_pct": float(base.max_stop_pct if max_stop is None else max_stop),
        "price_cleared": cleared,
        "would_enter": entered,
        "approximate": True,
    }


def _price_reasons(row: GateRow, min_rr: Decimal, max_stop: Decimal) -> set[str]:
    """저장된 rr·stop_pct 를 후보 기준과 다시 비교. 값이 없으면 해소 못 함."""
    rr = _dec((row.gate or {}).get("rr"))
    stop_pct = _dec((row.gate or {}).get("stop_pct"))
    if rr is None or stop_pct is None:
        return set(PRICE_RULE_REASONS)
    out: set[str] = set()
    if rr < min_rr:
        out.add("RR_BELOW_MIN")
    if stop_pct > max_stop:
        out.add("STOP_TOO_WIDE")
    return out
