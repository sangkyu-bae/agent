"""run-stream-subagent-noise — 채팅 본문 토큰 범위 판정.

Design Ref: run-stream-subagent-noise §2.2·§8.2 (T-1~7, T-10).
최상위 답변 노드(final_answer·direct_answer) 토큰만 채팅 본문에 흘린다.
"""
import inspect
import re
from typing import TypedDict

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.graph import END, StateGraph

from src.application.agent_builder import workflow_compiler
from src.application.agent_builder.chat_stream_scope import (
    CHAT_ANSWER_NODES,
    FINAL_ANSWER_NODE,
    is_chat_answer_stream,
)
from src.application.agent_builder.direct_answer_node import DIRECT_ANSWER_NODE


def _raw(node: str | None, ns: str | None = None) -> dict:
    metadata: dict = {}
    if node is not None:
        metadata["langgraph_node"] = node
    if ns is not None:
        metadata["langgraph_checkpoint_ns"] = ns
    return {"event": "on_chat_model_stream", "metadata": metadata}


class TestIsChatAnswerStream:
    def test_top_level_final_answer_passes(self):  # T-1
        assert is_chat_answer_stream(_raw("final_answer", "final_answer:abc"))

    def test_top_level_direct_answer_passes(self):  # T-2
        assert is_chat_answer_stream(_raw("direct_answer", "direct_answer:abc"))

    @pytest.mark.parametrize(
        "node", ["worker_dart", "supervisor", "quality_gate", "chart_builder"],
    )
    def test_other_nodes_blocked(self, node):  # T-3
        assert not is_chat_answer_stream(_raw(node, f"{node}:abc"))

    def test_nested_direct_answer_blocked(self):  # T-4
        raw = _raw("direct_answer", "worker_x:abc|direct_answer:def")
        assert not is_chat_answer_stream(raw)

    def test_missing_metadata_blocked(self):  # T-6
        assert not is_chat_answer_stream({"event": "on_chat_model_stream"})
        assert not is_chat_answer_stream(_raw(None, "final_answer:abc"))

    def test_malformed_metadata_blocked(self):  # Analysis G-5
        assert not is_chat_answer_stream({"metadata": "final_answer"})
        assert not is_chat_answer_stream({"metadata": ["final_answer"]})

    def test_missing_namespace_treated_as_top_level(self):  # T-7
        assert is_chat_answer_stream(_raw("final_answer"))


class _S(TypedDict, total=False):
    x: str


def _fake(text: str) -> GenericFakeChatModel:
    return GenericFakeChatModel(messages=iter([AIMessage(content=text)]))


@pytest.mark.asyncio
async def test_real_nested_graph_only_top_level_answer_passes():  # T-5
    """실제 LangGraph 중첩 실행의 메타데이터로 판정 — 하위 direct_answer 차단."""
    child_llm, worker_llm, final_llm = _fake("child"), _fake("worker"), _fake("final")

    async def child_direct(state):
        await child_llm.ainvoke("q")
        return {"x": "c"}

    sub = StateGraph(_S)
    sub.add_node(DIRECT_ANSWER_NODE, child_direct)
    sub.set_entry_point(DIRECT_ANSWER_NODE)
    sub.add_edge(DIRECT_ANSWER_NODE, END)
    sub_graph = sub.compile()

    async def worker(state):
        await worker_llm.ainvoke("q")
        await sub_graph.ainvoke({"x": ""})
        return {"x": "w"}

    async def final(state):
        await final_llm.ainvoke("q")
        return {"x": "f"}

    parent = StateGraph(_S)
    parent.add_node("worker_x", worker)
    parent.add_node(FINAL_ANSWER_NODE, final)
    parent.set_entry_point("worker_x")
    parent.add_edge("worker_x", FINAL_ANSWER_NODE)
    parent.add_edge(FINAL_ANSWER_NODE, END)

    passed, blocked = "", ""
    async for ev in parent.compile().astream_events({"x": ""}, version="v2"):
        if ev["event"] != "on_chat_model_stream":
            continue
        text = ev["data"]["chunk"].content
        if is_chat_answer_stream(ev):
            passed += text
        else:
            blocked += text
    assert passed == "final"
    assert "child" in blocked and "worker" in blocked


class TestNodeNameContract:  # T-10
    def test_answer_nodes_are_final_and_direct(self):
        assert CHAT_ANSWER_NODES == frozenset({FINAL_ANSWER_NODE, DIRECT_ANSWER_NODE})

    def test_compiler_registers_final_answer_under_same_name(self):
        source = inspect.getsource(workflow_compiler)
        pattern = r'add_node\(\s*"' + re.escape(FINAL_ANSWER_NODE) + r'"'
        assert re.search(pattern, source), "WorkflowCompiler 의 답변 노드 이름이 바뀌었다"

    def test_stream_node_names_include_final_answer(self):
        from src.application.agent_builder.run_agent_use_case import _collect_node_names
        from src.domain.agent_builder.schemas import WorkflowDefinition

        names = _collect_node_names(
            WorkflowDefinition(supervisor_prompt="", workers=[], flow_hint=""),
        )
        assert FINAL_ANSWER_NODE in names
