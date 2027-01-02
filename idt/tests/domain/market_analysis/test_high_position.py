"""ma-high-position §3.1 — 고점 대비 위치 판정 (D1·D2)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.domain.market_analysis.entry_diagnostics import normalize_reason
from src.domain.market_analysis.high_position import (
    assess_high_position,
    high_position_reason,
    threshold_for,
)

D = Decimal
HIGH = D("10000")
SEVENTY = D("70")


@pytest.mark.parametrize(
    ("price", "pct", "blocked"),
    [
        ("6999", "69.99", True),
        ("7000", "70.00", False),  # 같으면 통과
        ("7001", "70.01", False),
        ("6999.6", "69.99", True),  # 69.996 을 70.00 으로 올려 적지 않는다
        ("10500", "105.00", False),  # 고점 갱신 중
    ],
)
def test_ratio_against_threshold_d1(price, pct, blocked):
    r = assess_high_position(D(price), HIGH, SEVENTY)
    assert (r.pct, r.would_block) == (D(pct), blocked)


def test_threshold_is_none_for_regimes_without_a_value_d2():
    by_regime = {"neutral": SEVENTY}
    assert threshold_for("neutral", by_regime) == SEVENTY
    assert threshold_for("bull", by_regime) is None
    assert threshold_for(None, by_regime) is None
    assert threshold_for("neutral", {}) is None


@pytest.mark.parametrize(
    ("threshold", "text"),
    [("70", "70"), ("70.00", "70"), ("67.5", "67.5")],
)
def test_reason_text_and_its_code(threshold, text):
    reason = high_position_reason(D("62.41"), D(threshold))
    assert reason == f"HIGH_POSITION(62.41<{text})"
    assert normalize_reason(reason) == "HIGH_POSITION"
