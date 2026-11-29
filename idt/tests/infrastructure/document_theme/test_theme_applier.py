"""ThemeApplier — 테마 → 변환 입력 준비 (Design §2.2·D14·D7, 테스트 #15~#17)."""
import base64
import dataclasses
from datetime import datetime
from unittest.mock import MagicMock

from src.domain.document_theme.interfaces import PreparedDocument
from src.domain.document_theme.schemas import DocumentTheme, ThemeSpec, ThemeVisibility
from src.infrastructure.document_theme.docx_theme_builder import (
    THEME_TABLE_STYLE,
    DocxThemeBuilder,
)
from src.infrastructure.document_theme.theme_applier import ThemeApplier

HTML = "<h1>보고서</h1><p>본문</p>"


def _theme(**spec_overrides) -> DocumentTheme:
    spec = dataclasses.replace(
        ThemeSpec.default(), header_text="대외비", footer_text="상상인", **spec_overrides
    )
    return DocumentTheme(
        id="theme-1", user_id="1", name="여신", description="", spec=spec,
        logo=None, logo_mime=None, visibility=ThemeVisibility.PRIVATE,
        department_id=None, status="active",
        created_at=datetime(2026, 11, 27), updated_at=datetime(2026, 11, 27),
    )


def _applier(builder=None, logger=None):
    return ThemeApplier(docx_builder=builder or DocxThemeBuilder(), logger=logger or MagicMock())


def test_no_theme_is_plain():
    prepared = _applier().prepare(HTML, "pdf", None, "req")
    assert prepared == PreparedDocument.plain(HTML)
    assert prepared.is_plain


def test_pdf_injects_css_and_keeps_embed_for_pretendard():
    prepared = _applier().prepare(HTML, "pdf", _theme(), "req")
    assert "<style>" in prepared.html and "@page" in prepared.html
    assert prepared.html.endswith("</html>") and "<h1>보고서</h1>" in prepared.html
    assert prepared.options is None
    assert prepared.embed_font is True
    assert prepared.font_extra_text == "대외비 상상인 0123456789/"


def test_pdf_with_system_font_skips_embed():
    prepared = _applier().prepare(HTML, "pdf", _theme(font="noto_sans_kr"), "req")
    assert prepared.embed_font is False
    assert "Noto Sans CJK KR" in prepared.html


def test_pdf_logo_data_url_included():
    theme = _theme()
    theme.set_logo(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "image/png")
    prepared = _applier().prepare(HTML, "pdf", theme, "req")
    assert "url(data:image/png;base64," in prepared.html


def test_docx_builds_base_and_options():
    prepared = _applier().prepare(HTML, "docx", _theme(), "req")
    assert prepared.html == HTML
    assert prepared.options["table_style"] == THEME_TABLE_STYLE
    assert base64.b64decode(prepared.options["base_docx"])[:4] == b"PK\x03\x04"
    assert prepared.is_plain is False


def test_builder_failure_falls_back_to_plain_and_warns():
    builder = MagicMock()
    builder.build.side_effect = RuntimeError("boom")
    logger = MagicMock()
    prepared = _applier(builder, logger).prepare(HTML, "docx", _theme(), "req")
    assert prepared == PreparedDocument.plain(HTML)
    logger.warning.assert_called_once()


def test_unknown_format_is_plain():
    assert _applier().prepare(HTML, "hwp", _theme(), "req").is_plain
