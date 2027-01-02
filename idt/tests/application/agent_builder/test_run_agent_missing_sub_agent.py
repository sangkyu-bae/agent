"""RunAgentUseCase — 삭제된 하위 에이전트를 답변에 싣는다.

Design Ref: sub-agent-reference-integrity §3.4, §8.1 R1·R2
"""
from unittest.mock import AsyncMock, MagicMock, patch

from src.application.agent_builder.run_agent_use_case import (
    RunAgentUseCase,
    _StreamState,
)
from src.domain.agent_builder.schemas import WorkerDefinition
from src.domain.agent_builder.sub_agent_reference import MissingSubAgent
from src.domain.agent_run.value_objects import AgentRunEventType

from tests.application.agent_builder.test_identity_subject_wiring import (
    _agent,
    _bare_run_uc,
)

_INIT = "src.application.agent_builder.run_agent_use_case.build_initial_state"


def _request():
    return MagicMock(
        user_id="7", session_id=None, query="q", attachments=None,
        llm_model_id=None, temperature=None,
    )


def _uc():
    uc = _bare_run_uc()
    uc._build_messages = AsyncMock(return_value=[])
    uc._build_graph_config = MagicMock(return_value={})
    return uc


def _missing(worker_id: str, name: str, depth: int) -> MissingSubAgent:
    return MissingSubAgent(
        worker_id=worker_id, ref_agent_id=f"ref-{name}", name=name, depth=depth,
    )


async def _prepare(uc, agent, **kw):
    with patch(_INIT, return_value={}) as init:
        await uc._prepare_graph(
            agent=agent, request=_request(), session_id="s", callback=None,
            run_id=None, request_id="rid", **kw,
        )
    return init.call_args.kwargs["available_workers"]


class TestPrepareGraph:
    async def test_only_top_level_missing_leaves_available_workers(self):
        # R2: 중첩 단계에서 빠진 하위와 worker_id 가 같아도 상위의 정상 담당은 남는다
        uc, agent = _uc(), _agent()
        agent.to_workflow_definition.return_value = MagicMock(workers=[
            WorkerDefinition(tool_id="t", worker_id=w, description="")
            for w in ("gone", "same", "web")
        ])

        async def fake_compile(**kw):
            kw["missing_sink"].extend(
                [_missing("gone", "B", 0), _missing("same", "C", 1)]
            )
            return MagicMock()

        uc._compiler.compile = AsyncMock(side_effect=fake_compile)
        sink: list = []
        assert await _prepare(uc, agent, missing_sink=sink) == ["same", "web"]
        assert len(sink) == 2

    async def test_without_sink_compile_call_is_unchanged(self):
        uc = _uc()
        await _prepare(uc, _agent())
        assert "missing_sink" not in uc._compiler.compile.call_args.kwargs


class TestStream:
    async def _answer(self, *, recursion_error: bool, missing: list) -> dict:
        """실제 stream() 을 돌려 ANSWER_COMPLETED payload 를 얻는다."""
        from langchain_core.messages import AIMessage
        from langgraph.errors import GraphRecursionError

        from tests.application.agent_builder.test_run_agent_use_case import (
            _make_use_case,
        )

        uc = _make_use_case()[0]
        graph = MagicMock()

        async def events(*_a, **_k):
            yield {
                "event": "on_chain_end", "name": "LangGraph", "run_id": "r",
                "tags": [], "metadata": {}, "parent_ids": [],
                "data": {"output": {"messages": [AIMessage(content="답")]}},
            }
            if recursion_error:
                raise GraphRecursionError("limit")

        graph.astream_events = events

        async def fake_prepare(**kw):
            kw["missing_sink"].extend(missing)
            return graph, {}, {}

        uc._prepare_graph = AsyncMock(side_effect=fake_prepare)
        from src.application.agent_builder.schemas import RunAgentRequest

        payloads = [
            ev.payload async for ev in uc.stream(
                "agent-1", RunAgentRequest(query="q", user_id="user-1"), "rid",
            ) if ev.event_type == AgentRunEventType.ANSWER_COMPLETED
        ]
        assert len(payloads) == 1
        return payloads[0]

    async def test_completed_answer_carries_unique_names_only(self):
        payload = await self._answer(recursion_error=False, missing=[
            _missing("wb", "B", 0), _missing("wc", "C", 1), _missing("wb2", "B", 1),
        ])
        assert payload["missing_sub_agents"] == ["B", "C"]
        assert "ref-B" not in str(payload)

    async def test_degraded_answer_carries_names(self):
        payload = await self._answer(
            recursion_error=True, missing=[_missing("wb", "B", 0)],
        )
        assert payload["limit_reached"] is True
        assert payload["missing_sub_agents"] == ["B"]

    async def test_key_is_absent_when_nothing_is_missing(self):
        payload = await self._answer(recursion_error=False, missing=[])
        assert "missing_sub_agents" not in payload

    def test_state_starts_empty(self):
        assert _StreamState().missing_sub_agents == []


class TestExecute:
    async def _execute(self, extra: dict):
        uc = _bare_run_uc()

        async def fake_stream(*_a, **_k):
            yield MagicMock(
                event_type=AgentRunEventType.ANSWER_COMPLETED,
                payload={"answer": "a", "tools_used": [], **extra},
            )

        uc.stream = fake_stream
        return await RunAgentUseCase.execute(uc, "ag1", _request(), "rid")

    async def test_response_carries_names(self):
        res = await self._execute({"missing_sub_agents": ["B"]})
        assert res.missing_sub_agents == ["B"]

    async def test_response_defaults_to_empty(self):
        assert (await self._execute({})).missing_sub_agents == []
