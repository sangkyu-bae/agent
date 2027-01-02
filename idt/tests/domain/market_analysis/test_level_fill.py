"""서버 채움 값 읽기와 조합 — ma-level-fill-outcome design §3.1, §8.2."""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.domain.market_analysis.level_fill import (
    FillLevels,
    FillSource,
    combine,
    fill_from_record,
)

D = Decimal


def _record(target="2344", stop=None, **over):
    return {"mode": "shadow", "fill": {"target": target, "stop": stop}, **over}


@pytest.mark.parametrize(
    "record",
    [
        None,
        "shadow",
        {},
        {"mode": "shadow", "fill": None},
        {"mode": "shadow", "error": "판정 실패", "fill": {"target": "100"}},
        {"mode": "shadow", "fill": "2344"},
    ],
)
def test_no_fill_when_the_record_has_none(record):
    assert fill_from_record(record) is None


def test_target_only_fill():
    fill = fill_from_record(_record(price_ok=False))
    assert fill == FillLevels(D("2344"), None, False, FillSource.GATE)


def test_stop_only_fill():
    fill = fill_from_record(_record(target=None, stop="7050", price_ok=True))
    assert fill == FillLevels(None, D("7050"), True, FillSource.GATE)


def test_both_sides_filled():
    fill = fill_from_record(_record(target="120", stop="90"))
    assert fill is not None
    assert (fill.target, fill.stop) == (D("120"), D("90"))


@pytest.mark.parametrize("bad", ["abc", "0", "-5", "NaN", "", True, [], {}])
def test_a_bad_value_empties_only_that_side(bad):
    fill = fill_from_record(_record(target=bad, stop="90"))
    assert fill is not None
    assert (fill.target, fill.stop) == (None, D("90"))


@pytest.mark.parametrize("bad", ["abc", "0", None])
def test_both_sides_bad_means_no_fill(bad):
    assert fill_from_record(_record(target=bad, stop=bad)) is None


@pytest.mark.parametrize("value", [None, "true", 1, "false"])
def test_price_ok_is_read_only_when_bool(value):
    fill = fill_from_record(_record(price_ok=value))
    assert fill is not None and fill.price_ok is None


def test_number_values_are_accepted():
    fill = fill_from_record(_record(target=2344))
    assert fill is not None and fill.target == D("2344")


def test_combine_uses_the_filled_side_and_keeps_the_verdict_side():
    fill = FillLevels(D("120"), None, None, FillSource.GATE)
    assert combine(None, D("90"), fill) == (D("120"), D("90"))
    fill = FillLevels(None, D("85"), None, FillSource.BACKFILL)
    assert combine(D("130"), None, fill) == (D("130"), D("85"))


def test_combine_leaves_an_unfilled_side_empty():
    fill = FillLevels(D("120"), None, None, FillSource.GATE)
    assert combine(None, None, fill) == (D("120"), None)
