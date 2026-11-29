"""테마 적용을 위한 변환 경로 인자 (Design §2.2·D14, 테스트 #18~#20).

- HtmlFontEmbedder.wrap(extra_text=): <style> 안 머리글·바닥글 문자를 서브셋에 포함
- DocumentConversionAdapter.to_document(options=, embed_font=, font_extra_text=)
- DocumentGenerator.generate(theme=): ThemeApplier 결과로 어댑터 호출, 테마 없으면 기존 호출 그대로
"""
import base64
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.document_font.schemas import EmbeddedFont, FontEmbedResult
from src.domain.document_generator.schemas import DocumentGenerationType, DocumentSection
from src.domain.document_generator.tool_config import DocumentGeneratorToolConfig
from src.domain.document_theme.interfaces import PreparedDocument
from src.infrastructure.document_extractor.document_conversion_adapter import (
    DocumentConversionAdapter,
)
from src.infrastructure.document_font.html_font_embedder import HtmlFontEmbedder
from src.infrastructure.document_generator.generator import DocumentGenerator


# ── HtmlFontEmbedder.extra_text (#20) ─────────────────────────────────────

class _SpySubsetter:
    def __init__(self):
        self.chars: list[frozenset[str]] = []

    def subset(self, weight, chars):
        self.chars.append(chars)
        return EmbeddedFont(family="Pretendard", weight=weight,
                            data_uri="data:font/ttf;base64,AA==", byte_size=1)


class TestEmbedderExtraText:
    def test_extra_text_chars_are_subset(self):
        spy = _SpySubsetter()
        embedder = HtmlFontEmbedder(subsetter=spy, logger=MagicMock(), family="Pretendard")
        embedder.wrap("<p>본문</p>", "req", extra_text="대외비 쪽")
        assert {"대", "외", "비", "쪽", "본", "문"} <= spy.chars[0]

    def test_default_has_no_extra_but_always_spaces(self):
        spy = _SpySubsetter()
        embedder = HtmlFontEmbedder(subsetter=spy, logger=MagicMock(), family="Pretendard")
        embedder.wrap("<p>본문</p>", "req")
        assert spy.chars[0] == frozenset({"본", "문", " ", " "})


# ── 기존 결함 수정: PDF 띄어쓰기가 .notdef(검은 네모)로 렌더 ──────────────
# DocumentCharsetPolicy는 공백을 '그려지는 문자'에서 빼므로 서브셋 폰트에 U+0020 글리프가
# 없었다 → WeasyPrint가 띄어쓰기 자리에 .notdef를 그림 (master에서도 재현, Design §12.1).

_FONT_DIR = __import__("pathlib").Path(__file__).resolve().parents[3] / "resources" / "fonts"


@pytest.mark.skipif(not (_FONT_DIR / "Pretendard-Regular.ttf").exists(), reason="font asset")
def test_real_subset_contains_space_glyph():
    import io as _io

    from fontTools.ttLib import TTFont

    from src.infrastructure.document_font.font_subsetter import FontSubsetter

    embedder = HtmlFontEmbedder(
        subsetter=FontSubsetter(font_dir=_FONT_DIR, family="Pretendard"),
        logger=MagicMock(), family="Pretendard",
    )
    result = embedder.wrap("<p>이 문서는 견본입니다</p>", "req")
    assert result.applied
    for font in result.fonts:
        data = base64.b64decode(font.data_uri.split(",", 1)[1])
        cmap = TTFont(_io.BytesIO(data)).getBestCmap()
        assert 0x20 in cmap, f"weight {font.weight} subset has no space glyph"
        assert 0xA0 in cmap


# ── DocumentConversionAdapter (#19) ──────────────────────────────────────

class _NullLogger:
    def __getattr__(self, name):
        return lambda *a, **k: None


class _FakeTool:
    def __init__(self, name):
        self.name = name
        self.payloads: list[dict] = []

    async def ainvoke(self, payload):
        self.payloads.append(payload)
        return json.dumps({"format": "docx", "output_mode": "base64",
                           "content": base64.b64encode(b"PK\x03\x04x").decode()})


class _FakeLoader:
    def __init__(self, tools):
        self._tools = tools

    async def load_by_tool_id(self, tool_id, repository, request_id):
        return self._tools


class _SpyEmbedder:
    def __init__(self):
        self.calls: list[tuple] = []

    def wrap(self, html, request_id, extra_text=""):
        self.calls.append((html, extra_text))
        return FontEmbedResult(html="<embedded>" + html, applied=True)


def _adapter(tool, embedder):
    return DocumentConversionAdapter(
        mcp_tool_loader=_FakeLoader([tool]), mcp_repository=object(),
        logger=_NullLogger(), font_embedder=embedder,
    )


class TestAdapterArgs:
    @pytest.mark.asyncio
    async def test_options_forwarded_to_mcp(self):
        tool, embedder = _FakeTool("html_to_docx"), _SpyEmbedder()
        await _adapter(tool, embedder).to_document(
            "<p>x</p>", "docx", "mcp_h2d", "req",
            options={"base_docx": "QUJD", "table_style": "ThemeTable"},
        )
        assert tool.payloads[0]["arguments"]["options"] == {
            "base_docx": "QUJD", "table_style": "ThemeTable"
        }

    @pytest.mark.asyncio
    async def test_embed_font_false_skips_embedder(self):
        tool, embedder = _FakeTool("html_to_pdf"), _SpyEmbedder()
        await _adapter(tool, embedder).to_document(
            "<p>x</p>", "pdf", "mcp_h2d", "req", embed_font=False
        )
        assert embedder.calls == []
        sent = base64.b64decode(tool.payloads[0]["arguments"]["source"]["value"]).decode()
        assert sent == "<p>x</p>"

    @pytest.mark.asyncio
    async def test_extra_text_passed_to_embedder(self):
        tool, embedder = _FakeTool("html_to_pdf"), _SpyEmbedder()
        await _adapter(tool, embedder).to_document(
            "<p>x</p>", "pdf", "mcp_h2d", "req", font_extra_text="대외비"
        )
        assert embedder.calls == [("<p>x</p>", "대외비")]

    @pytest.mark.asyncio
    async def test_defaults_unchanged(self):
        tool, embedder = _FakeTool("html_to_pdf"), _SpyEmbedder()
        await _adapter(tool, embedder).to_document("<p>x</p>", "pdf", "mcp_h2d", "req")
        assert embedder.calls == [("<p>x</p>", "")]
        assert "options" not in tool.payloads[0]["arguments"]


# ── DocumentGenerator.generate(theme=) (#18) ─────────────────────────────

def _gen_type() -> DocumentGenerationType:
    now = datetime.now(timezone.utc)
    return DocumentGenerationType(
        id=str(uuid.uuid4()), agent_id="a", worker_id="w", name="보고서",
        description="", sections=[DocumentSection(title="개요")],
        output_format="docx", status="active", created_at=now, updated_at=now,
    )


def _generator(applier):
    adapter = MagicMock()
    adapter.to_document = AsyncMock(return_value=b"doc")
    store = MagicMock()
    store.save = MagicMock(return_value=MagicMock(file_id="f", filename="보고서.docx"))
    gen = DocumentGenerator(
        conversion_adapter=adapter, attachment_store=store, logger=MagicMock(),
        default_html_to_doc_tool_id="", fallback_html_to_doc_tool_id="",
        llm_input_max_chars=20000, theme_applier=applier,
    )
    return gen, adapter


def _llm():
    llm = MagicMock()
    llm.ainvoke = AsyncMock(return_value=MagicMock(content="<h1>보고서</h1><h2>개요</h2><p>x</p>"))
    return llm


_CONFIG = DocumentGeneratorToolConfig(type_id="t", mcp_html_to_doc_tool_id="mcp_h2d",
                                      output_format="docx")


class TestGeneratorTheme:
    @pytest.mark.asyncio
    async def test_theme_applied_via_applier(self):
        applier = MagicMock()
        applier.prepare.return_value = PreparedDocument(
            html="<themed/>", options={"base_docx": "QQ=="}, embed_font=False,
            font_extra_text="머리",
        )
        gen, adapter = _generator(applier)
        theme = MagicMock()
        await gen.generate(_llm(), _gen_type(), _CONFIG, "근거", "대화", "7", "req", theme=theme)

        html_arg, fmt, _, _ = applier.prepare.call_args.args
        assert "<h2>개요</h2>" in html_arg and fmt == "docx"
        assert applier.prepare.call_args.args[2] is theme
        call = adapter.to_document.call_args
        assert call.args[:3] == ("<themed/>", "docx", "mcp_h2d")
        assert call.kwargs == {"options": {"base_docx": "QQ=="}, "embed_font": False,
                               "font_extra_text": "머리"}

    @pytest.mark.asyncio
    async def test_no_theme_keeps_legacy_call(self):
        applier = MagicMock()
        gen, adapter = _generator(applier)
        await gen.generate(_llm(), _gen_type(), _CONFIG, "근거", "대화", "7", "req")
        applier.prepare.assert_not_called()
        assert adapter.to_document.call_args.kwargs == {}

    @pytest.mark.asyncio
    async def test_theme_without_applier_is_ignored(self):
        gen, adapter = _generator(None)
        await gen.generate(_llm(), _gen_type(), _CONFIG, "근거", "대화", "7", "req",
                           theme=MagicMock())
        assert adapter.to_document.call_args.kwargs == {}
