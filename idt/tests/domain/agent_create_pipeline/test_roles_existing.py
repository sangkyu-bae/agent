"""역할 분담 + 기존 에이전트.

Design Ref: wizard-existing-subagent-recommend §3.2, Plan FR-07·09.
"""

from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RoleSplitMode,
    RoleSplitPolicy,
)

A = "mcp:dart:a"
B = "mcp:kis:b"
C = "mcp:news:c"


def _draft(name, tools, description="설명"):
    return RoleDraft(name=name, description=description,
                     tool_ids=tuple(tools), instruction="지침")


def _validate(drafts, max_roles):
    return RoleSplitPolicy.validate(
        RoleSplitMode.EXPLICIT, drafts, (A, B, C), max_roles=max_roles
    )


class TestMaxRoles:
    def test_default_keeps_three(self):
        drafts = [_draft("a", [A]), _draft("b", [B]), _draft("c", [C])]
        plan = RoleSplitPolicy.validate(RoleSplitMode.EXPLICIT, drafts, (A, B, C))
        assert len(plan.roles) == 3 and plan.note == ""

    def test_reduced_budget_trims_with_existing_note(self):
        drafts = [_draft("a", [A]), _draft("b", [B]), _draft("c", [C])]
        plan = _validate(drafts, max_roles=2)
        assert [r.name for r in plan.roles] == ["a", "b"]
        assert "기존 에이전트 1개" in plan.note and "3" in plan.note
        assert C in plan.parent_tool_ids

    def test_budget_below_two_discards_plan(self):
        drafts = [_draft("a", [A]), _draft("b", [B])]
        assert _validate(drafts, max_roles=1) is None
        assert _validate(drafts, max_roles=0) is None


class TestAppendixWithExisting:
    def _plan(self):
        return RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("공시 담당", [A], "공시 조사"), _draft("시세 담당", [B], "주가")],
            (A, B),
        )

    def test_plan_only_unchanged(self):
        plan = self._plan()
        assert RoleSplitPolicy.render_parent_appendix(plan) == "\n".join([
            "## 담당 위임", "- 공시 담당: 공시 조사", "- 시세 담당: 주가",
            RoleSplitPolicy.APPENDIX_FOOTER,
        ])

    def test_existing_listed_after_new_roles(self):
        text = RoleSplitPolicy.render_parent_appendix(
            self._plan(), existing=(("여신규정 담당", "규정 조항 확인"),)
        )
        lines = text.split("\n")
        assert lines[3] == "- 여신규정 담당: 규정 조항 확인"
        assert lines[-1] == RoleSplitPolicy.APPENDIX_FOOTER

    def test_existing_without_plan(self):
        text = RoleSplitPolicy.render_parent_appendix(
            None, existing=(("여신규정 담당", "규정 조항 확인"),)
        )
        assert text.startswith("## 담당 위임\n- 여신규정 담당: 규정 조항 확인")

    def test_nothing_renders_empty(self):
        assert RoleSplitPolicy.render_parent_appendix(None) == ""
