"""web-search-freshness Design §5 — 최근 검색 병행·재검색·마무리 (T6~T10)."""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import HumanMessage
from src.application.agent_run.step_tracking import STEP_OUTPUT_SUMMARY_KEY
from src.application.deep_search.llm_schemas import (
    CoverageVerdictOut,
    EvidenceExtractOut,
    EvidenceOut,
    QueryOut,
    RequirementOut,
    RequirementVerdictOut,
    SearchPlanOut,
)
from src.application.deep_search.workflow import (
    create_deep_search_node,
)
from src.domain.deep_search.freshness import FRESHNESS_NOTES_KEY
from src.domain.deep_search.policies import DeepSearchBudgetPolicy
from src.domain.deep_search.schemas import MAX_EVIDENCE_PER_REQUIREMENT

from tests.application.deep_search._base_rate_fixture import (
    HIKE_URL,
    TODAY,
    hike_evidence,
    november_29_results,
)
from tests.application.deep_search._fakes import FakeLLM, FakeLogger, FakeTool

QUERY = "현재 한국 기준금리"


def _plan(*currents: bool) -> SearchPlanOut:
    return SearchPlanOut(
        strategy="single" if len(currents) == 1 else "parallel",
        requirements=[
            RequirementOut(id=f"r{i}", description=f"요구 {i}", current=c)
            for i, c in enumerate(currents, 1)
        ],
        queries=[
            QueryOut(requirement_id=f"r{i}", query=QUERY if i == 1 else f"{QUERY} {i}")
            for i in range(1, len(currents) + 1)
        ],
    )


def _extract(items) -> EvidenceExtractOut:
    return EvidenceExtractOut(evidence=[
        EvidenceOut(
            requirement_id=e.requirement_id, content=e.content, source=e.source,
            confidence=e.confidence, value=e.value, as_of=e.as_of,
        ) for e in items
    ])


def _verdict(*satisfied: bool, next_q=(), can_retry=True) -> CoverageVerdictOut:
    return CoverageVerdictOut(
        requirements=[
            RequirementVerdictOut(id=f"r{i}", satisfied=s)
            for i, s in enumerate(satisfied, 1)
        ],
        complete=all(satisfied),
        can_retry=can_retry,
        next_queries=[QueryOut(requirement_id=r, query=q) for r, q in next_q],
    )


class _RecentFailTool(FakeTool):
    """time_range 가 붙은 호출만 실패한다."""

    def __init__(self, error: Exception, after: int = 0) -> None:
        super().__init__()
        self._error = error

    async def ainvoke(self, payload: dict) -> str:
        if "time_range" in payload:
            self.payloads.append(dict(payload))
            raise self._error
        return await super().ainvoke(payload)


async def _run(llm, tool, logger=None):
    node = create_deep_search_node(
        worker_id="web", tool=tool, pipeline_llm=llm, policy=DeepSearchBudgetPolicy(),
        logger=logger or FakeLogger(), today=TODAY,
    )
    return await node(
        {
            "messages": [HumanMessage(content="현재 한국 기준금리가 몇 %야?")],
            "token_usage": 0,
        }
    )


def _notes(result) -> list[dict]:
    return result["messages"][0].additional_kwargs.get(FRESHNESS_NOTES_KEY, [])


async def test_t6_current_requirement_searches_general_and_recent():
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract(november_29_results()), _extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    tool = FakeTool()
    await _run(llm, tool)
    assert tool.payloads == [
        {"query": QUERY, "max_results": 5},
        {"query": QUERY, "max_results": 5, "time_range": "month"},
    ]


async def test_t6_ordinary_requirement_is_unchanged():
    """SC-5: 일반 요구는 호출·본문·메시지가 기존과 같다."""
    llm = FakeLLM(
        plan=[_plan(False)], extract=[_extract(november_29_results())],
        evaluate=[_verdict(True)],
    )
    tool = FakeTool()
    result = await _run(llm, tool)
    body = result["messages"][0].content
    assert tool.payloads == [{"query": QUERY, "max_results": 5}]
    assert "기준일" not in body
    assert "3.50%" in body
    assert result["messages"][0].additional_kwargs == {}
    assert "current=" not in result[STEP_OUTPUT_SUMMARY_KEY]


async def test_only_current_requirement_gets_recent_twin():
    llm = FakeLLM(
        plan=[_plan(False, True)],
        extract=[_extract([])],
        evaluate=[_verdict(True, False)],
    )
    tool = FakeTool()
    await _run(llm, tool)
    first_round = tool.payloads[:3]
    assert [(p["query"], "time_range" in p) for p in first_round] == [
        (QUERY, False), (f"{QUERY} 2", False), (f"{QUERY} 2", True),
    ]


async def test_t7_worst_case_stays_within_budget():
    next_q = [(f"r{i}", f"새 검색어 {i}") for i in range(1, 6)]
    llm = FakeLLM(
        plan=[_plan(*[True] * 5)], extract=[_extract([])],
        evaluate=[_verdict(*[False] * 5, next_q=next_q)],
    )
    tool = FakeTool()
    await _run(llm, tool)
    assert len(tool.payloads) == 10
    assert llm.total_calls <= 13


async def test_t7_two_round_worst_case_and_truncation_is_logged():
    next_q = [(f"r{i}", f"새 검색어 {i}") for i in range(1, 5)]
    llm = FakeLLM(
        plan=[_plan(*[True] * 4)], extract=[_extract([])],
        evaluate=[_verdict(*[False] * 4, next_q=next_q)],
    )
    tool, logger = FakeTool(), FakeLogger()
    await _run(llm, tool, logger)
    assert len(tool.payloads) == 10
    assert llm.total_calls <= 13
    assert logger.has("warning", "search budget")


@pytest.mark.parametrize("error", [TypeError("time_range"), RuntimeError("down")])
async def test_t8_recent_failure_never_retries_without_period(error):
    """D-09: 기간 조건을 뺀 결과가 최근 결과로 둔갑하지 않는다."""
    llm = FakeLLM(
        plan=[_plan(True)], extract=[_extract(november_29_results())],
        evaluate=[_verdict(True)],
    )
    tool = _RecentFailTool(error)
    result = await _run(llm, tool)
    assert tool.queries == [QUERY]
    assert _notes(result)[0]["confirmed"] is False
    # 2회차 검색이 전부 실패해도 1회차 근거는 남는다
    assert "3.00%" in result["messages"][0].content


async def test_t9_unconfirmed_is_searched_again_even_if_llm_is_satisfied():
    """SC-1: LLM 이 충족·재시도 없음이라 해도 최근 검색을 한 번 더 한다."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[
            _extract(november_29_results()),
            _extract([]),
            _extract([hike_evidence()]),
        ],
        evaluate=[_verdict(True, can_retry=False), _verdict(True)],
    )
    tool = FakeTool()
    result = await _run(llm, tool)
    assert len(tool.payloads) == 3
    assert tool.payloads[2]["query"] == "요구 1 2026년 11월"
    assert tool.payloads[2]["time_range"] == "month"
    assert _notes(result)[0]["value"] == "연 3.25%"


async def test_t9_uses_llm_query_when_offered():
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract(november_29_results()), _extract([])],
        evaluate=[_verdict(False, next_q=[("r1", "금통위 11월 결정")])],
    )
    tool = FakeTool()
    await _run(llm, tool)
    assert tool.payloads[2:] == [
        {"query": "금통위 11월 결정", "max_results": 5, "time_range": "month"},
    ]


async def test_t10_latest_value_only_reaches_the_answer():
    """SC-2: 본문에 옛 값이 없고 기준일 정보가 메시지에 실린다."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract(november_29_results()), _extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    result = await _run(llm, FakeTool())
    body = result["messages"][0].content
    assert "3.25%" in body and HIKE_URL in body
    assert "기준일: 2026-11-26 (최근 1개월 자료로 확인)" in body
    assert not any(old in body for old in ("3.00%", "3.50%", "2.75%", "2.5%"))
    assert _notes(result) == [
        {
            "label": "요구 1",
            "value": "연 3.25%",
            "as_of": "2026-11-26",
            "confirmed": True,
        }
    ]
    summary = result[STEP_OUTPUT_SUMMARY_KEY]
    assert "current=1 as_of=2026-11-26 confirmed=1/1" in summary


async def test_t10_unconfirmed_value_is_marked_in_body():
    """SC-1: 재검색에도 새 자료가 없으면 미확인으로 답변 재료에 남긴다."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract(november_29_results()), _extract([])],
        evaluate=[_verdict(True)],
    )
    result = await _run(llm, FakeTool())
    body = result["messages"][0].content
    assert "기준일: 2026-08-27 (이후 변경 여부 미확인)" in body
    assert _notes(result)[0] | {"label": ""} == {
        "label": "", "value": "3.00%", "as_of": "2026-08-27", "confirmed": False,
    }


async def test_extract_failure_yields_blank_note():
    llm = FakeLLM(
        plan=[_plan(True)], extract=[RuntimeError("down")], evaluate=[_verdict(True)],
    )
    result = await _run(llm, FakeTool())
    assert _notes(result) == [
        {"label": "요구 1", "value": "", "as_of": "", "confirmed": False},
    ]


async def test_total_search_failure_has_no_note():
    llm = FakeLLM(plan=[_plan(True)])
    result = await _run(llm, FakeTool(fail_all=True))
    assert _notes(result) == []


async def test_today_defaults_without_injection():
    """today 미주입(None)이면 UTC 오늘을 쓴다 — 오늘은 채택하고 모레는 전망으로 뺀다."""
    today = datetime.now(UTC).date()
    near = [
        replace(hike_evidence(), as_of=str(today - timedelta(days=1)), value="3.25%"),
        replace(hike_evidence(), as_of=str(today + timedelta(days=2)), value="3.75%"),
    ]
    llm = FakeLLM(
        plan=[_plan(True)], extract=[_extract(near)], evaluate=[_verdict(True)]
    )
    node = create_deep_search_node(
        worker_id="web", tool=FakeTool(), pipeline_llm=llm,
        policy=DeepSearchBudgetPolicy(), logger=FakeLogger(),
    )
    result = await node({"messages": [HumanMessage(content="q")], "token_usage": 0})
    assert _notes(result)[0]["value"] == "3.25%"


async def test_tool_without_time_range_is_not_treated_as_recent():
    """스키마에 없는 인자는 조용히 버려진다 — 최근 검색으로 치지 않는다 (D-09)."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    tool = FakeTool()
    tool.args = {"query": {}, "max_results": {}}
    result = await _run(llm, tool)
    assert all("time_range" not in p for p in tool.payloads)
    assert _notes(result)[0]["confirmed"] is False


# ── module-3: 채택 출처 기록 ────────────────────────────────────


class _AdoptingTool(FakeTool):
    def __init__(self, error: Exception | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.adopted: list[list[str] | None] = []
        self.seen: list[list[str]] = []
        self._adopt_error = error

    async def mark_adopted(self, sources: list[str] | None, seen: list[str]) -> int:
        self.adopted.append(sources)
        self.seen.append(seen)
        if self._adopt_error:
            raise self._adopt_error
        return len(sources or [])


async def test_only_adopted_sources_are_marked():
    """SC-4: 옛 값의 출처는 채택으로 기록하지 않는다."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract(november_29_results()), _extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    tool = _AdoptingTool()
    await _run(llm, tool)
    assert tool.adopted == [[HIKE_URL]]


async def test_ordinary_requirement_marks_every_evidence_source():
    llm = FakeLLM(
        plan=[_plan(False)], extract=[_extract(november_29_results())],
        evaluate=[_verdict(True)],
    )
    tool = _AdoptingTool()
    await _run(llm, tool)
    assert tool.adopted == [[e.source for e in november_29_results()]]


async def test_raw_body_is_recorded_as_unknown():
    """G3: 원문을 넘기면 무엇을 썼는지 모른다 — 뒤 검색이 덮지 않게 남긴다."""
    llm = FakeLLM(
        plan=[_plan(False)], extract=[RuntimeError("down")], evaluate=[_verdict(True)],
    )
    tool = _AdoptingTool()
    await _run(llm, tool)
    assert tool.adopted == [None]


async def test_search_without_evidence_is_recorded_as_unused():
    """G7: 근거를 얻지 못한 검색도 기록해 자료가 답변 근거로 보이지 않게 한다."""
    llm = FakeLLM(
        plan=[_plan(False)], extract=[_extract([])],
        evaluate=[_verdict(False, can_retry=False)],
    )
    tool = _AdoptingTool(default=_TWO_RESULTS)
    await _run(llm, tool)
    assert tool.adopted == [[]]
    assert tool.seen == [["https://old.example/a?x=1&y=2", HIKE_URL]]


async def test_seen_urls_cover_every_round():
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[
            _extract(november_29_results()),
            _extract([]),
            _extract([hike_evidence()]),
        ],
        evaluate=[_verdict(True)],
    )
    tool = _AdoptingTool(responses={QUERY: _TWO_RESULTS}, default=(
        "<result><url>https://second.example/b</url></result>"
    ))
    await _run(llm, tool)
    assert tool.seen == [[
        "https://old.example/a?x=1&y=2", HIKE_URL, "https://second.example/b",
    ]]


async def test_g11_judge_failure_still_searches_for_the_latest():
    """판정 LLM 이 실패해도 최신 미확인이면 한 번 더 찾는다 (FR-05)."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[
            _extract(november_29_results()),
            _extract([]),
            _extract([hike_evidence()]),
        ],
        evaluate=[RuntimeError("timeout")],
    )
    tool = FakeTool()
    result = await _run(llm, tool)
    assert [p.get("time_range") for p in tool.payloads] == [None, "month", "month"]
    assert _notes(result)[0]["value"] == "연 3.25%"
    assert "stop=eval_failed" in result[STEP_OUTPUT_SUMMARY_KEY]


async def test_g11_judge_failure_stops_when_nothing_is_unconfirmed():
    llm = FakeLLM(
        plan=[_plan(False)], extract=[_extract(november_29_results())],
        evaluate=[RuntimeError("timeout")],
    )
    tool = FakeTool()
    result = await _run(llm, tool)
    assert len(tool.payloads) == 1
    assert "stop=eval_failed" in result[STEP_OUTPUT_SUMMARY_KEY]


async def test_ordinary_evidence_ignores_value_fields():
    """일반 요구는 값·기준일이 채워져도 근거 상한이 그대로 적용된다 (SC-5)."""
    many = [replace(e, source=f"https://e.example/{i}") for i, e in enumerate(
        november_29_results() * 2,
    )]
    llm = FakeLLM(
        plan=[_plan(False)], extract=[_extract(many)], evaluate=[_verdict(True)]
    )
    result = await _run(llm, FakeTool())
    assert f"evidence={MAX_EVIDENCE_PER_REQUIREMENT}" in result[STEP_OUTPUT_SUMMARY_KEY]


async def test_mark_failure_does_not_break_answer():
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    logger = FakeLogger()
    result = await _run(llm, _AdoptingTool(error=RuntimeError("db")), logger)
    assert "3.25%" in result["messages"][0].content
    assert logger.has("warning", "adopted")


_TWO_RESULTS = (
    "<search_results>\n  <result>\n    <url>https://old.example/a?x=1&amp;y=2</url>\n"
    "    <content>기준금리 3.00%</content>\n  </result>\n  <result>\n"
    f"    <url>{HIKE_URL}</url>\n    <content>기준금리 3.25%</content>\n  </result>\n"
    "</search_results>"
)


def _named(result_no: int) -> EvidenceOut:
    return EvidenceOut(
        requirement_id="r1",
        content="기준금리 3.25%",
        source="한겨레",
        result_no=result_no,
        confidence=0.9,
        value="3.25%",
        as_of="2026-11-26",
    )


@pytest.mark.parametrize(("result_no", "adopted"), [
    (2, HIKE_URL), (1, "https://old.example/a?x=1&y=2"),
    (0, "한겨레"), (3, "한겨레"), (-1, "한겨레"),
])
async def test_adoption_uses_the_numbered_result(result_no, adopted):
    """실제 실행에서 확인: 출처에 매체명만 적어도 그 글이 실린 검색 결과를 기록한다."""
    llm = FakeLLM(
        plan=[_plan(True)], extract=[EvidenceExtractOut(evidence=[_named(result_no)])],
        evaluate=[_verdict(True)],
    )
    tool = _AdoptingTool(default=_TWO_RESULTS)
    result = await _run(llm, tool)
    assert tool.adopted == [[adopted]]
    assert "출처: 한겨레" in result["messages"][0].content
    assert '<result no="2">' in llm.prompt_text("extract")


async def test_plan_prompt_contrasts_definition_with_current_value():
    """실제 실행에서 확인: 정의 질문이 현재 값 요구로 분류돼 설명 근거가 걸러졌다."""
    llm = FakeLLM(
        plan=[_plan(False)],
        extract=[_extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    await _run(llm, FakeTool())
    prompt = llm.prompt_text("plan")
    assert '"쿠버네티스 Service의 정의와 역할" / current: false' in prompt
    assert '"현재 원/달러 환율" / current: true' in prompt
    assert '"최근 원/달러 환율 추이" / current: false' in prompt


async def test_g14_history_asked_with_current_value_is_kept():
    """실제 실행에서 확인: 현재 값과 추이를 함께 물으면 추이 요구에 이력을 남긴다."""
    history = [replace(e, requirement_id="r2") for e in november_29_results()]
    llm = FakeLLM(
        plan=[_plan(True, False)],
        extract=[_extract([*november_29_results(), hike_evidence(), *history])],
        evaluate=[_verdict(True, True)],
    )
    result = await _run(llm, FakeTool())
    current, trend = result["messages"][0].content.split("요구 2")
    assert "3.25%" in current and "3.00%" not in current
    assert "3.00%" in trend and "2.75%" in trend


async def test_g14_body_says_older_values_were_left_out():
    """수집한 옛 값을 뺀 사실을 남긴다 — 답변이 "자료에 없다"고 쓰지 않게 한다."""
    llm = FakeLLM(
        plan=[_plan(True)],
        extract=[_extract([*november_29_results(), hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    body = (await _run(llm, FakeTool()))["messages"][0].content
    assert "다른 값 5건은 싣지 않음" in body


async def test_g14_nothing_left_out_adds_no_line():
    llm = FakeLLM(
        plan=[_plan(True)], extract=[_extract([hike_evidence()])],
        evaluate=[_verdict(True)],
    )
    body = (await _run(llm, FakeTool()))["messages"][0].content
    assert "싣지 않음" not in body
