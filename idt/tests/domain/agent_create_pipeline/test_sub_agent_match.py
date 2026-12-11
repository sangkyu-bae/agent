"""기존 에이전트 하위 추천 규칙 — wizard-existing-subagent-recommend Design §3.2."""

from src.domain.agent_create_pipeline.stages import PipelineStop
from src.domain.agent_create_pipeline.sub_agent_match import (
    ExistingSubAgentEcho,
    SubAgentCandidateRef,
    SubAgentMatchPolicy,
    SubAgentMatchResult,
    SubAgentPick,
    SubAgentSuggestion,
)

P = SubAgentMatchPolicy


def _cand(agent_id: str, source: str = "owned", name: str | None = None,
          description: str = "설명") -> SubAgentCandidateRef:
    return SubAgentCandidateRef(
        agent_id=agent_id, name=name or f"{agent_id} 담당",
        description=description, source_type=source,
    )


class TestShouldMatch:
    def test_first_tools_call_in_wizard(self):
        assert P.should_match(PipelineStop.TOOLS, tools_confirmed=False)

    def test_confirmed_tools_does_not_rematch(self):
        assert not P.should_match(PipelineStop.TOOLS, tools_confirmed=True)

    def test_prompt_stop_does_not_match(self):
        assert not P.should_match(PipelineStop.PROMPT, tools_confirmed=False)

    def test_nonstop_does_not_match(self):
        assert not P.should_match(None, tools_confirmed=False)


class TestPrepareCandidates:
    def test_orders_owned_department_public_keeping_input_order(self):
        cands = [_cand("p1", "public"), _cand("o1"), _cand("d1", "department"),
                 _cand("o2")]
        ids = [c.agent_id for c in P.prepare_candidates(cands)]
        assert ids == ["o1", "o2", "d1", "p1"]

    def test_excludes_ids_and_duplicates(self):
        cands = [_cand("a"), _cand("a"), _cand("self"), _cand("b")]
        ids = [c.agent_id for c in P.prepare_candidates(cands, frozenset({"self"}))]
        assert ids == ["a", "b"]

    def test_caps_candidate_count(self):
        cands = [_cand(f"x{i}") for i in range(P.MAX_PROMPT_CANDIDATES + 5)]
        assert len(P.prepare_candidates(cands)) == P.MAX_PROMPT_CANDIDATES

    def test_unknown_source_sorted_last(self):
        cands = [_cand("u", "weird"), _cand("p", "public")]
        assert [c.agent_id for c in P.prepare_candidates(cands)] == ["p", "u"]


class TestAliasBook:
    def test_numbers_from_a1(self):
        book = P.alias_book([_cand("x"), _cand("y")])
        assert [alias for alias, _ in book] == ["a1", "a2"]
        assert book[1][1].agent_id == "y"


class TestResolve:
    def _book(self):
        return P.alias_book([_cand("x"), _cand("y"), _cand("z"), _cand("w")])

    def test_maps_alias_to_suggestion(self):
        result = SubAgentMatchResult(picks=(SubAgentPick("a2", " 규정 확인 "),))
        out = P.resolve(result, self._book())
        assert out == (SubAgentSuggestion(
            agent_id="y", name="y 담당", description="설명",
            source_type="owned", task="규정 확인",
        ),)

    def test_alias_case_and_space_tolerated(self):
        result = SubAgentMatchResult(picks=(SubAgentPick(" A1 ", "일"),))
        assert P.resolve(result, self._book())[0].agent_id == "x"

    def test_drops_unknown_duplicate_and_blank_task(self):
        result = SubAgentMatchResult(picks=(
            SubAgentPick("a9", "없는 번호"),
            SubAgentPick("a1", "일"),
            SubAgentPick("a1", "중복"),
            SubAgentPick("a2", "  "),
        ))
        assert [s.agent_id for s in P.resolve(result, self._book())] == ["x"]

    def test_caps_three_and_clamps_task(self):
        result = SubAgentMatchResult(picks=tuple(
            SubAgentPick(f"a{i}", "가" * 300) for i in range(1, 5)
        ))
        out = P.resolve(result, self._book())
        assert len(out) == P.MAX_SUGGESTIONS
        assert len(out[0].task) == P.MAX_TASK_CHARS

    def test_degraded_result_is_empty(self):
        result = SubAgentMatchResult(degraded=True, reason="x")
        assert P.resolve(result, self._book()) == ()


class TestConfirmEcho:
    def test_keeps_accessible_with_server_values(self):
        accessible = [_cand("x", "public", name="서버 이름", description="서버 설명")]
        echo = [ExistingSubAgentEcho(agent_id="x", task="맡길 일")]
        out = P.confirm_echo(echo, accessible)
        assert out == (SubAgentSuggestion(
            agent_id="x", name="서버 이름", description="서버 설명",
            source_type="public", task="맡길 일",
        ),)

    def test_drops_inaccessible_and_duplicates(self):
        echo = [ExistingSubAgentEcho("x", "일"), ExistingSubAgentEcho("nope", "일"),
                ExistingSubAgentEcho("x", "또")]
        out = P.confirm_echo(echo, [_cand("x")])
        assert [s.agent_id for s in out] == ["x"]

    def test_blank_task_falls_back_to_description(self):
        out = P.confirm_echo([ExistingSubAgentEcho("x", " ")],
                             [_cand("x", description="규정 조항 확인")])
        assert out[0].task == "규정 조항 확인"

    def test_caps_three(self):
        cands = [_cand(f"x{i}") for i in range(5)]
        echo = [ExistingSubAgentEcho(f"x{i}", "일") for i in range(5)]
        assert len(P.confirm_echo(echo, cands)) == P.MAX_SUGGESTIONS


class TestRoleBudget:
    def test_subtracts_existing(self):
        assert P.role_budget(0) == 3
        assert P.role_budget(1) == 2
        assert P.role_budget(3) == 0

    def test_never_negative(self):
        assert P.role_budget(5) == 0
