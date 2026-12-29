"""ma-high-position §3.4·§6 — 고점 대비 위치 체크 객체 (C1~C3)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from src.application.market_analysis.high_position_check import (
    BARS_SHORT,
    CHECK_FAILED,
    NO_HIGH,
    NO_QUOTE,
    check_high_position,
    failed_check,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

D = Decimal
SETTING = MarketAnalysisSetting.defaults()
LIVE = dataclasses.replace(SETTING, high_position_mode="live")


def _check(price="6241", high="10000", bars=250, regime="neutral", setting=SETTING):
    return check_high_position(
        regime,
        None if price is None else D(price),
        None if high is None else D(high),
        bars,
        setting,
    )


@pytest.mark.parametrize("mode", ["off", "깨진 값"])
def test_off_or_broken_mode_records_nothing_c1(mode):
    c = _check(setting=dataclasses.replace(SETTING, high_position_mode=mode))
    assert c.reasons == () and c.gate() == {}


def test_regime_without_threshold_records_nothing_c1():
    assert _check(regime="bull").gate() == {}
    empty = dataclasses.replace(LIVE, high_position_by_regime={})
    assert _check(setting=empty).gate() == {} and _check(setting=empty).reasons == ()


def test_shadow_records_without_a_reason_c2():
    c = _check()
    assert c.reasons == ()
    assert c.gate() == {
        "high_position": {
            "mode": "shadow",
            "regime": "neutral",
            "pct": 62.41,
            "high": "10000",
            "bars": 250,
            "threshold": 70.0,
            "would_block": True,
        }
    }


def test_live_adds_the_reason_only_below_the_threshold_c2():
    assert _check(setting=LIVE).reasons == ("HIGH_POSITION(62.41<70)",)
    passed = _check(price="7000", setting=LIVE)
    assert passed.reasons == () and passed.record["would_block"] is False


@pytest.mark.parametrize(
    ("kw", "error"),
    [
        ({"price": None}, {"bars": 250, "error": NO_QUOTE}),
        ({"high": None, "bars": None}, {"error": NO_HIGH}),
        ({"high": "0"}, {"bars": 250, "error": NO_HIGH}),
        ({"bars": 199}, {"bars": 199, "error": BARS_SHORT}),
    ],
)
def test_unknown_inputs_never_block_c3(kw, error):
    c = _check(setting=LIVE, **kw)
    assert c.reasons == ()
    assert c.record == {"mode": "live", "regime": "neutral", **error}


def test_min_bars_boundary_and_override_c3():
    assert "error" not in _check(bars=200).record
    relaxed = dataclasses.replace(
        SETTING, judgement_params={"high_position_min_bars": 120}
    )
    assert "error" not in _check(bars=120, setting=relaxed).record


def test_failed_check_records_only_when_it_would_judge_c3():
    assert failed_check("neutral", SETTING).record == {
        "mode": "shadow",
        "regime": "neutral",
        "error": CHECK_FAILED,
    }
    assert failed_check("bull", SETTING).gate() == {}
