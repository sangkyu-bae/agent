"""역할 계획 LLM 어댑터 — wizard-role-subagents Design §2.3, §6."""

import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace

from src.domain.agent_create_pipeline.roles import RoleSplitMode
from src.domain.llm_model.entity import LlmModel
from src.domain.tool_selection.schemas import ToolCandidate
from src.infrastructure.agent_create_pipeline.role_planner import (
    LLMRolePlanner,
    NullRolePlanner,
)

from tests.application.agent_create_pipeline.test_use_case import FakeLogger

CANDIDATES = (
    ToolCandidate(
        tool_id="mcp:dart:list_disclosures",
        name="list_disclosures",
        description="공시 목록",
    ),
    ToolCandidate(tool_id="mcp:kis:get_quote", name="get_quote", description="현재가"),
)


def _model() -> LlmModel:
    now = datetime.now(UTC)
    return LlmModel(
        id="m",
        provider="openai",
        model_name="gpt-test",
        display_name="m",
        description=None,
        api_key_env="OPENAI_API_KEY",
        max_tokens=None,
        is_active=True,
        is_default=True,
        created_at=now,
        updated_at=now,
    )


class FakeLLM:
    def __init__(self, content=None, error=None, delay=0.0):
        self.content, self.error, self.delay = content, error, delay
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return SimpleNamespace(content=self.content)


class FakeFactory:
    def __init__(self, llm):
        self.llm = llm

    def create(self, model, **kwargs):
        return self.llm


def _planner(llm, timeout=5.0):
    return LLMRolePlanner(
        llm_factory=FakeFactory(llm),
        llm_model=_model(),
        logger=FakeLogger(),
        timeout_sec=timeout,
    )


async def _plan(planner):
    return await planner.plan(
        user_request="공시 담당, 시세 담당으로 나눠줘",
        mode=RoleSplitMode.EXPLICIT,
        candidates=CANDIDATES,
        request_id="r",
    )


VALID = {
    "roles": [
        {
            "name": "공시 담당",
            "description": "공시 조사",
            "tool_ids": ["mcp:dart:list_disclosures"],
            "instruction": "공시를 조사한다",
        },
        {
            "name": "시세 담당",
            "description": "현재가 조회",
            "tool_ids": ["mcp:kis:get_quote"],
            "instruction": "현재가를 조회한다",
        },
    ]
}


async def test_parses_json_roles() -> None:
    llm = FakeLLM(json.dumps(VALID, ensure_ascii=False))
    result = await _plan(_planner(llm))
    assert not result.degraded
    assert [d.name for d in result.drafts] == ["공시 담당", "시세 담당"]
    assert result.drafts[0].tool_ids == ("mcp:dart:list_disclosures",)
    assert result.drafts[1].instruction == "현재가를 조회한다"
    # 프롬프트에 후보 도구(번호 표기, wizard-tool-dependencies)·요청 문장이 들어간다
    user_msg = llm.messages[-1][1]
    assert "[t2] get_quote" in user_msg and "시세 담당" in user_msg


async def test_parses_fenced_json() -> None:
    fenced = "```json\n" + json.dumps(VALID, ensure_ascii=False) + "\n```"
    result = await _plan(_planner(FakeLLM(fenced)))
    assert len(result.drafts) == 2


async def test_invalid_json_degrades() -> None:
    result = await _plan(_planner(FakeLLM("roles: none")))
    assert result.degraded and result.drafts == ()


async def test_wrong_shape_skips_bad_items() -> None:
    bad = {"roles": [{"name": "x"}, VALID["roles"][0], "oops"]}
    result = await _plan(_planner(FakeLLM(json.dumps(bad, ensure_ascii=False))))
    assert [d.name for d in result.drafts] == ["공시 담당"]


async def test_llm_error_degrades() -> None:
    result = await _plan(_planner(FakeLLM(error=RuntimeError("boom"))))
    assert result.degraded and "실패" in result.reason


async def test_timeout_degrades() -> None:
    result = await _plan(_planner(FakeLLM(json.dumps(VALID), delay=0.2), timeout=0.01))
    assert result.degraded and "시간" in result.reason


async def test_null_planner_degrades() -> None:
    result = await _plan(NullRolePlanner())
    assert result.degraded and result.drafts == ()
