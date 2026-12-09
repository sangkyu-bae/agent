"""composer·planner 번호 별칭 — wizard-tool-dependencies Design §2.2 (T-5, T-6)."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from src.application.agent_composer.composer import (
    AgentComposer,
    _CapabilityOutput,
    _ComposeOutput,
    _WorkerOutput,
)
from src.application.agent_composer.planner import (
    AgentPlanner,
    _PlanOutput,
    _ToolHintOutput,
)
from src.application.agent_composer.schemas import ComposeCurrentConfig
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver
from src.domain.agent_composer.schemas import (
    BuildPlan,
    CandidateTool,
    ToolDirectionHint,
)

KIS = "de681d81-kis"
DART = "dab84266-dart"


def _candidates() -> list[CandidateTool]:
    return [
        CandidateTool(tool_id="document_generator", name="문서 생성",
                      description="보고서 문서 생성", source="internal"),
        CandidateTool(tool_id=f"mcp:{KIS}:get_quote", name="get_quote",
                      description="현재가", source="mcp", mcp_server_id=KIS),
        CandidateTool(tool_id=f"mcp:{DART}:get_financials", name="get_financials",
                      description="재무제표", source="mcp", mcp_server_id=DART),
    ]


def _llm(output):
    llm = MagicMock()
    llm.with_structured_output = MagicMock(return_value=llm)
    llm.ainvoke = AsyncMock(return_value=output)
    return llm


def _composer(output):
    llm = _llm(output)
    logger = MagicMock()
    composer = AgentComposer(
        llm_resolver=UtilityLLMResolver.fixed(llm, logger, "composer"),
        logger=logger,
    )
    return composer, llm, logger


def _output(worker_ids: list[str], matched: list[str]) -> _ComposeOutput:
    return _ComposeOutput(
        capabilities=[_CapabilityOutput(capability="c", matched_tool_ids=matched,
                                        reason="r")],
        workers=[
            _WorkerOutput(tool_id=t, worker_id=f"w{i}", description="d",
                          sort_order=i)
            for i, t in enumerate(worker_ids)
        ],
        flow_hint="f", system_prompt="p", agent_name="n",
    )


def _system(llm) -> str:
    return next(
        m for m in llm.ainvoke.call_args[0][0] if m["role"] == "system"
    )["content"]


class TestComposerAliases:
    @pytest.mark.asyncio
    async def test_t5_prompt_shows_alias_not_uuid(self):
        composer, llm, _ = _composer(_output([], []))
        await composer.compose("보고서", _candidates(), "r")
        system = _system(llm)
        assert KIS not in system and DART not in system
        assert "[t1] 문서 생성 — 보고서 문서 생성" in system
        assert "[t2] get_financials — 재무제표" in system

    @pytest.mark.asyncio
    async def test_t6_alias_output_resolved_to_real_ids(self):
        composer, _, _ = _composer(_output(["t1", "T2"], ["t1", "t2"]))
        out = await composer.compose("보고서", _candidates(), "r")
        assert [w.tool_id for w in out.workers] == [
            "document_generator", f"mcp:{DART}:get_financials"]
        assert out.capabilities[0].matched_tool_ids == [
            "document_generator", f"mcp:{DART}:get_financials"]

    @pytest.mark.asyncio
    async def test_t6_wrong_server_uuid_fixed_and_logged(self):
        wrong = f"mcp:{KIS}:get_financials"
        composer, _, logger = _composer(_output([wrong], [wrong]))
        out = await composer.compose("보고서", _candidates(), "r")
        assert out.workers[0].tool_id == f"mcp:{DART}:get_financials"
        assert any(
            c.args[0] == "Tool id name-fixed" for c in logger.warning.call_args_list
        )

    @pytest.mark.asyncio
    async def test_current_config_and_plan_hints_use_alias(self):
        composer, llm, _ = _composer(_output([], []))
        await composer.compose(
            "프롬프트만",
            _candidates(),
            "r",
            current_config=ComposeCurrentConfig(
                tool_ids=["internal:document_generator", f"mcp:{KIS}:get_quote",
                          "mcp:gone:old_tool"],
            ),
            plan=BuildPlan(
                requirement_summary="s",
                tool_hints=[ToolDirectionHint(
                    capability="재무",
                    suggested_tool_ids=[f"mcp:{DART}:get_financials"])],
                plan_summary="p",
                confidence=0.9,
            ),
        )
        system = _system(llm)
        tools_line = next(
            line for line in system.splitlines() if line.startswith("- 사용 중 도구:")
        )
        assert "[t1] 문서 생성" in tools_line and "[t3] get_quote" in tools_line
        assert "mcp:gone:old_tool" in tools_line  # 후보 밖은 원래 표기
        assert "재무: [t2] get_financials" in system
        assert DART not in system


class TestPlannerAliases:
    @pytest.mark.asyncio
    async def test_hints_alias_resolved(self):
        output = _PlanOutput(
            requirement_summary="s",
            tool_hints=[_ToolHintOutput(capability="재무",
                                        suggested_tool_ids=["t2", "nope"])],
            plan_summary="p",
            confidence=0.9,
        )
        llm = _llm(output)
        logger = MagicMock()
        planner = AgentPlanner(
            llm_resolver=UtilityLLMResolver.fixed(llm, logger, "planner"),
            logger=logger,
        )
        result = await planner.plan("보고서", _candidates(), "r")
        assert result.plan.tool_hints[0].suggested_tool_ids == [
            f"mcp:{DART}:get_financials", "nope"]
        assert DART not in _system(llm)


class TestComposerAliasText:
    @pytest.mark.asyncio
    async def test_alias_in_free_text_becomes_tool_name(self):
        # module-5 실측 결함: 번호가 자유 문장에 남는다
        out = _output([f"mcp:{KIS}:get_quote"], [])
        out.system_prompt = "현재가는 t3 로 조회한다"
        out.flow_hint = "[t3] get_quote → t1"
        out.workers[0].description = "t3 담당"
        composer, _, _ = _composer(out)
        result = await composer.compose("보고서", _candidates(), "r")
        assert result.system_prompt == "현재가는 get_quote 로 조회한다"
        assert result.flow_hint == "get_quote → 문서 생성"
        assert result.workers[0].description == "get_quote 담당"
        assert result.workers[0].tool_id == f"mcp:{KIS}:get_quote"


class TestPlannerAliasText:
    @pytest.mark.asyncio
    async def test_alias_in_plan_text_becomes_tool_name(self):
        # Check M-5: plan_summary 는 사용자에게 그대로 보인다
        output = _PlanOutput(
            requirement_summary="t2 로 재무를 본다",
            tool_hints=[_ToolHintOutput(capability="재무", suggested_tool_ids=["t2"],
                                        note="[t2] 우선")],
            plan_summary="재무는 t2, 보고서는 t1 로 만든다",
            confidence=0.9,
        )
        logger = MagicMock()
        planner = AgentPlanner(
            llm_resolver=UtilityLLMResolver.fixed(_llm(output), logger, "planner"),
            logger=logger,
        )
        result = await planner.plan("보고서", _candidates(), "r")
        assert result.plan.plan_summary == (
            "재무는 get_financials, 보고서는 문서 생성 로 만든다")
        assert result.plan.requirement_summary == "get_financials 로 재무를 본다"
        assert result.plan.tool_hints[0].suggested_tool_ids == [
            f"mcp:{DART}:get_financials"]
