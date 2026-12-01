"""실행 경로 infrastructure 생성기의 내부 LLM 호출은 INTERNAL_LLM_TAG 를 넘긴다.

Design Ref: agent-stream-noise-fix §4.1 (T-1~T-4) — 채팅 스트림은 이 태그가 붙은
호출만 거른다. 태그가 없으면 엑셀 계획 JSON·슬롯 JSON·검색 판정 JSON이 실행 중
채팅에 그대로 흐른다(2026-12-01 화면 시연).
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.search_decision.schemas import WebSearchDecision
from src.infrastructure.excel_generator.generator import ExcelGenerator
from src.infrastructure.search_decision.adapter import LLMSearchDecisionAdapter

from tests.infrastructure.document_extractor.test_composer import (
    FakeLLM as FakeComposeLLM,
)
from tests.infrastructure.document_extractor.test_composer import (
    _compose,
    _composer,
)
from tests.infrastructure.document_extractor.test_slot_extractor import (
    VALID_SLOTS_JSON,
    _extractor,
)


class _CapturingLLM:
    def __init__(self) -> None:
        self.configs: list[dict] = []

    async def ainvoke(self, messages, config=None):
        self.configs.append(config or {})
        return MagicMock(content="{}")


@pytest.mark.asyncio
async def test_excel_generator_plan_call_is_internal():
    llm = _CapturingLLM()
    await ExcelGenerator._invoke(llm, [], "excel_plan", "rid-1")
    config = llm.configs[0]
    assert INTERNAL_LLM_TAG in config["tags"]
    # 기존 추적 필드 유지
    assert config["run_name"] == "excel_plan"
    assert config["metadata"] == {"request_id": "rid-1"}


@pytest.mark.asyncio
async def test_document_composer_llm_call_is_internal():
    # Analysis G-1: 반환값이 아니라 실제 ainvoke 로 넘어간 config 를 본다.
    llm = FakeComposeLLM([json.dumps(
        {"loan_amount": "5억 원", "opinion": "소견"}, ensure_ascii=False,
    )])
    composer, _ = _composer()
    await _compose(composer, llm)
    config = llm.configs[0]
    assert INTERNAL_LLM_TAG in config["tags"]
    assert "compose" in config["tags"]


@pytest.mark.asyncio
async def test_slot_extractor_llm_call_is_internal():
    extractor, llm = _extractor([VALID_SLOTS_JSON])
    await extractor.extract("<p>양식</p>", "rid-1")
    config = llm.configs[0]
    assert INTERNAL_LLM_TAG in config["tags"]


@pytest.mark.asyncio
async def test_search_decision_call_is_internal():
    with patch("src.infrastructure.search_decision.adapter.ChatOpenAI"):
        adapter = LLMSearchDecisionAdapter(logger=Mock())
    adapter._chain = Mock()
    adapter._chain.ainvoke = AsyncMock(
        return_value=WebSearchDecision(needs_web_search=False),
    )
    await adapter.decide("q", "analysis", "rid-1")
    config = adapter._chain.ainvoke.await_args.kwargs["config"]
    assert INTERNAL_LLM_TAG in config["tags"]
