"""Fix 탭 도구 유실 보정 — wizard-tool-dependencies Design §2.2 (T-12~T-14, SC-4·5)."""
import pytest
from src.application.agent_composer.composer import _WorkerOutput
from src.application.agent_composer.schemas import (
    ComposeAgentRequest,
    ComposeCurrentConfig,
)

from tests.application.agent_composer.test_compose_agent_use_case import (
    _make_output,
    _make_use_case,
    _mcp_catalog_entry,
)


def _search_only():
    return _make_output([
        _WorkerOutput(tool_id="tavily_search", worker_id="search",
                      description="검색", sort_order=0),
    ])


def _request(text: str, tool_ids: list[str]) -> ComposeAgentRequest:
    return ComposeAgentRequest(
        user_request=text,
        current_config=ComposeCurrentConfig(name="a", system_prompt="p",
                                            tool_ids=tool_ids),
    )


@pytest.mark.asyncio
async def test_t12_lost_tool_restored_with_note():
    # Plan SC-4
    use_case, _, _, _ = _make_use_case(
        _search_only(), catalog_entries=[_mcp_catalog_entry("get_quote")])
    result = await use_case.execute(
        _request("도구는 그대로 두고 프롬프트만 간결하게",
                 ["tavily_search", "internal:document_generator",
                  "mcp:srv-1:get_quote"]),
        "req-1",
    )
    assert result.tool_ids == [
        "tavily_search", "document_generator", "mcp:srv-1:get_quote"]
    assert "유지한 도구:" in result.notes
    assert "get_quote" in result.notes


@pytest.mark.asyncio
async def test_t13_removal_intent_not_restored():
    # Plan SC-5
    use_case, _, _, _ = _make_use_case(_search_only())
    result = await use_case.execute(
        _request("문서 생성 도구는 빼줘",
                 ["tavily_search", "internal:document_generator"]),
        "req-1",
    )
    assert result.tool_ids == ["tavily_search"]
    assert "빠진 도구:" in result.notes
    assert "유지한 도구" not in result.notes


@pytest.mark.asyncio
async def test_lost_tool_not_in_candidates_reported_not_restored():
    use_case, _, _, _ = _make_use_case(_search_only())
    result = await use_case.execute(
        _request("프롬프트만", ["tavily_search", "mcp:gone:old_tool"]), "req-1")
    assert result.tool_ids == ["tavily_search"]
    assert "빠진 도구: mcp:gone:old_tool" in result.notes


@pytest.mark.asyncio
async def test_t14_no_current_config_no_restore():
    use_case, _, _, _ = _make_use_case(_search_only())
    result = await use_case.execute(
        ComposeAgentRequest(user_request="검색 에이전트"), "req-1")
    assert result.tool_ids == ["tavily_search"]
    assert "유지한 도구" not in result.notes
    assert "빠진 도구" not in result.notes
