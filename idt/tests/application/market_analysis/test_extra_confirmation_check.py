"""ma-extra-confirmation §3.4 — 약세 추가 확인 체크 객체 (모드·기록·사유)."""

from __future__ import annotations

import dataclasses

from src.application.market_analysis.extra_confirmation_check import (
    CHECK_FAILED,
    check_extra_confirmation,
    failed_check,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

SETTING = MarketAnalysisSetting.defaults()


def _with(**kw) -> MarketAnalysisSetting:
    return dataclasses.replace(SETTING, **kw)


def test_off_records_nothing():
    c = check_extra_confirmation(
        "strong_bear", -10, ["NO_BRIEF"], _with(extra_confirmation_mode="off")
    )
    assert c.reasons == () and c.gate() == {}


def test_regime_without_requirement_records_nothing():
    c = check_extra_confirmation("neutral", -10, ["NO_BRIEF"], SETTING)
    assert c.reasons == () and c.gate() == {}


def test_shadow_would_block_records_without_reason():
    c = check_extra_confirmation("strong_bear", -10, ["NO_BRIEF"], SETTING)
    assert c.reasons == ()
    assert c.gate() == {
        "extra_confirmation": {
            "mode": "shadow",
            "regime": "strong_bear",
            "required": 1,
            "met": [],
            "missed": ["flow"],
            "unknown": ["leader"],
            "smart_net_5d": -10,
            "macro_codes": ["NO_BRIEF"],
            "would_block": True,
        }
    }


def test_live_would_block_adds_the_reason():
    c = check_extra_confirmation(
        "bear", 0, ["BOTTOM_STRENGTH"], _with(extra_confirmation_mode="live")
    )
    assert c.reasons == ("EXTRA_CONFIRMATION(bear 0/1)",)
    assert c.record["would_block"] is True


def test_live_met_has_no_reason():
    c = check_extra_confirmation(
        "bear", -5, ["TOP_STRENGTH"], _with(extra_confirmation_mode="live")
    )
    assert c.reasons == () and c.record["met"] == ["leader"]


def test_live_both_unknown_does_not_block():
    c = check_extra_confirmation(
        "strong_bear", None, None, _with(extra_confirmation_mode="live")
    )
    assert c.reasons == ()
    assert c.record["would_block"] is False
    assert c.record["unknown"] == ["flow", "leader"]
    assert "error" not in c.record  # 판단표 GATE 규칙은 error 키 존재로 오류를 센다


def test_by_regime_override_is_used():
    c = check_extra_confirmation(
        "neutral", 10, None, _with(extra_confirmation_by_regime={"neutral": 2})
    )
    assert c.record["required"] == 2 and c.record["would_block"] is True


def test_failed_check_records_error_only_when_required():
    assert failed_check("strong_bear", SETTING).record == {
        "mode": "shadow",
        "regime": "strong_bear",
        "error": CHECK_FAILED,
    }
    assert failed_check("neutral", SETTING).gate() == {}
    assert (
        failed_check("strong_bear", _with(extra_confirmation_mode="off")).gate() == {}
    )
