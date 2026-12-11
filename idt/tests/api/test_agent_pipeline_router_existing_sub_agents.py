"""/api/v1/agents/pipeline 기존 에이전트 하위 추천 — Design §4.2."""

from dataclasses import replace

from src.domain.agent_create_pipeline.sub_agent_match import (
    ExistingSubAgentEcho,
    SubAgentSuggestion,
)

from tests.api.test_agent_pipeline_router import StubPipeline, _created_items
from tests.api.test_agent_pipeline_router_kb_id import _URL, _client

LOAN = SubAgentSuggestion(
    agent_id="ag-loan", name="여신규정 담당", description="여신 내규 답변",
    source_type="owned", task="규정 조항 확인",
)


def test_existing_echo_is_forwarded() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(_URL, json={
        "user_request": "보고서",
        "existing_sub_agents": [{"agent_id": "ag-loan", "task": "조항"}],
    })
    assert resp.status_code == 200
    assert stub.calls[0]["existing_sub_agents"] == (
        ExistingSubAgentEcho(agent_id="ag-loan", task="조항"),
    )


def test_defaults_keep_existing_contract() -> None:
    stub = StubPipeline(_created_items())
    body = _client(stub).post(_URL, json={"user_request": "보고서"}).json()
    assert stub.calls[0]["existing_sub_agents"] == ()
    assert body["sub_agent_suggestions"] == []
    assert body["existing_sub_agents"] == []


def test_suggestions_and_confirmed_are_serialized() -> None:
    items = _created_items()
    items[-1] = replace(
        items[-1], status="tools_proposed",
        sub_agent_suggestions=(LOAN,), existing_sub_agents=(LOAN,),
    )
    body = _client(StubPipeline(items)).post(
        _URL, json={"user_request": "보고서"}
    ).json()
    expected = {
        "agent_id": "ag-loan", "name": "여신규정 담당",
        "description": "여신 내규 답변", "source_type": "owned",
        "task": "규정 조항 확인",
    }
    assert body["sub_agent_suggestions"] == [expected]
    assert body["existing_sub_agents"] == [expected]


def test_too_many_existing_is_422() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(_URL, json={
        "user_request": "보고서",
        "existing_sub_agents": [{"agent_id": f"a{i}"} for i in range(4)],
    })
    assert resp.status_code == 422


def test_task_too_long_is_422() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(_URL, json={
        "user_request": "보고서",
        "existing_sub_agents": [{"agent_id": "a", "task": "가" * 201}],
    })
    assert resp.status_code == 422
