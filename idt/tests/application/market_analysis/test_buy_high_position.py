"""ma-high-position §8.2 — 매수 판단에 연결한 고점 대비 위치 (J1~J4)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from src.application.market_analysis import judgement as judgement_module
from src.application.market_analysis.high_position_check import (
    BARS_SHORT,
    CHECK_FAILED,
    NO_HIGH,
    NO_QUOTE,
)

from .test_buy_judgement import (
    ENTER_V2,
    NO_TARGET,
    SETTING,
    _facts,
    _judge,
    _lc_bars,
    _macro_target,
    _result,
    _v2_result,
    _v2_target,
)

D = Decimal
KEY = "high_position"
LOW = D("16000")  # 현재가 10,000 → 62.5%


async def _run(mode, high=LOW, *, fail_quote=False, result=None, target=None, **kw):
    setting = dataclasses.replace(SETTING, high_position_mode=mode, **kw)
    judge, runner, positions, decisions, tools = _judge(answer=ENTER_V2)
    if fail_quote:
        tools.fail.add("get_quote")
    facts = _facts(high_n=high)
    await judge(
        target or _v2_target(regime="neutral"),
        result or _v2_result(facts),
        setting,
        "r",
    )
    return decisions.rows[0], positions, runner, tools


async def test_shadow_only_adds_the_record_j1_j3():
    off, off_pos, off_runner, off_tools = await _run("off")
    d, positions, runner, tools = await _run("shadow")
    assert KEY not in off.gate
    assert d.gate[KEY]["would_block"] is True and d.gate[KEY]["pct"] == 62.5
    assert {k: v for k, v in d.gate.items() if k != KEY} == off.gate
    assert (d.decision, d.skip_reason) == (off.decision, off.skip_reason)
    assert d.decision == "enter" and len(positions.rows) == len(off_pos.rows) == 1
    context = [r.runs[0]["reference_context"] for r in (runner, off_runner)]
    assert context[0] == context[1]
    assert tools.calls == off_tools.calls  # 추가 조회 0


async def test_live_blocks_below_the_threshold_j2():
    d, positions, _, _ = await _run("live")
    assert d.decision == "skip" and positions.rows == {}
    assert d.gate["reasons"] == ["HIGH_POSITION(62.50<70)"]
    assert d.skip_reason == "GATE: HIGH_POSITION(62.50<70)"


async def test_live_lets_the_others_enter_j2():
    d, positions, _, _ = await _run("live", D("12000"))
    assert d.decision == "enter" and len(positions.rows) == 1
    assert d.gate[KEY]["would_block"] is False


async def test_record_follows_the_other_checks():
    d, *_ = await _run("shadow", target=_v2_target(regime="strong_bear"))
    keys = list(d.gate)
    assert keys.index(KEY) == keys.index("extra_confirmation") + 1


async def test_live_reason_comes_after_the_other_checks():
    facts = _facts(high_n=LOW, smart_net_5d=-10)
    d, *_ = await _run(
        "live",
        result=_v2_result(facts),
        target=_v2_target(regime="strong_bear"),
        extra_confirmation_mode="live",
    )
    assert [r.split("(")[0] for r in d.gate["reasons"]] == [
        "EXTRA_CONFIRMATION",
        "HIGH_POSITION",
    ]


async def test_live_reason_reaches_the_macro_would_gate_j4():
    target = _macro_target("금속", regime="neutral")
    shadow, *_ = await _run("shadow", target=target)
    live, *_ = await _run("live", target=target)
    assert shadow.gate["macro"]["would_pass"] is True
    assert live.gate["macro"]["would_pass"] is False


async def test_live_reason_reaches_the_level_candidates_would_gate():
    """FR-08 — 가격 후보의 가정 판정도 같은 사유를 받는다."""
    passes = {}
    for mode in ("shadow", "live"):
        setting = dataclasses.replace(
            SETTING, high_position_mode=mode, level_candidates_mode="shadow"
        )
        judge, _, _, decisions, _ = _judge(answer=NO_TARGET)
        result = dataclasses.replace(
            _v2_result(_facts(high_n=LOW)), level_bars=_lc_bars(11000)
        )
        await judge(_v2_target(regime="neutral"), result, setting, "r")
        rec = decisions.rows[0].gate["level_candidates"]
        passes[mode] = (rec["price_ok"], rec["would_pass"])
    assert passes == {"shadow": (True, True), "live": (True, False)}


async def test_missing_inputs_are_recorded_and_do_not_block():
    d, positions, _, _ = await _run("live", None)
    assert d.gate[KEY]["error"] == NO_HIGH and len(positions.rows) == 1
    short = _v2_result(_facts(high_n=LOW, high_n_bars=199))
    d, positions, _, _ = await _run("live", result=short)
    assert d.gate[KEY]["error"] == BARS_SHORT and d.gate[KEY]["bars"] == 199
    assert len(positions.rows) == 1
    d, *_ = await _run("live", result=_result())  # 판단 사실 없음
    assert d.gate[KEY]["error"] == NO_HIGH


async def test_quote_failure_is_recorded():
    d, *_ = await _run("live", fail_quote=True)
    assert d.skip_reason == "QUOTE_UNAVAILABLE"
    assert d.gate[KEY]["error"] == NO_QUOTE


async def test_unexpected_error_is_recorded_and_does_not_block(monkeypatch):
    def boom(*_):
        raise RuntimeError("boom")

    monkeypatch.setattr(judgement_module, "check_high_position", boom)
    d, positions, _, _ = await _run("live")
    assert d.decision == "enter" and len(positions.rows) == 1
    assert d.gate[KEY]["error"] == CHECK_FAILED
