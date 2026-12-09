"""ROLES 단계 — 카탈로그 action 도구 부모 고정 (wizard-tool-dependencies §3.1, SC-6)."""
from src.application.agent_create_pipeline.use_case import AgentCreatePipelineUseCase
from src.domain.agent_create_pipeline.roles import RoleDraft, RolePlannerResult
from src.domain.tool_selection.schemas import ToolCandidate

from tests.application.agent_create_pipeline.test_use_case import (
    FakeCandidateReader,
    FakeCreateUC,
    FakeIntentUC,
    FakeLogger,
    FakeSelector,
    _agent_response,
    _compose_result,
    _intent_ok,
    _outcome,
    _selection,
)
from tests.application.agent_create_pipeline.test_use_case_roles import (
    DISCLOSURES,
    DOCGEN,
    EXPLICIT_REQUEST,
    FINANCIALS,
    QUOTE,
    AppendixComposeUC,
    FakeRolePlanner,
    _run_r2,
)

SEND = "mcp:mail:send_report"
NEWS = "mcp:news:search_news"
TOOLS = (DISCLOSURES, FINANCIALS, QUOTE, NEWS, SEND, DOCGEN)


def _pipeline(drafts):
    planner = FakeRolePlanner(RolePlannerResult(drafts=drafts))
    candidates = tuple(
        ToolCandidate(
            tool_id=t,
            name=t.rsplit(":", 1)[-1],
            category="action" if t == SEND else None,
        )
        for t in TOOLS
    )
    use_case = AgentCreatePipelineUseCase(
        intent_use_case=FakeIntentUC(_intent_ok()),
        candidate_reader=FakeCandidateReader(candidates),
        tool_selector=FakeSelector(_selection(final=TOOLS, selected=TOOLS)),
        compose_use_case=AppendixComposeUC(_compose_result()),
        create_agent_use_case=FakeCreateUC(_agent_response()),
        logger=FakeLogger(),
        role_planner=planner,
    )
    return use_case, planner


async def test_action_tool_kept_on_parent_and_hidden_from_planner():
    drafts = (
        RoleDraft("공시·재무 담당", "d", (DISCLOSURES, FINANCIALS, SEND), "i"),
        RoleDraft("시세 담당", "d", (QUOTE,), "i"),
    )
    use_case, planner = _pipeline(drafts)
    outcome = _outcome(await _run_r2(use_case, EXPLICIT_REQUEST, TOOLS))
    plan = outcome.role_plan
    assert outcome.status == "roles_proposed"
    assert all(SEND not in r.tool_ids for r in plan.roles)
    assert SEND in plan.parent_tool_ids
    assert plan.direct_tool_ids == (NEWS,)
    offered = {c.tool_id for c in planner.calls[0]["candidates"]}
    assert SEND not in offered and DOCGEN not in offered


async def test_echo_revalidation_also_keeps_action_on_parent():
    use_case, planner = _pipeline(())
    echo = (
        RoleDraft("공시·재무 담당", "d", (DISCLOSURES, SEND), "i"),
        RoleDraft("시세 담당", "d", (QUOTE,), "i"),
    )
    outcome = _outcome(await _run_r2(
        use_case, EXPLICIT_REQUEST, TOOLS, roles_decided=True, roles=echo))
    assert planner.calls == []
    assert SEND in outcome.role_plan.parent_tool_ids
    assert all(SEND not in r.tool_ids for r in outcome.role_plan.roles)
