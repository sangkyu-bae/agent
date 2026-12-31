"""대화 기록 조회 인증 — 본인 기록만 볼 수 있다.

신원은 토큰에서만 온다. `user_id` 쿼리로 다른 사용자를 지정해도 쓰이지 않아야 한다.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.security.base import SecurityBase
from fastapi.testclient import TestClient
from src.api.routes.conversation_history_router import (
    get_history_use_case,
    router,
)
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.conversation.history_schemas import (
    AgentListResponse,
    AgentMessageListResponse,
    AgentSessionListResponse,
    MessageListResponse,
    SessionListResponse,
)
from src.interfaces.dependencies.auth import (
    get_current_user,
    get_jwt_adapter,
    get_user_repository,
)

_BASE = "/api/v1/conversations"
# 경로 → 그 경로가 부르는 유스케이스 메서드
_ENDPOINTS = {
    f"{_BASE}/sessions": "get_sessions",
    f"{_BASE}/sessions/s-1/messages": "get_messages",
    f"{_BASE}/agents": "get_agents_with_history",
    f"{_BASE}/agents/super/sessions": "get_sessions_by_agent",
    f"{_BASE}/agents/super/sessions/s-1/messages": "get_messages_by_agent",
}


@pytest.fixture
def use_case() -> AsyncMock:
    uc = AsyncMock()
    uc.get_sessions.return_value = SessionListResponse(user_id="7", sessions=[])
    uc.get_messages.return_value = MessageListResponse(
        user_id="7", session_id="s-1", messages=[]
    )
    uc.get_agents_with_history.return_value = AgentListResponse(user_id="7", agents=[])
    uc.get_sessions_by_agent.return_value = AgentSessionListResponse(
        user_id="7", agent_id="super", sessions=[]
    )
    uc.get_messages_by_agent.return_value = AgentMessageListResponse(
        user_id="7", agent_id="super", session_id="s-1", messages=[]
    )
    return uc


def _app(use_case: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_history_use_case] = lambda: use_case
    return app


def _user(role: UserRole = UserRole.USER) -> User:
    return User(
        id=7, email="t@t.com", password_hash="h", role=role,
        status=UserStatus.APPROVED,
    )


@pytest.mark.parametrize("url", _ENDPOINTS)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer broken-token"},
        {"X-User-Id": "1", "X-User-Role": "admin"},
    ],
    ids=["no-token", "invalid-token", "forged-header"],
)
def test_unauthenticated_read_is_rejected(use_case, url, headers):
    app = _app(use_case)
    jwt_adapter = MagicMock()
    jwt_adapter.decode.side_effect = ValueError("invalid")
    app.dependency_overrides[get_jwt_adapter] = lambda: jwt_adapter
    app.dependency_overrides[get_user_repository] = lambda: MagicMock()

    response = TestClient(app).get(url, params={"user_id": "1"}, headers=headers)

    assert response.status_code == 401
    assert use_case.mock_calls == []


@pytest.mark.parametrize(("url", "method"), _ENDPOINTS.items())
@pytest.mark.parametrize("role", [UserRole.USER, UserRole.ADMIN])
@pytest.mark.parametrize("params", [{}, {"user_id": "1"}], ids=["none", "other-user"])
def test_identity_comes_from_token_only(use_case, url, method, role, params):
    app = _app(use_case)
    app.dependency_overrides[get_current_user] = lambda: _user(role)

    response = TestClient(app).get(url, params=params)

    assert response.status_code == 200
    assert getattr(use_case, method).await_args.kwargs["user_id"] == "7"


def _requires_auth(route: APIRoute) -> bool:
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        if isinstance(dependant.call, SecurityBase):
            return True
        pending.extend(dependant.dependencies)
    return False


def test_every_history_route_requires_auth():
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert len(routes) >= len(_ENDPOINTS)
    assert [route.path for route in routes if not _requires_auth(route)] == []
