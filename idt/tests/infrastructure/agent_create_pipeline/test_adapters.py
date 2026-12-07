"""CatalogCandidateReader / NullToolSelector 테스트 — Design §2.3 / §6.1.

포트 계약 2개를 못박는다:
- 후보 로더는 **예외를 던지지 않는다** — 실패는 빈 튜플 + warning.
- Null 셀렉터는 항상 fallback 이며 required 를 보존한다 (파이프라인이
  degraded 로 진행할 수 있는 형태).
"""
from datetime import datetime

from src.domain.tool_catalog.entity import ToolCatalogEntry
from src.domain.tool_selection.schemas import ToolSource
from src.infrastructure.agent_create_pipeline.adapters import (
    CatalogCandidateReader,
    NullToolSelector,
)


class FakeLogger:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def debug(self, message, **kwargs): ...
    def info(self, message, **kwargs): ...

    def warning(self, message, **kwargs):
        self.warnings.append(message)

    def error(self, message, exception=None, **kwargs): ...
    def critical(self, message, exception=None, **kwargs): ...


class FakeCatalogRepo:
    def __init__(self, entries=None, error: Exception | None = None) -> None:
        self.entries = entries or []
        self.error = error

    async def list_active(self, request_id: str):
        if self.error is not None:
            raise self.error
        return self.entries


def _entry(tool_id="internal:hybrid_search", source="internal",
           description="검색 도구") -> ToolCatalogEntry:
    now = datetime(2026, 8, 19)
    return ToolCatalogEntry(
        id="1", tool_id=tool_id, source=source, name="검색",
        description=description, mcp_server_id=None, requires_env=[],
        is_active=True, is_builtin=False, created_at=now, updated_at=now,
    )


# --- CatalogCandidateReader --------------------------------------------------


async def test_maps_catalog_entries_to_candidates_verbatim() -> None:
    """tool_id 는 카탈로그 표기 그대로 통과한다 (이중 네임스페이스 변환 금지)."""
    repo = FakeCatalogRepo([
        _entry("internal:hybrid_search", "internal"),
        _entry("mcp:srv1:web_search", "mcp"),
    ])
    reader = CatalogCandidateReader(repository=repo, logger=FakeLogger())

    candidates = await reader.list_active()

    assert [c.tool_id for c in candidates] == [
        "internal:hybrid_search", "mcp:srv1:web_search",
    ]
    assert candidates[0].source is ToolSource.INTERNAL
    assert candidates[1].source is ToolSource.MCP


async def test_none_description_becomes_empty_string() -> None:
    repo = FakeCatalogRepo([_entry(description=None)])
    reader = CatalogCandidateReader(repository=repo, logger=FakeLogger())
    candidates = await reader.list_active()
    assert candidates[0].description == ""


async def test_repository_failure_degrades_to_empty_with_warning() -> None:
    logger = FakeLogger()
    reader = CatalogCandidateReader(
        repository=FakeCatalogRepo(error=RuntimeError("db down")), logger=logger
    )

    candidates = await reader.list_active()

    assert candidates == ()
    assert len(logger.warnings) == 1


async def test_unknown_source_falls_back_to_internal() -> None:
    repo = FakeCatalogRepo([_entry(source="???")])
    reader = CatalogCandidateReader(repository=repo, logger=FakeLogger())
    candidates = await reader.list_active()
    assert candidates[0].source is ToolSource.INTERNAL


# --- NullToolSelector --------------------------------------------------------


async def test_null_selector_always_falls_back_preserving_required() -> None:
    selector = NullToolSelector()

    result = await selector.select(
        "질의", (), required_ids=("internal:a", "internal:b", "internal:a")
    )

    assert result.fallback is True
    assert result.selected_ids == ()
    assert result.final_ids == ("internal:a", "internal:b")
    assert result.reason


# --- tool-recommendation-coverage §3.5 (R-1·R-2), §3.6 (C-1) -----------------


class FakeServerRepo:
    def __init__(self, servers=(), error: Exception | None = None) -> None:
        self.servers = list(servers)
        self.error = error

    async def find_all_active(self, request_id: str):
        if self.error is not None:
            raise self.error
        return self.servers


def _server(server_id, name, description):
    from types import SimpleNamespace

    return SimpleNamespace(id=server_id, name=name, description=description)


async def test_r1_mcp_candidates_get_server_name_and_description() -> None:
    repo = FakeCatalogRepo([
        _entry(tool_id="mcp:s1:find_corp", source="mcp"),
        _entry(tool_id="internal:excel_export"),
    ])
    reader = CatalogCandidateReader(
        repository=repo,
        logger=FakeLogger(),
        server_repository=FakeServerRepo(
            [_server("s1", "mcp-dart-server", "DART 공시")]
        ),
    )
    mcp, internal = await reader.list_active()
    assert mcp.server_name == "mcp-dart-server"
    assert mcp.server_description == "DART 공시"
    assert internal.server_name is None and internal.server_description is None


async def test_r2_server_lookup_failure_keeps_candidates() -> None:
    logger = FakeLogger()
    reader = CatalogCandidateReader(
        repository=FakeCatalogRepo([_entry(tool_id="mcp:s1:find_corp", source="mcp")]),
        logger=logger,
        server_repository=FakeServerRepo(error=RuntimeError("db down")),
    )
    (only,) = await reader.list_active()
    assert only.tool_id == "mcp:s1:find_corp"
    assert only.server_name is None
    assert logger.warnings


async def test_r_unknown_server_stays_unnamed() -> None:
    reader = CatalogCandidateReader(
        repository=FakeCatalogRepo([_entry(tool_id="mcp:gone:x", source="mcp")]),
        logger=FakeLogger(),
        server_repository=FakeServerRepo([_server("s1", "a", "b")]),
    )
    (only,) = await reader.list_active()
    assert only.server_name is None


def test_c1_pipeline_selector_top_k_default_is_12() -> None:
    from src.infrastructure.config.agent_create_pipeline_config import (
        AgentPipelineConfig,
    )

    field = AgentPipelineConfig.model_fields["AGENT_PIPELINE_SELECTOR_TOP_K"]
    assert field.default == 12
