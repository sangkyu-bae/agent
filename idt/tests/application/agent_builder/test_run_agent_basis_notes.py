"""기준일 보정의 적용 지점과 하위 에이전트 전달 — web-search-freshness T15·T16."""

from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, MessagesState, StateGraph
from src.application.agent_builder.run_agent_use_case import _StreamState
from src.application.agent_builder.schemas import RunAgentRequest
from src.domain.agent_run.value_objects import AgentRunEventType
from src.domain.deep_search.freshness import FRESHNESS_NOTES_KEY
from src.infrastructure.approval.snapshot import SnapshotSerializer

from tests.application.agent_builder.test_agent_iteration_limit import (
    _collect,
    _make_agent,
    _make_llm_model,
    _make_stream_use_case,
)
from tests.application.agent_builder.test_run_agent_file_links import _uc
from tests.application.agent_builder.test_sub_agent_image_forward import (
    _compiler,
    _state,
)

NOTE = {"label": "기준금리", "value": "3.25%", "as_of": "2026-11-26", "confirmed": True}
LINE = "기준일: 2026-11-26"


def _turn(answer: str) -> list:
    return [
        HumanMessage(content="금리?"),
        AIMessage(
            content="검색결과",
            name="web",
            additional_kwargs={FRESHNESS_NOTES_KEY: [NOTE]},
        ),
        AIMessage(content=answer),
    ]


def test_live_answer():
    state = _StreamState()
    state.final_messages = _turn("연 3.25%")
    uc = _uc()
    assert uc._resolve_answer(state)[0] == f"연 3.25%\n\n{LINE}"
    uc._logger.info.assert_any_call("answer basis notes appended", count=1)


def test_approval_notice_is_untouched():
    state = _StreamState()
    state.final_messages = _turn("연 3.25%")
    state.approval_pending = {"worker_id": "w", "tool_id": "t", "tool_args": {}}
    assert LINE not in _uc()._resolve_answer(state)[0]


def test_failure_keeps_answer(monkeypatch):
    from src.application.agent_builder import run_agent_use_case as mod

    monkeypatch.setattr(
        mod, "append_basis_notes", MagicMock(side_effect=ValueError("x"))
    )
    state = _StreamState()
    state.final_messages = _turn("연 3.25%")
    uc = _uc()
    assert uc._resolve_answer(state)[0] == "연 3.25%"
    uc._logger.warning.assert_called()


async def test_degraded_answer():
    def _factory(*args, **kwargs):
        async def _gen():
            yield {
                "event": "on_chain_end", "name": "LangGraph",
                "data": {"output": {"messages": _turn("연 3.25%")}},
                "metadata": {}, "run_id": "top",
            }
            raise GraphRecursionError("limit")
        return _gen()

    agent = _make_agent()
    use_case, _, _ = _make_stream_use_case(agent, astream_gen=_factory)
    events = await _collect(
        use_case.stream(agent.id, RunAgentRequest(query="x", user_id="user-1"), "r")
    )
    done = next(e for e in events if e.event_type == AgentRunEventType.ANSWER_COMPLETED)
    assert done.payload["answer"] == f"연 3.25%\n\n{LINE}"


async def test_resumed_answer_after_snapshot_round_trip():
    """승인 대기 전에 검색한 기준일도 저장·복원 뒤 남는다."""
    restored = SnapshotSerializer.loads(
        SnapshotSerializer.dumps({"messages": _turn("연 3.25%")})
    )
    uc = _uc()
    uc._tracker = uc._agent_skill_repo = uc._memory_assembler = None
    uc._compiler = MagicMock()
    uc._compiler.compile = AsyncMock(
        return_value=MagicMock(ainvoke=AsyncMock(return_value=restored))
    )
    uc._llm_model_repository = MagicMock()
    uc._llm_model_repository.find_by_id = AsyncMock(return_value=_make_llm_model())
    answer = await uc._resume_graph({}, _make_agent(), "req", subject_user_id="u")
    assert answer == f"연 3.25%\n\n{LINE}"


async def _run_sub_agent(messages: list) -> AIMessage:
    graph = AsyncMock()
    graph.ainvoke.return_value = {"messages": messages, "token_usage": 1}
    node = _compiler()._wrap_sub_agent("sub_w", graph)
    return (await node(_state(with_image=False)))["messages"][0]


async def test_sub_agent_notes_reach_parent_answer():
    """T16: 하위 에이전트가 검색한 값도 상위 답변에 기준일이 붙는다."""
    message = await _run_sub_agent(_turn("연 3.25%"))
    state = _StreamState()
    state.final_messages = [
        HumanMessage(content="q"),
        message,
        AIMessage(content="연 3.25%"),
    ]
    assert _uc()._resolve_answer(state)[0] == f"연 3.25%\n\n{LINE}"


async def test_sub_agent_without_notes_is_unchanged():
    message = await _run_sub_agent([AIMessage(content="서브 답")])
    assert message.additional_kwargs == {}


async def test_notes_survive_a_real_graph_stream():
    """워커가 남긴 기준일이 실제 LangGraph 이벤트의 최종 상태까지 보존된다."""
    _, worker, final = _turn("연 3.25%")
    builder = StateGraph(MessagesState)
    builder.add_node("web", lambda _s: {"messages": [worker]})
    builder.add_node("final", lambda _s: {"messages": [final]})
    builder.add_edge(START, "web")
    builder.add_edge("web", "final")
    builder.add_edge("final", END)
    graph = builder.compile()

    def _factory(*_args, **_kwargs):
        return graph.astream_events(
            {"messages": [HumanMessage(content="금리?")]}, version="v2"
        )

    agent = _make_agent()
    use_case, _, _ = _make_stream_use_case(agent, astream_gen=_factory)
    events = await _collect(
        use_case.stream(agent.id, RunAgentRequest(query="금리?", user_id="user-1"), "r")
    )
    done = next(e for e in events if e.event_type == AgentRunEventType.ANSWER_COMPLETED)
    assert done.payload["answer"] == f"연 3.25%\n\n{LINE}"
