"""/api/v1/agents/pipeline 역할 분담 — wizard-role-subagents Design §3.3."""

from dataclasses import replace

from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RolePlan,
    RoleSplitMode,
)

from tests.api.test_agent_pipeline_router import StubPipeline, _created_items
from tests.api.test_agent_pipeline_router_kb_id import _URL, _client

ROLE = {
    "name": "시세 담당",
    "description": "주가를 분석",
    "tool_ids": ["mcp:kis:get_quote"],
    "instruction": "현재가를 조회한다",
}


def _plan() -> RolePlan:
    return RolePlan(
        mode=RoleSplitMode.SUGGESTED,
        roles=(
            RoleDraft("공시 담당", "공시 조사", ("mcp:dart:list",), "공시 지침"),
            RoleDraft("시세 담당", "주가 분석", ("mcp:kis:get_quote",), "시세 지침"),
        ),
        parent_tool_ids=("internal:document_generator", "mcp:news:search"),
        note="합침",
        direct_tool_ids=("mcp:news:search",),
    )


def test_roles_echo_is_forwarded_as_drafts() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(
        _URL,
        json={"user_request": "보고서", "roles_decided": True, "roles": [ROLE]},
    )
    assert resp.status_code == 200
    call = stub.calls[0]
    assert call["roles_decided"] is True
    assert call["roles"] == (
        RoleDraft(
            "시세 담당", "주가를 분석", ("mcp:kis:get_quote",), "현재가를 조회한다"
        ),
    )


def test_defaults_keep_existing_contract() -> None:
    stub = StubPipeline(_created_items())
    resp = _client(stub).post(_URL, json={"user_request": "보고서"})
    assert stub.calls[0]["roles_decided"] is False
    assert stub.calls[0]["roles"] == ()
    assert resp.json()["role_plan"] is None


def test_roles_proposed_response_carries_plan() -> None:
    items = _created_items()
    items[-1] = replace(items[-1], status="roles_proposed", role_plan=_plan())
    resp = _client(StubPipeline(items)).post(_URL, json={"user_request": "보고서"})
    body = resp.json()
    assert body["status"] == "roles_proposed"
    plan = body["role_plan"]
    assert plan["mode"] == "suggested"
    assert [r["name"] for r in plan["roles"]] == ["공시 담당", "시세 담당"]
    assert plan["roles"][1]["tool_ids"] == ["mcp:kis:get_quote"]
    assert plan["roles"][1]["instruction"] == "시세 지침"
    assert plan["parent_tool_ids"] == [
        "internal:document_generator", "mcp:news:search"]
    # wizard-tool-dependencies FR-09: 담당에 배정되지 않아 직접 쓰는 도구
    assert plan["direct_tool_ids"] == ["mcp:news:search"]
    assert plan["note"] == "합침"


def test_invalid_role_is_422() -> None:
    stub = StubPipeline(_created_items())
    bad = {**ROLE, "tool_ids": []}
    resp = _client(stub).post(
        _URL,
        json={"user_request": "보고서", "roles_decided": True, "roles": [bad]},
    )
    assert resp.status_code == 422


def test_intent_failed_status_is_serialized() -> None:
    """wizard-role-subagents 후속(A안): 의도 판정 실패 정지 상태."""
    items = _created_items()
    items[-1] = replace(items[-1], status="intent_failed")
    resp = _client(StubPipeline(items)).post(_URL, json={"user_request": "보고서"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "intent_failed"
