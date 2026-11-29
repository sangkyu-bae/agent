"""WorkflowCompiler 문서생성 노드 — 테마 조회·폴백 (document-theme D7·D12, 테스트 #21)."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import HumanMessage

from src.application.agent_builder.supervisor_hooks import DefaultHooks
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.domain.agent_builder.schemas import WorkerDefinition
from src.domain.document_generator.schemas import (
    DocumentGenerationType,
    DocumentSection,
    GenerateResult,
)
from src.domain.document_theme.schemas import DocumentTheme, ThemeSpec, ThemeVisibility
from src.domain.llm.interfaces import LLMFactoryInterface

NOW = datetime.now(timezone.utc)


def _worker() -> WorkerDefinition:
    return WorkerDefinition(
        tool_id="document_generator", worker_id="document_generator_worker",
        description="문서생성기", sort_order=0,
        tool_config={"type_id": "t-1", "mcp_html_to_doc_tool_id": "mcp_h2d",
                     "output_format": "pdf"},
    )


def _gen_type(theme_id="theme-1") -> DocumentGenerationType:
    return DocumentGenerationType(
        id="t-1", agent_id="agent-1", worker_id="document_generator_worker",
        name="보고서", description="", sections=[DocumentSection(title="개요")],
        output_format="pdf", status="active", created_at=NOW, updated_at=NOW,
        theme_id=theme_id,
    )


def _theme(status="active") -> DocumentTheme:
    return DocumentTheme(
        id="theme-1", user_id="9", name="여신", description="", spec=ThemeSpec.default(),
        logo=None, logo_mime=None, visibility=ThemeVisibility.PRIVATE,
        department_id=None, status=status, created_at=NOW, updated_at=NOW,
    )


def _run(theme_reader, gen_type):
    type_repo = MagicMock()
    type_repo.find_by_id = AsyncMock(return_value=gen_type)
    generator = MagicMock()
    generator.generate = AsyncMock(return_value=GenerateResult(
        file_id="f" * 32, filename="보고서.pdf", section_count=1,
        missing_sections=[], used_evidence=False,
    ))
    llm_factory = MagicMock(spec=LLMFactoryInterface)
    logger = MagicMock()
    compiler = WorkflowCompiler(
        tool_factory=MagicMock(), llm_factory=llm_factory, logger=logger,
        hooks=DefaultHooks(), document_generation_type_repository=type_repo,
        document_generator=generator, document_theme_reader=theme_reader,
    )
    node = compiler._create_document_generator_node(
        MagicMock(), _worker(), auth_ctx=None, request_id="req",
    )
    return node, generator, logger


def _state():
    return {"messages": [HumanMessage(content="보고서 만들어줘")],
            "token_usage": 0, "token_limit": 8000}


def _reader(theme=None, error=None):
    reader = MagicMock()
    reader.find_by_id = AsyncMock(return_value=theme, side_effect=error)
    return reader


@pytest.mark.asyncio
async def test_active_theme_passed_to_generator():
    theme = _theme()
    node, generator, _ = _run(_reader(theme), _gen_type())
    await node(_state())
    assert generator.generate.call_args.kwargs["theme"] is theme


@pytest.mark.asyncio
@pytest.mark.parametrize("theme", [None, _theme(status="deleted")])
async def test_unavailable_theme_falls_back_with_warning(theme):
    node, generator, logger = _run(_reader(theme), _gen_type())
    result = await node(_state())
    assert generator.generate.call_args.kwargs["theme"] is None
    assert "생성 완료" in result["messages"][0].content
    assert any("theme" in str(c.args[0]) for c in logger.warning.call_args_list)


@pytest.mark.asyncio
async def test_reader_error_falls_back():
    node, generator, logger = _run(_reader(error=RuntimeError("db down")), _gen_type())
    await node(_state())
    assert generator.generate.call_args.kwargs["theme"] is None
    logger.warning.assert_called()


@pytest.mark.asyncio
async def test_no_theme_id_skips_reader():
    reader = _reader(_theme())
    node, generator, _ = _run(reader, _gen_type(theme_id=None))
    await node(_state())
    reader.find_by_id.assert_not_awaited()
    assert generator.generate.call_args.kwargs["theme"] is None


@pytest.mark.asyncio
async def test_unwired_reader_is_no_theme():
    node, generator, _ = _run(None, _gen_type())
    await node(_state())
    assert generator.generate.call_args.kwargs["theme"] is None
