"""매수 가격 조건 진단·미진입 사유 집계.

ma-entry-gate-diagnostics Design §3·§4 (D1~D9).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from src.domain.market_analysis.entry_diagnostics import (
    GateRow,
    Material,
    diagnose_levels,
    normalize_reason,
    read_material,
    summarize_gates,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

D = Decimal
SECTION = (
    "## 기술적 분석\n\n### 지지·저항\n"
    "- 지지: 5,740원(12-01 장중 저가, 미확정), 5,580원(11-30 저가). "
    "그 아래 5,020원(11-27 저가)이 있다(근거 daily).\n"
    "- 저항: 6,200원(11-30 고가), 6,450원(09-08 고가)(근거 daily).\n"
    "- 5,580원 지지가 유지되면 상승 구간이 이어진다.\n"
)
BOLD = (
    "### 지지·저항 (일봉 근거)\n"
    "- **저항:** 2,200원(2026-10-15 고가), 2,190원(2026-10-14 고가).\n"
    "- **지지:** 2,045원(2026-11-30 고가), 1,830원(2026-11-23 종가).\n"
)


# D1 — 가격 재료 판독


def test_d1_material_absent_when_no_section():
    assert read_material(None) == Material(False, None, None)
    assert read_material("") == Material(False, None, None)


def test_d1_counts_prices_on_support_and_resistance_lines():
    assert read_material(SECTION) == Material(True, 3, 2)
    assert read_material(BOLD) == Material(True, 2, 2)


def test_d1_present_but_uncountable():
    assert read_material("## 기술적 분석\n추세만 설명한다.") == Material(
        True, None, None
    )


# D2~D5 — 가격 조건 진단


def _diag(**kw):
    base = dict(
        target=D("6200"),
        stop=D("5580"),
        price=D("6020"),
        min_rr=D("2.00"),
        high_n=D("6450"),
        high_n_bars=250,
        near_high_pct=D("93.33"),
        near_high_threshold=D("95"),
        material=Material(True, 3, 2),
    )
    base.update(kw)
    return diagnose_levels(**base)


@pytest.mark.parametrize(
    ("target", "stop", "missing"),
    [
        (D("6200"), D("5580"), "none"),
        (None, None, "both"),
        (None, D("5580"), "target_only"),
        (D("6200"), None, "stop_only"),
    ],
)
def test_d2_missing_kind(target, stop, missing):
    assert _diag(target=target, stop=stop)["missing"] == missing


def test_d3_required_target_from_min_rr():
    out = _diag()
    assert out["required_target"] == "6900"
    assert out["required_target_pct"] == "14.62"
    assert out["target_gap_pct"] == "-11.63"
    assert out["min_rr"] == "2.00"
    assert out["material"] == {"present": True, "supports": 3, "resistances": 2}


def test_d4_breakout_and_near_high():
    out = _diag()
    assert out["breakout_needed"] is True  # 6900 > 6450
    assert out["near_high"] is False
    assert _diag(high_n=D("7000"))["breakout_needed"] is False
    assert _diag(near_high_pct=D("95"))["near_high"] is True
    none = _diag(high_n=None, near_high_pct=None)
    assert none["breakout_needed"] is None and none["near_high"] is None
    assert none["high_n"] is None


@pytest.mark.parametrize(
    "kw",
    [dict(stop=D("6100")), dict(price=None), dict(stop=None)],
)
def test_d5_no_required_target_without_valid_stop_or_price(kw):
    out = _diag(**kw)
    assert out["required_target"] is None
    assert out["required_target_pct"] is None
    assert out["target_gap_pct"] is None
    assert out["breakout_needed"] is None


# D6 — 사유 정규화


@pytest.mark.parametrize(
    ("code", "norm"),
    [
        ("RR_BELOW_MIN(0.64<2.00)", "RR_BELOW_MIN"),
        ("SCORE_BELOW_MIN(4<8, strong_bear)", "SCORE_BELOW_MIN"),
        ("DECISION_SKIP", "DECISION_SKIP"),
        (" STOP_TOO_WIDE(9.1>7.00) ", "STOP_TOO_WIDE"),
    ],
)
def test_d6_normalize_reason(code, norm):
    assert normalize_reason(code) == norm


# D7~D9 — 집계


def _row(
    reasons=None,
    *,
    rr=None,
    stop_pct=None,
    regime="strong_bear",
    decision="skip",
    levels=None,
    target=None,
    stop=None,
    skip_reason=None,
    gate=True,
    provisional=False,
):
    g = None
    if gate:
        g = {
            "passed": decision == "enter",
            "reasons": list(reasons or []),
            "price": "100",
            "rr": None if rr is None else str(rr),
            "stop_pct": None if stop_pct is None else str(stop_pct),
        }
        if levels is not None:
            g["levels"] = levels
    return GateRow(
        created_at=datetime(2026, 11, 30, 1, 0),
        regime=regime,
        provisional=provisional,
        decision=decision,
        skip_reason=skip_reason,
        gate=g,
        target=target,
        stop=stop,
    )


def _summary(rows, setting=None, **kw):
    s = setting or MarketAnalysisSetting.defaults()
    args = dict(limits=s.price_limits, overrides=_overrides(s))
    args.update(kw)
    return summarize_gates(rows, **args)


def _overrides(s):
    return {
        "min_rr": {k: float(v) for k, v in s.min_rr_by_regime.items()},
        "max_stop_pct": {k: float(v) for k, v in s.max_stop_pct_by_regime.items()},
    }


ROWS = [
    _row(
        [],
        rr=D("2.5"),
        stop_pct=D("4"),
        decision="enter",
        regime="neutral",
        target=D("110"),
        stop=D("96"),
    ),
    _row(
        [
            "DECISION_SKIP",
            "SCORE_BELOW_MIN(4<8, strong_bear)",
            "RR_BELOW_MIN(0.6<2.00)",
        ],
        rr=D("0.6"),
        stop_pct=D("5"),
        target=D("103"),
        stop=D("95"),
    ),
    _row(
        ["DECISION_SKIP", "RR_BELOW_MIN(1.6<2.00)", "STOP_TOO_WIDE(8<7.00)"],
        rr=D("1.6"),
        stop_pct=D("8"),
        target=D("112"),
        stop=D("92"),
    ),
    _row(
        ["RR_BELOW_MIN(1.6<2.00)"],
        rr=D("1.6"),
        stop_pct=D("5"),
        target=D("108"),
        stop=D("95"),
        regime="neutral",
    ),
    _row(
        ["DECISION_SKIP", "SCORE_BELOW_MIN(3<8, strong_bear)", "PRICE_LEVELS_MISSING"]
    ),
    _row(gate=False, skip_reason="JUDGE_FAILED: timeout"),
    _row(gate=False, skip_reason="buy 판단 보류 · QUOTE_UNAVAILABLE"),
]


def test_d7_counts_reasons_once_per_row_and_by_regime():
    out = _summary(ROWS)
    assert out["total"] == 7 and out["entered"] == 1 and out["with_gate"] == 5
    assert out["by_regime"] == {"neutral": 2, "strong_bear": 5}
    reasons = {r["code"]: r["count"] for r in out["reasons"]}
    assert reasons == {
        "DECISION_SKIP": 3,
        "RR_BELOW_MIN": 3,
        "SCORE_BELOW_MIN": 2,
        "STOP_TOO_WIDE": 1,
        "PRICE_LEVELS_MISSING": 1,
    }
    assert out["reasons"][0]["count"] == 3  # 많은 순


def test_d7_after_score_combinations():
    out = _summary(ROWS)
    assert out["score_passed"] == 3
    after = {tuple(a["codes"]): a["count"] for a in out["after_score"]}
    assert after == {(): 1, ("RR_BELOW_MIN", "STOP_TOO_WIDE"): 1, ("RR_BELOW_MIN",): 1}


def test_d7_rr_distribution():
    rr = _summary(ROWS)["rr"]
    assert rr["n"] == 4
    assert rr["median"] == 1.6  # 정렬 [0.6,1.6,1.6,2.5] → 인덱스 2
    assert rr["p25"] == 1.6 and rr["p75"] == 2.5
    assert rr["at_or_above_min"] == 1


def test_d8_whatif_clears_price_rules_and_counts_entries():
    out = _summary(ROWS, whatif_min_rr=D("1.5"), whatif_max_stop_pct=D("10"))
    w = out["whatif"]
    assert w["min_rr"] == 1.5 and w["max_stop_pct"] == 10.0 and w["approximate"]
    # 행 3(1.6/8, DECISION_SKIP 남음)·행 4(1.6/5, 가격 사유뿐) 해소, 행 2(0.6) 그대로
    assert w["price_cleared"] == 2
    assert w["would_enter"] == 1
    same = _summary(ROWS)["whatif"]
    assert same["price_cleared"] == 0 and same["would_enter"] == 0
    assert same["min_rr"] == 2.0 and same["max_stop_pct"] == 7.0


# ── ma-regime-price-limits §5.4 — 행별 체제 기준 (L5) ─────────────────────


def test_l5_rr_and_whatif_use_each_rows_regime():
    import dataclasses

    s = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        min_rr_by_regime={"neutral": D("1.5")},
    )
    out = _summary(ROWS, setting=s)
    # neutral 2.5·1.6 은 기준 1.5 이상, strong_bear 0.6·1.6 은 기준 2.00 미만
    assert out["rr"]["at_or_above_min"] == 2
    assert out["thresholds"] == {
        "min_rr": 2.0,
        "max_stop_pct": 7.0,
        "regime_overrides": {"min_rr": {"neutral": 1.5}, "max_stop_pct": {}},
    }
    # what-if 값이 없으면 각 행의 현재 기준 — neutral 행 4(1.6/5)는 해소
    w = out["whatif"]
    assert w["price_cleared"] == 1 and w["would_enter"] == 1
    # what-if 값이 있으면 모든 체제에 같은 값
    forced = _summary(ROWS, setting=s, whatif_min_rr=D("2.00"))["whatif"]
    assert forced["price_cleared"] == 0 and forced["min_rr"] == 2.0


def test_d9_missing_from_levels_or_legacy_columns():
    rows = [
        *ROWS,
        _row(
            ["PRICE_LEVELS_MISSING"],
            levels={"missing": "both", "material": {"present": False}},
        ),
        _row(
            ["PRICE_LEVELS_MISSING"],
            target=D("110"),
            levels={"missing": "stop_only", "material": {"present": True}},
        ),
        _row(
            ["PRICE_LEVELS_MISSING"],
            levels={"missing": "both", "material": {"present": True}},
        ),
    ]
    out = _summary(rows)
    assert out["missing"] == {"none": 4, "both": 3, "target_only": 0, "stop_only": 1}
    assert out["missing_both_cause"] == {
        "material_absent": 1,
        "material_present": 1,
        "unknown": 1,
    }
    assert out["with_levels"] == 3


def test_d9_no_gate_classified_by_skip_reason():
    out = _summary(ROWS)
    assert out["no_gate"] == {
        "JUDGE_FAILED": 1,
        "PARSE_FAILED": 0,
        "QUOTE_UNAVAILABLE": 1,
        "OTHER": 0,
    }


def test_empty_rows():
    out = _summary([])
    assert out["total"] == 0 and out["reasons"] == [] and out["rr"]["n"] == 0
    assert out["rr"]["median"] is None


def test_m3_agent_skip_alone_is_its_own_after_score_combo():
    """analysis M-3 — 서버 조건은 통과, 에이전트만 보류한 행은 따로 센다."""
    rows = [
        _row([], rr=D("2.5"), stop_pct=D("4"), decision="enter"),
        _row(["DECISION_SKIP"], rr=D("2.2"), stop_pct=D("4")),
        _row(["DECISION_SKIP", "RR_BELOW_MIN(1.6<2.00)"], rr=D("1.6"), stop_pct=D("4")),
    ]
    after = {tuple(a["codes"]): a["count"] for a in _summary(rows)["after_score"]}
    assert after == {(): 1, ("DECISION_SKIP",): 1, ("RR_BELOW_MIN",): 1}


# ma-missing-price-levels §4.2 — gate.level_candidates 집계 (A1)


def _with_lc(record):
    row = _row(["PRICE_LEVELS_MISSING"])
    row.gate["level_candidates"] = record
    return row


def test_level_candidates_counts():
    fill = {"target": "11000", "stop": None}
    rows = [
        _with_lc({"fill": fill, "price_ok": True, "would_pass": False}),
        _with_lc({"fill": fill, "price_ok": True, "would_pass": True, "applied": True}),
        _with_lc({"fill": None, "no_candidate": ["NO_RESISTANCE_ABOVE"]}),
        _with_lc({"fill": None, "no_candidate": ["NO_SUPPORT_BELOW"]}),
        _with_lc({"fill": None, "no_candidate": []}),
        _with_lc({"mode": "shadow", "error": "판정 실패"}),
        _row(["RR_BELOW_MIN"]),  # 기록 없음
        _row(gate=False),
    ]
    assert _summary(rows)["level_candidates"] == {
        "recorded": 6,
        "fillable": 2,
        "applied": 1,
        "price_ok": 2,
        "would_pass": 1,
        "no_resistance": 1,
        "no_support": 1,
        "errors": 1,
    }


def test_level_candidates_counts_are_zero_without_records():
    out = _summary([_row(["RR_BELOW_MIN"])])["level_candidates"]
    assert set(out.values()) == {0}
