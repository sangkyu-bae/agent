"""진입 비중 정책 (ma-position-sizing design §3.1, §8.2 T-1~5)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from src.domain.market_analysis.position_sizing import (
    FULL_WEIGHT,
    REGIME_WEAK,
    SCORE_BOUNDARY,
    applied_weight,
    decide_slot_weight,
    sizing_record,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

BASE = MarketAnalysisSetting.defaults()
HALF = Decimal("0.500")


def _decide(regime: Regime, score: int, **changes):
    setting = dataclasses.replace(BASE, **changes)
    return decide_slot_weight(regime=regime, score=score, setting=setting)


@pytest.mark.parametrize(
    ("regime", "reduced"),
    [
        (Regime.STRONG_BULL, False),
        (Regime.BULL, False),
        (Regime.NEUTRAL, False),
        (Regime.BEAR, True),
        (Regime.STRONG_BEAR, True),
    ],
)
def test_t1_only_weak_regimes_reduce(regime, reduced):
    r = _decide(regime, score=10)
    assert r.reasons == ((REGIME_WEAK,) if reduced else ())
    assert r.weight == (HALF if reduced else FULL_WEIGHT)


def test_t2_score_equal_to_minimum_is_boundary():
    at_min = _decide(Regime.BULL, score=6)  # bull 최소 6
    above = _decide(Regime.BULL, score=7)
    assert at_min.reasons == (SCORE_BOUNDARY,) and at_min.weight == HALF
    assert above.reasons == () and above.weight == FULL_WEIGHT
    assert (at_min.score, at_min.min_score) == (6, 6)


def test_t3_margin_widens_the_boundary():
    r = _decide(Regime.BULL, score=7, sizing_score_margin=1)
    assert r.reasons == (SCORE_BOUNDARY,)


def test_t4_two_reasons_do_not_reduce_further():
    r = _decide(Regime.BEAR, score=7)  # bear 최소 7
    assert r.reasons == (REGIME_WEAK, SCORE_BOUNDARY)
    assert r.weight == HALF


def test_reduced_weight_follows_setting_and_has_three_decimals():
    r = _decide(Regime.BEAR, score=10, reduced_slot_weight=Decimal("0.3"))
    assert r.weight == Decimal("0.300")
    assert r.weight.as_tuple().exponent == -3


def test_minimum_comes_from_setting_min_score():
    r = _decide(Regime.BULL, score=8, min_score_by_regime={"bull": 8})
    assert r.min_score == 8 and r.reasons == (SCORE_BOUNDARY,)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("off", FULL_WEIGHT), ("shadow", FULL_WEIGHT), ("live", HALF)],
)
def test_t5_applied_weight_by_mode(mode, expected):
    assert applied_weight(_decide(Regime.BEAR, score=10), mode) == expected


def test_record_has_mode_weights_reasons_and_scores():
    r = _decide(Regime.BEAR, score=7)
    assert sizing_record(r, "shadow", margin=0) == {
        "mode": "shadow",
        "weight": "0.500",
        "applied": "1.000",
        "reasons": ["REGIME_WEAK", "SCORE_BOUNDARY"],
        "score": 7,
        "min_score": 7,
        "margin": 0,
    }
