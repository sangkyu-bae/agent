"""에이전트 수정(공개) 라우터의 KB_SCOPE_TOO_NARROW 매핑.

kb-scope-publish-sync §4.3, T-12. 기존 save_error_http_exception 은
"최대 허용" 문구를 409 로 낸다 — 상태 코드는 유지하고 detail 만 구조화.
"""

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.api.routes.agent_builder_router import get_update_agent_use_case, router
from src.domain.auth.entities import User, UserRole, UserStatus
from src.domain.knowledge_base.errors import KbScopeTooNarrowError
from src.interfaces.dependencies.auth import get_current_user

MESSAGE = (
    "컬렉션 scope 제한으로 visibility를 'department'로 설정할 수 없습니다. "
    "최대 허용: 'private'"
)


def _client(exc) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: User(
        email="u@t",
        password_hash="h",
        role=UserRole.USER,
        status=UserStatus.APPROVED,
        id=1,
    )
    uc = MagicMock()
    uc.execute = AsyncMock(side_effect=exc)
    app.dependency_overrides[get_update_agent_use_case] = lambda: uc
    return TestClient(app)


def test_t12_too_narrow_maps_to_structured_409():
    err = KbScopeTooNarrowError(
        MESSAGE,
        requested="department",
        max_visibility="private",
        required_scope="DEPARTMENT",
        target_department_id="d1",
        kbs=[
            {"kb_id": "kb-1", "name": "규정집", "scope": "PERSONAL", "can_change": True}
        ],
    )
    res = _client(err).patch("/api/v1/agents/a1", json={"visibility": "department"})
    assert res.status_code == 409
    assert res.json()["detail"] == {
        "code": "KB_SCOPE_TOO_NARROW",
        "message": MESSAGE,
        "requested_visibility": "department",
        "max_visibility": "private",
        "required_scope": "DEPARTMENT",
        "target_department_id": "d1",
        "kbs": [
            {"kb_id": "kb-1", "name": "규정집", "scope": "PERSONAL", "can_change": True}
        ],
    }


def test_plain_value_error_keeps_string_detail():
    res = _client(ValueError(MESSAGE)).patch(
        "/api/v1/agents/a1", json={"visibility": "department"}
    )
    assert res.status_code == 409 and res.json()["detail"] == MESSAGE  # 기존 계약
