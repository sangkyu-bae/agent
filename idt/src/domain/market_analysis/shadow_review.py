"""shadow 판단 장치 집계 — live/on 으로 켜면 무엇이 달라지는지 기록으로 센다.

Design Ref: ma-shadow-review §3.1 — 장치 정의(키·종류·모드 설정 이름)를 한 표에 두고
순수 함수 하나가 그 표를 돈다. 모든 장치를 같은 네 숫자(기록·해당·추가 차단·오류)로
내되 '해당'의 뜻은 장치 종류마다 다르다. 키가 없는 행(이전 기록·모드 off)은 세지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.entry_diagnostics import GateRow
from src.domain.market_analysis.setting import MarketAnalysisSetting

SAMPLE_MIN = 20
"""이보다 기록이 적으면 표본 부족."""
ALWAYS = "always"


class DeviceKind(StrEnum):
    GATE = "gate"
    F2 = "f2"
    F13 = "f13"
    MACRO = "macro"
    RECALL = "recall"
    DISCLOSURE = "disclosure"
    SIZING = "sizing"
    LEVELS = "levels"


@dataclass(frozen=True)
class Device:
    id: str
    side: str
    """'buy' | 'sell'."""
    key: str
    """ma_decision.gate 의 키."""
    kind: DeviceKind
    mode_field: str | None
    """MarketAnalysisSetting 속성 이름. None 이면 항상 켜짐(공시)."""


DEVICES: tuple[Device, ...] = (
    Device("reentry", "buy", "reentry", DeviceKind.GATE, "reentry_mode"),
    Device(
        "fundamental_gate",
        "buy",
        "fundamental_gate",
        DeviceKind.GATE,
        "fundamental_gate_mode",
    ),
    Device("correlation", "buy", "correlation", DeviceKind.GATE, "correlation_mode"),
    Device("distribution", "buy", "distribution", DeviceKind.GATE, "distribution_mode"),
    Device(
        "extra_confirmation",
        "buy",
        "extra_confirmation",
        DeviceKind.GATE,
        "extra_confirmation_mode",
    ),
    Device(
        "high_position", "buy", "high_position", DeviceKind.GATE, "high_position_mode"
    ),
    Device(
        "industry_f2", "buy", "fundamental_server", DeviceKind.F2, "industry_f2_mode"
    ),
    Device(
        "fundamental_f13",
        "buy",
        "fundamental_f13",
        DeviceKind.F13,
        "fundamental_server_mode",
    ),
    Device("macro", "buy", "macro", DeviceKind.MACRO, "macro_mode"),
    Device(
        "journal_recall_buy",
        "buy",
        "journal_recall",
        DeviceKind.RECALL,
        "journal_recall_mode",
    ),
    Device(
        "journal_recall_sell",
        "sell",
        "journal_recall",
        DeviceKind.RECALL,
        "journal_recall_mode",
    ),
    Device("sell_disclosures", "sell", "disclosures", DeviceKind.DISCLOSURE, None),
    # ma-position-sizing §4.2 — 진입 크기 장치라 추가 차단은 없다
    Device(
        "position_sizing", "buy", "sizing", DeviceKind.SIZING, "position_sizing_mode"
    ),
    # ma-missing-price-levels §4.2 — 비운 가격을 채우는 장치라 추가 차단은 없다
    Device(
        "level_candidates",
        "buy",
        "level_candidates",
        DeviceKind.LEVELS,
        "level_candidates_mode",
    ),
)

# 규칙: (장치 기록 dict, 그 행의 gate 전체) → 참/거짓
_Rule = Callable[[dict[str, Any], dict[str, Any]], bool]


def _would_block(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return r.get("would_block") is True


def _newly_blocked(r: dict[str, Any], g: dict[str, Any]) -> bool:
    """막힘 대상인데 그 판단의 실제 게이트는 통과 — 켜면 새로 막힌다."""
    return _would_block(r, g) and g.get("passed") is True


def _has_error_key(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return "error" in r


def _has_error_value(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return r.get("error") is not None


def _f2_mismatch(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return r.get("mismatch") is True


def _f2_newly_failed(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return r.get("f2") == "fail" and r.get("llm_f2") != "fail"


def _f2_undetermined(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return r.get("f2") is None


_F13_ITEMS = ("f1", "f3")


def _f13_items(r: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in (r.get(k) for k in _F13_ITEMS) if isinstance(i, dict)]


def _f13_mismatch(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return any(i.get("mismatch") is True for i in _f13_items(r))


def _f13_newly_failed(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return any(
        i.get("result") == "fail" and i.get("llm") != "fail" for i in _f13_items(r)
    )


def _f13_undetermined(r: dict[str, Any], g: dict[str, Any]) -> bool:
    """판정 예외 또는 손익 사실 없음 — F2 의 f2=None 과 같은 자리."""
    return r.get("error") is not None or not _f13_items(r)


def _changed(r: dict[str, Any], g: dict[str, Any] | None = None) -> bool:
    would, actual = r.get("would_pass"), r.get("actual_pass")
    return isinstance(would, bool) and isinstance(actual, bool) and would != actual


def _macro_newly_blocked(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return _changed(r) and r.get("would_pass") is False


def _reduced(r: dict[str, Any], g: dict[str, Any]) -> bool:
    """정책 비중이 1슬롯보다 작다 — live 면 줄여서 진입한다."""
    try:
        return Decimal(str(r.get("weight"))) < 1
    except (InvalidOperation, TypeError):
        return False


def _fillable(r: dict[str, Any], g: dict[str, Any]) -> bool:
    """서버 후보로 채울 수 있었던(채운) 판단."""
    return r.get("fill") is not None


def _never(r: dict[str, Any], g: dict[str, Any]) -> bool:
    return False


def _listed(field: str) -> _Rule:
    def rule(r: dict[str, Any], g: dict[str, Any]) -> bool:
        value = r.get(field)
        return isinstance(value, list) and len(value) > 0

    return rule


# 종류 → (해당, 추가 차단 또는 None, 오류)
_RULES: dict[DeviceKind, tuple[_Rule, _Rule | None, _Rule]] = {
    DeviceKind.GATE: (_would_block, _newly_blocked, _has_error_key),
    DeviceKind.F2: (_f2_mismatch, _f2_newly_failed, _f2_undetermined),
    DeviceKind.F13: (_f13_mismatch, _f13_newly_failed, _f13_undetermined),
    DeviceKind.MACRO: (_changed, _macro_newly_blocked, _never),
    DeviceKind.RECALL: (_listed("picked"), None, _has_error_key),
    DeviceKind.DISCLOSURE: (_listed("critical"), None, _has_error_value),
    DeviceKind.SIZING: (_reduced, None, _has_error_key),
    DeviceKind.LEVELS: (_fillable, None, _has_error_key),
}


def summarize_devices(
    buy: Sequence[GateRow], sell: Sequence[GateRow], setting: MarketAnalysisSetting
) -> list[dict[str, Any]]:
    """§3.3 — 장치 표 순서대로 {id, side, kind, mode, records, hits, extra, errors,
    sample_short, detail}."""
    rows = {"buy": buy, "sell": sell}
    return [_summarize(d, rows[d.side], setting) for d in DEVICES]


def _records(device: Device, rows: Sequence[GateRow]) -> list[tuple[dict, dict]]:
    out = []
    for row in rows:
        gate = row.gate or {}
        record = gate.get(device.key)
        if isinstance(record, dict):
            out.append((record, gate))
    return out


def _summarize(
    device: Device, rows: Sequence[GateRow], setting: MarketAnalysisSetting
) -> dict[str, Any]:
    pairs = _records(device, rows)
    hit, extra, error = _RULES[device.kind]
    mode = getattr(setting, device.mode_field) if device.mode_field else ALWAYS
    return {
        "id": device.id,
        "side": device.side,
        "kind": device.kind.value,
        "mode": mode,
        "records": len(pairs),
        "hits": sum(hit(r, g) for r, g in pairs),
        "extra": None if extra is None else sum(extra(r, g) for r, g in pairs),
        "errors": sum(error(r, g) for r, g in pairs),
        "sample_short": len(pairs) < SAMPLE_MIN,
        "detail": _detail(device.kind, pairs),
    }


def _detail(kind: DeviceKind, pairs: list[tuple[dict, dict]]) -> dict[str, int]:
    if kind is DeviceKind.F2:
        return {"server_fail": sum(r.get("f2") == "fail" for r, _ in pairs)}
    if kind is DeviceKind.F13:
        return {
            f"{k}_fail": sum(
                isinstance(r.get(k), dict) and r[k].get("result") == "fail"
                for r, _ in pairs
            )
            for k in _F13_ITEMS
        }
    if kind is DeviceKind.MACRO:
        changed = [r for r, _ in pairs if _changed(r)]
        return {
            "to_pass": sum(r.get("would_pass") is True for r in changed),
            "to_block": sum(r.get("would_pass") is False for r in changed),
        }
    if kind is DeviceKind.SIZING:
        return {
            key: sum(_has_reason(r, code) for r, _ in pairs)
            for key, code in _SIZING_REASONS
        }
    if kind is DeviceKind.LEVELS:
        return _levels_detail([r for r, _ in pairs])
    return {}


def _levels_detail(recs: list[dict[str, Any]]) -> dict[str, int]:
    def lacks(code: str) -> int:
        return sum(code in (r.get("no_candidate") or []) for r in recs)

    return {
        "price_ok": sum(r.get("price_ok") is True for r in recs),
        "would_pass": sum(r.get("would_pass") is True for r in recs),
        "no_resistance": lacks("NO_RESISTANCE_ABOVE"),
        "no_support": lacks("NO_SUPPORT_BELOW"),
    }


_SIZING_REASONS = (("regime_weak", "REGIME_WEAK"), ("score_boundary", "SCORE_BOUNDARY"))


def _has_reason(r: dict[str, Any], code: str) -> bool:
    reasons = r.get("reasons")
    return isinstance(reasons, list) and code in reasons
