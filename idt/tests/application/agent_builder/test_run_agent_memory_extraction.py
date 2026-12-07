"""에이전트 런 메모리 후보 추출 호출.

agent-run-memory-extraction Design §4.2·§4.3 (T-8~14).
"""
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from langgraph.errors import GraphRecursionError
from src.application.agent_builder.schemas import RunAgentRequest
from src.domain.agent_run.value_objects import AgentRunEventType
from src.domain.prompt_guard.schemas import GuardDecision, GuardTier, InputSource

from tests.application.agent_builder.test_run_agent_use_case_stream import (
    _ai_message,
    _collect,
    _make_stream_use_case,
)

REQUEST = RunAgentRequest(query="우리 팀은 여신심사부야", user_id="user-1")


class _FakeExtractor:
    def __init__(self, raises: Exception | None = None) -> None:
        self.calls: list[tuple] = []
        self._raises = raises

    def kickoff(self, user_id, question, answer, run_id, request_id) -> None:
        self.calls.append((user_id, question, answer, run_id, request_id))
        if self._raises is not None:
            raise self._raises


def _uc(extractor=None, **kwargs):
    use_case, agent, tracker, graph, compiler = _make_stream_use_case(**kwargs)
    use_case._memory_extractor = extractor
    # 트래커 run_id 를 값 객체처럼 — kickoff 는 문자열을 받는다
    tracker_run = MagicMock()
    tracker_run.value = "run-123"
    use_case._begin_observability = AsyncMock(return_value=(tracker_run, None, None))
    return use_case, agent, graph


async def _events(use_case, agent_id, request=REQUEST, **kwargs):
    return await _collect(use_case.stream(agent_id, request, "req-1", **kwargs))


@pytest.mark.asyncio
class TestStreamKickoff:
    async def test_t11_conversation_turn_kicks_off_once(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(
            extractor, final_messages=[_ai_message("정리했습니다")]
        )

        events = await _events(use_case, agent.id, inject_memory=True)

        assert extractor.calls == [
            ("user-1", "우리 팀은 여신심사부야", "정리했습니다", "run-123", "req-1")
        ]
        types = [e.event_type for e in events]
        assert types[0] == AgentRunEventType.RUN_STARTED
        assert types[-2:] == [
            AgentRunEventType.ANSWER_COMPLETED, AgentRunEventType.RUN_COMPLETED,
        ]

    async def test_t12_without_inject_memory_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        await _events(use_case, agent.id)
        assert extractor.calls == []

    async def test_agent_without_user_context_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        use_case._repository.find_by_id = AsyncMock(
            return_value=replace(agent, include_user_context=False)
        )
        await _events(use_case, agent.id, inject_memory=True)
        assert extractor.calls == []

    async def test_unpersisted_turn_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        request = REQUEST.model_copy(update={"persist_conversation": False})
        await _events(use_case, agent.id, request=request, inject_memory=True)
        assert extractor.calls == []

    async def test_approval_pending_turn_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        use_case._resolve_answer = MagicMock(return_value=("승인 대기 중입니다", []))
        original = use_case._persist_approval_if_pending

        async def _pending(**kwargs):
            kwargs["state"].approval_pending = {"worker_id": "w", "tool_id": "t"}
            return await original(**kwargs) or "ap-1"

        use_case._persist_approval_if_pending = _pending
        await _events(use_case, agent.id, inject_memory=True)
        assert extractor.calls == []

    async def test_limit_reached_turn_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, graph = _uc(extractor)
        partial = {
            "event": "on_chain_end", "name": "LangGraph",
            "data": {"output": {"messages": [_ai_message("부분 답변")]}},
            "metadata": {}, "run_id": "top",
        }

        def _raising(*args, **kwargs):
            async def _gen():
                yield partial
                raise GraphRecursionError("limit")
            return _gen()

        graph.astream_events = _raising
        await _events(use_case, agent.id, inject_memory=True)
        assert extractor.calls == []

    async def test_guard_limit_reached_on_normal_path_no_kickoff(self) -> None:
        """Act-1 G-3: supervisor 가드가 정상 종료 경로에서 limit_reached 를 세운 턴."""
        extractor = _FakeExtractor()
        limit_event = {
            "event": "on_chain_end", "name": "LangGraph",
            "data": {"output": {
                "messages": [_ai_message("한도에 도달했습니다")],
                "limit_reached": True,
            }},
            "metadata": {}, "run_id": "top-limit",
        }
        use_case, agent, _ = _uc(extractor, astream_event_list=[limit_event])
        events = await _events(use_case, agent.id, inject_memory=True)
        answer = next(e for e in events
                      if e.event_type == AgentRunEventType.ANSWER_COMPLETED)
        assert answer.payload.get("limit_reached") is True
        assert events[-1].event_type == AgentRunEventType.RUN_COMPLETED
        assert extractor.calls == []

    async def test_failed_run_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor, astream_raises=RuntimeError("boom"))
        events = await _events(use_case, agent.id, inject_memory=True)
        assert events[-1].event_type == AgentRunEventType.RUN_FAILED
        assert extractor.calls == []

    async def test_t13_guard_blocked_turn_no_kickoff(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        guard = MagicMock()
        guard.inspect = AsyncMock(return_value=GuardDecision(
            tier=GuardTier.BLOCK, enforced=True, rule_ids=("ko.override.01",),
            judge=None, judge_error=None, input_len=3, input_hash12="abcdef012345",
            source=InputSource.USER_CHAT,
        ))
        use_case._prompt_guard = guard
        events = await _events(use_case, agent.id, inject_memory=True)
        assert any(e.payload.get("guard_blocked") for e in events
                   if e.event_type == AgentRunEventType.ANSWER_COMPLETED)
        assert extractor.calls == []

    async def test_t10_kickoff_error_does_not_break_run(self) -> None:
        extractor = _FakeExtractor(raises=RuntimeError("extract boom"))
        use_case, agent, _ = _uc(extractor)
        events = await _events(use_case, agent.id, inject_memory=True)
        assert events[-1].event_type == AgentRunEventType.RUN_COMPLETED
        assert len(extractor.calls) == 1
        use_case._logger.warning.assert_called()

    async def test_t9_no_extractor_is_noop(self) -> None:
        use_case, agent, _ = _uc(None)
        events = await _events(use_case, agent.id, inject_memory=True)
        assert events[-1].event_type == AgentRunEventType.RUN_COMPLETED

    async def test_t14_execute_kicks_off_once(self) -> None:
        extractor = _FakeExtractor()
        use_case, agent, _ = _uc(extractor)
        await use_case.execute(agent.id, REQUEST, "req-1", inject_memory=True)
        assert len(extractor.calls) == 1


def test_t9_legacy_new_fixture_without_attribute_is_safe() -> None:
    """__new__ 로 만든 기존 픽스처(속성 없음)도 헬퍼가 깨지지 않는다."""
    from src.application.agent_builder.run_agent_use_case import RunAgentUseCase

    uc = RunAgentUseCase.__new__(RunAgentUseCase)
    uc._logger = MagicMock()
    uc._maybe_extract_memory(
        agent=MagicMock(include_user_context=True), request=REQUEST, answer="a",
        state=MagicMock(approval_pending={}, limit_reached=False), run_id=None,
        inject_memory=True, request_id="r",
    )
