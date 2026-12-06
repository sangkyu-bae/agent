"""kb-delete-cleanup Design §4 — KB 삭제 응답·관리자 일괄 정리 (C9)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.api.routes.knowledge_base_router import get_kb_cleanup_use_case, router
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.knowledge_base.cleanup import KbPurgeFailure, KbPurgeResult
from src.interfaces.dependencies.auth import get_current_user

KB_ID = "11111111-2222-3333-4444-555555555555"
BASE = "/api/v1/knowledge-bases"


def _user(role=UserRole.USER) -> User:
    return User(
        id=1, email="t@t.com", password_hash="h", role=role, status=UserStatus.APPROVED
    )


def _client(uc: AsyncMock, role=UserRole.USER) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_kb_cleanup_use_case] = lambda: uc
    app.dependency_overrides[get_current_user] = lambda: _user(role)
    return TestClient(app)


DONE = KbPurgeResult(KB_ID, 3, 9, 6, (), True, True)
PARTIAL = KbPurgeResult(
    KB_ID,
    1,
    3,
    2,
    (KbPurgeFailure("d2", "store_error"), KbPurgeFailure("d3", "busy")),
    False,
    False,
)


def test_c9_delete_reports_cleanup_counts():
    uc = AsyncMock()
    uc.delete_kb.return_value = DONE
    body = _client(uc).delete(f"{BASE}/{KB_ID}").json()
    assert body["kb_id"] == KB_ID
    assert (body["documents_deleted"], body["qdrant_chunks"], body["es_chunks"]) == (
        3,
        9,
        6,
    )
    assert body["failed_documents"] == 0
    assert body["collection_deleted"] is True and body["kb_deleted"] is True
    assert "remain" not in body["message"]


def test_c9_partial_failure_is_200_with_kb_kept():
    uc = AsyncMock()
    uc.delete_kb.return_value = PARTIAL
    resp = _client(uc).delete(f"{BASE}/{KB_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kb_deleted"] is False and body["failed_documents"] == 2
    assert "again" in body["message"]
    # Analysis G-3 — 실패 사유도 함께
    assert body["failed"] == [
        {"document_id": "d2", "reason": "store_error"},
        {"document_id": "d3", "reason": "busy"},
    ]


@pytest.mark.parametrize(
    ("exc", "status"),
    [(ValueError("Knowledge base x not found"), 404), (PermissionError("no"), 403)],
)
def test_c9_delete_errors(exc, status):
    uc = AsyncMock()
    uc.delete_kb.side_effect = exc
    assert _client(uc).delete(f"{BASE}/{KB_ID}").status_code == status


def test_c9_admin_cleanup_returns_results():
    uc = AsyncMock()
    uc.cleanup_deleted.return_value = [DONE, PARTIAL]
    resp = _client(uc, UserRole.ADMIN).post(
        f"{BASE}/admin/cleanup-deleted", json={"kb_ids": [KB_ID]}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_documents_deleted"] == 4 and body["total_failed"] == 2
    assert body["results"][1]["failed"] == [
        {"document_id": "d2", "reason": "store_error"},
        {"document_id": "d3", "reason": "busy"},
    ]
    assert uc.cleanup_deleted.await_args.args[1] == [KB_ID]


def test_c9_admin_cleanup_without_body_means_all_and_non_admin_is_403():
    uc = AsyncMock()
    uc.cleanup_deleted.return_value = []
    assert (
        _client(uc, UserRole.ADMIN).post(f"{BASE}/admin/cleanup-deleted").status_code
        == 200
    )
    assert uc.cleanup_deleted.await_args.args[1] is None
    uc.cleanup_deleted.side_effect = PermissionError("admin only")
    assert _client(uc).post(f"{BASE}/admin/cleanup-deleted").status_code == 403


def test_g7_admin_route_is_registered_before_other_post_routes():
    """Analysis G-7 — 정적 경로가 /{kb_id}/... POST 보다 먼저 등록된다."""
    posts = [r.path for r in router.routes if "POST" in getattr(r, "methods", set())]
    admin = posts.index(f"{BASE}/admin/cleanup-deleted")
    dynamic = [i for i, p in enumerate(posts) if "{kb_id}" in p]
    assert dynamic and admin < min(dynamic)
