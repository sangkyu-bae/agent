"""매수 판단 — 진입 비중 차등 (ma-position-sizing design §2.2, §8.2 T-7~11)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from unittest.mock import patch

from .test_buy_judgement import (
    SETTING,
    _judge,
    _macro_target,
    _mode,
    _result,
    _score_answer,
    _target,
)


def _sizing(mode: str, **kw):
    return dataclasses.replace(SETTING, position_sizing_mode=mode, **kw)


async def _enter(setting, regime="bear", answer=None):
    judge, _, positions, decisions, _ = _judge(answer=answer or _score_answer(8))
    await judge(_target(regime=regime), _result(), setting, "r")
    (d,) = decisions.rows
    return d, list(positions.rows.values())


async def test_t7_shadow_records_but_enters_with_a_full_slot():
    d, (pos,) = await _enter(_sizing("shadow"))  # bear 최소 7, 점수 8
    assert d.decision == "enter"
    assert d.gate["sizing"] == {
        "mode": "shadow",
        "weight": "0.500",
        "applied": "1.000",
        "reasons": ["REGIME_WEAK"],
        "score": 8,
        "min_score": 7,
        "margin": 0,
    }
    assert pos["slot_weight"] == Decimal("1.000")


async def test_t8_live_opens_the_position_with_the_reduced_weight():
    d, (pos,) = await _enter(_sizing("live", reduced_slot_weight=Decimal("0.3")))
    assert d.gate["sizing"]["applied"] == "0.300"
    assert pos["slot_weight"] == Decimal("0.300")


async def test_live_full_weight_when_no_reason():
    d, (pos,) = await _enter(_sizing("live"), regime="bull")  # bull 최소 6, 점수 8
    assert d.gate["sizing"]["reasons"] == [] and d.gate["sizing"]["applied"] == "1.000"
    assert pos["slot_weight"] == Decimal("1.000")


async def test_t9_off_leaves_no_record_and_a_full_slot():
    d, (pos,) = await _enter(_sizing("off"))
    assert "sizing" not in d.gate and pos["slot_weight"] == Decimal("1.000")


async def test_t9_gate_failure_has_no_sizing_record():
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(6))
    await judge(_target(regime="bear"), _result(), _sizing("live"), "r")  # 6 < 7
    (d,) = decisions.rows
    assert d.decision == "skip" and "sizing" not in d.gate and positions.rows == {}


async def test_t10_policy_error_is_recorded_and_enters_with_a_full_slot():
    with patch(
        "src.application.market_analysis.judgement.decide_slot_weight",
        side_effect=RuntimeError("boom"),
    ):
        d, (pos,) = await _enter(_sizing("live"))
    assert d.decision == "enter"
    assert d.gate["sizing"] == {"mode": "live", "error": "RuntimeError"}
    assert pos["slot_weight"] == Decimal("1.000")


async def test_t10_policy_error_is_logged_with_the_exception():
    judge, _, _, _, _ = _judge(answer=_score_answer(8))
    with patch(
        "src.application.market_analysis.judgement.decide_slot_weight",
        side_effect=RuntimeError("boom"),
    ):
        await judge(_target(regime="bear"), _result(), _sizing("live"), "r")
    calls = [
        c
        for c in judge._logger.warning.call_args_list
        if c.args and c.args[0] == "market_analysis sizing failed"
    ]
    assert len(calls) == 1
    assert isinstance(calls[0].kwargs["exception"], RuntimeError)
    assert calls[0].kwargs["symbol"] == "000660"


async def test_t11_boundary_uses_the_score_the_gate_used():
    """live 브리프 +1 로 6→7 통과 — 경계 판정도 보정 점수 7(=bear 최소)로 한다."""
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(6))
    setting = _mode("live", position_sizing_mode="live")
    await judge(_macro_target("금속"), _result(), setting, "r")
    (d,) = decisions.rows
    assert d.decision == "enter"
    assert d.gate["sizing"]["score"] == 7
    assert d.gate["sizing"]["reasons"] == ["REGIME_WEAK", "SCORE_BOUNDARY"]
    (pos,) = positions.rows.values()
    assert pos["slot_weight"] == Decimal("0.500")
