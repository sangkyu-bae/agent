"""POST /api/v1/agents/{id}/run 은 direct_answer 를 받지 않는다.

reference-direct-answer T14.

Design Ref: §7 — 내부 호출자(시장 분석 어댑터) 전용 opt-in. HTTP 로 켜지면 외부 요청이
supervisor·도구를 건너뛰는 실행 형태를 고를 수 있게 된다.
본문에서 버리고 OpenAPI 에서 뺀다.
"""

from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.api.routes.agent_builder_router import get_run_agent_use_case, router
from src.domain.agent_run.auth_context import AuthContext
from src.interfaces.dependencies.auth import get_auth_context


def _auth() -> AuthContext:
    return AuthContext(
        user_id=7, display_name="u", role="user",
        primary_department_id=None, primary_department_name=None,
        department_ids=(), department_names=(), permissions=frozenset(),
    )


def _app(uc) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_auth_context] = _auth
    app.dependency_overrides[get_run_agent_use_case] = lambda: uc
    return app


def _uc() -> AsyncMock:
    uc = AsyncMock()
    uc.execute = AsyncMock(return_value={
        "agent_id": "ag", "query": "q", "answer": "a", "tools_used": [],
        "request_id": "r", "session_id": "s",
    })
    return uc


def test_direct_answer_in_body_is_dropped():
    uc = _uc()
    resp = TestClient(_app(uc)).post(
        "/api/v1/agents/ag/run",
        json={"query": "q", "user_id": "7", "direct_answer": True,
              "reference_context": "자료"},
    )
    assert resp.status_code == 200
    body = uc.execute.call_args.args[1]
    assert body.direct_answer is False
    assert body.reference_context is None


def test_openapi_body_does_not_expose_direct_answer():
    schema = _app(_uc()).openapi()
    body_ref = schema["paths"]["/api/v1/agents/{agent_id}/run"]["post"]["requestBody"]
    name = body_ref["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    assert "direct_answer" not in schema["components"]["schemas"][name]["properties"]


def test_direct_answer_grounding_in_body_is_dropped():
    """direct-answer-grounding-policy T11: 판정 끄기도 HTTP 로는 못 한다."""
    uc = _uc()
    resp = TestClient(_app(uc)).post(
        "/api/v1/agents/ag/run",
        json={"query": "q", "user_id": "7", "direct_answer_grounding": False},
    )
    assert resp.status_code == 200
    assert uc.execute.call_args.args[1].direct_answer_grounding is True
    schema = _app(_uc()).openapi()
    body_ref = schema["paths"]["/api/v1/agents/{agent_id}/run"]["post"]["requestBody"]
    name = body_ref["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    props = schema["components"]["schemas"][name]["properties"]
    assert "direct_answer_grounding" not in props
