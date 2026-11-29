"""document_theme_router — Design §4·§6 (UseCase fake, 에러 매핑·직렬화, 테스트 L1)."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.document_theme_router import (
    get_create_document_theme_use_case,
    get_delete_document_theme_use_case,
    get_get_document_theme_use_case,
    get_list_document_themes_use_case,
    get_update_document_theme_use_case,
    router,
)
from src.application.document_theme.schemas import (
    DocumentThemeDetail,
    DocumentThemeSummary,
    ListDocumentThemesResponse,
)
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.document_theme.exceptions import (
    DocumentThemeNotFoundError,
    InvalidThemeSpecError,
)
from src.domain.document_theme.schemas import ThemeSpec
from src.interfaces.dependencies.auth import get_current_user

BASE = "/api/v1/document-themes"


def _user() -> User:
    return User(email="a@t.com", password_hash="h", role=UserRole.USER,
                status=UserStatus.APPROVED, id=7)


def _detail(**overrides) -> DocumentThemeDetail:
    base = dict(
        id="theme-1", name="여신", description="", spec=ThemeSpec.default().to_dict(),
        logo_data_url=None, visibility="private", department_id=None, owner_user_id="7",
        can_edit=True, can_delete=True, usage_count=0,
        created_at="2026-11-27T00:00:00", updated_at="2026-11-27T00:00:00",
    )
    base.update(overrides)
    return DocumentThemeDetail(**base)


@pytest.fixture
def ucs():
    return {
        "create": AsyncMock(), "get": AsyncMock(), "list": AsyncMock(),
        "update": AsyncMock(), "delete": AsyncMock(),
    }


@pytest.fixture
def client(ucs):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_create_document_theme_use_case] = lambda: ucs["create"]
    app.dependency_overrides[get_get_document_theme_use_case] = lambda: ucs["get"]
    app.dependency_overrides[get_list_document_themes_use_case] = lambda: ucs["list"]
    app.dependency_overrides[get_update_document_theme_use_case] = lambda: ucs["update"]
    app.dependency_overrides[get_delete_document_theme_use_case] = lambda: ucs["delete"]
    return TestClient(app)


class TestCreate:
    def test_201_and_viewer_injected(self, client, ucs):
        ucs["create"].execute.return_value = _detail()
        res = client.post(BASE, json={"name": "여신", "spec": {"header_text": "대외비"}})
        assert res.status_code == 201
        assert res.json()["id"] == "theme-1"
        request, viewer_id, _ = ucs["create"].execute.call_args.args
        assert viewer_id == "7"
        assert request.spec == {"header_text": "대외비"}

    def test_422_on_domain_validation(self, client, ucs):
        ucs["create"].execute.side_effect = InvalidThemeSpecError("body_size_pt: 범위")
        res = client.post(BASE, json={"name": "x"})
        assert res.status_code == 422
        assert res.json()["detail"] == "body_size_pt: 범위"


class TestList:
    def test_get_with_query(self, client, ucs):
        ucs["list"].execute.return_value = ListDocumentThemesResponse(
            themes=[DocumentThemeSummary(
                id="theme-1", name="여신", description="", visibility="public",
                department_id=None, owner_user_id="7", has_logo=False, usage_count=2,
                can_edit=True, can_delete=True, updated_at="2026-11-27T00:00:00",
            )],
            total=1, page=1, size=50,
        )
        res = client.get(BASE, params={"scope": "accessible", "search": "여신"})
        assert res.status_code == 200
        assert res.json()["themes"][0]["usage_count"] == 2
        args = ucs["list"].execute.call_args.args
        assert args[:6] == ("7", "user", "accessible", "여신", 1, 50)

    def test_defaults_to_mine(self, client, ucs):
        ucs["list"].execute.return_value = ListDocumentThemesResponse(
            themes=[], total=0, page=1, size=50
        )
        client.get(BASE)
        assert ucs["list"].execute.call_args.args[2] == "mine"

    def test_size_bounds(self, client):
        assert client.get(BASE, params={"size": 0}).status_code == 422
        assert client.get(BASE, params={"size": 201}).status_code == 422

    def test_invalid_scope_is_422(self, client, ucs):
        ucs["list"].execute.side_effect = ValueError("scope: mine, accessible 중 하나")
        assert client.get(BASE, params={"scope": "all"}).status_code == 422


class TestGet:
    def test_200(self, client, ucs):
        ucs["get"].execute.return_value = _detail(usage_count=3)
        res = client.get(f"{BASE}/theme-1")
        assert res.status_code == 200 and res.json()["usage_count"] == 3
        assert ucs["get"].execute.call_args.args[:3] == ("theme-1", "7", "user")

    def test_404(self, client, ucs):
        ucs["get"].execute.side_effect = DocumentThemeNotFoundError("theme-1")
        assert client.get(f"{BASE}/theme-1").status_code == 404


class TestUpdate:
    def test_200_and_logo_tri_state_preserved(self, client, ucs):
        ucs["update"].execute.return_value = _detail()
        client.put(f"{BASE}/theme-1", json={"name": "새"})
        assert ucs["update"].execute.call_args.args[1].logo_specified is False
        client.put(f"{BASE}/theme-1", json={"logo_data_url": None})
        assert ucs["update"].execute.call_args.args[1].logo_specified is True

    def test_403(self, client, ucs):
        ucs["update"].execute.side_effect = PermissionError("x")
        assert client.put(f"{BASE}/theme-1", json={"name": "새"}).status_code == 403

    def test_404(self, client, ucs):
        ucs["update"].execute.side_effect = DocumentThemeNotFoundError("theme-1")
        assert client.put(f"{BASE}/theme-1", json={"name": "새"}).status_code == 404

    def test_422(self, client, ucs):
        ucs["update"].execute.side_effect = ValueError("name: 비어 있을 수 없습니다")
        assert client.put(f"{BASE}/theme-1", json={"name": " "}).status_code == 422


class TestDelete:
    def test_204(self, client, ucs):
        res = client.delete(f"{BASE}/theme-1")
        assert res.status_code == 204
        assert ucs["delete"].execute.call_args.args[:3] == ("theme-1", "7", "user")

    def test_403_404(self, client, ucs):
        ucs["delete"].execute.side_effect = PermissionError("x")
        assert client.delete(f"{BASE}/theme-1").status_code == 403
        ucs["delete"].execute.side_effect = DocumentThemeNotFoundError("theme-1")
        assert client.delete(f"{BASE}/theme-1").status_code == 404


# ── Preview (module-4, 테스트 #22) ──────────────────────────────────────

from src.api.routes.document_theme_router import get_preview_document_theme_use_case  # noqa: E402
from src.domain.document_extractor.exceptions import (  # noqa: E402
    McpConversionError,
    McpToolNotConfiguredError,
)


@pytest.fixture
def preview_client(ucs):
    ucs["preview"] = AsyncMock()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_preview_document_theme_use_case] = lambda: ucs["preview"]
    return TestClient(app)


class TestPreview:
    def test_returns_pdf_inline(self, preview_client, ucs):
        ucs["preview"].execute.return_value = b"%PDF-1.7 fake"
        res = preview_client.post(f"{BASE}/preview", json={"spec": {"header_text": "x"}})
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"].startswith("inline")
        assert res.content == b"%PDF-1.7 fake"
        assert ucs["preview"].execute.call_args.args[:2] == ({"header_text": "x"}, None)

    def test_route_not_shadowed_by_theme_id(self, preview_client, ucs):
        ucs["preview"].execute.return_value = b"%PDF"
        assert preview_client.post(f"{BASE}/preview", json={}).status_code == 200

    @pytest.mark.parametrize(
        "error, status",
        [
            (ValueError("body_size_pt: 범위"), 422),
            (McpToolNotConfiguredError("미구성"), 503),
            (McpConversionError("변환 실패"), 502),
        ],
    )
    def test_error_mapping(self, preview_client, ucs, error, status):
        ucs["preview"].execute.side_effect = error
        assert preview_client.post(f"{BASE}/preview", json={}).status_code == status
