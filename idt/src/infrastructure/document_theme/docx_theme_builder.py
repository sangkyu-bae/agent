"""DocxThemeBuilder: 테마 → Word 기준 문서(base_docx) (Design §2.2·D4, 스파이크 §1.4).

변환 MCP(html_to_docx)는 이 문서에서 시작해 본문을 이어 쓴다. MCP는 테마 값을 모르므로
모양은 전부 여기서 스타일로 정한다:
  - Normal / Heading 1~3: 글꼴(rFonts 4종)·크기·굵기·색·줄 간격
  - Strong: 강조색 (MCP가 본문의 굵은 run에 이 스타일을 입힌다)
  - ThemeTable: 첫 행 배경·글자색·굵게 + 단락 간격(행 높이가 본문 줄 간격을 따라 커지는 문제 방지)
  - 섹션: 용지·방향·여백 / 머리글: 로고·문구 / 바닥글: 문구·PAGE 필드
같은 입력이면 같은 바이트를 낸다(문서 속성·zip 시각 고정).
"""
import io
import zipfile
from datetime import datetime

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor

from src.domain.document_theme.fonts import THEME_FONTS
from src.domain.document_theme.schemas import ThemeSpec

THEME_TABLE_STYLE = "ThemeTable"
_PAGE_SIZES_MM = {"A4": (210.0, 297.0), "LETTER": (215.9, 279.4)}
_LOGO_WIDTH_MM = 40
_MARGIN_TEXT_PT = 8
_MARGIN_TEXT_COLOR = RGBColor(0x66, 0x66, 0x66)
_FIXED_TIME = datetime(2000, 1, 1)
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def _hex(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#").upper())


class DocxThemeBuilder:
    def build(self, spec: ThemeSpec, logo: bytes | None, logo_mime: str | None) -> bytes:
        doc = Document()
        family = THEME_FONTS[spec.font].docx_family
        self._section(doc, spec)
        self._styles(doc, spec, family)
        self._header(doc, spec, logo if logo_mime else None)
        self._footer(doc, spec)
        props = doc.core_properties
        props.created = props.modified = _FIXED_TIME
        props.last_modified_by = ""
        props.revision = 1
        buf = io.BytesIO()
        doc.save(buf)
        return self._normalize_zip(buf.getvalue())

    # ── 섹션 ───────────────────────────────────────────────────────────
    @staticmethod
    def _section(doc, spec: ThemeSpec) -> None:
        sec = doc.sections[0]
        width, height = _PAGE_SIZES_MM[spec.page_size]
        if spec.orientation == "landscape":
            sec.orientation = WD_ORIENT.LANDSCAPE
            width, height = height, width
        else:
            sec.orientation = WD_ORIENT.PORTRAIT
        sec.page_width, sec.page_height = Mm(width), Mm(height)
        m = spec.margin_mm
        sec.top_margin, sec.bottom_margin = Mm(m.top), Mm(m.bottom)
        sec.left_margin, sec.right_margin = Mm(m.left), Mm(m.right)

    # ── 스타일 ─────────────────────────────────────────────────────────
    def _styles(self, doc, spec: ThemeSpec, family: str) -> None:
        normal = doc.styles["Normal"]
        self._set_font(normal, family)
        normal.font.size = Pt(spec.body_size_pt)
        normal.paragraph_format.line_spacing = spec.line_height

        for level, heading in ((1, spec.h1), (2, spec.h2), (3, spec.h3)):
            style = doc.styles[f"Heading {level}"]
            self._set_font(style, family)
            style.font.size = Pt(heading.size_pt)
            style.font.bold = heading.bold
            style.font.color.rgb = _hex(spec.color_heading)

        strong = doc.styles["Strong"]
        strong.font.bold = True
        strong.font.color.rgb = _hex(spec.color_accent)

        doc.styles.element.append(parse_xml(self._table_style_xml(spec)))
        for name in ("Header", "Footer"):
            self._clear_tabs(doc.styles[name])

    @staticmethod
    def _set_font(style, family: str) -> None:
        style.font.name = family
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(attr), family)
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rfonts.attrib.pop(qn(attr), None)

    @staticmethod
    def _clear_tabs(style) -> None:
        ppr = style.element.pPr
        tabs = ppr.find(qn("w:tabs")) if ppr is not None else None
        if tabs is not None:
            ppr.remove(tabs)

    @staticmethod
    def _table_style_xml(spec: ThemeSpec) -> str:
        border = 'w:val="single" w:sz="4" w:space="0" w:color="999999"'
        bg = spec.table_header_bg.lstrip("#").upper()
        fg = spec.table_header_fg.lstrip("#").upper()
        return f"""
<w:style {nsdecls('w')} w:type="table" w:customStyle="1" w:styleId="{THEME_TABLE_STYLE}">
  <w:name w:val="{THEME_TABLE_STYLE}"/>
  <w:basedOn w:val="TableGrid"/>
  <w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>
  <w:tblPr>
    <w:tblBorders>
      <w:top {border}/><w:left {border}/><w:bottom {border}/><w:right {border}/>
      <w:insideH {border}/><w:insideV {border}/>
    </w:tblBorders>
  </w:tblPr>
  <w:tblStylePr w:type="firstRow">
    <w:rPr><w:b/><w:color w:val="{fg}"/></w:rPr>
    <w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{bg}"/></w:tcPr>
  </w:tblStylePr>
</w:style>"""

    # ── 머리글·바닥글 ──────────────────────────────────────────────────
    @staticmethod
    def _usable_width(doc):
        sec = doc.sections[0]
        return sec.page_width - sec.left_margin - sec.right_margin

    def _header(self, doc, spec: ThemeSpec, logo: bytes | None) -> None:
        paragraph = doc.sections[0].header.paragraphs[0]
        paragraph.paragraph_format.tab_stops.add_tab_stop(
            self._usable_width(doc), WD_TAB_ALIGNMENT.RIGHT
        )
        show_logo = logo is not None and spec.logo_position != "none"
        if show_logo and spec.logo_position == "left":
            paragraph.add_run().add_picture(io.BytesIO(logo), width=Mm(_LOGO_WIDTH_MM))
            if spec.header_text:
                self._margin_run(paragraph, "\t" + spec.header_text)
        elif show_logo:  # right
            if spec.header_text:
                self._margin_run(paragraph, spec.header_text)
            paragraph.add_run("\t").add_picture(io.BytesIO(logo), width=Mm(_LOGO_WIDTH_MM))
        elif spec.header_text:
            self._margin_run(paragraph, "\t" + spec.header_text)

    def _footer(self, doc, spec: ThemeSpec) -> None:
        paragraph = doc.sections[0].footer.paragraphs[0]
        paragraph.paragraph_format.tab_stops.add_tab_stop(
            self._usable_width(doc), WD_TAB_ALIGNMENT.RIGHT
        )
        if spec.footer_text:
            self._margin_run(paragraph, spec.footer_text)
        if spec.page_number:
            self._margin_run(paragraph, "\t")
            self._page_field(paragraph)

    @staticmethod
    def _margin_run(paragraph, text: str):
        run = paragraph.add_run(text)
        run.font.size = Pt(_MARGIN_TEXT_PT)
        run.font.color.rgb = _MARGIN_TEXT_COLOR
        return run

    @staticmethod
    def _page_field(paragraph) -> None:
        run = paragraph.add_run()
        run.font.size = Pt(_MARGIN_TEXT_PT)
        for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
            if kind:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), kind)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = text
            run._r.append(el)

    # ── 결정적 출력 ────────────────────────────────────────────────────
    @staticmethod
    def _normalize_zip(data: bytes) -> bytes:
        """zip 항목 시각을 고정해 같은 입력이면 같은 바이트를 낸다."""
        src = zipfile.ZipFile(io.BytesIO(data))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                fixed = zipfile.ZipInfo(info.filename, date_time=_ZIP_TIME)
                fixed.compress_type = zipfile.ZIP_DEFLATED
                fixed.external_attr = info.external_attr
                dst.writestr(fixed, src.read(info.filename))
        return out.getvalue()
