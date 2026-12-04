"""시장 브리프 서비스 — 강도표 + 검색 1회 + 역할 실행 + 필터 + 저장, 실패 흡수.

Design Ref: macro-sector-brief §2.1, §6, §11 (A3~A5).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.macro_brief import (
    BriefOutcome,
    MacroBriefService,
)
from src.application.market_analysis.sector_strength import SectorStrengthService
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import MarketBrief
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

from .fakes import FakeRoles, FakeRunner, FakeTools

D = Decimal
DAY = date(2026, 12, 1)
SETTING = MarketAnalysisSetting(
    kis_server_id="kis",
    perplexity_server_id="pplx",
    run_as_user_id="7",
    macro_mode="shadow",
)
RESEARCH = {
    "results": [
        {"title": "화학 규제 발표", "date": "2026-11-30", "snippet": "…"},
    ]
}
ANSWER = (
    "```json\n"
    + json.dumps(
        {
            "summary": "반도체 강세, 화학 규제 우려",
            "risk_events": [
                {
                    "title": "화학 규제",
                    "severity": "high",
                    "affected_sectors": ["화학", "반도체"],
                    "source_date": "2026-11-30",
                    "source": "정부 발표",
                },
                {
                    "title": "지어낸 사건",
                    "severity": "high",
                    "affected_sectors": ["금속"],
                    "source_date": "2026-11-29",
                },
            ],
            "themes": [{"name": "수출", "sectors": ["전기·전자"]}],
        },
        ensure_ascii=False,
    )
    + "\n```"
)


def _index(args: dict) -> dict:
    end = (
        "115"
        if args["index"] == "0013"
        else "110"
        if args["index"] == "KOSPI"
        else "100"
    )
    rows = [{"date": f"d{i}", "close": "100"} for i in range(24)]
    rows.append({"date": "today", "close": end})
    return {"bars": rows}


class FakeBriefs:
    def __init__(self, *, fail: bool = False) -> None:
        self.saved: list[dict] = []
        self.fail = fail

    async def save(
        self, brief, *, run_id, tokens, cost_usd, request_id, research_text=None
    ):
        if self.fail:
            raise RuntimeError("db down")
        self.saved.append(
            {
                "brief": brief,
                "run_id": run_id,
                "tokens": tokens,
                "cost": cost_usd,
                "research_text": research_text,
            }
        )
        return 41

    async def by_round(self, round_id, request_id):
        return None

    async def latest(self, request_id):
        return None


def _tools() -> FakeTools:
    tools = FakeTools()
    tools.payloads["get_index_history"] = _index
    tools.payloads["research"] = RESEARCH
    return tools


def _service(
    tools=None,
    runner=None,
    roles=None,
    briefs=None,
    timeout_s: float = 5,
) -> tuple[MacroBriefService, FakeTools, FakeRunner, FakeBriefs]:
    tools = tools or _tools()
    runner = runner or FakeRunner(answers={"brief-agent": ANSWER})
    briefs = briefs or FakeBriefs()
    service = MacroBriefService(
        strength=SectorStrengthService(tools=tools, logger=MagicMock()),
        tools=tools,
        runner=runner,
        roles=roles or FakeRoles({AgentRole.MARKET_BRIEF: "brief-agent"}),
        briefs=briefs,
        extractor=None,
        logger=MagicMock(),
        timeout_s=timeout_s,
    )
    return service, tools, runner, briefs


async def _build(service, setting=SETTING) -> BriefOutcome:
    return await service.build(
        round_id=213,
        trade_date=DAY,
        setting=setting,
        market_context="[시장 체제] 상승(bull)",
        request_id="r",
    )


def _research_calls(tools: FakeTools) -> list:
    return [c for c in tools.calls if c[0] is ToolSource.PERPLEXITY]


async def test_full_brief_is_built_filtered_and_saved():
    service, tools, runner, briefs = _service()
    out = await _build(service)

    brief = out.brief
    assert isinstance(brief, MarketBrief) and brief.id == 41
    assert (brief.round_id, brief.trade_date, brief.bars) == (213, DAY, 20)
    assert brief.llm_status is EvidenceStatus.OK
    assert brief.research_status is EvidenceStatus.OK
    assert brief.summary == "반도체 강세, 화학 규제 우려"
    # 목록 밖 업종 '반도체' 와 원문에 없는 날짜의 사건은 버린다
    assert [(e.title, e.affected_sectors) for e in brief.risk_events] == [
        ("화학 규제", ("화학",))
    ]
    assert brief.dropped == {"sector": 1, "severity": 0, "date": 1}
    assert [t.name for t in brief.themes] == ["수출"]
    top = next(s for s in brief.strengths if s.code == "0013")
    assert top.rank == 1 and top.rel_pct == D("5.00")
    # 비용 = 에이전트 0.01 + 검색 0.004, 저장소에 run_id 와 함께
    assert (out.tokens, out.cost_usd) == (100, D("0.014"))
    assert briefs.saved[0]["run_id"] == "run-brief-agent"
    assert "0013" in out.index_bars and "KOSPI" in out.index_bars


async def test_reference_context_has_regime_table_allowlist_and_research():
    service, _, runner, _ = _service()
    await _build(service)
    context = runner.runs[0]["reference_context"]
    assert "[시장 체제] 상승(bull)" in context
    assert "전기·전자" in context and "(중앙값 대비 +15.00%p)" in context
    assert "[허용 업종명]" in context
    assert "2026-11-30" in context  # 검색 원문
    assert runner.runs[0]["user"] == "7"


async def test_a4_research_is_called_exactly_once():
    service, tools, _, _ = _service()
    await _build(service)
    calls = _research_calls(tools)
    assert len(calls) == 1
    assert calls[0][1] == "research"
    assert calls[0][2]["recency"] == "day" and "2026-12-01" in calls[0][2]["query"]


async def test_a4_no_perplexity_server_means_no_research_call():
    service, tools, runner, briefs = _service()
    out = await _build(service, replace(SETTING, perplexity_server_id=None))
    assert _research_calls(tools) == []
    assert out.brief.research_status is EvidenceStatus.NOT_REQUESTED
    # 검색 근거가 없으면 날짜를 확인할 수 없어 사건은 모두 버려진다
    assert out.brief.risk_events == ()
    assert len(runner.runs) == 1


async def test_research_failure_is_source_unavailable():
    tools = _tools()
    tools.fail = {"research"}
    service, *_ = _service(tools=tools)
    out = await _build(service)
    assert out.brief.research_status is EvidenceStatus.SOURCE_UNAVAILABLE
    assert out.brief.risk_events == ()


async def test_a3_unmapped_role_keeps_the_strength_table():
    service, tools, runner, briefs = _service(roles=FakeRoles({}))
    out = await _build(service)
    assert runner.runs == []
    assert out.brief.llm_status is EvidenceStatus.NOT_REQUESTED
    assert out.brief.strengths and out.brief.summary is None
    assert _research_calls(tools) == []  # 읽을 에이전트가 없으면 검색하지 않는다
    assert briefs.saved[0]["run_id"] is None


async def test_a3_failed_run_is_source_unavailable():
    runner = FakeRunner(fail_agents={"brief-agent"})
    service, *_ = _service(runner=runner)
    out = await _build(service)
    assert out.brief.llm_status is EvidenceStatus.SOURCE_UNAVAILABLE
    assert out.brief.risk_events == () and out.brief.strengths


async def test_a3_unparseable_answer_is_source_unavailable():
    runner = FakeRunner(answers={"brief-agent": "JSON 이 아닌 답"})
    service, *_ = _service(runner=runner)
    out = await _build(service)
    assert out.brief.llm_status is EvidenceStatus.SOURCE_UNAVAILABLE


async def test_save_failure_keeps_the_brief_without_id():
    service, *_ = _service(briefs=FakeBriefs(fail=True))
    out = await _build(service)
    assert out.brief is not None and out.brief.id is None


async def test_off_mode_does_nothing():
    service, tools, runner, briefs = _service()
    out = await _build(service, replace(SETTING, macro_mode="off"))
    assert out == BriefOutcome.empty()
    assert tools.calls == [] and runner.runs == [] and briefs.saved == []


async def test_a5_unexpected_error_is_absorbed():
    class Boom(FakeTools):
        async def call(self, **kw):
            raise RuntimeError("boom")

    service, *_ = _service(tools=Boom())
    out = await _build(service)
    assert out.brief is None and out.index_bars == {}


async def test_a5_timeout_is_absorbed():
    class Slow(FakeRunner):
        async def run(self, **kw):
            await asyncio.sleep(1)
            return await super().run(**kw)

    service, *_ = _service(runner=Slow(), timeout_s=0.05)
    out = await _build(service)
    assert out.brief is None


async def test_m6_long_summary_is_clipped_not_rejected():
    """Check M-6: 요약이 길어도 이벤트·테마까지 버리지 않는다."""
    long_answer = ANSWER.replace(
        '"반도체 강세, 화학 규제 우려"', json.dumps("가" * 3000, ensure_ascii=False)
    )
    runner = FakeRunner(answers={"brief-agent": long_answer})
    service, *_ = _service(runner=runner)
    out = await _build(service)
    assert out.brief.llm_status is EvidenceStatus.OK
    assert len(out.brief.summary) == 2000
    assert [e.title for e in out.brief.risk_events] == ["화학 규제"]


# ── 실측 후속(2026-11-30): 브리프 단계 67초 → 검색과 지수 조회를 동시에 ─────────


async def test_research_runs_while_index_lookups_are_in_flight():
    """검색은 지수 조회가 끝나기를 기다리지 않는다 (둘이 겹친다)."""
    events: list[str] = []

    class Timeline(FakeTools):
        async def call(self, **kw):
            tool = kw["tool"]
            events.append(f"start:{tool}")
            await asyncio.sleep(0.01 if tool == "get_index_history" else 0)
            events.append(f"end:{tool}")
            return await super().call(**kw)

    tools = Timeline()
    tools.payloads["get_index_history"] = _index
    tools.payloads["research"] = RESEARCH
    service, *_ = _service(tools=tools)
    out = await _build(service)

    assert out.brief is not None and out.brief.research_status is EvidenceStatus.OK
    last_index_end = max(
        i for i, e in enumerate(events) if e == "end:get_index_history"
    )
    assert events.index("start:research") < last_index_end


# ── macro-brief-high-scope §3.1·§6 — 근거 인용 ────────────────────────────


def _answer_with(evidence) -> str:
    data = json.loads(ANSWER.removeprefix("```json\n").removesuffix("\n```"))
    data["risk_events"][0]["evidence"] = evidence
    return "```json\n" + json.dumps(data, ensure_ascii=False) + "\n```"


async def test_quoted_high_event_stays_high_for_the_quoted_sector():
    quote = "정부는 화학 업종 배출 규제를 내년부터 강화한다"
    runner = FakeRunner(answers={"brief-agent": _answer_with(quote)})
    service, tools, *_ = _service(runner=runner)
    tools.payloads["research"] = {
        "results": [{"title": "화학 규제 발표", "date": "2026-11-30", "snippet": quote}]
    }
    (event,) = (await _build(service)).brief.risk_events
    assert (event.severity, event.downgrade) == ("high", None)
    assert event.confirmed_sectors == ("화학",)


async def test_unquoted_high_event_is_kept_as_medium():
    service, *_ = _service()
    (event,) = (await _build(service)).brief.risk_events
    assert (event.severity, event.raw_severity) == ("medium", "high")
    assert event.downgrade == "EVIDENCE_MISSING"


async def test_long_or_non_text_evidence_is_clipped_not_rejected():
    """Check M-6 과 같은 이유 — 인용 하나 때문에 이벤트·테마를 버리지 않는다."""
    for evidence in ("가" * 900, 12345):
        runner = FakeRunner(answers={"brief-agent": _answer_with(evidence)})
        service, *_ = _service(runner=runner)
        out = await _build(service)
        assert [e.title for e in out.brief.risk_events] == ["화학 규제"]
        assert len(out.brief.risk_events[0].evidence) <= 300


# ── macro-brief-high-scope §3.4·§4.1 — 원문 저장 · 강등 집계 ──────────────


async def test_research_text_is_saved_with_the_brief():
    """Plan FR-07: 지난 브리프에 규칙을 다시 적용할 수 있게 검색 원문을 남긴다."""
    service, _, _, briefs = _service()
    await _build(service)
    assert "화학 규제 발표" in briefs.saved[0]["research_text"]


async def test_failed_research_saves_no_text():
    tools = _tools()
    tools.fail = {"research"}
    service, _, _, briefs = _service(tools=tools)
    await _build(service)
    assert briefs.saved[0]["research_text"] is None


def test_brief_view_counts_downgrades_and_carries_the_new_event_keys():
    from src.application.market_analysis.macro_brief import brief_view
    from src.domain.market_analysis.macro_brief import RiskEvent

    def event(title, downgrade):
        return RiskEvent(
            title=title,
            severity="medium" if downgrade else "high",
            affected_sectors=("건설",),
            source_date=DAY,
            source=None,
            raw_severity="high",
            downgrade=downgrade,
            evidence="인용",
            confirmed_sectors=() if downgrade else ("건설",),
        )

    brief = MarketBrief(
        id=1, round_id=2, trade_date=DAY, provisional=False, bars=20,
        board_change={}, strengths=(),
        risk_events=(
            event("a", "TOO_MANY_SECTORS"),
            event("b", "TOO_MANY_SECTORS"),
            event("c", "EVIDENCE_NOT_FOUND"),
            event("d", None),
        ),
        themes=(), summary=None, llm_status=EvidenceStatus.OK,
        research_status=EvidenceStatus.OK, dropped={},
    )  # fmt: skip
    view = brief_view(brief, SETTING, compact=True)
    assert view["downgraded"] == {"TOO_MANY_SECTORS": 2, "EVIDENCE_NOT_FOUND": 1}
    first = view["risk_events"][0]
    assert (first["raw_severity"], first["downgrade"]) == ("high", "TOO_MANY_SECTORS")
    assert view["risk_events"][3]["confirmed_sectors"] == ["건설"]
    assert "research_text" not in view


# direct-answer-grounding-policy T14: 근거 판정은 매수·매도 판단에만


async def test_market_brief_runs_without_grounding():
    service, _, runner, _ = _service()
    await _build(service)
    assert [r["grounding"] for r in runner.runs] == [False]


async def test_stubborn_or_leaking_runner_still_gives_empty_brief():
    """ma-round-stall-guard §3.7 — 회차 474: 브리프가 취소된 뒤 회차가 넘어가지
    않았다. 취소를 무시하는 실행·새어 나온 취소 모두 빈 브리프로 돌아온다."""
    import contextlib

    class Stubborn(FakeRunner):
        async def run(self, **kw):
            loop = asyncio.get_running_loop()
            end = loop.time() + 1.0
            while loop.time() < end:
                with contextlib.suppress(asyncio.CancelledError):
                    await asyncio.sleep(0.05)
            return await super().run(**kw)

    class Leaks(FakeRunner):
        async def run(self, **kw):
            raise asyncio.CancelledError

    for runner in (Stubborn(), Leaks()):
        service, *_ = _service(runner=runner, timeout_s=0.1)
        async with asyncio.timeout(3):
            out = await _build(service)
        assert out.brief is None
