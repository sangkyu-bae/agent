"""document_generator_router — builder-doc-type-guard Design §4 (T-13)."""
from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.api.routes.document_generator_router import (
    get_draft_generation_outline_use_case,
    router,
)
from src.application.document_generator.schemas import (
    OutlineDraftResponse,
    OutlineSectionDto,
)
from src.domain.auth.entities import User, UserRole, UserStatus
from src.interfaces.dependencies.auth import get_current_user

PATH = "/api/v1/document-generator/outline-draft"


def _user() -> User:
    return User(
        email="t@t.com", password_hash="h",
        role=UserRole.USER, status=UserStatus.APPROVED, id=7,
    )


def _app(use_case, authed=True) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    if authed:
        app.dependency_overrides[get_current_user] = lambda: _user()
    app.dependency_overrides[get_draft_generation_outline_use_case] = (
        lambda: use_case
    )
    return app


def _use_case():
    uc = MagicMock()
    uc.execute = AsyncMock(return_value=OutlineDraftResponse(
        name="보고서", description="", output_format="docx", degraded=False,
        sections=[OutlineSectionDto(title="개요", guidance="요약")],
    ))
    return uc


def test_t13_success_shape():
    uc = _use_case()
    res = TestClient(_app(uc)).post(PATH, json={"user_request": "보고서 만들어줘"})
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "name": "보고서", "description": "", "output_format": "docx",
        "degraded": False, "sections": [{"title": "개요", "guidance": "요약"}],
    }
    uc.execute.assert_awaited_once()


def test_t13_unauthenticated_rejected():
    res = TestClient(_app(_use_case(), authed=False)).post(
        PATH, json={"user_request": "보고서"}
    )
    assert res.status_code in (401, 403)


def test_t13_empty_request_422():
    res = TestClient(_app(_use_case())).post(PATH, json={"user_request": ""})
    assert res.status_code == 422


def test_t13_too_long_request_422():
    res = TestClient(_app(_use_case())).post(
        PATH, json={"user_request": "가" * 1001}
    )
    assert res.status_code == 422
