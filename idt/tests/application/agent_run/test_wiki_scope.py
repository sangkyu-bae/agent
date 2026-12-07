"""wiki_scope — 하위 에이전트 실행 구간의 위키 조회 기준 에이전트.

subagent-wiki-scope Design §3.1 / §8.1 T-1~T-6.
RunContext.agent_id(최상위, 실행 기록용)는 바꾸지 않고 위키 조회 키만 바꾼다.
"""
from typing import TypedDict
from unittest.mock import MagicMock

import pytest
from langgraph.graph import END, START, StateGraph
from src.application.agent_run.context import (
    RunContext,
    get_current_run_context,
    reset_run_context,
    set_current_run_context,
)
from src.application.agent_run.wiki_scope import (
    current_wiki_agent_id,
    wiki_agent_scope,
)
from src.domain.agent_run.value_objects import RunId


@pytest.fixture
def parent_ctx():
    ctx = RunContext(
        run_id=RunId("00000000-0000-0000-0000-000000000001"),
        user_id="u1",
        agent_id="parent",
        callback=MagicMock(),
    )
    token = set_current_run_context(ctx)
    yield ctx
    reset_run_context(token)


# T-1
def test_outside_scope_returns_run_context_agent_id(parent_ctx):
    assert current_wiki_agent_id() == "parent"


def test_no_run_context_and_no_scope_returns_none():
    assert current_wiki_agent_id() is None


# T-2
def test_inside_scope_returns_scoped_then_restores(parent_ctx):
    with wiki_agent_scope("child"):
        assert current_wiki_agent_id() == "child"
    assert current_wiki_agent_id() == "parent"


# T-3
def test_nested_scope_uses_innermost(parent_ctx):
    with wiki_agent_scope("child"):
        with wiki_agent_scope("grandchild"):
            assert current_wiki_agent_id() == "grandchild"
        assert current_wiki_agent_id() == "child"
    assert current_wiki_agent_id() == "parent"


# T-4
def test_restores_when_body_raises(parent_ctx):
    with pytest.raises(RuntimeError):
        with wiki_agent_scope("child"):
            raise RuntimeError("sub graph failed")
    assert current_wiki_agent_id() == "parent"


@pytest.mark.asyncio
async def test_restores_when_cancelled_in_same_task(parent_ctx):
    # analysis G-2: 취소(CancelledError)가 스코프를 빠져나가면 같은 태스크
    # 안에서 바로 이전 값으로 복원된다 (부모 워커가 이어서 위키를 조회하는 경로).
    import asyncio

    seen = []

    async def body():
        try:
            with wiki_agent_scope("child"):
                seen.append(current_wiki_agent_id())
                await asyncio.sleep(10)
        except asyncio.CancelledError:
            seen.append(current_wiki_agent_id())
            raise

    task = asyncio.create_task(body())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert seen == ["child", "parent"]


@pytest.mark.parametrize("empty", [None, ""])
def test_empty_agent_id_changes_nothing(parent_ctx, empty):
    with wiki_agent_scope(empty):
        assert current_wiki_agent_id() == "parent"


# T-5
def test_run_context_agent_id_is_untouched(parent_ctx):
    with wiki_agent_scope("child"):
        assert get_current_run_context().agent_id == "parent"


# T-6
class _S(TypedDict):
    seen: str


@pytest.mark.asyncio
async def test_langgraph_node_sees_scoped_value(parent_ctx):
    async def node(state: _S) -> dict:
        return {"seen": current_wiki_agent_id() or ""}

    g = StateGraph(_S)
    g.add_node("n", node)
    g.add_edge(START, "n")
    g.add_edge("n", END)
    graph = g.compile()

    with wiki_agent_scope("child"):
        result = await graph.ainvoke({"seen": ""})
    assert result["seen"] == "child"
    assert current_wiki_agent_id() == "parent"
