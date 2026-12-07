"""Fix 탭 내부 도구 유지 — builder-doc-type-guard Design §2.1 (T-11, T-12).

폼은 `internal:document_generator`(카탈로그 표기)를 current_config 로 보낸다.
실LLM 재현(3/3): 표기를 그대로 돌려줘 "후보에 없는 도구 제외"로 지워졌다.
"""
import pytest
from src.application.agent_composer.composer import _WorkerOutput
from src.application.agent_composer.schemas import (
    ComposeAgentRequest,
    ComposeCurrentConfig,
)

from tests.application.agent_composer.test_agent_composer import (
    _candidates,
    _make_composer,
)
from tests.application.agent_composer.test_compose_agent_use_case import (
    _make_output,
    _make_use_case,
)


@pytest.mark.asyncio
async def test_t11_current_config_block_uses_candidate_notation():
    composer, mock_llm, _ = _make_composer()
    await composer.compose(
        "프롬프트만 간결하게",
        _candidates(),
        "req-1",
        current_config=ComposeCurrentConfig(
            name="보고서",
            system_prompt="p",
            tool_ids=["internal:document_generator", "mcp:srv:fetch"],
        ),
    )
    system = next(
        m for m in mock_llm.ainvoke.call_args[0][0] if m["role"] == "system"
    )["content"]
    tools_line = next(
        line for line in system.splitlines() if line.startswith("- 사용 중 도구:")
    )
    assert "internal:" not in tools_line
    assert "document_generator" in tools_line
    assert "mcp:srv:fetch" in tools_line


@pytest.mark.asyncio
async def test_t12_internal_prefixed_worker_kept():
    output = _make_output([
        _WorkerOutput(tool_id="tavily_search", worker_id="search",
                      description="검색", sort_order=0),
        _WorkerOutput(tool_id="internal:document_generator", worker_id="report",
                      description="보고서", sort_order=1),
    ])
    use_case, _, _, _ = _make_use_case(output)
    result = await use_case.execute(
        ComposeAgentRequest(user_request="프롬프트만 간결하게"), "req-1"
    )
    assert result.tool_ids == ["tavily_search", "document_generator"]
    assert "후보에 없는 도구 제외" not in result.notes


@pytest.mark.asyncio
async def test_t12_real_hallucination_still_dropped():
    output = _make_output([
        _WorkerOutput(tool_id="tavily_search", worker_id="search",
                      description="검색", sort_order=0),
        _WorkerOutput(tool_id="internal:no_such_tool", worker_id="x",
                      description="x", sort_order=1),
    ])
    use_case, _, _, _ = _make_use_case(output)
    result = await use_case.execute(
        ComposeAgentRequest(user_request="요청"), "req-1"
    )
    assert result.tool_ids == ["tavily_search"]
    assert "후보에 없는 도구 제외: internal:no_such_tool" in result.notes
