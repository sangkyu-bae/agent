"""결과물·변환 도구 부모 고정 + 직접 사용 도구 — wizard-tool-dependencies §3.1 (T-15, T-16)."""
from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RoleSplitMode,
    RoleSplitPolicy,
)

SEND = "mcp:mail:send_report"  # 카탈로그 category=action
QUOTE = "mcp:kis:get_quote"
FIN = "mcp:dart:get_financials"
NEWS = "mcp:news:search_news"
DOC = "internal:document_generator"


def _draft(name: str, *tools: str) -> RoleDraft:
    return RoleDraft(name=name, description="d", tool_ids=tools, instruction="i")


class TestParentOnly:
    def test_t15_action_tool_never_assigned_to_role(self):
        # Plan SC-6
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("시세 담당", QUOTE, SEND), _draft("재무 담당", FIN)],
            [QUOTE, FIN, SEND, DOC],
            parent_only=frozenset({SEND}),
        )
        assert plan is not None
        assert all(SEND not in r.tool_ids for r in plan.roles)
        assert SEND in plan.parent_tool_ids and DOC in plan.parent_tool_ids

    def test_parent_only_excluded_from_assignable_and_decide(self):
        assert RoleSplitPolicy.assignable_tools(
            [QUOTE, SEND], parent_only=frozenset({SEND})) == (QUOTE,)
        # SEND 를 빼면 서로 다른 출처 2개뿐 → 제안 기준(도구 3개) 미달
        assert RoleSplitPolicy.decide(
            "보고서", [QUOTE, FIN, SEND], parent_only=frozenset({SEND})
        ) is RoleSplitMode.SKIP

    def test_default_keeps_previous_behavior(self):
        assert RoleSplitPolicy.assignable_tools([QUOTE, SEND]) == (QUOTE, SEND)


class TestDirectTools:
    def test_t16_unassigned_collect_tools_are_direct(self):
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("시세 담당", QUOTE), _draft("재무 담당", FIN)],
            [QUOTE, FIN, NEWS, SEND, DOC],
            parent_only=frozenset({SEND}),
        )
        assert plan is not None
        assert plan.direct_tool_ids == (NEWS,)
        assert set(plan.parent_tool_ids) == {NEWS, SEND, DOC}

    def test_no_direct_when_all_assigned(self):
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("시세 담당", QUOTE), _draft("재무 담당", FIN)],
            [QUOTE, FIN, DOC],
        )
        assert plan is not None
        assert plan.direct_tool_ids == ()
