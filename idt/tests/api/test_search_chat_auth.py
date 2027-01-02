"""검색·질의·멀티턴 대화 API 인증.

로그인 없이 쓸 수 없고, 사용자를 구분하는 API 는 토큰의 사용자만 쓴다.
요청 본문에 다른 사람의 `user_id` 를 넣어도 쓰이지 않아야 한다.
"""
from dataclasses import dataclass
from typing import Callable
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.security.base import SecurityBase
from fastapi.testclient import TestClient
from src.api.routes import (
    conversation_router,
    hybrid_search_router,
    rag_agent_router,
    retrieval_router,
    routed_retrieval_router,
)
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.conversation.schemas import ConversationChatResponse
from src.domain.rag_agent.schemas import RAGAgentResponse
from src.domain.retrieval.schemas import RetrievalResult
from src.interfaces.dependencies.auth import (
    get_current_user,
    get_jwt_adapter,
    get_user_repository,
)


@dataclass(frozen=True)
class Endpoint:
    router: APIRouter
    use_case_dependency: Callable
    url: str
    body: dict


_CONVERSATION = Endpoint(
    conversation_router.router,
    conversation_router.get_conversation_use_case,
    "/api/v1/conversation/chat",
    {"session_id": "s-1", "message": "질문"},
)
_RETRIEVAL = Endpoint(
    retrieval_router.router,
    retrieval_router.get_retrieval_use_case,
    "/api/v1/retrieval/search",
    {"query": "질문"},
)
_RAG_AGENT = Endpoint(
    rag_agent_router.router,
    rag_agent_router.get_rag_agent_use_case,
    "/api/v1/rag-agent/query",
    {"query": "질문"},
)
_HYBRID = Endpoint(
    hybrid_search_router.router,
    hybrid_search_router.get_hybrid_search_use_case,
    "/api/v1/hybrid-search/search",
    {"query": "질문"},
)
_ROUTED = Endpoint(
    routed_retrieval_router.router,
    routed_retrieval_router.get_routed_retrieval_use_case,
    "/api/v1/retrieval/routed",
    {"query": "질문"},
)

_ALL = [_CONVERSATION, _RETRIEVAL, _RAG_AGENT, _HYBRID, _ROUTED]
# 사용자별로 동작이 달라지는 API → 유스케이스가 돌려주는 정상 응답
_PER_USER = [
    (
        _CONVERSATION,
        ConversationChatResponse(
            user_id="7", session_id="s-1", answer="답변",
            was_summarized=False, request_id="r-1",
        ),
    ),
    (
        _RETRIEVAL,
        RetrievalResult(
            query="질문", rewritten_query=None, documents=[],
            total_found=0, request_id="r-1",
        ),
    ),
    (
        _RAG_AGENT,
        RAGAgentResponse(
            query="질문", answer="답변", sources=[],
            used_internal_docs=False, request_id="r-1",
        ),
    ),
]


def _url(value) -> str | None:
    return value.url if isinstance(value, Endpoint) else None


def _app(endpoint: Endpoint, use_case: AsyncMock) -> tuple[FastAPI, MagicMock]:
    factory = MagicMock(return_value=use_case)
    app = FastAPI()
    app.include_router(endpoint.router)
    app.dependency_overrides[endpoint.use_case_dependency] = lambda: factory()
    return app, factory


@pytest.mark.parametrize("endpoint", _ALL, ids=_url)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer broken-token"},
        {"X-User-Id": "1", "X-User-Role": "admin"},
    ],
    ids=["no-token", "invalid-token", "forged-header"],
)
def test_unauthenticated_request_is_rejected(endpoint, headers):
    use_case = AsyncMock()
    app, factory = _app(endpoint, use_case)
    jwt_adapter = MagicMock()
    jwt_adapter.decode.side_effect = ValueError("invalid")
    app.dependency_overrides[get_jwt_adapter] = lambda: jwt_adapter
    app.dependency_overrides[get_user_repository] = lambda: MagicMock()

    response = TestClient(app).post(
        endpoint.url, json={**endpoint.body, "user_id": "1"}, headers=headers
    )

    assert response.status_code == 401
    assert use_case.mock_calls == []
    # 유스케이스 생성은 DB 세션·LLM 클라이언트를 잡으므로 인증이 먼저여야 한다
    factory.assert_not_called()


@pytest.mark.parametrize(("endpoint", "result"), _PER_USER, ids=_url)
@pytest.mark.parametrize("extra", [{}, {"user_id": "1"}], ids=["none", "other-user"])
def test_user_comes_from_token_only(endpoint, result, extra):
    use_case = AsyncMock()
    use_case.execute.return_value = result
    app, _ = _app(endpoint, use_case)
    app.dependency_overrides[get_current_user] = lambda: User(
        id=7, email="t@t.com", password_hash="h",
        role=UserRole.USER, status=UserStatus.APPROVED,
    )

    response = TestClient(app).post(endpoint.url, json={**endpoint.body, **extra})

    assert response.status_code == 200
    assert use_case.execute.await_args.args[0].user_id == "7"


def _requires_auth(route: APIRoute) -> bool:
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        if isinstance(dependant.call, SecurityBase):
            return True
        pending.extend(dependant.dependencies)
    return False


@pytest.mark.parametrize("endpoint", _ALL, ids=_url)
def test_every_route_requires_auth(endpoint):
    routes = [r for r in endpoint.router.routes if isinstance(r, APIRoute)]
    assert routes
    assert [r.path for r in routes if not _requires_auth(r)] == []
