"""web-search-freshness Design §4.1 — 기간 조건은 에이전트용 도구에만 노출 (T17)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from src.infrastructure.agent_builder.tool_factory import ToolFactory
from src.infrastructure.web_search.schemas import TavilyAgentSearchInput
from src.infrastructure.web_search.tavily_tool import TavilySearchTool


def _tool(**kwargs) -> TavilySearchTool:
    tool = TavilySearchTool(api_key="test-key", **kwargs)
    tool._client = MagicMock()
    tool._client.search.return_value = {"results": []}
    return tool


def test_default_schema_hides_time_range():
    """SC-5: 일반 채팅 LLM 이 보는 스키마는 그대로다."""
    assert "time_range" not in _tool().args


async def test_agent_tool_forwards_time_range():
    tool = _tool(args_schema=TavilyAgentSearchInput)
    await tool.ainvoke({"query": "기준금리", "max_results": 5, "time_range": "month"})
    assert tool._client.search.call_args.kwargs["time_range"] == "month"


@pytest.mark.parametrize("schema", [None, TavilyAgentSearchInput])
async def test_time_range_is_omitted_by_default(schema):
    tool = _tool(**({"args_schema": schema} if schema else {}))
    await tool.ainvoke({"query": "기준금리", "max_results": 5})
    assert "time_range" not in tool._client.search.call_args.kwargs


def test_sync_run_forwards_time_range():
    tool = _tool(args_schema=TavilyAgentSearchInput)
    tool.invoke({"query": "기준금리", "time_range": "week"})
    assert tool._client.search.call_args.kwargs["time_range"] == "week"


def test_factory_builds_agent_tool_with_time_range():
    factory = ToolFactory(logger=MagicMock(), tavily_api_key="test-key")
    assert "time_range" in factory.create("tavily_search").args
