"""module-4 실렌더 준비(idt 쪽): 실제 ThemeApplier + HtmlFontEmbedder로 변환 입력을 만든다.

cwd = worktree idt. 출력: OUT/pdf_input.html, OUT/docx_options.json, OUT/body.html
"""
import base64
import dataclasses
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from PIL import Image  # noqa: E402

from src.config import settings  # noqa: E402
from src.domain.document_theme.preview_sample import PREVIEW_HTML  # noqa: E402
from src.domain.document_theme.schemas import (  # noqa: E402
    DocumentTheme, ThemeSpec, ThemeVisibility,
)
from src.infrastructure.document_font.factory import create_html_font_embedder  # noqa: E402
from src.infrastructure.document_theme.docx_theme_builder import DocxThemeBuilder  # noqa: E402
from src.infrastructure.document_theme.theme_applier import ThemeApplier  # noqa: E402
from datetime import datetime  # noqa: E402

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)


class _Log:
    def __getattr__(self, n):
        return lambda *a, **k: print(n, a, {k2: v for k2, v in k.items() if k2 != "exception"})


buf = io.BytesIO()
img = Image.new("RGB", (240, 60), "#1F3864")
img.paste((192, 0, 0), (8, 8, 52, 52))
img.save(buf, "PNG")

spec = dataclasses.replace(
    ThemeSpec.default(), header_text="대외비 · 여신심사부",
    footer_text="상상인플러스저축은행", color_heading="#1F3864",
)
theme = DocumentTheme(
    id="t", user_id="1", name="여신", description="", spec=spec,
    logo=buf.getvalue(), logo_mime="image/png", visibility=ThemeVisibility.PRIVATE,
    department_id=None, status="active", created_at=datetime(2026, 11, 27),
    updated_at=datetime(2026, 11, 27),
)
applier = ThemeApplier(DocxThemeBuilder(), _Log())

pdf = applier.prepare(PREVIEW_HTML, "pdf", theme, "req")
embedder = create_html_font_embedder(settings, _Log())
html = (
    embedder.wrap(pdf.html, "req", extra_text=pdf.font_extra_text).html
    if pdf.embed_font else pdf.html
)
(OUT / "pdf_input.html").write_text(html, encoding="utf-8")

docx = applier.prepare(PREVIEW_HTML, "docx", theme, "req")
(OUT / "docx_options.json").write_text(json.dumps(docx.options), encoding="utf-8")
(OUT / "body.html").write_text(docx.html, encoding="utf-8")
print("prepared", len(html), "bytes html,", len(base64.b64decode(docx.options["base_docx"])), "bytes base_docx")
