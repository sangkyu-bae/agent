"""파이프라인 ROLES 단계 — wizard-role-subagents Design §2.2, §8.3 (P-1~P-6)."""

from typing import Any

from src.application.agent_create_pipeline.use_case import AgentCreatePipelineUseCase
from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RolePlannerResult,
    RoleSplitMode,
)
from src.domain.agent_create_pipeline.stages import PipelineStop, StageStatus
from src.domain.tool_selection.schemas import ToolCandidate

from tests.application.agent_create_pipeline.test_use_case import (
    FakeCandidateReader,
    FakeComposeUC,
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

DISCLOSURES = "mcp:dart:list_disclosures"
FINANCIALS = "mcp:dart:get_financials"
QUOTE = "mcp:kis:get_quote"
INDICATORS = "mcp:kis:compute_indicators"
DOCGEN = "internal:document_generator"
TOOLS = (DISCLOSURES, FINANCIALS, QUOTE, INDICATORS, DOCGEN)
EXPLICIT_REQUEST = "공시·재무 담당, 시세 담당으로 나눠서 보고서를 써줘"


class FakeRolePlanner:
    def __init__(self, result: RolePlannerResult) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    async def plan(self, *, user_request, mode, candidates, request_id):
        self.calls.append(
            {"user_request": user_request, "mode": mode, "candidates": candidates}
        )
        return self.result


class AppendixComposeUC(FakeComposeUC):
    """appendix 를 받는 compose (실제 ComposePromptUseCase 계약)."""

    async def compose(self, *, appendix="", roles=(), **kwargs):
        result = await super().compose(**kwargs)
        self.compose_calls[-1]["appendix"] = appendix
        self.compose_calls[-1]["roles"] = roles
        return result


def _drafts():
    return (
        RoleDraft(
            "공시·재무 담당",
            "공시와 재무를 조사",
            (DISCLOSURES, FINANCIALS),
            "공시 지침",
        ),
        RoleDraft("시세 담당", "주가를 분석", (QUOTE, INDICATORS), "시세 지침"),
    )


def _pipeline(planner=None, compose=None, tools=TOOLS):
    fakes = {
        "planner": planner or FakeRolePlanner(RolePlannerResult(drafts=_drafts())),
        "compose": compose or AppendixComposeUC(_compose_result()),
        "create": FakeCreateUC(_agent_response()),
    }
    use_case = AgentCreatePipelineUseCase(
        intent_use_case=FakeIntentUC(_intent_ok()),
        candidate_reader=FakeCandidateReader(
            tuple(ToolCandidate(tool_id=t, name=t.rsplit(":", 1)[-1]) for t in tools)
        ),
        tool_selector=FakeSelector(_selection(final=tools, selected=tools)),
        compose_use_case=fakes["compose"],
        create_agent_use_case=fakes["create"],
        logger=FakeLogger(),
        role_planner=fakes["planner"],
    )
    return use_case, fakes


async def _run_r2(use_case, user_request=EXPLICIT_REQUEST, tools=TOOLS, **kw):
    return await _drain(
        use_case,
        user_request=user_request,
        tool_ids=tools,
        tools_confirmed=True,
        stop_after=PipelineStop.PROMPT,
        **kw,
    )


def _roles_step(outcome):
    return next(s for s in outcome.steps if s.stage.value == "roles")


async def test_p1_skip_keeps_existing_flow_without_planner_call() -> None:
    use_case, fakes = _pipeline()
    tools = ("internal:internal_document_search",)
    outcome = _outcome(await _run_r2(use_case, "여신 규정 질문에 답해줘", tools))
    assert outcome.status == "prompt_ready"
    assert fakes["planner"].calls == []
    assert _roles_step(outcome).status is StageStatus.SKIPPED
    assert outcome.final_tool_ids == tools
    assert outcome.role_plan is None
    assert "appendix" not in fakes["compose"].compose_calls[0] or (
        fakes["compose"].compose_calls[0]["appendix"] == ""
    )


async def test_p2_explicit_stops_with_roles_proposed() -> None:
    use_case, fakes = _pipeline()
    outcome = _outcome(await _run_r2(use_case))
    assert outcome.status == "roles_proposed"
    assert fakes["compose"].compose_calls == []  # PROMPT 미실행
    assert outcome.role_plan.mode is RoleSplitMode.EXPLICIT
    assert [r.name for r in outcome.role_plan.roles] == ["공시·재무 담당", "시세 담당"]
    assert outcome.role_plan.parent_tool_ids == (DOCGEN,)
    assert outcome.final_tool_ids == TOOLS  # 확정 목록 그대로
    assert fakes["planner"].calls[0]["mode"] is RoleSplitMode.EXPLICIT


async def test_p3_suggested_when_tools_span_sources() -> None:
    use_case, _ = _pipeline()
    outcome = _outcome(await _run_r2(use_case, "삼성전자 투자 보고서를 써줘"))
    assert outcome.status == "roles_proposed"
    assert outcome.role_plan.mode is RoleSplitMode.SUGGESTED


async def test_p4_echo_roles_skip_planner_and_compose_parent_tools() -> None:
    use_case, fakes = _pipeline()
    outcome = _outcome(await _run_r2(use_case, roles_decided=True, roles=_drafts()))
    assert outcome.status == "prompt_ready"
    assert fakes["planner"].calls == []
    call = fakes["compose"].compose_calls[0]
    assert call["tool_ids"] == (DOCGEN,)
    assert call["appendix"].startswith("## 담당 위임")
    assert outcome.final_tool_ids == (DOCGEN,)
    assert [r.name for r in outcome.role_plan.roles] == ["공시·재무 담당", "시세 담당"]


async def test_p4_echo_is_revalidated() -> None:
    use_case, _ = _pipeline()
    tampered = (
        RoleDraft("조사", "", (DISCLOSURES, "mcp:evil:rm"), "지침"),
        RoleDraft("시세", "", (QUOTE, DOCGEN), "지침"),
    )
    outcome = _outcome(await _run_r2(use_case, roles_decided=True, roles=tampered))
    roles = outcome.role_plan.roles
    assert roles[0].tool_ids == (DISCLOSURES,)
    assert roles[1].tool_ids == (QUOTE,)
    assert DOCGEN in outcome.final_tool_ids


async def test_p5_decline_returns_existing_prompt_inputs() -> None:
    use_case, fakes = _pipeline()
    outcome = _outcome(await _run_r2(use_case, roles_decided=True, roles=()))
    assert outcome.status == "prompt_ready"
    assert fakes["planner"].calls == []
    assert fakes["compose"].compose_calls[0]["tool_ids"] == TOOLS
    assert fakes["compose"].compose_calls[0]["appendix"] == ""
    assert outcome.role_plan is None
    assert _roles_step(outcome).status is StageStatus.SKIPPED


async def test_p6_planner_failure_degrades_and_continues() -> None:
    planner = FakeRolePlanner(RolePlannerResult(degraded=True, reason="시간 초과"))
    use_case, _ = _pipeline(planner=planner)
    outcome = _outcome(await _run_r2(use_case))
    assert outcome.status == "prompt_ready"
    assert _roles_step(outcome).status is StageStatus.DEGRADED
    assert outcome.role_plan is None


async def test_single_role_plan_is_discarded() -> None:
    planner = FakeRolePlanner(RolePlannerResult(drafts=_drafts()[:1]))
    use_case, _ = _pipeline(planner=planner)
    outcome = _outcome(await _run_r2(use_case))
    assert outcome.status == "prompt_ready"
    assert _roles_step(outcome).status is StageStatus.SKIPPED


async def test_stop_after_tools_never_reaches_roles() -> None:
    use_case, fakes = _pipeline()
    outcome = _outcome(
        await _drain(
            use_case,
            user_request=EXPLICIT_REQUEST,
            stop_after=PipelineStop.TOOLS,
        )
    )
    assert outcome.status == "tools_proposed"
    assert fakes["planner"].calls == []


async def test_nonstop_run_skips_roles() -> None:
    # 문서생성기는 빼고 돌린다 — 논스톱 문서 유형 가드(builder-doc-type-guard)와 무관하게
    # "논스톱은 ROLES 를 건너뛴다"만 본다. 수집 도구 4개(출처 2)라 위저드였다면 분할 대상.
    use_case, fakes = _pipeline(tools=TOOLS[:-1])
    outcome = _outcome(await _drain(use_case, user_request=EXPLICIT_REQUEST))
    assert outcome.status == "created"
    assert fakes["planner"].calls == []
    assert _roles_step(outcome).status is StageStatus.SKIPPED


async def test_without_planner_explicit_request_degrades() -> None:
    use_case = AgentCreatePipelineUseCase(
        intent_use_case=FakeIntentUC(_intent_ok()),
        candidate_reader=FakeCandidateReader(()),
        tool_selector=FakeSelector(_selection(final=TOOLS, selected=TOOLS)),
        compose_use_case=AppendixComposeUC(_compose_result()),
        create_agent_use_case=FakeCreateUC(_agent_response()),
        logger=FakeLogger(),
    )
    outcome = _outcome(await _run_r2(use_case))
    assert outcome.status == "prompt_ready"
    assert _roles_step(outcome).status is StageStatus.DEGRADED


# sub-agent-handoff-quality §3.4 G-3 — 역할 계획을 프롬프트 생성 입력으로
async def test_g3_role_plan_names_are_passed_as_roles() -> None:
    use_case, fakes = _pipeline()
    await _run_r2(use_case, roles_decided=True, roles=_drafts())
    call = fakes["compose"].compose_calls[0]
    assert [name for name, _ in call["roles"]] == ["공시·재무 담당", "시세 담당"]


async def test_g3_without_split_roles_not_passed() -> None:
    use_case, fakes = _pipeline()
    await _run_r2(use_case, roles_decided=True, roles=())
    calls = fakes["compose"].compose_calls
    assert calls[0]["roles"] == ()

