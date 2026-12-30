"""회차 실행 — 휴장 → 후보 → 스캔 → 상한 → 종목 분석 → 집계 (design §2.2, §10, U8)."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.pipeline import PipelineResult
from src.application.market_analysis.round_runner import RoundRunner
from src.domain.market_analysis.report import ReportStatus
from src.domain.market_analysis.round import SkipReason
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import RoundKind

from .fakes import FakeHeld, FakeRounds, FakeTools

TODAY = date(2026, 11, 26)
NOW_UTC = datetime(2026, 11, 26, 1, 5)  # 서울 10:05
SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    run_as_user_id="7",
    ranking_kinds=("volume",),
    max_per_round=2,
    max_per_day=50,
    max_concurrent_stocks=2,
)


def _tools(
    symbols=("000010", "000020", "000030"),
    signaled=("000010", "000020", "000030"),
    index_day="2026-11-26",
):
    tools = FakeTools()
    tools.payloads["get_rankings"] = {
        "entries": [
            {"symbol": s, "name": f"종목{s}", "volume": i}
            for i, s in enumerate(symbols)
        ]
    }
    tools.payloads["scan_signals"] = {
        "signals": {
            "volume_spike": [
                {"symbol": s, "direction": "up", "provisional": True, "values": {}}
                for s in signaled
            ]
        }
    }
    tools.payloads["get_index_history"] = lambda args: {
        "index": args["index"],
        "bars": [
            {"date": "2026-11-25", "close": "4600.00", "provisional": False},
            {"date": index_day, "close": "4697.51", "provisional": True},
        ],
    }
    return tools


class FakePipeline:
    def __init__(self, *, fail=frozenset(), raise_on=frozenset()):
        self.targets = []
        self.fail = fail
        self.raise_on = raise_on
        self.active = 0
        self.max_active = 0

    async def run(self, target, setting, *, run_slots, request_id, today=None):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0)
        self.active -= 1
        self.targets.append(target)
        if target.symbol in self.raise_on:
            raise RuntimeError("boom")
        status = (
            ReportStatus.FAILED if target.symbol in self.fail else ReportStatus.DONE
        )
        return PipelineResult(
            report_id=len(self.targets),
            status=status,
            header=None,
            strategy="s",
            summary="m",
            tokens=100,
            cost_usd=Decimal("0.01"),
        )


def _runner(tools, pipeline=None, rounds=None, held=None, hook=None):
    rounds = rounds or FakeRounds()
    pipeline = pipeline or FakePipeline()
    runner = RoundRunner(
        tools=tools,
        pipeline=pipeline,
        rounds=rounds,
        held=held or FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        after_report=hook,
    )
    return runner, rounds, pipeline


async def _claim(rounds, kind=RoundKind.INTRADAY):
    from src.domain.market_analysis.value_objects import RoundTrigger

    return await rounds.try_claim(
        trade_date=TODAY,
        slot="10:00",
        kind=kind,
        trigger=RoundTrigger.AUTO,
        request_id="r",
    )


async def _run(runner, rounds, setting=SETTING, kind=RoundKind.INTRADAY):
    rid = await _claim(rounds, kind)
    await runner.run(
        round_id=rid, trade_date=TODAY, kind=kind, setting=setting, request_id="r"
    )
    return rounds.rounds[rid]


async def test_happy_path_caps_and_records():
    runner, rounds, pipeline = _runner(_tools())
    r = await _run(runner, rounds)

    assert r["status"] == "done"
    c = r["counts"]
    assert (c.candidates, c.signaled, c.analyzed, c.over_cap, c.failed) == (
        3,
        3,
        2,
        1,
        0,
    )
    assert (c.tokens, c.cost_usd) == (200, Decimal("0.02"))
    statuses = sorted(i["status"] for i in rounds.items.values())
    assert statuses == ["done", "done", "over_cap"]
    # 거래량 많은 순 → 000003, 000002 가 분석된다
    assert {t.symbol for t in pipeline.targets} == {"000030", "000020"}
    t = pipeline.targets[0]
    assert t.provisional is True and t.round_id == 1 and t.trade_date == TODAY
    assert "KOSPI" in t.market_context and "4697.51" in t.market_context
    assert t.signals[0]["rule"] == "volume_spike"
    # ma-distribution-days §3.6 — 체제 단계 지수 봉이 매수 대상까지 간다
    assert set(t.index_daily) == {"KOSPI", "KOSDAQ"}
    done = [i for i in rounds.items.values() if i["status"] == "done"]
    assert all(i["report_id"] for i in done)


async def test_close_round_targets_are_not_provisional_unless_signal_says_so():
    tools = _tools()
    tools.payloads["scan_signals"] = {
        "signals": {
            "gap": [
                {
                    "symbol": "000010",
                    "direction": "up",
                    "provisional": False,
                    "values": {},
                }
            ]
        }
    }
    runner, rounds, pipeline = _runner(tools)
    await _run(runner, rounds, kind=RoundKind.CLOSE)
    assert pipeline.targets[0].provisional is False


async def test_holiday_skips_without_analysis_u8():
    runner, rounds, pipeline = _runner(_tools(index_day="2026-11-25"))
    r = await _run(runner, rounds)
    assert (r["status"], r["skip_reason"]) == ("skipped", SkipReason.HOLIDAY)
    assert pipeline.targets == [] and rounds.items == {}


async def test_duplicate_and_held_are_recorded_not_analyzed():
    rounds = FakeRounds()
    rounds.analyzed = {"000010"}
    runner, rounds, pipeline = _runner(
        _tools(), rounds=rounds, held=FakeHeld({"000020"})
    )
    await _run(runner, rounds)
    by_symbol = {i["symbol"]: i["status"] for i in rounds.items.values()}
    assert by_symbol == {"000010": "duplicate", "000020": "held", "000030": "done"}
    assert [t.symbol for t in pipeline.targets] == ["000030"]


async def test_items_keep_ranking_volume_used_for_selection():
    """ma-candidate-selection §3.1 — 상태와 관계없이 순서를 정한 거래량을 남긴다."""
    symbols = ("000010", "000020", "000030", "000040", "000050")
    tools = _tools(symbols=symbols, signaled=symbols)
    tools.payloads["get_rankings"]["entries"][0].pop("volume")  # 거래량을 모르는 종목
    rounds = FakeRounds()
    rounds.analyzed = {"000040"}
    runner, rounds, pipeline = _runner(tools, rounds=rounds, held=FakeHeld({"000050"}))
    await _run(runner, rounds)
    saved = {i["symbol"]: (i["status"], i["volume"]) for i in rounds.items.values()}
    assert saved == {
        "000010": ("over_cap", None),
        "000020": ("done", 1),
        "000030": ("done", 2),
        "000040": ("duplicate", 3),
        "000050": ("held", 4),
    }
    assert {t.symbol for t in pipeline.targets} == {"000030", "000020"}


async def test_day_cap_uses_attempts_including_failed_g8():
    """failed 재시도로 하루 상한을 넘기지 않는다 — 예산은 시도 행 수로 센다."""
    rounds = FakeRounds()
    rounds.attempts = 49  # 오늘 failed 포함 시도 49, 하루 상한 50
    runner, rounds, pipeline = _runner(_tools(), rounds=rounds)
    await _run(runner, rounds)
    assert len(pipeline.targets) == 1
    statuses = sorted(i["status"] for i in rounds.items.values())
    assert statuses == ["done", "over_cap", "over_cap"]


async def test_failed_report_and_exception_mark_items_failed_but_round_done():
    runner, rounds, _ = _runner(
        _tools(), pipeline=FakePipeline(fail={"000030"}, raise_on={"000020"})
    )
    r = await _run(runner, rounds)
    assert r["status"] == "done"
    assert r["counts"].failed == 2 and r["counts"].analyzed == 0
    errors = {
        i["symbol"]: i["error"]
        for i in rounds.items.values()
        if i["status"] == "failed"
    }
    assert errors["000020"].startswith("PIPELINE_ERROR")
    assert errors["000030"] == "REPORT_FAILED"


async def test_missing_configuration_fails_round():
    runner, rounds, _ = _runner(_tools())
    r = await _run(
        runner, rounds, setting=dataclasses.replace(SETTING, run_as_user_id=None)
    )
    assert (r["status"], r["error"]) == ("failed", "RUN_AS_USER_MISSING")
    runner, rounds, _ = _runner(_tools())
    r = await _run(
        runner, rounds, setting=dataclasses.replace(SETTING, kis_server_id=None)
    )
    assert (r["status"], r["error"]) == ("failed", "KIS_NOT_CONFIGURED")


async def test_concurrent_stock_limit():
    pipeline = FakePipeline()
    runner, rounds, _ = _runner(_tools(), pipeline=pipeline)
    await _run(
        runner,
        rounds,
        setting=dataclasses.replace(SETTING, max_per_round=3, max_concurrent_stocks=1),
    )
    assert pipeline.max_active == 1 and len(pipeline.targets) == 3


async def test_after_report_hook_runs_and_its_failure_is_contained():
    seen = []

    async def hook(target, result, setting, request_id):
        seen.append(target.symbol)
        raise RuntimeError("judge exploded")

    runner, rounds, _ = _runner(_tools(), hook=hook)
    r = await _run(runner, rounds)
    assert sorted(seen) == ["000020", "000030"]
    assert r["status"] == "done" and r["counts"].analyzed == 2


async def test_no_signals_finishes_done_with_zero():
    runner, rounds, pipeline = _runner(_tools(signaled=()))
    r = await _run(runner, rounds)
    assert (
        r["status"] == "done" and r["counts"].signaled == 0 and pipeline.targets == []
    )


# ── module-6 통합: 체제 → 보유 관리 → 분석 → 매수 판단 → 성과 ────────────────


class FakeManager:
    def __init__(self, order):
        self.order = order
        self.calls = []

    async def manage(self, setting, *, regime, provisional, run_slots, request_id):
        from src.application.market_analysis.positions import ManageResult

        self.order.append("manage")
        self.calls.append((regime, provisional))
        return ManageResult(closed=(1,), tokens=50, cost_usd=Decimal("0.005"))


class FakePerformance:
    def __init__(self):
        self.calls = []

    async def record(self, *, trade_date, snapshot, setting, request_id):
        self.calls.append(trade_date)


def _integrated(tools=None, roles=None, kind_order=None):
    from src.application.market_analysis.regime import MarketRegimeService

    from .fakes import FakeRegimes

    order = kind_order if kind_order is not None else []
    tools = tools or _tools()
    original = tools.call

    async def traced(**kw):
        if kw["tool"] == "get_rankings":
            order.append("candidates")
        return await original(**kw)

    tools.call = traced
    regimes = FakeRegimes()
    manager = FakeManager(order)
    performance = FakePerformance()
    judged = []

    async def judge(target, result, setting, request_id):
        judged.append(target)
        return (30, Decimal("0.003"))

    rounds = FakeRounds()
    runner = RoundRunner(
        tools=tools,
        pipeline=FakePipeline(),
        rounds=rounds,
        held=FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        after_report=judge,
        market=MarketRegimeService(tools=tools, regimes=regimes, logger=MagicMock()),
        positions=manager,
        performance=performance,
        roles=roles,
    )
    return runner, rounds, order, manager, performance, judged, regimes


async def test_positions_managed_before_candidates_and_costs_summed():
    runner, rounds, order, manager, perf, judged, regimes = _integrated()
    r = await _run(runner, rounds)
    assert order[:2] == ["manage", "candidates"]
    assert manager.calls == [("neutral", True)]
    assert [t.regime for t in judged] == ["neutral", "neutral"]
    assert judged[0].market_context.startswith("[시장 체제]")
    # 분석 100×2 + 판단 30×2 + 보유 관리 50
    assert r["counts"].tokens == 310 and r["counts"].cost_usd == Decimal("0.031")
    done = [i for i in rounds.items.values() if i["status"] == "done"]
    assert all(i["tokens"] == 130 for i in done)
    assert TODAY in regimes.regimes
    assert perf.calls == []  # 장중 회차는 성과 스냅샷을 남기지 않는다


async def test_close_round_records_performance():
    runner, rounds, _, _, perf, _, _ = _integrated()
    await _run(runner, rounds, kind=RoundKind.CLOSE)
    assert perf.calls == [TODAY]


async def test_holiday_skips_before_position_management():
    runner, rounds, order, manager, _, _, regimes = _integrated(
        tools=_tools(index_day="2026-11-25")
    )
    r = await _run(runner, rounds)
    assert r["status"] == "skipped" and manager.calls == [] and regimes.regimes == {}


async def test_missing_judge_roles_fail_round_before_any_call():
    from src.domain.market_analysis.value_objects import AgentRole

    from .fakes import FakeRoles

    roles = FakeRoles({r: r.value for r in AgentRole if r is not AgentRole.SELL_JUDGE})
    runner, rounds, order, manager, _, _, _ = _integrated(roles=roles)
    r = await _run(runner, rounds)
    assert (r["status"], r["error"]) == ("failed", "ROLE_UNMAPPED(sell_judge)")
    assert order == [] and manager.calls == []


async def test_position_management_failure_does_not_block_analysis():
    runner, rounds, _, manager, _, judged, _ = _integrated()

    async def boom(*a, **k):
        raise RuntimeError("quotes down")

    manager.manage = boom
    r = await _run(runner, rounds)
    assert r["status"] == "done" and len(judged) == 2


# ── 중간 점검 I1: KIS 를 쓸 수 없으면 '신호 없음'이 아니라 failed ───────────────


async def test_kis_unavailable_fails_round_instead_of_done_zero():

    for code in ("SERVER_UNAVAILABLE", "KIS_AUTH_FAILED"):
        tools = _tools()
        tools.fail = {"get_index_history", "get_rankings", "scan_signals"}
        tools.fail_code = code
        runner, rounds, pipeline = _runner(tools)
        r = await _run(runner, rounds)
        assert (r["status"], r["error"]) == ("failed", f"KIS_UNAVAILABLE({code})")
        assert pipeline.targets == [] and rounds.items == {}


async def test_transient_index_error_does_not_fail_round():
    tools = _tools()
    tools.fail = {"get_index_history"}  # KIS_TIMEOUT — 일시 오류는 neutral 로 계속
    runner, rounds, pipeline = _runner(tools)
    r = await _run(runner, rounds)
    assert r["status"] == "done" and len(pipeline.targets) == 2


async def test_scan_rejected_everywhere_fails_round():
    tools = _tools()
    tools.fail = {"scan_signals"}
    tools.fail_code = "INVALID_ARGUMENT"
    runner, rounds, pipeline = _runner(tools)
    r = await _run(runner, rounds)
    assert (r["status"], r["error"]) == ("failed", "SCAN_FAILED(INVALID_ARGUMENT)")
    assert pipeline.targets == []


# ── 추적 트리 (LangSmith) ────────────────────────────────────────────────────
# 회차 하나가 에이전트별 프로젝트에 흩어져 따라가기 어려웠다 (2026-11-27).
# 회차 → 단계·종목 → (에이전트 실행) 순으로 span 을 연다.


class RecordingTracer:
    def __init__(self):
        self.opened: list[tuple[str | None, str]] = []  # (부모, 이름)
        self.outputs: dict[str, dict] = {}
        self._stack: contextvars.ContextVar = contextvars.ContextVar(
            "stack", default=()
        )

    def span(self, name, *, run_type="chain", inputs=None, metadata=None):
        tracer = self

        class _Span:
            def set_output(self, outputs):
                tracer.outputs[name] = outputs

        @contextlib.asynccontextmanager
        async def cm():
            stack = tracer._stack.get()
            tracer.opened.append((stack[-1] if stack else None, name))
            token = tracer._stack.set((*stack, name))
            try:
                yield _Span()
            finally:
                tracer._stack.reset(token)

        return cm()


def _traced_runner(tools, tracer, pipeline=None):
    rounds = FakeRounds()
    runner = RoundRunner(
        tools=tools,
        pipeline=pipeline or FakePipeline(),
        rounds=rounds,
        held=FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        tracer=tracer,
    )
    return runner, rounds


async def test_round_opens_one_tree_with_stage_and_stock_spans():
    tracer = RecordingTracer()
    runner, rounds = _traced_runner(_tools(), tracer)
    await _run(runner, rounds)
    root = "시장 분석 회차 #1 · 장중 10:05"
    assert tracer.opened[0] == (None, root)
    children = [n for parent, n in tracer.opened if parent == root]
    # 보유 관리 span 은 보유 관리기가 있을 때만 (여기선 없음)
    assert children[0] == "후보·신호 스캔"
    assert set(children[1:]) == {"종목000030(000030)", "종목000020(000020)"}
    assert tracer.outputs["후보·신호 스캔"] == {"candidates": 3, "signaled": 3}


async def test_stock_span_wraps_the_pipeline_run():
    tracer = RecordingTracer()
    seen: list[tuple] = []

    class SpyPipeline(FakePipeline):
        async def run(self, target, setting, *, run_slots, request_id, today=None):
            seen.append(tracer._stack.get())
            return await super().run(
                target, setting, run_slots=run_slots, request_id=request_id
            )

    runner, rounds = _traced_runner(_tools(), tracer, pipeline=SpyPipeline())
    await _run(runner, rounds)
    root = "시장 분석 회차 #1 · 장중 10:05"
    assert {s[:1] for s in seen} == {(root,)}
    assert {s[1] for s in seen} == {"종목000030(000030)", "종목000020(000020)"}


async def test_without_tracer_nothing_changes():
    runner, rounds, _ = _runner(_tools())
    r = await _run(runner, rounds)
    assert r["status"] == "done"


# ── ma-judgement-criteria §2.1 ④ — 섹터는 회차당 한 번 정해 대상에 싣는다 ───


class FakeSectors:
    def __init__(self, *, fail=False):
        self.calls: list[list[str]] = []
        self.fail = fail

    async def resolve(self, symbols, setting, *, request_id):
        self.calls.append(list(symbols))
        if self.fail:
            raise RuntimeError("boom")
        return {
            s: SectorInfo("전기·전자", "0013", "kis", "mid", "kospi") for s in symbols
        }


async def test_sectors_are_resolved_once_for_the_selected_stocks():
    sectors = FakeSectors()
    pipeline = FakePipeline()
    rounds = FakeRounds()
    runner = RoundRunner(
        tools=_tools(),
        pipeline=pipeline,
        rounds=rounds,
        held=FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        sectors=sectors,
    )
    await _run(runner, rounds)

    assert len(sectors.calls) == 1
    assert sorted(sectors.calls[0]) == sorted(t.symbol for t in pipeline.targets)
    assert {t.sector.name for t in pipeline.targets} == {"전기·전자"}


async def test_sector_failure_does_not_stop_the_round():
    pipeline = FakePipeline()
    rounds = FakeRounds()
    runner = RoundRunner(
        tools=_tools(),
        pipeline=pipeline,
        rounds=rounds,
        held=FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        sectors=FakeSectors(fail=True),
    )
    r = await _run(runner, rounds)
    assert r["status"] == "done"
    assert len(pipeline.targets) == 2
    assert {t.sector for t in pipeline.targets} == {None}


# ── macro-sector-brief §2.1 — 회차 ①-1 시장 브리프 배선 (A6·A7) ────────────────


class FakeBriefService:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls: list[dict] = []

    async def build(self, *, round_id, trade_date, setting, market_context, request_id):
        self.calls.append(
            {"round_id": round_id, "trade_date": trade_date, "context": market_context}
        )
        return self.outcome


def _brief_outcome():
    from src.application.market_analysis.macro_brief import BriefOutcome
    from src.domain.market_analysis.judgement_facts import EvidenceStatus
    from src.domain.market_analysis.macro_brief import MarketBrief
    from src.domain.market_analysis.runtime import ToolOutcome, ToolSource

    brief = MarketBrief(
        id=5,
        round_id=1,
        trade_date=TODAY,
        provisional=True,
        bars=20,
        board_change={},
        strengths=(),
        risk_events=(),
        themes=(),
        summary=None,
        llm_status=EvidenceStatus.NOT_REQUESTED,
        research_status=EvidenceStatus.NOT_REQUESTED,
        dropped={},
    )
    bars = {"0013": ToolOutcome(source=ToolSource.KIS, tool="get_index_history")}
    return BriefOutcome(
        brief=brief, index_bars=bars, tokens=300, cost_usd=Decimal("0.02")
    )


def _brief_runner(tools, service):
    rounds, pipeline = FakeRounds(), FakePipeline()
    runner = RoundRunner(
        tools=tools,
        pipeline=pipeline,
        rounds=rounds,
        held=FakeHeld(),
        logger=MagicMock(),
        now_utc=lambda: NOW_UTC,
        brief=service,
    )
    return runner, rounds, pipeline


async def test_a7_brief_is_built_once_and_handed_to_every_target():
    service = FakeBriefService(_brief_outcome())
    runner, rounds, pipeline = _brief_runner(_tools(), service)
    r = await _run(runner, rounds)

    assert len(service.calls) == 1
    call = service.calls[0]
    assert call["trade_date"] == TODAY and "[시장 체제]" in call["context"]
    assert len(pipeline.targets) == 2
    assert all(t.brief is not None and t.brief.id == 5 for t in pipeline.targets)
    assert all("0013" in t.index_bars for t in pipeline.targets)
    # 브리프 비용은 회차 집계에 더한다 (종목 2개 × 100 토큰 + 브리프 300)
    assert r["counts"].tokens == 500
    assert r["counts"].cost_usd == Decimal("0.04")


async def test_a6_without_brief_service_targets_have_no_brief():
    runner, rounds, pipeline = _runner(_tools())
    await _run(runner, rounds)
    assert all(t.brief is None and t.index_bars == {} for t in pipeline.targets)


async def test_brief_is_not_built_on_holiday():
    service = FakeBriefService(_brief_outcome())
    runner, rounds, _ = _brief_runner(_tools(index_day="2026-11-25"), service)
    r = await _run(runner, rounds)
    assert r["status"] == "skipped" and service.calls == []



async def test_m4_failed_round_after_brief_keeps_brief_cost():
    """Check M-4: 브리프를 만든 뒤 스캔이 실패해도 브리프 토큰·비용은 회차에 남는다."""
    tools = _tools()
    tools.fail = {"scan_signals"}
    tools.fail_code = "INVALID_ARGUMENT"
    runner, rounds, _ = _brief_runner(tools, FakeBriefService(_brief_outcome()))
    r = await _run(runner, rounds)
    assert r["status"] == "failed"
    assert (r["counts"].tokens, r["counts"].cost_usd) == (300, Decimal("0.02"))


# ── ma-round-stall-guard §3.2·§3.5·§3.7·§8.2: 멈춘 단계와 새어 나온 취소 ──

def _budget():
    from src.application.market_analysis.bounded import StallBudget

    return StallBudget(
        brief_max_s=0.2,
        manage_max_s=0.2,
        scan_chunk_max_s=0.2,
        stock_max_s=0.2,
        round_max_s=5,
        step_grace_s=0.1,
        stock_grace_s=0.1,
        round_grace_s=0.1,
    )


async def _stubborn():
    """취소를 삼키며 오래 버틴다 — 회차 451·474 처럼 끝나지 않는 단계."""
    loop = asyncio.get_running_loop()
    end = loop.time() + 1.0
    while loop.time() < end:
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(0.05)


def _guarded_runner(tools, *, pipeline=None, brief=None, positions=None, logger=None):
    rounds = FakeRounds()
    runner = RoundRunner(
        tools=tools,
        pipeline=pipeline or FakePipeline(),
        rounds=rounds,
        held=FakeHeld(),
        logger=logger or MagicMock(),
        now_utc=lambda: NOW_UTC,
        brief=brief,
        positions=positions,
        budget=_budget(),
    )
    return runner, rounds


async def _run_bounded(runner, rounds):
    async with asyncio.timeout(5):  # 무한 대기면 테스트 실패
        return await _run(runner, rounds)


async def test_stuck_brief_is_skipped_and_round_continues():
    from src.application.market_analysis.macro_brief import BriefOutcome

    class StuckBrief:
        async def build(self, **_):
            await _stubborn()
            return BriefOutcome.empty()

    runner, rounds = _guarded_runner(_tools(), brief=StuckBrief())
    r = await _run_bounded(runner, rounds)
    assert r["status"] == "done" and r["counts"].analyzed == 2


async def test_stuck_position_management_is_skipped():
    class StuckManager:
        async def manage(self, setting, **_):
            await _stubborn()

    runner, rounds = _guarded_runner(_tools(), positions=StuckManager())
    r = await _run_bounded(runner, rounds)
    assert r["status"] == "done" and r["counts"].analyzed == 2


async def test_stuck_scan_fails_round_with_stage_timeout_instead_of_hanging():
    tools = _tools()
    original = tools.call

    async def stuck_scan(**kw):
        if kw["tool"] == "scan_signals":
            await _stubborn()
        return await original(**kw)

    tools.call = stuck_scan
    runner, rounds = _guarded_runner(tools)
    r = await _run_bounded(runner, rounds)
    # 묶음이 하나뿐이라 전부 실패 → 기존 규칙대로 SCAN_FAILED
    assert r["status"] == "failed"
    assert r["error"] == "SCAN_FAILED(STAGE_TIMEOUT)"


async def test_stuck_stock_fails_only_that_stock():
    class OneStuck(FakePipeline):
        async def run(self, target, setting, **kw):
            if target.symbol == "000030":
                await _stubborn()
            return await super().run(target, setting, **kw)

    runner, rounds = _guarded_runner(_tools(), pipeline=OneStuck())
    r = await _run_bounded(runner, rounds)
    assert r["status"] == "done" and r["counts"].analyzed == 1
    by_status = {
        i["symbol"]: (i["status"], i.get("error")) for i in rounds.items.values()
    }
    assert by_status["000030"] == ("failed", "STOCK_TIMEOUT")
    assert by_status["000020"][0] == "done"


async def test_stock_leaking_cancelled_error_fails_only_that_stock():
    class Leaks(FakePipeline):
        async def run(self, target, setting, **kw):
            if target.symbol == "000030":
                raise asyncio.CancelledError
            return await super().run(target, setting, **kw)

    runner, rounds = _guarded_runner(_tools(), pipeline=Leaks())
    r = await _run_bounded(runner, rounds)
    assert r["status"] == "done"
    by_status = {
        i["symbol"]: (i["status"], i.get("error")) for i in rounds.items.values()
    }
    assert by_status["000030"] == ("failed", "STOCK_CANCELLED")


async def test_cancelled_error_leaking_from_a_stage_fails_the_round():
    """회차 474 추정 경로: 취소 예외가 except Exception 을 빠져나가 회차가
    running 으로 남았다 — 이제 failed 로 닫고 단계 이름을 남긴다."""
    tools = _tools()
    original = tools.call

    async def leaks(**kw):
        if kw["tool"] == "get_rankings":
            raise asyncio.CancelledError
        return await original(**kw)

    tools.call = leaks
    runner, rounds = _guarded_runner(tools)
    rid = await _claim(rounds)
    task = asyncio.create_task(
        runner.run(
            round_id=rid,
            trade_date=TODAY,
            kind=RoundKind.INTRADAY,
            setting=SETTING,
            request_id="r",
        )
    )
    async with asyncio.timeout(5):
        with contextlib.suppress(asyncio.CancelledError):
            await task
    assert rounds.rounds[rid]["status"] == "failed"
    assert rounds.failed_if_running == [(rid, "ROUND_INNER_CANCELLED(scan)")]


async def test_stages_are_logged_with_elapsed_time():
    logger = MagicMock()
    runner, rounds = _guarded_runner(_tools(), logger=logger)
    await _run_bounded(runner, rounds)
    finished = [
        c.kwargs["stage"]
        for c in logger.info.call_args_list
        if c.args and c.args[0] == "market_analysis stage finished"
    ]
    assert finished[:2] == ["regime", "brief"]
    assert "scan" in finished and "analyze" in finished
    assert all(
        "elapsed_s" in c.kwargs
        for c in logger.info.call_args_list
        if c.args and c.args[0] == "market_analysis stage finished"
    )
