"""이 에이전트를 하위로 쓰는 에이전트 조회 — 권한과 비공개 이름 보호.

Design Ref: sub-agent-reference-integrity §4.2, §8.2 A1~A3·U4
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from src.api.routes.agent_builder_router import get_agent_usages_use_case
from src.application.agent_builder.get_agent_usages_use_case import (
    GetAgentUsagesUseCase,
)
from src.domain.agent_builder.schemas import AgentDefinition
from src.domain.agent_builder.sub_agent_reference import AgentUsageRef, split_usages

from tests.api.test_agent_builder_router import _make_client

NOW = datetime(2026, 12, 30, tzinfo=UTC)
REFS = [
    AgentUsageRef("p1", "내 도우미", "1"),
    AgentUsageRef("p2", "남의 비밀 봇", "2"),
    AgentUsageRef("p3", "주간 보고", "1"),
    AgentUsageRef("p4", "또 다른 봇", "3"),
]


def _agent(status="active", owner="1"):
    return AgentDefinition(
        id="b", user_id=owner, name="B", description="", system_prompt="p",
        flow_hint="", workers=[], llm_model_id="m", status=status,
        created_at=NOW, updated_at=NOW,
    )


def _get(agent, *, refs=REFS, user_id=1, role="user"):
    from src.interfaces.dependencies.auth import get_current_user

    repo = MagicMock(find_by_id=AsyncMock(return_value=agent))
    reader = MagicMock(find_parents=AsyncMock(return_value=refs))
    use_case = GetAgentUsagesUseCase(repo, reader, MagicMock())
    client = _make_client({
        get_agent_usages_use_case: lambda: use_case,
        get_current_user: lambda: MagicMock(id=user_id, role=MagicMock(value=role)),
    })
    return client.get("/api/v1/agents/b/usages"), reader


def test_split_keeps_only_my_agents():
    owned, others = split_usages(REFS, "1")
    assert [r.agent_id for r in owned] == ["p1", "p3"]
    assert others == 2


def test_owner_sees_own_names_and_count_of_others():
    # Plan SC-6
    resp, _ = _get(_agent())
    assert resp.status_code == 200
    assert resp.json() == {
        "owned": [
            {"agent_id": "p1", "name": "내 도우미"},
            {"agent_id": "p3", "name": "주간 보고"},
        ],
        "other_count": 2,
    }


@pytest.mark.parametrize(("user_id", "role"), [(1, "user"), (9, "admin")])
def test_other_owners_names_and_ids_never_leak(user_id, role):
    resp, _ = _get(_agent(), user_id=user_id, role=role)
    assert resp.status_code == 200
    for secret in ("남의 비밀 봇", "또 다른 봇", "p2", "p4"):
        assert secret not in resp.text


def test_unused_agent_returns_empty():
    resp, _ = _get(_agent(), refs=[])
    assert resp.json() == {"owned": [], "other_count": 0}


def test_without_delete_permission_is_403_and_does_not_query():
    resp, reader = _get(_agent(owner="2"))
    assert resp.status_code == 403
    reader.find_parents.assert_not_awaited()


@pytest.mark.parametrize("agent", [None, _agent(status="deleted")])
def test_missing_or_deleted_agent_is_404(agent):
    resp, _ = _get(agent)
    assert resp.status_code == 404


def test_requires_login():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from src.api.routes.agent_builder_router import router
    from src.interfaces.dependencies.auth import (
        get_current_user,
        get_jwt_adapter,
        get_user_repository,
    )

    route = next(r for r in router.routes if r.path.endswith("/usages"))
    assert get_current_user in [d.call for d in route.dependant.dependencies]
    app = FastAPI()
    app.include_router(router)
    # 토큰이 없으면 401 이 나야 한다. 인증 부품이 미주입이어서 난 500 과 구분한다
    app.dependency_overrides[get_agent_usages_use_case] = MagicMock
    app.dependency_overrides[get_jwt_adapter] = MagicMock
    app.dependency_overrides[get_user_repository] = MagicMock
    resp = TestClient(app, raise_server_exceptions=False).get(
        "/api/v1/agents/b/usages"
    )
    assert resp.status_code == 401
