"""보유 관리 — 결정론 청산(SC-4) · 매도 판단 hold/sell/adjust
· 저널 자리 (design §2.2 ②, U4)."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.positions import PositionManager
from src.domain.market_analysis.account import ExitReason
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

from .fakes import (
    FakeDecisions,
    FakeExtractor,
    FakePositions,
    FakeRoles,
    FakeRunner,
    FakeTools,
)

NOW = datetime(2026, 11, 26, 6, 30)  # 서울 15:30
SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(), kis_server_id="kis-1", run_as_user_id="7"
)


def _sell(action="hold", target=None, stop=None, confidence=6):
    t = "null" if target is None else f'"{target}"'
    s = "null" if stop is None else f'"{stop}"'
    return (
        f'```json\n{{"action": "{action}", "new_target_price": {t}, '
        f'"new_stop_loss": {s}, "confidence": {confidence}, "reason": "근거"}}\n```'
    )


def _manager(
    prices, answer=_sell(), roles=None, on_closed=None, extractor=None, now=NOW
):
    tools = FakeTools()
    tools.payloads["get_quotes"] = lambda args: {
        "quotes": [
            {"symbol": s, "price": prices[s]} for s in args["symbols"] if s in prices
        ],
        "missing": [s for s in args["symbols"] if s not in prices],
    }
    positions = FakePositions()
    decisions = FakeDecisions()
    runner = FakeRunner(answers={"sell_judge": answer})
    manager = PositionManager(
        tools=tools,
        runner=runner,
        roles=roles or FakeRoles(),
        positions=positions,
        decisions=decisions,
        extractor=extractor,
        principles=None,
        logger=MagicMock(),
        now_utc=lambda: now,
        on_closed=on_closed,
    )
    return manager, positions, decisions, runner, tools


async def _manage(manager, provisional=False):
    return await manager.manage(
        SETTING,
        regime="bull",
        provisional=provisional,
        run_slots=asyncio.Semaphore(4),
        request_id="r",
    )


async def test_sc4_stop_closes_without_agent_and_notifies_journal():
    closed_seen = []

    async def on_closed(pid, request_id):
        closed_seen.append(pid)

    manager, positions, decisions, runner, _ = _manager(
        {"000001": "9400"}, on_closed=on_closed
    )
    a = positions.seed(symbol="000001")
    result = await _manage(manager)

    assert result.closed == (a,) and runner.runs == []
    ra = positions.rows[a]
    assert (ra["status"], ra["exit_reason"], ra["exit_price"]) == (
        "closed",
        ExitReason.STOP,
        Decimal("9400"),
    )
    assert ra["profit_rate"] == Decimal("-6.0000") and ra["holding_days"] == 6
    (d,) = decisions.rows
    assert d.decision == "sell" and "결정론 청산" in d.rationale
    assert closed_seen == [a]


async def test_target_hit_is_a_milestone_not_an_exit():
    """ma-judgement-criteria §5.4 — 목표가 도달은 기록만 하고 매도 판단으로 간다."""
    manager, positions, decisions, runner, _ = _manager({"000002": "12500"})
    b = positions.seed(symbol="000002")
    result = await _manage(manager)
    rb = positions.rows[b]
    assert result.closed == () and rb["status"] == "open"
    assert rb["target_hit_at"] == NOW and rb["peak_price"] == Decimal("12500")
    assert len(runner.runs) == 1
    assert "목표가 도달 (" in runner.runs[0]["reference_context"]


async def test_hold_records_decision_and_keeps_position():
    manager, positions, decisions, runner, tools = _manager({"000001": "10500"})
    pid = positions.seed(symbol="000001")
    result = await _manage(manager)
    assert result.closed == () and result.judged == 1 and result.tokens == 100
    assert positions.rows[pid]["status"] == "open"
    (d,) = decisions.rows
    assert (d.kind, d.decision, d.confidence, d.position_id) == ("sell", "hold", 6, pid)
    ctx = runner.runs[0]["reference_context"]
    assert (
        "[포지션]" in ctx
        and "진입 대비 5.0000%" in ctx
        and "[매수 당시 근거]\n매수 근거" in ctx
    )
    assert any(c[1] == "compute_indicators" for c in tools.calls)


async def test_sell_verdict_closes_with_judge_reason():
    manager, positions, decisions, _, _ = _manager(
        {"000001": "10200"}, answer=_sell("sell")
    )
    pid = positions.seed(symbol="000001")
    result = await _manage(manager)
    assert result.closed == (pid,)
    assert positions.rows[pid]["exit_reason"] is ExitReason.JUDGE
    assert decisions.rows[0].decision == "sell"


async def test_adjust_only_raises_the_stop_below_price():
    """§5.4 래칫 — 목표가는 바꾸지 않는다."""
    manager, positions, decisions, _, _ = _manager(
        {"000001": "10500"}, answer=_sell("adjust", target="13000", stop="10000")
    )
    pid = positions.seed(symbol="000001")
    result = await _manage(manager)
    assert result.adjusted == (pid,)
    row = positions.rows[pid]
    assert (row["stop_loss"], row["target_price"]) == (
        Decimal("10000"),
        Decimal("12000"),
    )

    for bad in ("10600", "9300"):  # 현재가 이상 · 기존보다 낮음
        manager, positions, decisions, _, _ = _manager(
            {"000001": "10500"}, answer=_sell("adjust", stop=bad)
        )
        pid = positions.seed(symbol="000001")
        result = await _manage(manager)
        assert result.adjusted == ()
        assert positions.rows[pid]["stop_loss"] == Decimal("9500")
        assert decisions.rows[0].skip_reason.startswith("ADJUST_REJECTED")


async def test_parse_failure_holds():
    ex = FakeExtractor(None)
    manager, positions, decisions, _, _ = _manager(
        {"000001": "10500"}, answer="잘 모르겠다", extractor=ex
    )
    pid = positions.seed(symbol="000001")
    await _manage(manager)
    assert positions.rows[pid]["status"] == "open" and ex.calls == 1
    assert (decisions.rows[0].decision, decisions.rows[0].skip_reason) == (
        "hold",
        "PARSE_FAILED",
    )


async def test_missing_quote_leaves_position_untouched():
    manager, positions, decisions, runner, _ = _manager({})
    positions.seed(symbol="000001")
    result = await _manage(manager)
    assert result.unpriced == ("000001",) and decisions.rows == [] and runner.runs == []


async def test_role_unmapped_still_runs_deterministic_exit():
    roles = FakeRoles({r: r.value for r in AgentRole if r is not AgentRole.SELL_JUDGE})
    manager, positions, decisions, runner, _ = _manager(
        {"000001": "9000", "000002": "10500"}, roles=roles
    )
    a = positions.seed(symbol="000001")
    positions.seed(symbol="000002")
    result = await _manage(manager)
    assert result.closed == (a,) and runner.runs == []
    assert sorted(d.skip_reason or "" for d in decisions.rows) == ["", "ROLE_UNMAPPED"]


async def test_on_closed_failure_is_contained():
    async def boom(pid, request_id):
        raise RuntimeError("journal down")

    manager, positions, _, _, _ = _manager({"000001": "9000"}, on_closed=boom)
    pid = positions.seed(symbol="000001")
    result = await _manage(manager)
    assert result.closed == (pid,) and positions.rows[pid]["status"] == "closed"


async def test_no_positions_does_nothing():
    manager, _, _, runner, tools = _manager({})
    result = await _manage(manager)
    assert result.closed == () and tools.calls == [] and runner.runs == []


async def test_m4_one_position_exception_does_not_drop_other_closures():
    """중간 점검 M4: 한 포지션의 예외가 다른 청산의 저널(on_closed)을 빼먹지 않는다."""
    closed_seen = []

    async def on_closed(pid, request_id):
        closed_seen.append(pid)

    manager, positions, _, _, tools = _manager(
        {"000001": "9000", "000002": "10500"}, on_closed=on_closed
    )
    a = positions.seed(symbol="000001")
    b = positions.seed(symbol="000002")
    original = tools.call

    async def flaky(**kw):
        if kw["tool"] == "compute_indicators":
            raise RuntimeError("indicator crash")
        return await original(**kw)

    tools.call = flaky
    result = await _manage(manager)
    assert result.closed == (a,) and closed_seen == [a]
    assert result.errors == (b,) and positions.rows[b]["status"] == "open"


# ── ma-judgement-criteria §5.4 — 최고가 · 트레일링 · 추세 약화 ─────────────

EARLY = datetime(2026, 11, 26, 1, 30)  # 서울 10:30 — late_exit_time(14:00) 전


def _daily(closes, volumes):
    return {
        "bars": [
            {
                "ts": f"2026-11-{19 + i:02d}T00:00:00+09:00",
                "close": str(c),
                "high": str(c),
                "volume": v,
                "provisional": False,
            }
            for i, (c, v) in enumerate(zip(closes, volumes, strict=True))
        ]
    }


async def test_peak_comes_from_bars_since_entry_and_is_stored():
    manager, positions, _, _, tools = _manager({"000001": "10500"})
    # 진입일(서울 11-20) 이전 봉의 고가 15000 은 세지 않는다
    tools.payloads["get_price_history"] = _daily(
        [15000, 10200, 11100, 10800, 10500], [1000] * 5
    )
    pid = positions.seed(symbol="000001")
    await _manage(manager)
    assert positions.rows[pid]["peak_price"] == Decimal("11100")
    call = [c for c in tools.calls if c[1] == "get_price_history"][0][2]
    assert call == {"symbol": "000001", "interval": "D", "limit": 30}


async def test_trailing_stop_closes_after_the_peak_gives_back():
    # 진입 10000 · 고점 11000(+10%) · 상승 체제 8% → 10120 이하
    manager, positions, decisions, runner, _ = _manager({"000001": "10100"})
    pid = positions.seed(symbol="000001", peak_price=Decimal("11000"))
    result = await _manage(manager)
    assert result.closed == (pid,) and runner.runs == []
    assert positions.rows[pid]["exit_reason"] is ExitReason.TRAIL
    assert "트레일링" in decisions.rows[0].rationale


async def test_trailing_waits_for_a_late_round():
    manager, positions, _, runner, _ = _manager({"000001": "10100"}, now=EARLY)
    pid = positions.seed(symbol="000001", peak_price=Decimal("11000"))
    result = await _manage(manager)
    assert result.closed == () and positions.rows[pid]["status"] == "open"
    assert len(runner.runs) == 1


def _day(i: int) -> str:
    """2026-10-10 부터 i 번째 날 (진입일 10-01 이후)."""
    from datetime import date, timedelta

    return f"{date(2026, 10, 10) + timedelta(days=i)}T00:00:00+09:00"


async def test_trend_weakening_closes_in_a_late_round():
    manager, positions, _, runner, tools = _manager({"000001": "9700"})
    # 25봉: 20일 평균 거래량 기준(직전 20봉) + 연속 하락 3일
    closes = [9900] * 20 + [10100, 10000, 9900, 9800, 9700]
    volumes = [800] * 22 + [1500, 1500, 1500]
    tools.payloads["get_price_history"] = {
        "bars": [
            {
                "ts": _day(i),
                "close": str(c),
                "high": str(c),
                "volume": v,
                "provisional": False,
            }
            for i, (c, v) in enumerate(zip(closes, volumes, strict=True))
        ]
    }
    pid = positions.seed(
        symbol="000001", entry_at=datetime(2026, 10, 1, 1, 0), stop_loss=Decimal("9000")
    )
    result = await _manage(manager)
    assert result.closed == (pid,) and runner.runs == []
    assert positions.rows[pid]["exit_reason"] is ExitReason.TREND


async def test_sell_context_shows_peak_and_trailing_state():
    manager, _, _, runner, _ = _manager({"000001": "10300"})
    manager_positions = manager._positions
    manager_positions.seed(symbol="000001", peak_price=Decimal("10400"))
    await _manage(manager)
    ctx = runner.runs[0]["reference_context"]
    assert "최고가 10400" in ctx  # 저장된 최고가가 현재가보다 높다 (+4%, 활성 전)
    assert "트레일링 미활성" in ctx and "목표가 미도달" in ctx


async def test_sell_context_shows_an_active_trailing_line():
    manager, positions, _, runner, _ = _manager({"000001": "10700"})
    positions.seed(symbol="000001", peak_price=Decimal("11000"))
    await _manage(manager)
    ctx = runner.runs[0]["reference_context"]
    # 상승 체제 8% → 11000 × 0.92 = 10120
    assert "트레일링 활성 — 최고가 대비 8.00% 하락 시 서버가 청산(기준 10120)" in ctx


# ma-sell-disclosures §9.2 T17~T20 — 보유 중 공시


DART_SETTING = dataclasses.replace(SETTING, dart_server_id="dart-1")
HALT = {
    "date": "2026-11-24",
    "title": "[기재정정]매매거래정지(기업의 주요경영사항 관련)",
    "filer": "유가증권시장본부",
    "remark": "유",
    "rcept_no": "20261124000001",
    "url": "https://dart.fss.or.kr",
}


def _with_disclosures(manager, tools, rows=(HALT,)):
    tools.payloads["list_disclosures"] = {
        "items": list(rows),
        "total_count": len(rows),
        "truncated": False,
    }
    return manager


async def _manage_dart(manager):
    return await manager.manage(
        DART_SETTING,
        regime="bull",
        provisional=False,
        run_slots=asyncio.Semaphore(4),
        request_id="r",
    )


async def test_t17_disclosure_blocks_follow_position_block():
    manager, positions, _, runner, tools = _manager({"000001": "10500"})
    _with_disclosures(manager, tools)
    positions.seed(symbol="000001")
    await _manage_dart(manager)
    ctx = runner.runs[0]["reference_context"]
    pos, crit = ctx.index("[포지션]"), ctx.index("[중대 공시 — 서버 판별")
    listing, tracking = ctx.index("[보유 중 공시"), ctx.index("[서버 관리 상태]")
    assert pos < crit < listing < tracking
    assert "매매거래정지 · [기재정정]매매거래정지" in ctx


def _gate(decision):
    return decision.gate["disclosures"]


async def test_t18_stop_exit_keeps_exit_keys_and_adds_disclosures():
    manager, positions, decisions, _, tools = _manager({"000001": "9400"})
    _with_disclosures(manager, tools)
    positions.seed(symbol="000001")
    await _manage_dart(manager)
    (d,) = decisions.rows
    assert d.gate["exit"] == "stop" and d.gate["price"] == "9400"
    assert _gate(d)["status"] == "ok"
    assert _gate(d)["critical"][0]["category"] == "trading_halt"


async def test_t18_every_judge_path_records_disclosures():
    cases = [
        dict(answer=_sell("hold")),
        dict(answer=_sell("sell")),
        dict(answer=_sell("adjust", stop="10000")),
        dict(answer=_sell("adjust", stop="99999")),  # ADJUST_REJECTED
        dict(answer="JSON 아님"),  # PARSE_FAILED
        dict(roles=FakeRoles({})),  # ROLE_UNMAPPED
    ]
    for kw in cases:
        manager, positions, decisions, _, tools = _manager({"000001": "10500"}, **kw)
        _with_disclosures(manager, tools)
        positions.seed(symbol="000001")
        await _manage_dart(manager)
        (d,) = decisions.rows
        assert _gate(d)["status"] == "ok", (kw, d)
        assert len(_gate(d)["critical"]) == 1, kw


async def test_t18_judge_failure_records_disclosures():
    manager, positions, decisions, runner, tools = _manager({"000001": "10500"})
    runner.fail_agents = {"sell_judge"}
    _with_disclosures(manager, tools)
    positions.seed(symbol="000001")
    await _manage_dart(manager)
    (d,) = decisions.rows
    assert d.skip_reason.startswith("JUDGE_FAILED") and _gate(d)["status"] == "ok"


async def test_t19_dart_failure_does_not_change_outcome():
    async def run(setting, fail):
        manager, positions, decisions, runner, tools = _manager(
            {"000001": "9400", "000002": "10500"}
        )
        if fail:
            tools.fail.add("list_disclosures")
        positions.seed(symbol="000001")
        positions.seed(symbol="000002")
        result = await manager.manage(
            setting,
            regime="bull",
            provisional=False,
            run_slots=asyncio.Semaphore(4),
            request_id="r",
        )
        return result, decisions.rows, runner.runs

    base, base_rows, _ = await run(SETTING, fail=False)
    failed, failed_rows, runs = await run(DART_SETTING, fail=True)
    assert (failed.closed, failed.errors) == (base.closed, base.errors)
    assert [d.decision for d in failed_rows] == [d.decision for d in base_rows]
    assert {_gate(d)["status"] for d in failed_rows} == {"failed"}
    assert {_gate(d)["status"] for d in base_rows} == {"off"}
    assert "공시 조회 실패" in runs[0]["reference_context"]


async def test_t20_one_lookup_per_position():
    manager, positions, _, _, tools = _manager({"000001": "10500", "000002": "10600"})
    _with_disclosures(manager, tools)
    positions.seed(symbol="000001")
    positions.seed(symbol="000002")
    await _manage_dart(manager)
    lookups = [c for c in tools.calls if c[1] == "list_disclosures"]
    assert sorted(c[2]["symbol"] for c in lookups) == ["000001", "000002"]
    assert {c[2]["days"] for c in lookups} == {6}


# direct-answer-grounding-policy T14: 근거 판정은 매수·매도 판단에만


async def test_sell_judge_runs_with_grounding():
    manager, positions, _, runner, _ = _manager({"000001": "10200"})
    positions.seed(symbol="000001")
    await _manage(manager)
    assert runner.runs and all(r["grounding"] is True for r in runner.runs)
