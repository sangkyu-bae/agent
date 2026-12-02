"""GET /api/v1/agents/{agent_id}/run/stream — heartbeat 가 실행을 끊지 않는다.

`asyncio.wait_for(aiter.__anext__(), timeout)` 은 timeout 때 `__anext__` 를
취소해 CancelledError 를 실행 제너레이터 안(LLM await 지점)으로 넣는다.
그러면 이벤트 사이 대기가 heartbeat 주기보다 긴 실행(첫 토큰이 늦은 직답 등)이
답변 없이 끝난다. heartbeat 는 흘리되, 기다리던 이벤트는 그대로 받아야 한다.
"""
import asyncio
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes import agent_builder_router as module
from src.api.routes.agent_builder_router import get_run_agent_use_case, router
from src.domain.agent_run.auth_context import AuthContext
from src.domain.agent_run.value_objects import AgentRunEvent, AgentRunEventType
from src.interfaces.dependencies.auth import get_auth_context_from_query_token

_PARAMS = {"query": "x", "user_id": "1", "token": "valid"}


def _auth_ctx() -> AuthContext:
    return AuthContext(
        user_id=1,
        display_name="tester",
        role="user",
        primary_department_id=None,
        primary_department_name=None,
        department_ids=(),
        department_names=(),
        permissions=frozenset(),
    )


def _ev(seq: int, et: AgentRunEventType, payload: dict) -> AgentRunEvent:
    return AgentRunEvent(
        seq=seq,
        event_type=et,
        run_id="rid",
        payload=payload,
        timestamp=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )


def _events(agent_id: str) -> list[AgentRunEvent]:
    return [
        _ev(1, AgentRunEventType.RUN_STARTED,
            {"run_id": "rid", "session_id": "s", "agent_id": agent_id}),
        _ev(2, AgentRunEventType.ANSWER_COMPLETED,
            {"answer": "늦은 답변", "tools_used": []}),
        _ev(3, AgentRunEventType.RUN_COMPLETED,
            {"run_id": "rid", "langsmith_run_url": None}),
    ]


def _slow_use_case(events, delay: float, cancelled: list[int]):
    """이벤트마다 delay 만큼 기다린다 — 첫 토큰이 늦는 LLM 대기의 대역."""
    uc = MagicMock()

    def _stream(*args, **kwargs):
        async def _gen():
            for e in events:
                try:
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    cancelled.append(e.seq)
                    raise
                yield e
        return _gen()

    uc.stream = _stream
    return uc


def _client(use_case) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_run_agent_use_case] = lambda: use_case
    app.dependency_overrides[get_auth_context_from_query_token] = _auth_ctx
    return TestClient(app)


def test_slow_event_is_not_cancelled_by_heartbeat(monkeypatch) -> None:
    monkeypatch.setattr(module, "_SSE_HEARTBEAT_INTERVAL_SEC", 0.01)
    agent_id = str(uuid.uuid4())
    cancelled: list[int] = []

    text = _client(_slow_use_case(_events(agent_id), 0.05, cancelled)).get(
        f"/api/v1/agents/{agent_id}/run/stream", params=_PARAMS
    ).text

    assert ": heartbeat" in text
    assert cancelled == []
    assert "event: answer_completed" in text
    assert "늦은 답변" in text
    assert "event: run_completed" in text


def test_cancel_pending_stops_waiting_run() -> None:
    """응답이 끝나면(클라이언트 이탈) 기다리던 다음 이벤트 작업을 멈춘다."""
    cancelled: list[bool] = []

    async def _waiting_run() -> None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    async def _scenario() -> bool:
        task = asyncio.ensure_future(_waiting_run())
        await asyncio.sleep(0)
        await module._cancel_pending(task)
        await module._cancel_pending(None)  # 기다리던 작업이 없어도 안전
        return task.cancelled()

    assert asyncio.run(_scenario()) is True
    assert cancelled == [True]


def test_fast_stream_has_no_heartbeat(monkeypatch) -> None:
    """이벤트가 주기 안에 오면 heartbeat 없이 순서대로 흐른다."""
    monkeypatch.setattr(module, "_SSE_HEARTBEAT_INTERVAL_SEC", 5.0)
    agent_id = str(uuid.uuid4())

    text = _client(_slow_use_case(_events(agent_id), 0.0, [])).get(
        f"/api/v1/agents/{agent_id}/run/stream", params=_PARAMS
    ).text

    assert ": heartbeat" not in text
    order = [line for line in text.splitlines() if line.startswith("event: ")]
    assert order == [
        "event: run_started",
        "event: answer_completed",
        "event: run_completed",
    ]
