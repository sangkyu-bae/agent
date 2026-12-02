"""약세장 재무 미달 게이트 판정 — ma-fundamental-gate Design §3.1 (U1·U2)."""

from __future__ import annotations

import pytest
from src.domain.market_analysis.fundamental_gate import (
    GATED_REGIMES,
    FundamentalGateMode,
    assess_fundamental_gate,
    fundamental_gate_reason,
)
from src.domain.market_analysis.judgement_facts import JudgementParams
from src.domain.market_analysis.value_objects import Regime

ZERO = {Regime.BEAR: 0, Regime.STRONG_BEAR: 0}


def _check(**results):
    return {k: {"result": v, "note": ""} for k, v in results.items()}


# U1 — 판정 표


@pytest.mark.parametrize("regime", [Regime.BEAR, Regime.STRONG_BEAR])
def test_u1_one_fail_blocks_in_bear_regimes(regime):
    a = assess_fundamental_gate(regime, _check(F1="pass", F2="fail"), ZERO)
    assert (a.applies, a.fails, a.max_fails, a.blocked) == (True, ("F2",), 0, True)


@pytest.mark.parametrize("regime", [Regime.NEUTRAL, Regime.BULL, Regime.STRONG_BULL])
def test_u1_other_regimes_are_not_judged(regime):
    a = assess_fundamental_gate(regime, _check(F2="fail", F3="fail"), ZERO)
    assert (a.applies, a.fails, a.max_fails, a.blocked) == (False, None, None, False)


def test_u1_no_data_is_not_a_fail():
    a = assess_fundamental_gate(
        Regime.STRONG_BEAR, _check(F1="no_data", F2="no_data", F3="pass"), ZERO
    )
    assert (a.fails, a.blocked) == ((), False)


def test_u1_allowed_count():
    allow1 = {Regime.BEAR: 1, Regime.STRONG_BEAR: 1}
    one = assess_fundamental_gate(Regime.BEAR, _check(F2="fail"), allow1)
    two = assess_fundamental_gate(Regime.BEAR, _check(F3="fail", F2="fail"), allow1)
    assert (one.blocked, one.max_fails) == (False, 1)
    assert (two.blocked, two.fails) == (True, ("F2", "F3"))  # 키 정렬


@pytest.mark.parametrize("check", [None, {}, "fail", ["F2"]])
def test_u1_missing_check_is_not_judged(check):
    a = assess_fundamental_gate(Regime.STRONG_BEAR, check, ZERO)
    assert (a.applies, a.fails, a.blocked) == (True, None, False)


def test_u1_malformed_items_are_ignored():
    check = {"F1": "fail", "F2": {"result": "fail"}, "F3": None, "F4": {"note": "x"}}
    a = assess_fundamental_gate(Regime.STRONG_BEAR, check, ZERO)
    assert (a.fails, a.blocked) == (("F2",), True)


# U2 — 사유 문자열


def test_u2_reason():
    a = assess_fundamental_gate(
        Regime.STRONG_BEAR, _check(F3="fail", F2="fail"), ZERO
    )
    assert fundamental_gate_reason(a, Regime.STRONG_BEAR) == (
        "FUNDAMENTAL_GATE(F2·F3, strong_bear)"
    )


def test_modes_and_regimes():
    assert [m.value for m in FundamentalGateMode] == ["off", "shadow", "live"]
    assert GATED_REGIMES == (Regime.BEAR, Regime.STRONG_BEAR)


# 허용 수 (Design §3.2)


def test_params_defaults_and_range():
    p = JudgementParams()
    assert (p.fundamental_max_fails_bear, p.fundamental_max_fails_strong_bear) == (0, 0)
    got = JudgementParams.from_dict(
        {"fundamental_max_fails_bear": 2, "fundamental_max_fails_strong_bear": 4}
    )
    assert (got.fundamental_max_fails_bear, got.fundamental_max_fails_strong_bear) == (
        2,
        4,
    )
    for bad in (
        {"fundamental_max_fails_bear": -1},
        {"fundamental_max_fails_strong_bear": 5},
    ):
        with pytest.raises(ValueError):
            JudgementParams.from_dict(bad)
