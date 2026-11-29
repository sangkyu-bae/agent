"""PreviewDocumentThemeUseCase — 저장 전 값으로 견본 PDF (Design §4.2, 테스트 #22)."""
import base64
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.document_theme.preview_document_theme_use_case import (
    PreviewDocumentThemeUseCase,
)
from src.domain.document_extractor.exceptions import McpToolNotConfiguredError
from src.domain.document_theme.exceptions import InvalidThemeLogoError, InvalidThemeSpecError
from src.domain.document_theme.interfaces import PreparedDocument
from src.domain.document_theme.preview_sample import PREVIEW_HTML

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode()


def _uc(default_tool="mcp_default", fallback_tool=""):
    applier = MagicMock()
    applier.prepare.return_value = PreparedDocument(
        html="<themed/>", options=None, embed_font=True, font_extra_text="머리",
    )
    adapter = MagicMock()
    adapter.to_document = AsyncMock(return_value=b"%PDF-1.7")
    uc = PreviewDocumentThemeUseCase(
        theme_applier=applier, conversion_adapter=adapter, logger=MagicMock(),
        default_html_to_doc_tool_id=default_tool,
        fallback_html_to_doc_tool_id=fallback_tool, logo_max_kb=200,
    )
    return uc, applier, adapter


@pytest.mark.asyncio
async def test_renders_sample_with_draft_theme():
    uc, applier, adapter = _uc()
    pdf = await uc.execute({"color_heading": "#112233", "header_text": "대외비"}, PNG_URL, "req")
    assert pdf == b"%PDF-1.7"
    html, fmt, theme, _ = applier.prepare.call_args.args
    assert html == PREVIEW_HTML and fmt == "pdf"
    assert theme.spec.color_heading == "#112233" and theme.logo == PNG
    call = adapter.to_document.call_args
    assert call.args[:3] == ("<themed/>", "pdf", "mcp_default")
    assert call.kwargs == {"options": None, "embed_font": True, "font_extra_text": "머리"}


@pytest.mark.asyncio
async def test_fallback_tool_used_when_default_missing():
    uc, _, adapter = _uc(default_tool="", fallback_tool="mcp_fallback")
    await uc.execute({}, None, "req")
    assert adapter.to_document.call_args.args[2] == "mcp_fallback"


@pytest.mark.asyncio
async def test_no_tool_configured():
    uc, _, _ = _uc(default_tool="", fallback_tool="")
    with pytest.raises(McpToolNotConfiguredError):
        await uc.execute({}, None, "req")


@pytest.mark.asyncio
async def test_invalid_spec_and_logo():
    uc, _, adapter = _uc()
    with pytest.raises(InvalidThemeSpecError):
        await uc.execute({"body_size_pt": 99}, None, "req")
    with pytest.raises(InvalidThemeLogoError):
        await uc.execute({}, "data:image/gif;base64,R0lG", "req")
    adapter.to_document.assert_not_awaited()


def test_preview_sample_covers_theme_elements():
    for token in ("<h1>", "<h2>", "<h3>", "<strong>", "<ul>", "<thead>", "<tbody>"):
        assert token in PREVIEW_HTML
    assert "<style" not in PREVIEW_HTML
