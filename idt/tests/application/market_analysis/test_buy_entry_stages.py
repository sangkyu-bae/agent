"""매수 진입부의 순서 계약 — 기록 키·사유·호출 순서 (R1~R4).

Design Ref: ma-high-position §8.1 — 진입부를 단계로 나누기 전에 고정했다.
개별 게이트의 판정은 test_buy_judgement 가 맡고, 여기서는 순서만 본다.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest

from .fakes import FakePositions
from .test_buy_judgement import (
    ENTER_F_FAIL,
    SETTING,
    _cg_result,
    _closed_loss,
    _dd_target,
    _facts,
    _judge,
    bars_payload,
    walk,
)

ALL_GATES = (
    "reentry_mode",
    "fundamental_gate_mode",
    "correlation_mode",
    "distribution_mode",
    "extra_confirmation_mode",
)
POLICY_KEYS = ["passed", "reasons", "price", "rr", "stop_pct"]
CHECK_KEYS = [
    "reentry",
    "fundamental_gate",
    "correlation",
    "distribution",
    "extra_confirmation",
]


def _setting(mode: str):
    return dataclasses.replace(SETTING, **{name: mode for name in ALL_GATES})


def _trace(judge, positions, decisions, tools) -> list[str]:
    """저장소·도구 호출을 부른 순서대로 남긴다."""
    log: list[str] = []

    def wrap(owner, name, label):
        inner = getattr(owner, name)

        async def call(*args, **kwargs):
            log.append(label(kwargs))
            return await inner(*args, **kwargs)

        setattr(owner, name, call)

    wrap(positions, "open_positions", lambda _: "held")
    wrap(positions, "open_position", lambda _: "open")
    wrap(decisions, "add", lambda _: "add")
    wrap(decisions, "link_position", lambda _: "link")
    wrap(decisions, "mark_entry_failed", lambda _: "revert")
    wrap(tools, "call", lambda kw: kw["tool"])
    return log


def _scene(answer=ENTER_F_FAIL):
    """다섯 게이트가 모두 막힘 대상이 되는 상황 (강한 약세)."""
    positions = FakePositions()
    _closed_loss(positions)
    positions.seed(symbol="005930")
    judge, _, positions, decisions, tools = _judge(answer=answer, positions=positions)
    tools.payloads["get_price_history"] = bars_payload(walk(70, 1))
    target = dataclasses.replace(_dd_target(), regime="strong_bear")
    result = dataclasses.replace(_cg_result(), facts=_facts(smart_net_5d=-10))
    log = _trace(judge, positions, decisions, tools)
    return judge, target, result, positions, decisions, tools, log


def _check_keys(gate: dict) -> list[str]:
    return [k for k in gate if k in CHECK_KEYS]


async def test_r1_entry_keeps_the_record_and_call_order():
    judge, target, result, _, decisions, _, log = _scene()
    await judge(target, result, _setting("shadow"), "r")
    (d,) = decisions.rows
    assert d.decision == "enter"
    keys = list(d.gate)
    assert keys[: len(POLICY_KEYS)] == POLICY_KEYS
    assert _check_keys(d.gate) == CHECK_KEYS
    assert keys[-3:] == ["macro", "levels", "sizing"]
    # 판단 전 보유 조회 → (잠금) 보유 → 시세 → 판단 기록 → 포지션 → 연결
    assert log == [
        "held",
        "get_price_history",
        "held",
        "get_quote",
        "add",
        "open",
        "link",
    ]


async def test_r2_live_reasons_keep_their_order():
    judge, target, result, _, decisions, _, log = _scene()
    await judge(target, result, _setting("live"), "r")
    (d,) = decisions.rows
    reasons = [
        "RECENT_LOSS_EXIT(1회, 마지막 2026-11-23, 11일 남음)",
        "FUNDAMENTAL_GATE(F2, strong_bear)",
        "CORRELATION_LIMIT(005930 1.00)",
        "DISTRIBUTION_DAYS(KOSPI 6/25)",
        "EXTRA_CONFIRMATION(strong_bear 0/1)",
    ]
    assert d.gate["reasons"] == reasons
    assert d.skip_reason == "GATE: " + ", ".join(reasons)
    assert d.price_at_decision == Decimal("10000")
    assert log[-2:] == ["get_quote", "add"]


async def test_r3_quote_failure_keeps_every_check_record():
    judge, target, result, _, decisions, tools, log = _scene()
    tools.fail.add("get_quote")
    await judge(target, result, _setting("live"), "r")
    (d,) = decisions.rows
    assert (d.decision, d.skip_reason) == ("skip", "QUOTE_UNAVAILABLE")
    assert _check_keys(d.gate) == CHECK_KEYS
    assert list(d.gate)[-2:] == ["macro", "levels"]
    assert not set(POLICY_KEYS) & set(d.gate) and d.price_at_decision is None
    assert log[-2:] == ["get_quote", "add"]


async def test_r4_position_failure_reverts_and_releases_the_lock():
    judge, target, result, positions, decisions, _, log = _scene()

    async def boom(**_):
        log.append("open")
        raise RuntimeError("db down")

    positions.open_position = boom
    with pytest.raises(RuntimeError):
        await judge(target, result, _setting("shadow"), "r")
    assert log[-3:] == ["add", "open", "revert"]
    assert decisions.links == {} and decisions.reverted == {1: "ENTRY_FAILED: db down"}
    assert not judge._entry_lock.locked()
