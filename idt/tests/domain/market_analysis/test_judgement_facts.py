"""판단 사실 규칙 — 모멘텀 신호 · 추세 게이트 · 과열.

ma-judgement-criteria design §3.1.
모든 값은 서버가 도구 결과에서 계산한 사실이다.
재료가 없으면 판정하지 않는다(None·제외).
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from src.domain.market_analysis.judgement_facts import (
    EvidenceStatus,
    JudgementFacts,
    JudgementParams,
    MomentumSignal,
    RejectionCode,
    momentum_signals,
    overheated,
    trend_gate,
)

D = Decimal
P = JudgementParams()


def _facts(**kw) -> JudgementFacts:
    base = dict(
        close=D("10000"),
        ma={5: D("9900"), 20: D("9800"), 60: D("9500"), 120: D("9000")},
        ma20_slope_pct=D("0.5"),
        ma60_slope_pct=D("0.2"),
        gap_ma20_pct=D("2.04"),
        volume_ratio=D("1.0"),
        rsi14=D("55"),
        foreign_streak=1,
        institution_streak=-1,
        smart_streak=1,
        smart_net_5d=100,
        high_n=D("12000"),
        high_n_bars=250,
        near_high_pct=D("83.33"),
        breakout=False,
        sector_change_20d=D("1.0"),
        board_change_20d=D("2.0"),
        sector_above_ma20=True,
        provisional=False,
        status={},
    )
    base.update(kw)
    return JudgementFacts(**base)


# ── 모멘텀 신호 ────────────────────────────────────────────────────────────


def test_quiet_facts_have_no_signal():
    assert momentum_signals(_facts(), P) == ()


def test_each_signal_fires_on_its_own_fact():
    facts = _facts(
        volume_ratio=D("2.5"),
        smart_streak=3,
        near_high_pct=D("96"),
        sector_change_20d=D("5"),
        breakout=True,
    )
    assert momentum_signals(facts, P) == (
        MomentumSignal.VOLUME_SURGE,
        MomentumSignal.SMART_MONEY,
        MomentumSignal.NEAR_HIGH,
        MomentumSignal.SECTOR_UP,
        MomentumSignal.BREAKOUT,
    )


def test_breakout_needs_volume():
    assert MomentumSignal.BREAKOUT not in momentum_signals(
        _facts(breakout=True, volume_ratio=D("1.2")), P
    )
    assert MomentumSignal.BREAKOUT in momentum_signals(
        _facts(breakout=True, volume_ratio=D("1.5")), P
    )


def test_sector_up_needs_to_beat_the_market_and_be_above_its_ma20():
    assert MomentumSignal.SECTOR_UP not in momentum_signals(
        _facts(sector_change_20d=D("3"), board_change_20d=D("4")), P
    )
    assert MomentumSignal.SECTOR_UP not in momentum_signals(
        _facts(sector_change_20d=D("5"), sector_above_ma20=False), P
    )
    # 시장이 내려도 업종이 0 이하면 강세가 아니다
    assert MomentumSignal.SECTOR_UP not in momentum_signals(
        _facts(sector_change_20d=D("-1"), board_change_20d=D("-3")), P
    )


def test_intraday_bars_do_not_count_volume_signals():
    facts = _facts(provisional=True, volume_ratio=D("3"), breakout=True)
    signals = momentum_signals(facts, P)
    assert MomentumSignal.VOLUME_SURGE not in signals
    assert MomentumSignal.BREAKOUT not in signals


def test_missing_facts_never_fire():
    facts = _facts(
        volume_ratio=None,
        smart_streak=None,
        near_high_pct=None,
        sector_change_20d=None,
        board_change_20d=None,
        sector_above_ma20=None,
        breakout=None,
    )
    assert momentum_signals(facts, P) == ()


def test_thresholds_come_from_params():
    params = dataclasses.replace(P, volume_surge=D("1.0"), smart_days=1)
    assert momentum_signals(_facts(), params) == (
        MomentumSignal.VOLUME_SURGE,
        MomentumSignal.SMART_MONEY,
    )


def test_params_can_be_overridden_from_setting_json():
    params = JudgementParams.from_dict({"volume_surge": "3", "smart_days": 5})
    assert params.volume_surge == D("3") and params.smart_days == 5
    assert params.near_high_pct == P.near_high_pct
    assert JudgementParams.from_dict(None) == P


# ── 추세 게이트 · 과열 ──────────────────────────────────────────────────────


def _downtrend(**kw) -> JudgementFacts:
    base = dict(
        close=D("9000"),
        ma={5: D("9100"), 20: D("9600"), 60: D("9800"), 120: D("10000")},
        ma20_slope_pct=D("-1.2"),
        gap_ma20_pct=D("-6.25"),
    )
    base.update(kw)
    return _facts(**base)


def test_trend_gate_hits_a_falling_stock_below_its_ma60():
    assert trend_gate(_downtrend(), P) is True


def test_trend_gate_passes_when_any_condition_is_missing():
    assert trend_gate(_downtrend(ma20_slope_pct=D("0.1")), P) is False
    assert trend_gate(_downtrend(gap_ma20_pct=D("-3")), P) is False
    assert (
        trend_gate(_downtrend(ma={5: None, 20: D("9600"), 60: D("8800"), 120: None}), P)
        is False
    )


def test_trend_gate_without_material_is_unknown():
    assert (
        trend_gate(_downtrend(ma={5: None, 20: None, 60: None, 120: None}), P) is None
    )
    assert trend_gate(_downtrend(ma20_slope_pct=None), P) is None


def test_overheated_needs_rsi_gap_and_selling():
    hot = _facts(rsi14=D("82"), gap_ma20_pct=D("21"), smart_net_5d=-50)
    assert overheated(hot, P) is True
    assert overheated(dataclasses.replace(hot, smart_net_5d=10), P) is False
    assert overheated(dataclasses.replace(hot, rsi14=None), P) is None


# ── 코드 목록 ──────────────────────────────────────────────────────────────


def test_rejection_codes_are_a_closed_list():
    assert {c.value for c in RejectionCode} == {
        "SCORE_LOW",
        "FUNDAMENTAL_FAIL",
        "MOMENTUM_LOW",
        "TREND_GATE",
        "OVERHEATED",
        "NEGATIVE_EVENT",
        "NO_PRICE_LEVEL",
        "DATA_INSUFFICIENT",
    }


def test_evidence_status_codes():
    assert {s.value for s in EvidenceStatus} == {
        "OK",
        "NOT_REQUESTED",
        "SOURCE_UNAVAILABLE",
        "NOT_IN_INPUT",
        "PROVISIONAL",
    }


def test_facts_serialize_to_json_friendly_dict():
    data = _facts(status={"daily": EvidenceStatus.OK}).to_dict()
    assert data["close"] == "10000"
    assert data["ma"] == {"5": "9900", "20": "9800", "60": "9500", "120": "9000"}
    assert data["status"] == {"daily": "OK"}
    assert data["high_n_bars"] == 250 and data["breakout"] is False


# ── ma-server-f1-f3 §3.2 — ROE 문턱 · 손익 묶음 ──


def test_min_roe_pct_defaults_to_five_and_can_be_overridden():
    assert P.min_roe_pct == D("5")
    assert JudgementParams.from_dict({"min_roe_pct": "7.5"}).min_roe_pct == D("7.5")


def test_earnings_stay_out_of_the_prompt_dict():
    """손익 묶음은 서버 판정에만 쓴다 — 머리 사실 JSON(프롬프트)은 그대로."""
    from src.domain.market_analysis.fundamental_server import Amounts, EarningsFacts

    earnings = EarningsFacts(
        latest_period=None,
        latest_operating=Amounts(1, 0),
        latest_revenue=None,
        annual_period=None,
        annual_operating=None,
        annual_revenue=None,
        annual_net_income=None,
        annual_equity=None,
        financial=False,
    )
    plain = _facts().to_dict()
    data = dataclasses.replace(_facts(), earnings=earnings).to_dict()
    assert "earnings" not in data
    assert data == plain
