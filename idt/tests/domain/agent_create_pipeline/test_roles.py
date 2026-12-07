"""RoleSplitPolicy — 위저드 역할 분담 판단·검증 규칙.

Design Ref: wizard-role-subagents §3.2 (D1~D10), §8.2 (R-1~R-12).
도구 id 는 파이프라인 카탈로그 표기(`internal:…`, `mcp:{server}:{tool}`).
"""

import pytest
from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RoleSplitMode,
    RoleSplitPolicy,
)

DART = "mcp:dart-server:"
KIS = "mcp:kis-server:"
FIND_CORP = DART + "find_corp"
DISCLOSURES = DART + "list_disclosures"
FINANCIALS = DART + "get_financials"
QUOTE = KIS + "get_quote"
INDICATORS = KIS + "compute_indicators"
DOCGEN = "internal:document_generator"
EXCEL = "internal:excel_export"


def _draft(name, tools, instruction="지침", description="설명"):
    return RoleDraft(
        name=name,
        description=description,
        tool_ids=tuple(tools),
        instruction=instruction,
    )


class TestDecide:
    @pytest.mark.parametrize(
        "text",
        [
            "일을 세 담당으로 나눠줘",  # R-1
            "역할을 분담해서 처리해",  # R-2
            "서브에이전트로 나눠서 맡겨줘",  # R-2
            "공시 담당과 시세 담당에게 맡겨줘",
        ],
    )
    def test_explicit(self, text):
        assert RoleSplitPolicy.decide(text, [DOCGEN]) is RoleSplitMode.EXPLICIT

    def test_r3_mention_without_split_verb_is_not_explicit(self):
        mode = RoleSplitPolicy.decide("담당자에게 메일을 보내는 에이전트", [DOCGEN])
        assert mode is RoleSplitMode.SKIP

    def test_r4_many_tools_from_two_sources_suggests(self):
        tools = [DISCLOSURES, QUOTE, INDICATORS, DOCGEN]
        mode = RoleSplitPolicy.decide("삼성전자 보고서를 써줘", tools)
        assert mode is RoleSplitMode.SUGGESTED

    def test_r5_output_tools_do_not_count(self):
        tools = ["internal:tavily_search", "internal:data_analysis", EXCEL]
        assert RoleSplitPolicy.decide("금리 엑셀", tools) is RoleSplitMode.SKIP

    def test_r6_single_source_is_skipped(self):
        tools = [f"mcp:inquiry:{n}" for n in ("a", "b", "c", "d")]
        assert RoleSplitPolicy.decide("문의 답변", tools) is RoleSplitMode.SKIP


class TestValidate:
    CONFIRMED = (FIND_CORP, DISCLOSURES, FINANCIALS, QUOTE, INDICATORS, DOCGEN)

    def _plan(self, drafts, mode=RoleSplitMode.EXPLICIT):
        return RoleSplitPolicy.validate(mode, drafts, self.CONFIRMED)

    def test_two_roles_and_parent_tools(self):
        plan = self._plan(
            [
                _draft("공시·재무 담당", [FIND_CORP, DISCLOSURES, FINANCIALS]),
                _draft("시세 담당", [QUOTE, INDICATORS]),
            ]
        )
        assert [r.name for r in plan.roles] == ["공시·재무 담당", "시세 담당"]
        assert plan.parent_tool_ids == (DOCGEN,)
        assert plan.mode is RoleSplitMode.EXPLICIT

    def test_r7_output_tool_stays_with_parent(self):
        plan = self._plan(
            [
                _draft("조사", [DISCLOSURES, DOCGEN]),
                _draft("시세", [QUOTE]),
            ]
        )
        assert DOCGEN not in plan.roles[0].tool_ids
        assert DOCGEN in plan.parent_tool_ids

    def test_r8_unknown_and_duplicate_tools_removed(self):
        plan = self._plan(
            [
                _draft("조사", [DISCLOSURES, "mcp:x:unknown"]),
                _draft("시세", [DISCLOSURES, QUOTE]),
            ]
        )
        assert plan.roles[0].tool_ids == (DISCLOSURES,)
        assert plan.roles[1].tool_ids == (QUOTE,)

    def test_roles_without_tools_or_instruction_dropped(self):
        plan = self._plan(
            [
                _draft("빈 도구", []),
                _draft("빈 지침", [FIND_CORP], instruction="  "),
                _draft("조사", [DISCLOSURES]),
                _draft("시세", [QUOTE]),
            ]
        )
        assert [r.name for r in plan.roles] == ["조사", "시세"]

    def test_r9_more_than_three_roles_merged_with_note(self):
        plan = self._plan(
            [
                _draft("a", [FIND_CORP]),
                _draft("b", [DISCLOSURES]),
                _draft("c", [FINANCIALS]),
                _draft("d", [QUOTE]),
            ]
        )
        assert len(plan.roles) == 3
        assert "4" in plan.note and "3" in plan.note
        # 넘친 담당의 도구는 부모로 돌아간다(사라지지 않는다)
        assert QUOTE in plan.parent_tool_ids

    def test_r10_one_role_left_discards_plan(self):
        assert self._plan([_draft("조사", [DISCLOSURES])]) is None
        assert self._plan([]) is None

    def test_r11_parent_tools_keep_confirmed_order(self):
        plan = self._plan(
            [
                _draft("조사", [FINANCIALS]),
                _draft("시세", [INDICATORS]),
            ]
        )
        assert plan.parent_tool_ids == (FIND_CORP, DISCLOSURES, QUOTE, DOCGEN)

    def test_lengths_clamped(self):
        plan = self._plan(
            [
                _draft(
                    "가" * 60,
                    [FIND_CORP],
                    instruction="i" * 5000,
                    description="d" * 600,
                ),
                _draft("시세", [QUOTE]),
            ]
        )
        role = plan.roles[0]
        assert len(role.name) == RoleSplitPolicy.MAX_NAME_CHARS
        assert len(role.instruction) == RoleSplitPolicy.MAX_INSTRUCTION_CHARS
        assert len(role.description) == RoleSplitPolicy.MAX_DESCRIPTION_CHARS


class TestRender:
    def test_r12_child_name_and_clamp(self):
        assert RoleSplitPolicy.child_name("투자 보고서", "시세 담당") == (
            "투자 보고서 · 시세 담당"
        )
        assert len(RoleSplitPolicy.child_name("가" * 200, "시세")) == 200

    def test_r12_parent_appendix_is_deterministic(self):
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [
                _draft(
                    "공시·재무 담당", [DISCLOSURES], description="공시와 재무를 조사"
                ),
                _draft("시세 담당", [QUOTE], description="주가를 분석"),
            ],
            (DISCLOSURES, QUOTE, DOCGEN),
        )
        text = RoleSplitPolicy.render_parent_appendix(plan)
        assert text.startswith("## 담당 위임\n")
        assert "- 공시·재무 담당: 공시와 재무를 조사" in text
        assert "- 시세 담당: 주가를 분석" in text
        assert text == RoleSplitPolicy.render_parent_appendix(plan)

    def test_assignable_tools_excludes_output_and_wiki(self):
        tools = (DISCLOSURES, DOCGEN, "internal:wiki_read", QUOTE)
        assert RoleSplitPolicy.assignable_tools(tools) == (DISCLOSURES, QUOTE)


class TestAct1:
    """Check G-1·G-6 (wizard-role-subagents analysis v0.1)."""

    def test_g1_document_search_stays_with_parent(self):
        # 위저드 KB 설정(tool_configs)은 부모에만 붙는다 — 검색 도구를 하위에 주면
        # 하위가 KB 없는 검색 도구로 저장된다.
        rag = "internal:internal_document_search"
        assert RoleSplitPolicy.is_parent_only(rag)
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("규정", [rag, FIND_CORP]), _draft("시세", [QUOTE])],
            [rag, FIND_CORP, QUOTE, DOCGEN],
        )
        assert plan is not None
        assert all(rag not in r.tool_ids for r in plan.roles)
        assert rag in plan.parent_tool_ids

    def test_g6_tools_per_role_clamped_to_ten_rest_to_parent(self):
        many = [f"{DART}t{i}" for i in range(12)]
        plan = RoleSplitPolicy.validate(
            RoleSplitMode.EXPLICIT,
            [_draft("공시", many), _draft("시세", [QUOTE])],
            [*many, QUOTE, DOCGEN],
        )
        assert plan is not None
        assert plan.roles[0].tool_ids == tuple(many[:10])
        assert many[10] in plan.parent_tool_ids and many[11] in plan.parent_tool_ids
