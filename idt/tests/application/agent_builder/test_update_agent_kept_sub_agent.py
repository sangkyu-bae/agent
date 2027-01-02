"""이미 붙어 있던 삭제된 하위의 보존과 새 추가 거부.

Design Ref: sub-agent-reference-integrity §3.5, §8.2 W1~W3 — 라우터부터 실제
UpdateAgentUseCase 까지 태운다. 저장소만 가짜다.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from src.api.routes.agent_builder_router import get_update_agent_use_case
from src.application.agent_builder.schemas import SubAgentConfigRequest
from src.application.agent_builder.sub_agent_worker_builder import SubAgentWorkerBuilder
from src.application.agent_builder.update_agent_use_case import UpdateAgentUseCase
from src.domain.agent_builder.schemas import AgentDefinition, WorkerDefinition

from tests.api.test_agent_builder_router import _make_client

NOW = datetime(2026, 12, 30, tzinfo=UTC)
OWNER = "1"


def _agent(
    agent_id, name, *workers, status="active", owner=OWNER, visibility="private",
):
    return AgentDefinition(
        id=agent_id, user_id=owner, name=name, description=f"{name} 설명",
        system_prompt="지침", flow_hint="", workers=list(workers),
        llm_model_id="m", status=status, visibility=visibility,
        created_at=NOW, updated_at=NOW,
    )


def _sub(ref, worker_id, description="역할"):
    return WorkerDefinition(
        tool_id=f"sub_agent_{ref}", worker_id=worker_id, description=description,
        sort_order=1, worker_type="sub_agent", ref_agent_id=ref,
    )


def _repo(*agents):
    by_id = {a.id: a for a in agents}
    repo = MagicMock()
    repo.find_by_id = AsyncMock(side_effect=lambda ref, _rid: by_id.get(ref))
    repo.update = AsyncMock(side_effect=lambda agent, _rid: agent)
    return repo


def _patch(repo, body):
    from src.interfaces.dependencies.auth import get_current_user

    perm_repo = MagicMock()
    perm_repo.find_by_collection_name = AsyncMock(return_value=None)
    use_case = UpdateAgentUseCase(
        repository=repo, perm_repo=perm_repo, logger=MagicMock(),
    )
    client = _make_client({
        get_update_agent_use_case: lambda: use_case,
        get_current_user: lambda: MagicMock(id=1, role=MagicMock(value="user")),
    })
    return client.patch("/api/v1/agents/a", json=body)


def _subs(agent):
    return [w for w in agent.workers if w.worker_type == "sub_agent"]


def _config(ref, description="역할"):
    return {"ref_agent_id": ref, "description": description}


def _parent(*subs):
    return _agent("a", "A", WorkerDefinition("tavily_search", "web", "검색", 0), *subs)


def test_rename_keeps_deleted_reference_and_settings():
    # Plan SC-4. 남의 비공개였더라도 삭제된 기존 참조는 권한을 다시 묻지 않는다
    parent = _parent(_sub("b", "sub_agent_B_0"))
    repo = _repo(parent, _agent("b", "B", status="deleted", owner="other"))
    resp = _patch(repo, {"name": "새 이름", "sub_agent_configs": [_config("b")]})
    assert resp.status_code == 200
    saved = repo.update.call_args.args[0]
    assert saved.name == "새 이름"
    assert [(w.ref_agent_id, w.description) for w in _subs(saved)] == [("b", "역할")]
    assert [w.tool_id for w in saved.workers if w.worker_type == "tool"] == [
        "tavily_search"
    ]


def test_deleted_reference_and_new_sub_agent_are_saved_together():
    parent = _parent(_sub("b", "sub_agent_same_0"))
    repo = _repo(
        parent, _agent("b", "same", status="deleted"), _agent("c", "same"),
    )
    resp = _patch(repo, {"sub_agent_configs": [_config("c"), _config("b")]})
    assert resp.status_code == 200
    subs = _subs(repo.update.call_args.args[0])
    assert [w.ref_agent_id for w in subs] == ["c", "b"]
    assert len({w.worker_id for w in subs}) == 2


def test_adding_deleted_agent_is_rejected_with_422():
    # Plan SC-5
    repo = _repo(_parent(), _agent("b", "비밀 이름", status="deleted", owner="other"))
    resp = _patch(repo, {"sub_agent_configs": [_config("b")]})
    assert resp.status_code == 422
    assert "삭제된 에이전트" in resp.json()["detail"]
    assert "비밀 이름" not in resp.text
    repo.update.assert_not_awaited()


def test_kept_deleted_reference_does_not_relax_other_checks():
    parent = _parent(_sub("b", "wb"), _sub("p", "wp"))
    repo = _repo(
        parent, _agent("b", "B", status="deleted"), _agent("p", "P", owner="other"),
    )
    resp = _patch(repo, {"sub_agent_configs": [_config("b"), _config("p")]})
    assert resp.status_code == 403


def test_kept_deleted_reference_counts_toward_limit():
    parent = _parent(_sub("b", "wb"))
    repo = _repo(
        parent, _agent("b", "B", status="deleted"),
        *(_agent(f"c{i}", f"C{i}") for i in range(3)),
    )
    configs = [_config("b"), *(_config(f"c{i}") for i in range(3))]
    resp = _patch(repo, {"sub_agent_configs": configs})
    assert resp.status_code >= 400
    repo.update.assert_not_awaited()


async def test_builder_rejects_deleted_by_default():
    # 생성 경로는 kept_ref_ids 를 넘기지 않으므로 항상 막힌다
    builder = SubAgentWorkerBuilder(
        repository=_repo(_agent("b", "B", status="deleted")), logger=MagicMock(),
    )
    with pytest.raises(ValueError, match="삭제된 에이전트"):
        await builder.build(
            configs=[SubAgentConfigRequest(ref_agent_id="b")], parent_user_id=OWNER,
            parent_department_ids=[], existing_tool_count=0, request_id="r",
        )


def test_create_api_rejects_deleted_sub_agent_with_422():
    # Plan SC-5
    from src.api.routes.agent_builder_router import get_create_agent_use_case
    from src.interfaces.dependencies.auth import get_current_user

    from tests.application.agent_builder.test_create_agent_use_case import (
        PROMPT,
        _make_sub_agent,
        _make_use_case_with_sub_agent,
    )

    sub = _make_sub_agent("sub-1", user_id=OWNER)
    sub.status = "deleted"
    use_case, *_ = _make_use_case_with_sub_agent(sub_agent=sub)
    resp = _make_client({
        get_create_agent_use_case: lambda: use_case,
        get_current_user: lambda: MagicMock(id=OWNER, role=MagicMock(value="user")),
    }).post("/api/v1/agents", json={
        "user_request": "테스트", "name": "새 에이전트", "user_id": OWNER,
        "system_prompt": PROMPT, "sub_agent_configs": [{"ref_agent_id": "sub-1"}],
    })
    assert resp.status_code == 422
    assert "삭제된 에이전트" in resp.text
