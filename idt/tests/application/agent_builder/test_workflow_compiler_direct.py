"""compile(direct_answer=True) 조기 분기 — 실제 컴파일 그래프로 검증 (T10~T12).

Design Ref: reference-direct-answer §2.1 (C안). 도구 팩토리만 가짜로 두고 compile 은
실제로 돌려 노드 목록·도구 생성 호출 여부를 본다 (위키 false-green 규칙).
"""
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.domain.agent_builder.schemas import WorkerDefinition, WorkflowDefinition
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm_model.entity import LlmModel

_CREATE_AGENT = "src.application.agent_builder.workflow_compiler.create_agent"


def _model() -> LlmModel:
    now = datetime.now(UTC)
    return LlmModel(
        id="model-1", provider="openai", model_name="gpt-4o-mini", display_name="m",
        description=None, api_key_env="OPENAI_API_KEY", max_tokens=1000,
        is_active=True, is_default=True, created_at=now, updated_at=now,
    )


def _wf() -> WorkflowDefinition:
    worker = WorkerDefinition(
        tool_id="tavily_search", worker_id="web", description="웹 검색"
    )
    return WorkflowDefinition(
        supervisor_prompt="재무 섹션 지침", workers=[worker], flow_hint=""
    )


def _tool(name: str):
    t = MagicMock()
    t.mcp_tool_name = name
    t.name = name
    return t


def _compiler(llm=None):
    tool_factory = MagicMock()
    tool_factory.create = MagicMock(side_effect=lambda tid, rid="", **kw: _tool(tid))
    tool_factory.create_all_async = AsyncMock(return_value=[_tool("search")])
    llm_factory = MagicMock(spec=LLMFactoryInterface)
    llm_factory.create.return_value = llm or MagicMock()
    compiler = WorkflowCompiler(
        tool_factory=tool_factory, llm_factory=llm_factory, logger=MagicMock(),
    )
    return compiler, tool_factory


def _nodes(graph) -> set[str]:
    return set(graph.get_graph().nodes) - {"__start__", "__end__"}


@pytest.fixture(autouse=True)
def _patch_agent():
    with patch(_CREATE_AGENT, return_value=MagicMock()):
        yield


async def test_direct_answer_graph_has_single_node_and_builds_no_tools():
    """T10: 노드 {direct_answer}, 도구 생성 0회."""
    compiler, factory = _compiler()
    graph = await compiler.compile(_wf(), _model(), "rid", direct_answer=True)
    assert _nodes(graph) == {"direct_answer"}
    factory.create.assert_not_called()
    factory.create_all_async.assert_not_called()


async def test_direct_answer_ignored_below_top_level():
    """T11: 서브에이전트(depth>0)는 기존 그래프."""
    compiler, _ = _compiler()
    graph = await compiler.compile(
        _wf(), _model(), "rid", depth=1, visited={"parent"}, direct_answer=True,
    )
    assert "supervisor" in _nodes(graph)
    assert "direct_answer" not in _nodes(graph)


async def test_default_graph_unchanged():
    """T12: 미전달·False 는 기존 노드 집합과 같다."""
    compiler, _ = _compiler()
    default = await compiler.compile(_wf(), _model(), "rid")
    explicit = await compiler.compile(_wf(), _model(), "rid", direct_answer=False)
    assert _nodes(default) == _nodes(explicit)
    assert {"supervisor", "web", "final_answer"} <= _nodes(default)
    assert "direct_answer" not in _nodes(default)


async def test_direct_answer_runs_and_records_step():
    """직답 그래프를 돌리면 답 1건이 나오고 ai_run_step 에 direct_answer 가 남는다."""
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=AIMessage(content="## 재무\n요지: 흑자"))
    compiler, _ = _compiler(llm)
    recorded: list[str] = []

    @asynccontextmanager
    async def fake_track_step(**kwargs):
        recorded.append(kwargs["node_name"])
        yield MagicMock()

    with patch(
        "src.application.agent_builder.workflow_compiler.track_step", fake_track_step
    ):
        graph = await compiler.compile(
            _wf(), _model(), "rid", direct_answer=True,
            tracker=MagicMock(), callback=MagicMock(), run_id=MagicMock(),
        )
        out = await graph.ainvoke({
            "messages": [{"role": "user", "content": "재무를 작성하라"}],
            "token_usage": 0,
        })
    assert recorded == ["direct_answer"]
    assert out["messages"][-1].content == "## 재무\n요지: 흑자"
    system = llm.ainvoke.call_args.args[0][0]
    assert system["role"] == "system" and "재무 섹션 지침" in system["content"]


async def test_direct_answer_judges_once_without_rewrite():
    """판정 1회만 — 직답은 재작성 없이(max_retries=0) 문장 제거까지만 한다.

    2026-11-30 E1 실측: 재작성 루프가 돌아 재무 섹션 토큰이 14.5k → 23.0k 로 늘었다.
    """
    from src.application.agent_builder.workflow_compiler import WorkflowCompiler

    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=AIMessage(content="## 재무\n요지: 흑자"))
    grounded = MagicMock()
    grounded.active = True
    grounded.corpus_max_chars = 24000

    async def fake_run(*, generate, max_retries, **kw):
        fake_run.max_retries = max_retries
        text = await generate("")
        return MagicMock(text=text)

    grounded.run = fake_run
    tool_factory = MagicMock()
    llm_factory = MagicMock(spec=LLMFactoryInterface)
    llm_factory.create.return_value = llm
    compiler = WorkflowCompiler(
        tool_factory=tool_factory, llm_factory=llm_factory, logger=MagicMock(),
        grounded_generator=grounded, answer_grounding_max_retries=2,
    )
    graph = await compiler.compile(_wf(), _model(), "rid", direct_answer=True)
    await graph.ainvoke({
        "messages": [{"role": "user", "content": "재무를 작성하라"}],
        "token_usage": 0,
    })
    assert fake_run.max_retries == 0


async def test_direct_answer_skips_tool_permission_filter():
    """Analysis G1: 직답은 도구를 만들지 않는다 — 권한 제외 안내·목록이 없다."""
    from src.domain.tool_access.value_objects import ToolAccessSet

    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=AIMessage(content="## 재무"))
    compiler, _ = _compiler(llm)
    sink: list = []
    graph = await compiler.compile(
        _wf(), _model(), "rid", direct_answer=True,
        tool_access=ToolAccessSet.deny_all(), excluded_sink=sink,
    )
    await graph.ainvoke({
        "messages": [{"role": "user", "content": "재무를 작성하라"}],
        "token_usage": 0,
    })
    assert sink == []
    system = llm.ainvoke.call_args.args[0][0]["content"]
    assert system.endswith("재무 섹션 지침")
    assert "웹 검색" not in system
