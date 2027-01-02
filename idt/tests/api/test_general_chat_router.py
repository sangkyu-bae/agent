"""API router tests for general_chat (UseCase mock)."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.api.routes.general_chat_router import get_general_chat_use_case, router
from src.domain.agent_run.auth_context import AuthContext
from src.domain.general_chat.schemas import GeneralChatResponse
from src.interfaces.dependencies.auth import (
    get_assemble_auth_context_use_case,
    get_auth_context,
    get_jwt_adapter,
    get_user_repository,
)

_AUTH_CTX = AuthContext(
    user_id=7,
    display_name="테스트",
    role="user",
    primary_department_id=None,
    primary_department_name=None,
    department_ids=(),
    department_names=(),
    permissions=frozenset(),
)


def _make_fake_response(**kwargs) -> GeneralChatResponse:
    defaults = dict(
        user_id="7",
        session_id="s1",
        answer="답변",
        tools_used=[],
        sources=[],
        was_summarized=False,
        request_id="req-1",
    )
    defaults.update(kwargs)
    return GeneralChatResponse(**defaults)


def _make_client(use_case=None):
    app = FastAPI()
    app.include_router(router)

    mock_uc = use_case or AsyncMock()
    if use_case is None:
        mock_uc.execute.return_value = _make_fake_response()

    app.dependency_overrides[get_general_chat_use_case] = lambda: mock_uc
    app.dependency_overrides[get_auth_context] = lambda: _AUTH_CTX

    return TestClient(app), mock_uc


# ── TC 1-8 ──────────────────────────────────────────────────────────────────

def test_post_chat_200_ok():
    """TC-1: POST /api/v1/chat 정상 응답 200."""
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/chat",
        json={"message": "안녕"},
        headers={"Authorization": "Bearer token"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["answer"] == "답변"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer broken-token"},
        {"X-User-Id": "1", "X-User-Role": "admin"},
    ],
    ids=["no-token", "invalid-token", "forged-header"],
)
def test_post_chat_unauthenticated_401(headers):
    """TC-2: 토큰이 없거나 잘못되면 401 이고 유스케이스를 만들지 않는다."""
    factory = MagicMock()
    jwt_adapter = MagicMock()
    jwt_adapter.decode.side_effect = ValueError("invalid")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_general_chat_use_case] = lambda: factory()
    app.dependency_overrides[get_jwt_adapter] = lambda: jwt_adapter
    app.dependency_overrides[get_user_repository] = lambda: MagicMock()
    app.dependency_overrides[get_assemble_auth_context_use_case] = (
        lambda: AsyncMock()
    )

    resp = TestClient(app).post(
        "/api/v1/chat", json={"message": "안녕"}, headers=headers
    )

    assert resp.status_code == 401
    factory.assert_not_called()


@pytest.mark.parametrize("extra", [{}, {"user_id": "1"}], ids=["none", "other-user"])
def test_user_comes_from_token_only(extra):
    """본문에 다른 사람의 user_id 를 넣어도 토큰의 사용자로 대화한다."""
    client, mock_uc = _make_client()

    resp = client.post(
        "/api/v1/chat",
        json={"session_id": "s1", "message": "질문", "top_k": 3, **extra},
    )

    assert resp.status_code == 200
    call = mock_uc.execute.await_args
    assert call.args[0].model_dump() == {
        "user_id": "7", "session_id": "s1", "message": "질문", "top_k": 3,
    }
    assert call.kwargs["auth_ctx"] is _AUTH_CTX


def test_post_chat_missing_message_422():
    """TC-3: 필수 필드 message 누락 → 422."""
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/chat",
        json={"session_id": "s1"},
        headers={"Authorization": "Bearer token"},
    )
    assert resp.status_code == 422


def test_langsmith_called_on_request():
    """TC-4: LangSmith langsmith() — UseCase execute() 시 호출 확인."""
    client, mock_uc = _make_client()
    # UseCase.execute가 호출되면 langsmith()가 내부에서 호출됨
    # UseCase 자체는 mock이므로 호출 여부만 확인
    resp = client.post(
        "/api/v1/chat",
        json={"message": "질문"},
        headers={"Authorization": "Bearer token"},
    )
    assert resp.status_code == 200
    mock_uc.execute.assert_called_once()


def test_top_k_default_5():
    """TC-5: top_k 미전송 시 기본값 5 사용."""
    client, mock_uc = _make_client()
    client.post(
        "/api/v1/chat",
        json={"message": "질문"},
        headers={"Authorization": "Bearer token"},
    )
    call_args = mock_uc.execute.call_args
    request_obj = call_args[0][0]
    assert request_obj.top_k == 5


def test_session_id_in_response():
    """TC-6: session_id가 응답에 포함."""
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/chat",
        json={"message": "질문"},
        headers={"Authorization": "Bearer token"},
    )
    assert "session_id" in resp.json()


def test_tools_used_empty_array():
    """TC-7: tools_used 빈 배열 응답 — 정상 직렬화."""
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/chat",
        json={"message": "질문"},
        headers={"Authorization": "Bearer token"},
    )
    assert resp.json()["tools_used"] == []


def test_sources_empty_array():
    """TC-8: sources 빈 배열 응답 — 정상 직렬화."""
    client, _ = _make_client()
    resp = client.post(
        "/api/v1/chat",
        json={"message": "질문"},
        headers={"Authorization": "Bearer token"},
    )
    assert resp.json()["sources"] == []
