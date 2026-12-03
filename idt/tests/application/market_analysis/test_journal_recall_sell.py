"""비슷한 과거 거래 — 매도 판단 (ma-journal-recall §2.1·§3.4, S1)."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.positions import PositionManager
from src.domain.market_analysis.journal_recall import JournalCase
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import (
    FakeDecisions,
    FakeJournalRecall,
    FakePositions,
    FakeRoles,
    FakeRunner,
    FakeTools,
)

NOW = datetime(2026, 11, 26, 6, 30)
HOLD = (
    '```json\n{"action": "hold", "new_target_price": null, "new_stop_loss": null, '
    '"confidence": 6, "reason": "근거"}\n```'
)
CASE = JournalCase(
    journal_id=3,
    symbol="000001",
    name="종목000001",
    sector=None,
    entry_regime="bear",
    exit_at=datetime(2026, 11, 10, 6, 0),
    exit_reason="trail",
    profit_rate=Decimal("2.50"),
    holding_days=5,
    one_line="수익 보호 청산",
    lessons=(),
)


async def _run(mode, journals):
    tools = FakeTools()
    tools.payloads["get_quotes"] = lambda args: {
        "quotes": [{"symbol": s, "price": "10500"} for s in args["symbols"]],
        "missing": [],
    }
    positions = FakePositions()
    positions.seed(symbol="000001")
    positions.seed(symbol="000002")
    decisions = FakeDecisions()
    runner = FakeRunner(answers={"sell_judge": HOLD})
    manager = PositionManager(
        tools=tools,
        runner=runner,
        roles=FakeRoles(),
        positions=positions,
        decisions=decisions,
        extractor=None,
        principles=None,
        logger=MagicMock(),
        now_utc=lambda: NOW,
        journals=journals,
    )
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        kis_server_id="kis-1",
        run_as_user_id="7",
        journal_recall_mode=mode,
    )
    await manager.manage(
        setting,
        regime="bull",
        provisional=False,
        run_slots=asyncio.Semaphore(4),
        request_id="r",
    )
    ctxs = {r["query"][-30:]: r["reference_context"] for r in runner.runs}
    by_symbol = {d.symbol: d for d in decisions.rows}
    return runner, by_symbol, ctxs


def _ctx_for(runner, symbol):
    return next(
        r["reference_context"] for r in runner.runs if f"({symbol})" in r["query"]
    )


async def test_s1_off_does_not_look_up():
    fake = FakeJournalRecall([CASE])
    runner, rows, _ = await _run("off", fake)
    assert fake.calls == 0
    assert all("journal_recall" not in d.gate for d in rows.values())


async def test_s1_shadow_looks_up_once_per_round_and_records():
    fake = FakeJournalRecall([CASE])
    runner, rows, _ = await _run("shadow", fake)
    assert fake.calls == 1  # 보유 2종목이어도 회차당 1회
    assert rows["000001"].gate["journal_recall"]["picked"] == [
        {"journal_id": 3, "symbol": "000001", "score": 3, "match": ["same_symbol"]}
    ]
    assert rows["000002"].gate["journal_recall"]["picked"] == []
    assert "disclosures" in rows["000001"].gate  # 기존 기록은 그대로
    assert "[비슷한 과거 거래" not in _ctx_for(runner, "000001")


async def test_s1_on_puts_the_block_after_the_buy_rationale():
    runner, rows, _ = await _run("on", FakeJournalRecall([CASE]))
    ctx = _ctx_for(runner, "000001")
    at = ctx.index("[비슷한 과거 거래")
    assert ctx.index("[매수 당시 근거]") < at < ctx.index("[시장 체제]")
    assert "트레일링 스톱 · 2.50% · 보유 5일 · 매칭: 같은 종목" in ctx
    assert "[비슷한 과거 거래" not in _ctx_for(runner, "000002")


async def test_s1_lookup_failure_records_and_judges():
    runner, rows, _ = await _run("on", FakeJournalRecall(fail=True))
    assert len(runner.runs) == 2
    assert rows["000001"].gate["journal_recall"] == {
        "mode": "on",
        "error": "저널 조회 실패",
    }


async def test_s1_shadow_input_equals_off_input():
    """Analysis G-1 — 매도 shadow 는 LLM 입력을 바꾸지 않는다(SC-2)."""
    off_runner, _, _ = await _run("off", FakeJournalRecall([CASE]))
    shadow_runner, _, _ = await _run("shadow", FakeJournalRecall([CASE]))
    for symbol in ("000001", "000002"):
        assert _ctx_for(shadow_runner, symbol) == _ctx_for(off_runner, symbol)
