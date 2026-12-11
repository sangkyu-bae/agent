"""파이프라인 기존 에이전트 하위 추천.

Design Ref: wizard-existing-subagent-recommend §8.2 (L1-1~9).
"""

import asyncio
from typing import Any

from src.application.agent_create_pipeline.use_case import AgentCreatePipelineUseCase
from src.domain.agent_create_pipeline.roles import RolePlannerResult, RoleSplitMode
from src.domain.agent_create_pipeline.stages import PipelineStop, StageStatus
from src.domain.agent_create_pipeline.sub_agent_match import (
    ExistingSubAgentEcho,
    SubAgentCandidateRef,
    SubAgentMatchResult,
    SubAgentPick,
)
from src.domain.tool_selection.schemas import ToolCandidate

from tests.application.agent_create_pipeline.test_use_case import (
    FakeCandidateReader,
    FakeCreateUC,
    FakeIntentUC,
    FakeLogger,
    FakeSelector,
    _agent_response,
    _compose_result,
    _drain,
    _intent_ok,
    _outcome,
    _selection,
)
from tests.application.agent_create_pipeline.test_use_case_roles import (
    EXPLICIT_REQUEST,
    TOOLS,
    AppendixComposeUC,
    FakeRolePlanner,
    _drafts,
)

LOAN = SubAgentCandidateRef("ag-loan", "여신규정 담당", "여신 내규 조항 답변", "owned")
STOCK = SubAgentCandidateRef("ag-stock", "주가 분석", "종목 시세 분석", "public")
OTHER = SubAgentCandidateRef("ag-x", "기타", "기타", "department")


class FakeSubAgentReader:
    def __init__(self, candidates=(LOAN, STOCK, OTHER)) -> None:
        self.candidates = tuple(candidates)
        self.calls: list[str] = []

    async def list_for_user(self, *, user_id, request_id):
        self.calls.append(user_id)
        return self.candidates


class FakeMatcher:
    def __init__(self, result=None, delay=0.0, error=None) -> None:
        self.result = result or SubAgentMatchResult(
            picks=(SubAgentPick("a1", "규정 조항 확인"),)
        )
        self.delay, self.error = delay, error
        self.calls: list[dict[str, Any]] = []

    async def match(self, *, user_request, candidates, request_id):
        self.calls.append({"user_request": user_request, "candidates": candidates})
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.result


class CoveredRolePlanner(FakeRolePlanner):
    async def plan(self, *, user_request, mode, candidates, request_id, covered=()):
        result = await super().plan(
            user_request=user_request, mode=mode,
            candidates=candidates, request_id=request_id,
        )
        self.calls[-1]["covered"] = covered
        return result


def _pipeline(reader=None, matcher=None, planner=None, selector=None):
    fakes = {
        "reader": reader or FakeSubAgentReader(),
        "matcher": matcher or FakeMatcher(),
        "planner": planner
        or CoveredRolePlanner(RolePlannerResult(drafts=_drafts())),
        "compose": AppendixComposeUC(_compose_result()),
        "selector": selector or FakeSelector(_selection(final=TOOLS, selected=TOOLS)),
    }
    use_case = AgentCreatePipelineUseCase(
        intent_use_case=FakeIntentUC(_intent_ok()),
        candidate_reader=FakeCandidateReader(
            tuple(ToolCandidate(tool_id=t, name=t.rsplit(":", 1)[-1]) for t in TOOLS)
        ),
        tool_selector=fakes["selector"],
        compose_use_case=fakes["compose"],
        create_agent_use_case=FakeCreateUC(_agent_response()),
        logger=FakeLogger(),
        role_planner=fakes["planner"],
        sub_agent_reader=fakes["reader"],
        sub_agent_matcher=fakes["matcher"],
    )
    return use_case, fakes


def _tools_step(outcome):
    return next(s for s in outcome.steps if s.stage.value == "tools")


def _roles_step(outcome):
    return next(s for s in outcome.steps if s.stage.value == "roles")


# ── TOOLS: 매칭 ──────────────────────────────────────────────────────────


async def test_l1_tools_proposed_carries_suggestions() -> None:
    use_case, fakes = _pipeline()
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
    assert outcome.status == "tools_proposed"
    [s] = outcome.sub_agent_suggestions
    assert (s.agent_id, s.name, s.task) == (
        "ag-loan", "여신규정 담당", "규정 조항 확인",
    )
    assert fakes["reader"].calls == ["u1"]
    # 후보는 내 것 → 부서 → 전체 순으로 정리돼 넘어간다
    assert [c.agent_id for c in fakes["matcher"].calls[0]["candidates"]] == [
        "ag-loan", "ag-x", "ag-stock",
    ]


async def test_l2_empty_match_is_empty_list_and_tools_ok() -> None:
    use_case, _ = _pipeline(matcher=FakeMatcher(SubAgentMatchResult()))
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
    assert outcome.sub_agent_suggestions == ()
    assert _tools_step(outcome).status is StageStatus.OK


async def test_l3_matcher_failure_keeps_tools_status() -> None:
    for matcher in (
        FakeMatcher(SubAgentMatchResult(degraded=True, reason="x")),
        FakeMatcher(error=RuntimeError("boom")),
    ):
        use_case, _ = _pipeline(matcher=matcher)
        outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
        assert outcome.status == "tools_proposed"
        assert outcome.sub_agent_suggestions == ()
        assert _tools_step(outcome).status is StageStatus.OK


async def test_no_candidates_skips_matcher() -> None:
    use_case, fakes = _pipeline(reader=FakeSubAgentReader(()))
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
    assert outcome.sub_agent_suggestions == ()
    assert fakes["matcher"].calls == []


async def test_matcher_runs_in_parallel_with_selector() -> None:
    class SlowSelector(FakeSelector):
        async def select(self, *args, **kwargs):
            await asyncio.sleep(0.2)
            return await super().select(*args, **kwargs)

    use_case, _ = _pipeline(
        matcher=FakeMatcher(delay=0.2),
        selector=SlowSelector(_selection(final=TOOLS, selected=TOOLS)),
    )
    loop = asyncio.get_running_loop()
    start = loop.time()
    await _drain(use_case, stop_after=PipelineStop.TOOLS)
    assert loop.time() - start < 0.35


async def test_l4_nonstop_never_matches() -> None:
    # 문서생성기 없는 도구 — 논스톱 CREATE 의 문서 유형 검증과 무관하게
    use_case, fakes = _pipeline(selector=FakeSelector(_selection()))
    outcome = _outcome(await _drain(use_case))
    assert outcome.status == "created"
    assert fakes["matcher"].calls == [] and fakes["reader"].calls == []
    assert outcome.sub_agent_suggestions == ()


async def test_l5_confirmed_tools_do_not_rematch() -> None:
    use_case, fakes = _pipeline()
    await _drain(
        use_case, user_request="여신 규정 질문", tool_ids=("internal:a",),
        tools_confirmed=True, stop_after=PipelineStop.TOOLS,
    )
    assert fakes["matcher"].calls == []


# ── 확정 에코 → ROLES·PROMPT ────────────────────────────────────────────


async def _prompt_run(use_case, existing, user_request="여신 규정 질문에 답해줘",
                      tools=("internal:internal_document_search",), **kw):
    return _outcome(await _drain(
        use_case, user_request=user_request, tool_ids=tools,
        tools_confirmed=True, stop_after=PipelineStop.PROMPT,
        existing_sub_agents=tuple(existing), **kw,
    ))


async def test_l6_inaccessible_echo_dropped_and_server_values_used() -> None:
    use_case, fakes = _pipeline()
    outcome = await _prompt_run(use_case, [
        ExistingSubAgentEcho("ag-loan", "조항 확인"),
        ExistingSubAgentEcho("ag-nope", "몰래"),
    ])
    assert outcome.status == "prompt_ready"
    assert [(s.agent_id, s.name, s.task) for s in outcome.existing_sub_agents] == [
        ("ag-loan", "여신규정 담당", "조항 확인"),
    ]
    assert fakes["matcher"].calls == []


async def test_l8_existing_only_appendix_and_roles() -> None:
    use_case, fakes = _pipeline()
    await _prompt_run(use_case, [ExistingSubAgentEcho("ag-loan", "조항 확인")])
    call = fakes["compose"].compose_calls[0]
    assert "- 여신규정 담당: 조항 확인" in call["appendix"]
    assert call["roles"] == (("여신규정 담당", "조항 확인"),)


async def test_no_existing_keeps_compose_call_unchanged() -> None:
    use_case, fakes = _pipeline()
    await _prompt_run(use_case, [])
    assert fakes["compose"].compose_calls[0]["appendix"] == ""


async def test_existing_passed_to_planner_as_covered() -> None:
    use_case, fakes = _pipeline()
    outcome = await _prompt_run(
        use_case, [ExistingSubAgentEcho("ag-loan", "조항 확인")],
        user_request=EXPLICIT_REQUEST, tools=TOOLS,
    )
    assert outcome.status == "roles_proposed"
    assert fakes["planner"].calls[0]["covered"] == (("여신규정 담당", "조항 확인"),)
    assert outcome.role_plan.mode is RoleSplitMode.EXPLICIT
    assert len(outcome.role_plan.roles) == 2
    assert [s.agent_id for s in outcome.existing_sub_agents] == ["ag-loan"]


async def test_l7_two_existing_leave_no_room_for_new_roles() -> None:
    use_case, fakes = _pipeline()
    outcome = await _prompt_run(
        use_case,
        [
            ExistingSubAgentEcho("ag-loan", "조항"),
            ExistingSubAgentEcho("ag-stock", "시세"),
        ],
        user_request=EXPLICIT_REQUEST, tools=TOOLS,
    )
    assert outcome.status == "prompt_ready"
    assert fakes["planner"].calls == []
    assert _roles_step(outcome).status is StageStatus.SKIPPED
    assert "기존 에이전트" in _roles_step(outcome).reason
    appendix = fakes["compose"].compose_calls[0]["appendix"]
    assert "- 여신규정 담당: 조항" in appendix and "- 주가 분석: 시세" in appendix


async def test_confirmed_roles_trimmed_to_budget() -> None:
    use_case, _ = _pipeline()
    draft_cls = _drafts()[0].__class__
    drafts = tuple(
        draft_cls(f"담당{i}", "일", (tool,), "지침")
        for i, tool in enumerate(TOOLS[:3])
    )
    outcome = await _prompt_run(
        use_case, [ExistingSubAgentEcho("ag-loan", "조항")],
        user_request=EXPLICIT_REQUEST, tools=TOOLS,
        roles_decided=True, roles=drafts,
    )
    assert outcome.status == "prompt_ready"
    assert len(outcome.role_plan.roles) == 2
    assert "기존 에이전트 1개" in outcome.role_plan.note
