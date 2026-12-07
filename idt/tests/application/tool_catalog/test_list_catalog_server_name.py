"""도구 목록 응답의 MCP 서버 이름 — tool-recommendation-coverage module-5 화면 발견.

위저드 "같은 서버 도구" 묶음 제목이 UUID 로 나왔다: 응답에 mcp_server_name 이
없었다(프론트 타입에만 있음). 서버 등록 정보에서 이름을 채운다.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from src.application.tool_catalog.list_tool_catalog_use_case import (
    ListToolCatalogUseCase,
)
from src.domain.tool_catalog.entity import ToolCatalogEntry

_SERVER = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"


def _entry(tool_id: str, source: str, server_id: str | None) -> ToolCatalogEntry:
    now = datetime.now(UTC)
    return ToolCatalogEntry(
        id=tool_id, tool_id=tool_id, source=source, name=tool_id.rsplit(":", 1)[-1],
        description="", mcp_server_id=server_id, created_at=now, updated_at=now,
    )


def _repo():
    repo = MagicMock()
    repo.list_active = AsyncMock(return_value=[
        _entry(f"mcp:{_SERVER}:get_quote", "mcp", _SERVER),
        _entry("internal:excel_export", "internal", None),
    ])
    return repo


async def test_mcp_tools_carry_server_name():
    servers = MagicMock()
    servers.find_all_active = AsyncMock(
        return_value=[SimpleNamespace(id=_SERVER, name="mcp-kis-server")]
    )
    uc = ListToolCatalogUseCase(
        repository=_repo(), logger=MagicMock(), server_repository=servers
    )
    result = await uc.execute("req")
    mcp, internal = result.tools
    assert mcp.mcp_server_name == "mcp-kis-server"
    assert internal.mcp_server_name is None


async def test_server_lookup_failure_still_lists_tools():
    servers = MagicMock()
    servers.find_all_active = AsyncMock(side_effect=RuntimeError("db"))
    logger = MagicMock()
    uc = ListToolCatalogUseCase(
        repository=_repo(), logger=logger, server_repository=servers
    )
    result = await uc.execute("req")
    assert len(result.tools) == 2
    assert result.tools[0].mcp_server_name is None
    assert logger.warning.called


async def test_without_server_repository_name_is_none():
    uc = ListToolCatalogUseCase(repository=_repo(), logger=MagicMock())
    result = await uc.execute("req")
    assert all(t.mcp_server_name is None for t in result.tools)
