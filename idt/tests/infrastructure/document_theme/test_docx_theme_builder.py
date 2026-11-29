"""DocxThemeBuilder — 테마 → 기준 docx (Design §2.2·D4, 테스트 #7·#8, 스파이크 §1.4)."""
import dataclasses
import io

import pytest
from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from src.domain.document_theme.schemas import HeadingSpec, MarginSpec, ThemeSpec
from src.infrastructure.document_theme.docx_theme_builder import (
    THEME_TABLE_STYLE,
    DocxThemeBuilder,
)


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (240, 60), "#1F3864").save(buf, "PNG")
    return buf.getvalue()


LOGO = _png()


def _spec(**overrides) -> ThemeSpec:
    base = dataclasses.replace(
        ThemeSpec.default(), header_text="대외비", footer_text="상상인플러스저축은행"
    )
    return dataclasses.replace(base, **overrides)


def _build(spec=None, logo=LOGO, mime="image/png"):
    data = DocxThemeBuilder().build(spec or _spec(), logo, mime)
    return data, Document(io.BytesIO(data))


def _rfonts(style) -> dict:
    rfonts = style.element.rPr.find(qn("w:rFonts"))
    return {k: rfonts.get(qn(f"w:{k}")) for k in ("ascii", "hAnsi", "eastAsia", "cs")}


class TestStyles:
    def test_normal_style(self):
        _, doc = _build()
        normal = doc.styles["Normal"]
        assert set(_rfonts(normal).values()) == {"Malgun Gothic"}
        assert normal.font.size.pt == 10.5
        assert normal.paragraph_format.line_spacing == pytest.approx(1.6)

    def test_headings(self):
        _, doc = _build(_spec(h2=HeadingSpec(size_pt=15, bold=False)))
        h1 = doc.styles["Heading 1"]
        assert h1.font.size.pt == 20 and h1.font.bold is True
        assert str(h1.font.color.rgb) == "1F3864"
        assert set(_rfonts(h1).values()) == {"Malgun Gothic"}
        h2 = doc.styles["Heading 2"]
        assert h2.font.size.pt == 15 and h2.font.bold is False

    def test_strong_style_color(self):
        _, doc = _build()
        strong = doc.styles["Strong"]
        assert str(strong.font.color.rgb) == "C00000" and strong.font.bold is True

    def test_theme_table_style(self):
        _, doc = _build()
        names = {s.name for s in doc.styles}
        assert THEME_TABLE_STYLE in names
        xml = doc.styles[THEME_TABLE_STYLE].element.xml
        assert 'w:type="firstRow"' in xml
        assert 'w:fill="D9E2F3"' in xml
        assert 'w:val="1F3864"' in xml
        assert 'w:after="0"' in xml  # 단락 간격 — 행 높이 문제 방지 (module-3 확인)


class TestSection:
    def test_a4_portrait_margins(self):
        _, doc = _build()
        sec = doc.sections[0]
        assert (round(sec.page_width.mm), round(sec.page_height.mm)) == (210, 297)
        assert [round(x.mm) for x in (sec.top_margin, sec.bottom_margin,
                                       sec.left_margin, sec.right_margin)] == [25, 25, 20, 20]

    def test_letter_landscape(self):
        _, doc = _build(_spec(page_size="LETTER", orientation="landscape",
                              margin_mm=MarginSpec(top=10, bottom=11, left=12, right=13)))
        sec = doc.sections[0]
        assert (round(sec.page_width.mm), round(sec.page_height.mm)) == (279, 216)
        assert sec.orientation == 1  # WD_ORIENT.LANDSCAPE


class TestHeaderFooter:
    def test_header_has_logo_and_text_without_default_tabs(self):
        _, doc = _build()
        header = doc.sections[0].header
        assert "대외비" in header.paragraphs[0].text
        assert "graphicData" in header._element.xml           # 로고 그림
        ppr = doc.styles["Header"].element.pPr
        assert ppr is None or ppr.find(qn("w:tabs")) is None

    def test_no_logo_when_position_none_or_missing(self):
        _, doc = _build(_spec(logo_position="none"))
        assert "graphicData" not in doc.sections[0].header._element.xml
        _, doc = _build(logo=None, mime=None)
        assert "graphicData" not in doc.sections[0].header._element.xml

    def test_footer_text_and_page_field(self):
        _, doc = _build()
        footer = doc.sections[0].footer
        assert "상상인플러스저축은행" in footer.paragraphs[0].text
        assert "PAGE" in footer._element.xml

    def test_no_page_field_when_disabled(self):
        _, doc = _build(_spec(page_number=False, footer_text=""))
        assert "PAGE" not in doc.sections[0].footer._element.xml

    def test_body_is_empty(self):
        """변환기가 본문을 이어 쓰므로 기준 문서 본문에는 글자가 없어야 한다."""
        _, doc = _build()
        assert all(not p.text.strip() for p in doc.paragraphs)


class TestDeterminism:
    def test_same_input_same_bytes(self):
        a, _ = _build()
        b, _ = _build()
        assert a == b

    def test_output_is_docx_zip(self):
        data, _ = _build()
        assert data[:4] == b"PK\x03\x04"
