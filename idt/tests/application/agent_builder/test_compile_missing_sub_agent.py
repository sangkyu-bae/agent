"""삭제된 하위 에이전트가 있는 상위의 조립·실행.

Design Ref: sub-agent-reference-integrity §3.3, §8.1 C1~C5·R3

`_compile_sub_agent` 를 가짜로 바꾸지 않는다. LLM·저장소·도구만
가짜이고 조립과 그래프 실행은 실제다.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder import workflow_compiler as wc
from src.application.agent_builder.supervisor_nodes import build_initial_state
from src.domain.agent_builder.schemas import (
    AgentDefinition,
    SupervisorConfig,
    WorkerDefinition,
)
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm_model.entity import LlmModel

from tests.application.agent_builder.test_identity_subject_wiring import _bare_run_uc

NOTICE = "## 사용할 수 없는 하위 에이전트"
NOW = datetime(2026, 12, 30, tzinfo=UTC)


def _model() -> LlmModel:
    return LlmModel(
        id="model-1", provider="openai", model_name="gpt-4o-mini", display_name="m",
        description=None, api_key_env="OPENAI_API_KEY", max_tokens=1000,
        is_active=True, is_default=True, created_at=NOW, updated_at=NOW,
    )


def _sub(ref: str, worker_id: str) -> WorkerDefinition:
    return WorkerDefinition(
        tool_id=f"sub_agent_{ref}", worker_id=worker_id, description=f"{ref} 담당",
        worker_type="sub_agent", ref_agent_id=ref,
    )


def _tool(worker_id: str) -> WorkerDefinition:
    return WorkerDefinition(
        tool_id="tavily_search", worker_id=worker_id, description="검색",
    )


def _agent(agent_id, name, *workers, status="active") -> AgentDefinition:
    return AgentDefinition(
        id=agent_id, user_id="u1", name=name, description="",
        system_prompt=f"{name} 역할", flow_hint="", workers=list(workers),
        llm_model_id="model-1", status=status, created_at=NOW, updated_at=NOW,
    )


class _ScriptedLlm:
    """supervisor 는 곧바로 종료를 고르고 최종 답변은 '답변'."""

    def with_structured_output(self, schema, **_kw):
        runner = MagicMock()

        async def _invoke(*_a, **_k):
            fields = {"next": "FINISH", "reasoning": "끝"}
            return schema.model_construct(
                **{k: v for k, v in fields.items() if k in schema.model_fields}
            )

        runner.ainvoke = _invoke
        return runner

    def bind_tools(self, *_a, **_k):
        return self

    def with_config(self, *_a, **_k):
        return self

    async def ainvoke(self, *_a, **_k):
        return AIMessage(content="답변")


def _compiler(*agents):
    by_id = {a.id: a for a in agents}
    repo = MagicMock()
    repo.find_by_id = AsyncMock(side_effect=lambda ref, _rid: by_id.get(ref))
    llm_factory = MagicMock(spec=LLMFactoryInterface)
    llm_factory.create.return_value = _ScriptedLlm()
    compiler = wc.WorkflowCompiler(
        tool_factory=MagicMock(), llm_factory=llm_factory, logger=MagicMock(),
        agent_repository=repo,
    )
    return compiler, repo


async def _compile(compiler, agent, **kw):
    """(그래프, supervisor 지침 목록 — 안쪽 그래프부터)."""
    real = wc.create_supervisor_node
    with patch.object(wc, "create_supervisor_node", wraps=real) as spy:
        graph = await compiler.compile(
            agent.to_workflow_definition(), _model(), "rid",
            visited={agent.id}, agent_id=agent.id, **kw,
        )
    prompts = [c.kwargs["supervisor_prompt"] for c in spy.call_args_list]
    workers = [
        [w.worker_id for w in c.kwargs["workers"]] for c in spy.call_args_list
    ]
    return graph, prompts, workers


async def _run(graph, agent):
    state = build_initial_state(
        messages=[HumanMessage(content="질문")], config=SupervisorConfig(),
        available_workers=[w.worker_id for w in agent.workers],
    )
    return await graph.ainvoke(state)


@pytest.fixture(autouse=True)
def _patch_agent():
    with patch.object(wc, "create_agent", return_value=MagicMock()):
        yield


async def test_deleted_sub_agent_is_dropped_and_run_completes():
    # Plan SC-1
    parent = _agent("a", "A", _tool("web"), _sub("b", "wb"))
    compiler, _ = _compiler(_agent("b", "B", status="deleted"))
    sink: list = []
    graph, prompts, workers = await _compile(
        compiler, parent, missing_sink=sink, run_id=None,
    )
    assert "wb" not in graph.get_graph().nodes
    assert workers == [["web"]]
    assert NOTICE in prompts[0] and "제외되었다: B." in prompts[0]
    assert prompts[0].endswith("A 역할")
    assert [(m.ref_agent_id, m.name, m.depth) for m in sink] == [("b", "B", 0)]
    result = await _run(graph, parent)
    assert result["messages"][-1].content == "답변"


async def test_exclusion_is_logged_once_with_reference_ids():
    # Plan FR-07
    parent = _agent("a", "A", _sub("b", "wb"), _sub("c", "wc"))
    compiler, _ = _compiler(
        _agent("b", "B", status="deleted"), _agent("c", "C", status="deleted"),
    )
    await _compile(compiler, parent)
    calls = [
        c for c in compiler._logger.warning.call_args_list
        if "sub agents excluded" in c.args[0]
    ]
    assert len(calls) == 1
    kw = calls[0].kwargs
    assert kw["request_id"] == "rid" and kw["ref_agent_ids"] == ["b", "c"]
    assert "run_id" in kw and kw["depth"] == 0


async def test_nested_deleted_sub_agent_is_reported_at_depth_1():
    # Plan SC-2: A → B → C(삭제)
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, _ = _compiler(
        _agent("b", "B", _tool("web"), _sub("c", "wc")),
        _agent("c", "C", status="deleted"),
    )
    sink: list = []
    graph, prompts, workers = await _compile(compiler, parent, missing_sink=sink)
    assert "wb" in graph.get_graph().nodes
    assert workers == [["web"], ["wb"]]
    assert NOTICE in prompts[0] and NOTICE not in prompts[1]
    assert [(m.name, m.depth) for m in sink] == [("C", 1)]
    assert (await _run(graph, parent))["messages"][-1].content == "답변"


async def test_all_sub_agents_deleted_runs_as_conversation():
    # Plan SC-3
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, _ = _compiler(_agent("b", "B", status="deleted"))
    graph, _, _ = await _compile(compiler, parent)
    assert (await _run(graph, parent))["messages"][-1].content == "답변"


async def test_intact_references_keep_prompt_and_query_count():
    # Plan SC-7: 끊긴 참조가 없으면 지침은 바이트 단위로 같고 하위당 조회는 1회
    parent = _agent("a", "A", _tool("web"), _sub("b", "wb"))
    compiler, repo = _compiler(_agent("b", "B", _tool("web")))
    sink: list = []
    _, prompts, _ = await _compile(compiler, parent, missing_sink=sink)
    assert prompts == ["B 역할", "A 역할"]
    assert sink == []
    assert repo.find_by_id.await_count == 1


async def test_direct_answer_skips_lookup_and_notice():
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, repo = _compiler(_agent("b", "B", status="deleted"))
    sink: list = []
    with patch.object(
        compiler, "_compile_direct", wraps=compiler._compile_direct,
    ) as direct:
        await _compile(compiler, parent, missing_sink=sink, direct_answer=True)
    assert direct.call_args.args[1] == "A 역할"
    repo.find_by_id.assert_not_awaited()
    assert sink == []


async def test_database_error_still_fails_the_run():
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, repo = _compiler()
    repo.find_by_id = AsyncMock(side_effect=RuntimeError("db down"))
    with pytest.raises(RuntimeError, match="db down"):
        await _compile(compiler, parent)


async def test_approval_resume_survives_deleted_sub_agent():
    # Plan SC-3·FR-06: 스냅샷의 available_workers 에 삭제된 하위가 남아 있어도 재개된다
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, _ = _compiler(_agent("b", "B", status="deleted"))
    uc = _bare_run_uc()
    uc._compiler = compiler
    uc._llm_model_repository.find_by_id = AsyncMock(return_value=_model())
    uc._pii_masker = None
    state = build_initial_state(
        messages=[HumanMessage(content="질문")], config=SupervisorConfig(),
        available_workers=["wb"],
    )
    answer = await uc._resume_graph(state, parent, "rid", subject_user_id="u1")
    assert "답변" in answer


async def test_nested_private_agent_of_another_owner_is_not_named():
    # 설계 §7: 내 A → 남의 공개 B → B 소유자의 비공개 C(삭제)
    nested = _agent("c", "비밀봇", status="deleted")
    nested.user_id = "other"
    parent = _agent("a", "A", _sub("b", "wb"))
    agents = (_agent("b", "B", _tool("web"), _sub("c", "sub_agent_비밀봇_0")), nested)
    for viewer, hidden in (("u1", True), ("other", False)):
        compiler, _ = _compiler(*agents)
        sink: list = []
        _, prompts, _ = await _compile(
            compiler, parent, missing_sink=sink, subject_user_id=viewer,
        )
        assert [m.hidden for m in sink] == [hidden]
        assert ("비밀봇" in prompts[0]) is not hidden


async def test_approval_resume_logs_original_run_id():
    # Plan FR-07: 재개는 새 추적 기록을 만들지 않으므로 원래 실행 ID 로 남긴다
    parent = _agent("a", "A", _sub("b", "wb"))
    compiler, _ = _compiler(_agent("b", "B", status="deleted"))
    uc = _bare_run_uc()
    uc._compiler = compiler
    uc._llm_model_repository.find_by_id = AsyncMock(return_value=_model())
    uc._pii_masker = None
    state = build_initial_state(
        messages=[HumanMessage(content="질문")], config=SupervisorConfig(),
        available_workers=["wb"],
    )
    await uc._resume_graph(
        state, parent, "rid", subject_user_id="u1", origin_run_id="run-1",
    )
    kw = next(
        c.kwargs for c in uc._logger.warning.call_args_list
        if "sub agents excluded" in c.args[0]
    )
    assert (kw["run_id"], kw["request_id"]) == ("run-1", "rid")
    assert kw["ref_agent_ids"] == ["b"]
