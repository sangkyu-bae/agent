"""역할 계획기 번호 표기 — wizard-tool-dependencies Design §2.1 (T-7)."""
import json

import pytest

from tests.infrastructure.agent_create_pipeline.test_role_planner import (
    FakeLLM,
    _plan,
    _planner,
)


def _roles(*tool_lists):
    return json.dumps({"roles": [
        {"name": f"담당{i}", "description": "d", "tool_ids": list(tools),
         "instruction": "i"}
        for i, tools in enumerate(tool_lists)
    ]})


@pytest.mark.asyncio
async def test_t7_prompt_uses_alias_not_tool_id():
    llm = FakeLLM(content=_roles(["t1"], ["t2"]))
    await _plan(_planner(llm))
    user = llm.messages[1][1]
    assert "mcp:dart" not in user and "mcp:kis" not in user
    assert "[t1] list_disclosures — 공시 목록" in user
    assert "[t2] get_quote — 현재가" in user


@pytest.mark.asyncio
async def test_t7_alias_output_resolved():
    llm = FakeLLM(content=_roles(["t1"], ["T2", "t9"]))
    result = await _plan(_planner(llm))
    assert result.drafts[0].tool_ids == ("mcp:dart:list_disclosures",)
    # 모르는 번호는 원문 그대로 — RoleSplitPolicy 가 확정 도구 밖으로 버린다
    assert result.drafts[1].tool_ids == ("mcp:kis:get_quote", "t9")


@pytest.mark.asyncio
async def test_wrong_server_fixed_by_unique_name():
    llm = FakeLLM(content=_roles(["mcp:other:list_disclosures"], ["t2"]))
    result = await _plan(_planner(llm))
    assert result.drafts[0].tool_ids == ("mcp:dart:list_disclosures",)


@pytest.mark.asyncio
async def test_alias_in_instruction_text_becomes_tool_name():
    # module-5 실측: 지침에 "t6 도구" 가 그대로 남았다
    content = json.dumps({"roles": [
        {"name": "시세 t2 담당", "description": "[t2] 로 조회", "tool_ids": ["t2"],
         "instruction": "현재가는 t2 도구를 사용한다"},
    ]})
    result = await _plan(_planner(FakeLLM(content=content)))
    draft = result.drafts[0]
    assert draft.instruction == "현재가는 get_quote 도구를 사용한다"
    assert draft.description == "get_quote 로 조회"
    assert draft.name == "시세 get_quote 담당"
