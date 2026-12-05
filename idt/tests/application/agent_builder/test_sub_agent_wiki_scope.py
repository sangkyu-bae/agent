"""하위 에이전트 위키 범위 — subagent-wiki-scope Design §4 / §8.1 T-7~T-11.

- 하위 에이전트 컴파일 시 그 에이전트 id로 위키 목차를 주입한다(wiki_read 보유 시).
- 하위 그래프 실행 구간에서만 위키 조회 기준 에이전트가 하위 에이전트가 되고,
  끝나거나 예외가 나면 부모로 돌아간다. RunContext.agent_id는 그대로다.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_run.context import (
    RunContext,
    get_current_run_context,
    reset_run_context,
    set_current_run_context,
)
from src.application.agent_run.wiki_scope import current_wiki_agent_id
from src.domain.agent_builder.schemas import (
    SupervisorConfig,
    WorkerDefinition,
    WorkflowDefinition,
)

from tests.application.agent_builder.test_workflow_compiler_memory import (
    _compiler,
    _llm_model,
    _patches,
)


def _workflow(prompt: str, tool_id: str) -> WorkflowDefinition:
    return WorkflowDefinition(
        supervisor_prompt=prompt, flow_hint="t",
        workers=[WorkerDefinition(
            tool_id=tool_id, worker_id="w0", description="워커", sort_order=0,
        )],
    )


def _parent_with_child() -> WorkflowDefinition:
    return WorkflowDefinition(
        supervisor_prompt="부모", flow_hint="t",
        workers=[WorkerDefinition(
            tool_id="sub_agent", worker_id="child", description="서브",
            sort_order=0, worker_type="sub_agent", ref_agent_id="agent-child",
        )],
    )


def _sub_agent(workflow: WorkflowDefinition) -> MagicMock:
    sub = MagicMock()
    sub.status = "active"
    sub.llm_model_id = "model-1"
    sub.temperature = 0.0
    sub.include_user_context = True
    sub.reasoning_effort = None
    sub.to_workflow_definition.return_value = workflow
    return sub


def _toc_provider() -> MagicMock:
    provider = MagicMock()
    provider.render_block = AsyncMock(
        side_effect=lambda agent_id, request_id: f"[TOC {agent_id}]\n"
    )
    return provider


async def _compile_parent(sub_tool_id: str):
    provider = _toc_provider()
    repo = MagicMock()
    repo.find_by_id = AsyncMock(
        return_value=_sub_agent(_workflow("하위", sub_tool_id))
    )
    compiler = _compiler(agent_repository=repo, wiki_toc_provider=provider)
    p_user, p_date, p_agent, p_sup = _patches(user="", date="")
    with p_user, p_date, p_agent, p_sup as sup:
        await compiler.compile(
            _parent_with_child(), _llm_model(), "req-1", agent_id="agent-parent",
        )
    prompts = [c.kwargs["supervisor_prompt"] for c in sup.call_args_list]
    return provider, prompts


class TestSubAgentToc:
    # T-7 (Plan SC-1)
    @pytest.mark.asyncio
    async def test_sub_agent_with_wiki_read_gets_own_toc(self):
        provider, prompts = await _compile_parent("wiki_read")
        called = [c.args[0] for c in provider.render_block.await_args_list]
        assert called == ["agent-child"]
        # 재귀(서브)가 먼저 생성된다
        assert prompts[0] == "[TOC agent-child]\n하위"
        assert prompts[1] == "부모"

    # T-8
    @pytest.mark.asyncio
    async def test_sub_agent_without_wiki_read_gets_no_toc(self):
        provider, prompts = await _compile_parent("tool_0")
        provider.render_block.assert_not_awaited()
        assert prompts == ["하위", "부모"]

    @pytest.mark.asyncio
    async def test_compile_sub_agent_passes_wiki_agent_id_to_wrapper(self):
        repo = MagicMock()
        repo.find_by_id = AsyncMock(
            return_value=_sub_agent(_workflow("하위", "wiki_read"))
        )
        compiler = _compiler(agent_repository=repo)
        compiler.compile = AsyncMock(return_value=MagicMock())
        compiler._wrap_sub_agent = MagicMock(return_value=lambda s: s)
        worker_def = _parent_with_child().workers[0]
        await compiler._compile_sub_agent(
            worker_def, _llm_model(), "req-1", 0.7, SupervisorConfig(),
            1, set(),
        )
        assert compiler.compile.call_args.kwargs["agent_id"] == "agent-child"
        assert (
            compiler._wrap_sub_agent.call_args.kwargs["wiki_agent_id"]
            == "agent-child"
        )


def _state() -> dict:
    return {
        "messages": [HumanMessage(content="질문")],
        "worker_task": "작업", "attachments": [],
        "token_usage": 0, "token_limit": 8000, "max_iterations": 20,
    }


class _RecordingGraph:
    def __init__(self, *, fail: bool = False):
        self.seen: list[tuple[str | None, str]] = []
        self._fail = fail

    async def ainvoke(self, state, config=None):
        self.seen.append(
            (current_wiki_agent_id(), get_current_run_context().agent_id)
        )
        if self._fail:
            raise RuntimeError("sub graph failed")
        return {"messages": [AIMessage(content="서브 답")], "token_usage": 1}


@pytest.fixture
def parent_ctx():
    token = set_current_run_context(RunContext(
        run_id=MagicMock(), user_id="u", agent_id="agent-parent",
        callback=MagicMock(),
    ))
    yield
    reset_run_context(token)


class TestWrapperScope:
    # T-9 (Plan SC-2·SC-3·SC-4)
    @pytest.mark.asyncio
    async def test_sub_graph_runs_under_child_wiki_scope(self, parent_ctx):
        graph = _RecordingGraph()
        node = _compiler()._wrap_sub_agent(
            "child", graph, wiki_agent_id="agent-child",
        )
        await node(_state())
        assert graph.seen == [("agent-child", "agent-parent")]
        assert current_wiki_agent_id() == "agent-parent"

    # T-10 (Plan SC-3)
    @pytest.mark.asyncio
    async def test_scope_restored_when_sub_graph_raises(self, parent_ctx):
        graph = _RecordingGraph(fail=True)
        node = _compiler()._wrap_sub_agent(
            "child", graph, wiki_agent_id="agent-child",
        )
        with pytest.raises(RuntimeError):
            await node(_state())
        assert graph.seen == [("agent-child", "agent-parent")]
        assert current_wiki_agent_id() == "agent-parent"

    # T-11
    @pytest.mark.asyncio
    async def test_without_wiki_agent_id_keeps_existing_behaviour(self, parent_ctx):
        graph = _RecordingGraph()
        node = _compiler()._wrap_sub_agent("child", graph)
        await node(_state())
        assert graph.seen == [("agent-parent", "agent-parent")]
