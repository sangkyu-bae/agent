"""MCP 동기화가 도구별 입력 인자 요약을 싣는다.

wizard-tool-dependencies §2.1 (T-11).
"""
import pytest

from tests.application.tool_catalog.test_sync_preserves_category import (
    FakeToolCatalogRepo,
    _make_server,
    _make_tool,
    _make_use_case,
)


def _tool(name: str, schema):
    tool = _make_tool(name)
    tool.mcp_input_schema = schema
    return tool


@pytest.mark.asyncio
async def test_sync_attaches_args_summary_from_input_schema():
    repo = FakeToolCatalogRepo()
    schema = {
        "properties": {"symbol": {"type": "string", "description": "6자리 종목코드"}},
        "required": ["symbol"],
    }
    use_case = _make_use_case(
        repo, _make_server(), [_tool("get_quote", schema), _tool("ping", {})]
    )
    await use_case.execute(None, "r")
    by_id = {e.tool_id: e for e in repo.upsert_calls}
    assert by_id["mcp:srv-1:get_quote"].args_summary == "symbol — 6자리 종목코드 (필수)"
    assert by_id["mcp:srv-1:ping"].args_summary is None


@pytest.mark.asyncio
async def test_sync_uses_tool_description_args_section():
    # Check I-1: inputSchema 에 설명이 없으면 도구 설명의 Args: 절로 보충
    repo = FakeToolCatalogRepo()
    tool = _tool("get_quote", {"properties": {"symbol": {"type": "string"}},
                               "required": ["symbol"]})
    tool.description = "현재가 조회.\n\nArgs:\n    symbol: 6자리 종목코드\n"
    use_case = _make_use_case(repo, _make_server(), [tool])
    await use_case.execute(None, "r")
    assert repo.upsert_calls[0].args_summary == "symbol — 6자리 종목코드 (필수)"
