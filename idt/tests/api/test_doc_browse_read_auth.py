"""컬렉션 문서 목록·청크 조회 인증.

청크 응답에는 문서 본문이 들어 있으므로 로그인한 사용자만 조회할 수 있어야 한다.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.security.base import SecurityBase
from fastapi.testclient import TestClient
from src.api.routes.doc_browse_router import (
    get_chunks_use_case,
    get_list_documents_use_case,
    router,
)
from src.interfaces.dependencies.auth import (
    get_jwt_adapter,
    get_user_repository,
)

LIST_URL = "/api/v1/collections/col/documents"
CHUNKS_URL = "/api/v1/collections/col/documents/doc-1/chunks"


@pytest.fixture
def use_case_factory() -> MagicMock:
    """유스케이스 팩토리 — 인증 전에 불리면 안 된다."""
    use_case = MagicMock()
    use_case.execute = AsyncMock()
    return MagicMock(return_value=use_case)


@pytest.fixture
def client(use_case_factory) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_list_documents_use_case] = lambda: use_case_factory()
    app.dependency_overrides[get_chunks_use_case] = lambda: use_case_factory()

    jwt_adapter = MagicMock()
    jwt_adapter.decode.side_effect = ValueError("invalid")
    app.dependency_overrides[get_jwt_adapter] = lambda: jwt_adapter
    app.dependency_overrides[get_user_repository] = lambda: MagicMock()
    return TestClient(app)


@pytest.mark.parametrize("url", [LIST_URL, CHUNKS_URL])
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer broken-token"},
        {"X-User-Id": "1", "X-User-Role": "admin"},
    ],
    ids=["no-token", "invalid-token", "forged-header"],
)
def test_unauthenticated_read_is_rejected(client, use_case_factory, url, headers):
    response = client.get(url, headers=headers)

    assert response.status_code == 401
    use_case_factory.assert_not_called()


def _requires_auth(route: APIRoute) -> bool:
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        if isinstance(dependant.call, SecurityBase):
            return True
        pending.extend(dependant.dependencies)
    return False


def test_every_document_route_requires_auth():
    """이 라우터에 엔드포인트가 추가돼도 인증 없이 열리지 않게 한다."""
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes
    assert [route.path for route in routes if not _requires_auth(route)] == []
