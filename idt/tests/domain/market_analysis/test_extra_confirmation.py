"""ma-extra-confirmation §3.1 — 약세 체제 추가 확인 판정 (domain 순수 규칙)."""

from __future__ import annotations

import pytest
from src.domain.market_analysis.extra_confirmation import (
    Factor,
    confirm,
    extra_confirmation_reason,
    flow_status,
    leader_status,
    required_for,
)

DEFAULT = {"strong_bull": 0, "bull": 0, "neutral": 0, "bear": 1, "strong_bear": 1}


@pytest.mark.parametrize(
    ("value", "expected"), [(None, None), (0, False), (-1, False), (1, True)]
)
def test_flow_status(value, expected):
    assert flow_status(value) is expected


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (None, None),
        (["NO_BRIEF"], None),
        (["SECTOR_UNKNOWN"], None),
        (["SECTOR_NOT_RANKED"], None),
        (["TOP_STRENGTH"], True),
        (["TOP_STRENGTH", "PLUS_BLOCKED_TREND_GATE"], True),
        (["BOTTOM_STRENGTH"], False),
        ([], False),
    ],
)
def test_leader_status(codes, expected):
    assert leader_status(codes) is expected


def test_flow_alone_passes_when_leader_unknown():
    c = confirm(1, True, None)
    assert c.met == (Factor.FLOW,) and c.unknown == (Factor.LEADER,)
    assert c.determined and not c.would_block


def test_both_missed_blocks():
    c = confirm(1, False, False)
    assert c.missed == (Factor.FLOW, Factor.LEADER)
    assert c.would_block


def test_known_factor_decides_when_other_unknown():
    c = confirm(1, False, None)
    assert c.would_block and c.unknown == (Factor.LEADER,)


def test_both_unknown_is_not_determined_and_does_not_block():
    c = confirm(1, None, None)
    assert not c.determined and not c.would_block
    assert c.unknown == (Factor.FLOW, Factor.LEADER)


def test_two_required_with_one_known_blocks():
    c = confirm(2, True, None)
    assert c.would_block


def test_two_required_both_met_passes():
    assert not confirm(2, True, True).would_block


@pytest.mark.parametrize(
    ("regime", "expected"), [("bear", 1), ("strong_bear", 1), ("neutral", 0), (None, 0)]
)
def test_required_for(regime, expected):
    assert required_for(regime, DEFAULT) == expected


def test_required_for_missing_key_is_zero():
    assert required_for("bear", {}) == 0


def test_reason_has_regime_and_counts():
    c = confirm(1, False, None)
    assert extra_confirmation_reason("strong_bear", c) == (
        "EXTRA_CONFIRMATION(strong_bear 0/1)"
    )
