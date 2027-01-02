"""ma-shadow-review §3.1 — shadow 판단 장치 집계 (V1~V5)."""

from __future__ import annotations

import dataclasses
from datetime import datetime

import pytest
from src.domain.market_analysis.entry_diagnostics import GateRow
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.shadow_review import (
    DEVICES,
    SAMPLE_MIN,
    summarize_devices,
)

SETTING = MarketAnalysisSetting.defaults()
NOW = datetime(2026, 12, 3, 1, 0)


def row(gate: dict | None, decision: str = "skip") -> GateRow:
    return GateRow(
        created_at=NOW,
        regime="neutral",
        provisional=False,
        decision=decision,
        skip_reason=None,
        gate=gate,
    )


def device(out: list[dict], device_id: str) -> dict:
    return next(d for d in out if d["id"] == device_id)


def buy(*gates: dict | None) -> list[dict]:
    return summarize_devices([row(g) for g in gates], [], SETTING)


# V1 — 게이트 4종


@pytest.mark.parametrize(
    "key", ["reentry", "fundamental_gate", "correlation", "distribution"]
)
def test_gate_devices_count_hits_extra_and_errors(key):
    out = buy(
        None,  # 이전 기록 — 세지 않음
        {"passed": True},  # 키 없음 — 세지 않음
        {"passed": True, key: {"mode": "shadow", "would_block": True}},
        {"passed": False, key: {"mode": "shadow", "would_block": True}},
        {key: {"mode": "shadow", "would_block": True}},  # 시세 없음 경로 — passed 없음
        {"passed": True, key: {"mode": "shadow", "would_block": False}},
        {"passed": True, key: {"mode": "shadow", "error": "실패"}},
        {key: "깨진 값"},
    )
    d = device(out, key)
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (5, 3, 1, 1)
    assert d["side"] == "buy" and d["kind"] == "gate"


# V2 — F2 서버 판정


def test_f2_counts_mismatch_new_fails_and_undetermined():
    out = buy(
        {"fundamental_server": {"f2": "fail", "llm_f2": "pass", "mismatch": True}},
        {"fundamental_server": {"f2": "fail", "llm_f2": "fail", "mismatch": False}},
        {"fundamental_server": {"f2": "pass", "llm_f2": "fail", "mismatch": True}},
        {"fundamental_server": {"f2": None, "reason": "판단 사실 없음"}},
    )
    d = device(out, "industry_f2")
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (4, 2, 1, 1)
    assert d["detail"] == {"server_fail": 2}


# V3 — 브리프 보정


def test_macro_counts_changed_pass_both_ways():
    out = buy(
        {"macro": {"would_pass": False, "actual_pass": True}},  # 켜면 새로 막힘
        {"macro": {"would_pass": True, "actual_pass": False}},  # 켜면 새로 통과
        {"macro": {"would_pass": True, "actual_pass": True}},
        {"macro": {"would_pass": None, "actual_pass": None}},  # 시세 없음
    )
    d = device(out, "macro")
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (4, 2, 1, 0)
    assert d["detail"] == {"to_pass": 1, "to_block": 1}


# V4 — 과거 거래·공시


def test_recall_buy_and_sell_are_separate():
    picked = {"journal_recall": {"mode": "shadow", "candidates": 2, "picked": [{}]}}
    empty = {"journal_recall": {"mode": "shadow", "candidates": 2, "picked": []}}
    failed = {"journal_recall": {"mode": "shadow", "error": "저널 조회 실패"}}
    out = summarize_devices(
        [row(picked), row(empty)], [row(picked), row(failed)], SETTING
    )
    b, s = device(out, "journal_recall_buy"), device(out, "journal_recall_sell")
    assert (b["records"], b["hits"], b["extra"], b["errors"]) == (2, 1, None, 0)
    assert (s["records"], s["hits"], s["errors"]) == (2, 1, 1)
    assert s["side"] == "sell"


def test_sell_disclosures_count_critical_and_errors():
    out = summarize_devices(
        [],
        [
            row({"disclosures": {"count": 2, "error": None, "critical": [{}]}}),
            row({"disclosures": {"count": 0, "error": None, "critical": []}}),
            row({"disclosures": {"count": 0, "error": "DART_TIMEOUT", "critical": []}}),
        ],
        SETTING,
    )
    d = device(out, "sell_disclosures")
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (3, 1, None, 1)
    assert d["mode"] == "always"


# V5 — 표본·모드·순서


@pytest.mark.parametrize(("n", "short"), [(SAMPLE_MIN - 1, True), (SAMPLE_MIN, False)])
def test_sample_short_boundary(n, short):
    gate = {"passed": True, "reentry": {"would_block": False}}
    d = device(buy(*[gate] * n), "reentry")
    assert d["sample_short"] is short


def test_modes_come_from_settings_and_order_is_fixed():
    s = dataclasses.replace(SETTING, correlation_mode="live", macro_mode="off")
    out = summarize_devices([], [], s)
    assert [d["id"] for d in out] == [d.id for d in DEVICES]
    assert device(out, "correlation")["mode"] == "live"
    assert device(out, "macro")["mode"] == "off"
    assert all(d["records"] == 0 and d["sample_short"] for d in out)


# ma-server-f1-f3 §3.5 — F1·F3 서버 판정


def _f13(f1: str | None, llm1: str | None, f3: str | None, llm3: str | None) -> dict:
    def item(result, llm):
        return {
            "result": result,
            "llm": llm,
            "mismatch": llm is not None and llm != result,
        }

    return {
        "fundamental_f13": {
            "mode": "shadow",
            "f1": item(f1, llm1),
            "f3": item(f3, llm3),
            "error": None,
        }
    }


def test_f13_counts_mismatch_new_fails_and_undetermined():
    out = buy(
        _f13("fail", "pass", "pass", "pass"),  # 불일치 · 새로 fail
        _f13("pass", "pass", "fail", "fail"),  # 같음 · 서버 fail 이지만 LLM 도 fail
        _f13("pass", "fail", "no_data", None),  # 불일치
        {"fundamental_f13": {"mode": "shadow", "error": "ValueError"}},
        {
            "fundamental_f13": {
                "mode": "shadow",
                "f1": None,
                "f3": None,
                "reason": "손익 사실 없음",
            }
        },
    )
    d = device(out, "fundamental_f13")
    assert d["side"] == "buy" and d["kind"] == "f13" and d["mode"] == "shadow"
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (5, 2, 1, 2)
    assert d["detail"] == {"f1_fail": 1, "f3_fail": 1}


# ma-position-sizing §4.2 T-12 — 진입 비중 축소


def _sizing(weight: str, reasons: list[str]) -> dict:
    return {
        "sizing": {
            "mode": "shadow",
            "weight": weight,
            "applied": "1.000",
            "reasons": reasons,
            "score": 8,
            "min_score": 7,
            "margin": 0,
        }
    }


def test_sizing_counts_reduced_entries_reasons_and_errors():
    out = buy(
        _sizing("0.500", ["REGIME_WEAK"]),
        _sizing("0.500", ["REGIME_WEAK", "SCORE_BOUNDARY"]),
        _sizing("1.000", []),
        {"sizing": {"mode": "shadow", "error": "RuntimeError"}},
        {"passed": False},  # 게이트 미통과 — 기록 없음, 세지 않는다
    )
    d = device(out, "position_sizing")
    assert (d["kind"], d["mode"], d["side"]) == ("sizing", "shadow", "buy")
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (4, 2, None, 1)
    assert d["detail"] == {"regime_weak": 2, "score_boundary": 1}


def test_sizing_mode_comes_from_settings():
    s = dataclasses.replace(SETTING, position_sizing_mode="live")
    assert device(summarize_devices([], [], s), "position_sizing")["mode"] == "live"


# ma-extra-confirmation §2.1 — 약세 추가 확인은 GATE 규칙 그대로


def test_extra_confirmation_device_uses_gate_rules():
    key = "extra_confirmation"
    out = buy(
        {"passed": True, key: {"mode": "shadow", "would_block": True}},
        {"passed": False, key: {"mode": "shadow", "would_block": True}},
        {"passed": True, key: {"mode": "shadow", "would_block": False}},
        {"passed": True, key: {"mode": "shadow", "error": "판정 실패"}},
    )
    d = device(out, key)
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (4, 2, 1, 1)
    assert d["kind"] == "gate" and d["mode"] == "shadow"


# ma-missing-price-levels §4.2 — 서버 가격 후보 (A2)


def _lc(**kw) -> dict:
    return {"level_candidates": {"mode": "shadow", "fill": None, **kw}}


def test_level_candidates_device_counts_fills_and_detail():
    fill = {"target": "11000", "stop": None}
    out = buy(
        _lc(fill=fill, price_ok=True, would_pass=False),
        _lc(fill=fill, price_ok=False, would_pass=False),
        _lc(no_candidate=["NO_RESISTANCE_ABOVE"]),
        _lc(),
        {"level_candidates": {"mode": "shadow", "error": "판정 실패"}},
        {"passed": False},
    )
    d = device(out, "level_candidates")
    assert (d["kind"], d["mode"], d["side"]) == ("levels", "shadow", "buy")
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (5, 2, None, 1)
    assert d["detail"] == {
        "price_ok": 1,
        "would_pass": 0,
        "no_resistance": 1,
        "no_support": 0,
    }


def test_level_candidates_mode_comes_from_settings():
    s = dataclasses.replace(SETTING, level_candidates_mode="off")
    assert device(summarize_devices([], [], s), "level_candidates")["mode"] == "off"


# ma-high-position §8.3 S5 — 고점 대비 위치도 GATE 규칙 그대로


def test_high_position_device_uses_gate_rules():
    key = "high_position"
    out = buy(
        {"passed": True, key: {"mode": "shadow", "would_block": True}},
        {"passed": False, key: {"mode": "shadow", "would_block": True}},
        {"passed": True, key: {"mode": "shadow", "would_block": False}},
        {"passed": True, key: {"mode": "shadow", "error": "봉 부족", "bars": 120}},
    )
    d = device(out, key)
    assert (d["records"], d["hits"], d["extra"], d["errors"]) == (4, 2, 1, 1)
    assert (d["kind"], d["mode"], d["side"]) == ("gate", "shadow", "buy")
