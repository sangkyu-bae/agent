"""종목 분석 파이프라인 — prefetch → 6섹션 → 전략 → 요약 → 저장 (design §2.3, §10, U10).

가짜 포트로 순서·근거 배분·실패 처리·비용 합산만 본다. 실제 LLM·MCP 는 부르지 않는다.
"""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.pipeline import StockAnalysisPipeline
from src.domain.market_analysis.report import (
    AnalysisTarget,
    ReportStatus,
    SectionStatus,
)
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

from .fakes import FakeReports, FakeRoles, FakeRunner, FakeTools

SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    dart_server_id="dart-1",
    perplexity_server_id="pplx-1",
    run_as_user_id="7",
)
TARGET = AnalysisTarget(
    symbol="005930",
    name="삼성전자",
    trade_date=date(2026, 11, 26),
    signals=({"rule": "volume_spike", "values": {"ratio": 3.1}},),
    provisional=False,
    market_context="[시장] KOSPI 4697.51 · 체제 bear",
    round_id=41,
    regime="bear",
)


def _pipeline(tools=None, runner=None, reports=None, roles=None):
    tools = tools or FakeTools()
    runner = runner or FakeRunner()
    reports = reports or FakeReports()
    roles = roles or FakeRoles()
    p = StockAnalysisPipeline(
        tools=tools, runner=runner, reports=reports, roles=roles, logger=MagicMock()
    )
    return p, tools, runner, reports


async def _run(p, setting=SETTING, slots=4):
    return await p.run(
        TARGET, setting, run_slots=asyncio.Semaphore(slots), request_id="r"
    )


async def test_happy_path_order_and_persistence():
    p, tools, runner, reports = _pipeline()
    result = await _run(p)

    assert result.status is ReportStatus.DONE
    assert result.report_id == 1
    agents = [r["agent_id"] for r in runner.runs]
    sections = [r.value for r in AgentRole.section_roles()]
    assert set(agents[:6]) == set(sections)
    assert agents[6:] == ["strategy", "summary"]  # 섹션이 끝난 뒤 전략 → 요약
    assert len(reports.sections) == 6
    assert reports.created[0]["header"].price == "70000"
    finished = reports.finished[0]
    assert finished["status"] is ReportStatus.DONE
    assert (
        finished["strategy"] == "strategy 본문"
        and finished["summary"] == "summary 본문"
    )
    # 에이전트 8회 × (100 토큰, $0.01) + Perplexity 추정 $0.004
    assert finished["tokens"] == 800
    assert finished["cost_usd"] == Decimal("0.084")
    assert (result.tokens, result.cost_usd) == (800, Decimal("0.084"))
    assert result.strategy == "strategy 본문"


async def test_each_section_gets_only_its_evidence_and_header():
    p, _, runner, _ = _pipeline()
    await _run(p)
    by_agent = {r["agent_id"]: r for r in runner.runs}

    tech = by_agent["section_technical"]["reference_context"]
    assert "[머리 사실" in tech and "[근거 daily" in tech and "[근거 indicators" in tech
    assert "[근거 investor" not in tech
    flow = by_agent["section_flow"]["reference_context"]
    assert "[근거 investor" in flow and "[근거 daily" not in flow
    market = by_agent["section_market"]["reference_context"]
    assert "KOSPI 4697.51" in market
    news = by_agent["section_news"]["reference_context"]
    assert "[근거 news" in news and "[근거 research" in news
    # 섹션 질의는 짧고(2000자 이하) 실행자는 설정의 run_as_user_id
    for r in runner.runs:
        assert len(r["query"]) <= 2000 and r["user"] == "7"
    assert "삼성전자(005930)" in by_agent["section_technical"]["query"]


async def test_strategy_sees_all_sections_and_summary_sees_strategy():
    p, _, runner, _ = _pipeline()
    await _run(p)
    by_agent = {r["agent_id"]: r for r in runner.runs}
    strategy_ctx = by_agent["strategy"]["reference_context"]
    for role in AgentRole.section_roles():
        assert f"{role.value} 본문" in strategy_ctx
    assert "strategy 본문" in by_agent["summary"]["reference_context"]


async def test_one_failed_section_makes_partial_but_continues():
    p, _, runner, reports = _pipeline(runner=FakeRunner(fail_agents={"section_news"}))
    result = await _run(p)
    assert result.status is ReportStatus.PARTIAL
    news = next(s for _, s in reports.sections if s.role is AgentRole.SECTION_NEWS)
    assert news.status is SectionStatus.FAILED and news.error.startswith("RUN_FAILED")
    assert (
        "데이터 없음"
        in {r["agent_id"]: r for r in runner.runs}["strategy"]["reference_context"]
    )
    assert result.strategy  # 전략은 계속 나온다


async def test_empty_answer_is_empty_section():
    p, _, _, reports = _pipeline(runner=FakeRunner(empty_agents={"section_flow"}))
    await _run(p)
    flow = next(s for _, s in reports.sections if s.role is AgentRole.SECTION_FLOW)
    assert flow.status is SectionStatus.EMPTY


async def test_answer_that_repeats_the_request_is_an_empty_section():
    """2026-11-30 회차: 섹션 에이전트가 요청문을 그대로 돌려줘 66/270 섹션이
    '완료'로 저장됐다. 요청 반복은 분석이 아니다 — EMPTY 로 남겨 매수 판단이
    원자료 대신 '데이터 없음'을 받게 한다."""

    def echo(query: str) -> str:
        return f"{query}\n\n[참고 자료] ..."

    runner = FakeRunner(answers={"section_technical": echo})
    p, _, _, reports = _pipeline(runner=runner)
    result = await _run(p)
    tech = next(s for _, s in reports.sections if s.role is AgentRole.SECTION_TECHNICAL)
    assert tech.status is SectionStatus.EMPTY
    assert tech.error == "ANSWER_ECHOED_INPUT"
    assert result.technical is None


async def test_missing_quote_fails_without_running_agents():
    tools = FakeTools()
    tools.fail.add("get_quote")
    p, _, runner, reports = _pipeline(tools=tools)
    result = await _run(p)
    assert result.status is ReportStatus.FAILED
    assert runner.runs == []
    assert reports.finished[0]["status"] is ReportStatus.FAILED
    assert reports.evidence  # 실패한 근거도 남긴다


async def test_unmapped_role_fails_that_stage_only():
    roles = FakeRoles()
    del roles.mapping[AgentRole.SECTION_COMPANY]
    del roles.mapping[AgentRole.SUMMARY]
    p, _, runner, reports = _pipeline(roles=roles)
    result = await _run(p)
    company = next(
        s for _, s in reports.sections if s.role is AgentRole.SECTION_COMPANY
    )
    assert company.status is SectionStatus.FAILED and company.error == "ROLE_UNMAPPED"
    assert result.status is ReportStatus.PARTIAL and result.summary is None
    assert "section_company" not in {r["agent_id"] for r in runner.runs}


async def test_run_slots_bound_concurrency():
    runner = FakeRunner()
    p, _, _, _ = _pipeline(runner=runner)
    await _run(p, slots=2)
    assert runner.max_active <= 2


async def test_provisional_target_is_marked_in_queries():
    p, _, runner, _ = _pipeline()
    await p.run(
        dataclasses.replace(TARGET, provisional=True),
        SETTING,
        run_slots=asyncio.Semaphore(4),
        request_id="r",
    )
    assert all("미확정" in r["query"] for r in runner.runs)


async def test_exception_after_report_created_marks_it_failed_and_reraises():
    """중간 점검 I2: 리포트 행을 만든 뒤 예외가 나도 running 으로 남지 않는다."""
    import pytest

    class BoomReports(FakeReports):
        async def save_section(self, *, report_id, section, request_id):
            raise RuntimeError("db down")

    reports = BoomReports()
    p, _, _, _ = _pipeline(reports=reports)
    with pytest.raises(RuntimeError, match="db down"):
        await _run(p)
    assert reports.created and reports.finished[-1]["status"] is ReportStatus.FAILED


async def test_summary_context_is_bounded_even_for_huge_strategy():
    huge = "가" * 60_000
    runner = FakeRunner(answers={"strategy": huge})
    p, _, runner, _ = _pipeline(runner=runner)
    await _run(p)
    summary_ctx = {r["agent_id"]: r for r in runner.runs}["summary"][
        "reference_context"
    ]
    assert len(summary_ctx) <= 40_000


# ── ma-judgement-criteria §2.2·§3.5 — 판단 사실이 머리 사실에 실린다 ───────


def _with_kis_facts(tools):
    closes = [100 + i for i in range(130)]
    tools.payloads["get_price_history"] = {
        "bars": [
            {"close": str(c), "high": str(c), "volume": 1000, "provisional": False}
            for c in closes
        ]
    }
    tools.payloads["compute_indicators"] = {"values": {"rsi": {"rsi": 55.0}}}
    tools.payloads["get_investor_flow"] = {"days": []}
    tools.payloads["get_index_history"] = lambda args: {
        "bars": [{"close": str(1000 + i), "provisional": False} for i in range(25)]
    }
    return tools


async def test_header_carries_sector_and_judgement_facts():
    p, tools, runner, reports = _pipeline(tools=_with_kis_facts(FakeTools()))
    target = dataclasses.replace(
        TARGET, sector=SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")
    )
    result = await p.run(
        target, SETTING, run_slots=asyncio.Semaphore(4), request_id="r"
    )

    header = reports.created[0]["header"]
    data = header.to_dict()
    assert data["sector"]["name"] == "전기·전자"
    assert data["judgement_facts"]["close"] == "229"
    assert data["evidence_status"]["sector_index"] == "OK"
    assert "NEAR_HIGH" in data["signals_code"]
    assert data["trend_gate"] is False
    assert "섹터: 전기·전자" in header.render()
    assert result.facts is not None and result.facts.close == Decimal("229")
    # 업종·시장 지수 근거는 시장·섹터 섹션으로만 간다
    by_agent = {r["agent_id"]: r for r in runner.runs}
    market = by_agent["section_market"]["reference_context"]
    assert "[근거 sector_index" in market and "[근거 board_index" in market
    assert "[근거 sector_index" not in by_agent["section_flow"]["reference_context"]
    index_calls = [c[2] for c in tools.calls if c[1] == "get_index_history"]
    assert {c["index"] for c in index_calls} == {"0013", "KOSPI"}


async def test_unknown_sector_still_builds_the_report():
    p, _, _, reports = _pipeline()
    await _run(p)
    data = reports.created[0]["header"].to_dict()
    assert data["sector"] is None
    assert data["evidence_status"]["sector_index"] == "NOT_REQUESTED"
    assert "섹터: 데이터 없음" in reports.created[0]["header"].render()


# ── ma-judgement-criteria m7 실측 결함 ② — 재무·기업 섹션을 매수 판단에 넘긴다 ─


async def test_result_carries_financial_and_company_sections_for_the_judge():
    p, _, _, _ = _pipeline()
    result = await _run(p)
    assert result.fundamentals is not None
    assert "section_financial 본문" in result.fundamentals
    assert "section_company 본문" in result.fundamentals
    assert "section_news 본문" not in result.fundamentals


async def test_result_carries_technical_section_for_price_levels():
    """2026-11-30 평일 회차: 매수 판단이 지지·저항 재료를 못 받아 가격을 비우고
    PRICE_LEVELS_MISSING 으로 막혔다 — 기술적 분석 섹션을 넘긴다."""
    p, _, _, _ = _pipeline()
    result = await _run(p)
    assert result.technical is not None
    assert "section_technical 본문" in result.technical
    assert "section_flow 본문" not in result.technical


async def test_sector_status_is_part_of_the_evidence_status():
    """Check I-1 — 섹터 조회 실패는 SOURCE_UNAVAILABLE, 모르면 NOT_IN_INPUT."""
    cases = [
        (SectorInfo("전기·전자", "0013", "kis", "mid", "kospi"), "OK"),
        (SectorInfo.unknown(reason="SOURCE_UNAVAILABLE"), "SOURCE_UNAVAILABLE"),
        (SectorInfo.unknown("kosdaq", reason="MASTER_NO_SECTOR"), "NOT_IN_INPUT"),
        (None, "NOT_REQUESTED"),
    ]
    for sector, expected in cases:
        p, _, _, reports = _pipeline()
        target = dataclasses.replace(TARGET, sector=sector)
        await p.run(target, SETTING, run_slots=asyncio.Semaphore(4), request_id="r")
        data = reports.created[0]["header"].to_dict()
        assert data["evidence_status"]["sector"] == expected, sector


# ── macro-sector-brief §2.1 FR-03 — 회차 브리프가 받은 지수 봉 재사용 (A10) ─────


async def test_a10_index_bars_from_the_brief_are_reused():
    from src.domain.market_analysis.runtime import ToolOutcome, ToolSource

    tools = _with_kis_facts(FakeTools())
    bars = {"bars": [{"close": str(1000 + i), "provisional": False} for i in range(25)]}
    cached = {
        code: ToolOutcome(
            source=ToolSource.KIS,
            tool="get_index_history",
            args={"index": code, "limit": 25},
            payload=bars,
        )
        for code in ("0013", "KOSPI")
    }
    p, tools, runner, reports = _pipeline(tools=tools)
    target = dataclasses.replace(
        TARGET,
        sector=SectorInfo("전기·전자", "0013", "kis", "mid", "kospi"),
        index_bars=cached,
    )
    await p.run(target, SETTING, run_slots=asyncio.Semaphore(4), request_id="r")

    assert [c for c in tools.calls if c[1] == "get_index_history"] == []
    data = reports.created[0]["header"].to_dict()
    assert data["evidence_status"]["sector_index"] == "OK"
    assert data["evidence_status"]["board_index"] == "OK"
    saved = [o for _, outs in reports.evidence for o in outs]
    assert sum(o.tool == "get_index_history" for o in saved) == 2


async def test_a10_missing_codes_are_still_fetched():
    from src.domain.market_analysis.runtime import ToolOutcome, ToolSource

    tools = _with_kis_facts(FakeTools())
    p, tools, _, _ = _pipeline(tools=tools)
    target = dataclasses.replace(
        TARGET,
        sector=SectorInfo("전기·전자", "0013", "kis", "mid", "kospi"),
        index_bars={
            "KOSPI": ToolOutcome(
                source=ToolSource.KIS, tool="get_index_history", payload={"bars": []}
            )
        },
    )
    await p.run(target, SETTING, run_slots=asyncio.Semaphore(4), request_id="r")
    fetched = [c[2]["index"] for c in tools.calls if c[1] == "get_index_history"]
    assert fetched == ["0013"]


# direct-answer-grounding-policy T14: 근거 판정은 매수·매도 판단에만


async def test_report_roles_run_without_grounding():
    p, _, runner, _ = _pipeline()
    await _run(p)
    assert len(runner.runs) == 8
    assert all(r["grounding"] is False for r in runner.runs)


# ── ma-correlation-guard §3.6 — 매수 판단이 다시 쓸 대상 일봉 ──


async def test_result_carries_confirmed_daily_closes():
    tools = _with_kis_facts(FakeTools())
    tools.payloads["get_price_history"] = {
        "bars": [
            {"ts": "2026-11-24T00:00:00", "close": "100", "provisional": False},
            {"ts": "2026-11-25T00:00:00", "close": "1,010", "provisional": False},
            {"ts": "2026-11-26T00:00:00", "close": "990", "provisional": True},
        ]
    }
    p, *_ = _pipeline(tools=tools)
    slots = asyncio.Semaphore(4)
    result = await p.run(TARGET, SETTING, run_slots=slots, request_id="r")
    assert result.daily_closes == (("2026-11-24", 100.0), ("2026-11-25", 1010.0))


async def test_result_daily_closes_empty_when_bars_fail():
    tools = _with_kis_facts(FakeTools())
    tools.fail.add("get_price_history")
    p, *_ = _pipeline(tools=tools)
    slots = asyncio.Semaphore(4)
    result = await p.run(TARGET, SETTING, run_slots=slots, request_id="r")
    assert result.daily_closes == ()


# ── ma-missing-price-levels §3.5 — 매수 판단이 다시 쓸 대상 일봉 고가·저가 ──


async def test_result_carries_confirmed_level_bars():
    tools = _with_kis_facts(FakeTools())
    tools.payloads["get_price_history"] = {
        "bars": [
            {"ts": "2026-11-24T00:00:00", "high": "110", "low": "90", "close": "100"},
            {"ts": "2026-11-25T00:00:00", "high": "0", "low": "0", "close": "100"},
            {
                "ts": "2026-11-26T00:00:00",
                "high": "120",
                "low": "95",
                "close": "99",
                "provisional": True,
            },
        ]
    }
    p, *_ = _pipeline(tools=tools)
    slots = asyncio.Semaphore(4)
    result = await p.run(TARGET, SETTING, run_slots=slots, request_id="r")
    assert [(b.day, int(b.high), int(b.low)) for b in result.level_bars] == [
        ("2026-11-24", 110, 90)
    ]


async def test_result_level_bars_empty_when_bars_fail():
    tools = _with_kis_facts(FakeTools())
    tools.fail.add("get_price_history")
    p, *_ = _pipeline(tools=tools)
    slots = asyncio.Semaphore(4)
    result = await p.run(TARGET, SETTING, run_slots=slots, request_id="r")
    assert result.level_bars == ()
