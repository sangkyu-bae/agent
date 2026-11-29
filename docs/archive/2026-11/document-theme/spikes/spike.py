"""document-theme 스파이크: 테마 → PDF(CSS) / Word(기준 docx) 반영 범위 확인.

컨테이너(mcp-doc-convert-server) 안에서 실행한다. 결과는 OUT 디렉터리에.
"""
import base64
import copy
import io
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/spike/out")
OUT.mkdir(parents=True, exist_ok=True)
FONT = Path("/tmp/spike/Pretendard-Regular.ttf")
FONT_B = Path("/tmp/spike/Pretendard-Bold.ttf")

THEME = {
    "font_body": "Pretendard",
    "size_body_pt": 10.5,
    "line_height": 1.6,
    "h1": {"size_pt": 20, "bold": True},
    "h2": {"size_pt": 14, "bold": True},
    "h3": {"size_pt": 12, "bold": True},
    "color_heading": "#1F3864",
    "color_accent": "#C00000",
    "table_header_bg": "#D9E2F3",
    "table_header_fg": "#1F3864",
    "page_size": "A4",
    "orientation": "portrait",
    "margin_mm": {"top": 25, "bottom": 25, "left": 20, "right": 20},
    "header_text": "대외비 · 여신심사부",
    "footer_text": "상상인플러스저축은행",
    "page_number": True,
    "logo_position": "left",
}

# ── 견본 HTML (생성기 허용 태그만) ─────────────────────────────────────
ROWS = "".join(
    f"<tr><td>항목 {i}</td><td>{i * 1250:,}원</td><td>2026-11-{i:02d}</td></tr>"
    for i in range(1, 9)
)
PARA = "<p>본 문서는 테마 반영 범위를 확인하기 위한 견본입니다. <strong>강조 문구</strong>와 <em>기울임</em>을 포함합니다. " * 3 + "</p>"
HTML_BODY = (
    "<h1>여신 심사 보고서</h1>"
    "<h2>1. 개요</h2>" + PARA +
    "<h3>1.1 배경</h3>" + PARA +
    "<ul><li>첫째 항목</li><li>둘째 항목</li></ul>"
    "<h2>2. 주요 수치</h2>"
    "<table><thead><tr><th>구분</th><th>금액</th><th>일자</th></tr></thead>"
    f"<tbody>{ROWS}</tbody></table>"
    + "".join(f"<h2>{i}. 추가 섹션</h2>" + PARA * 4 for i in range(3, 7))
)


def make_logo() -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (240, 60), "#1F3864")
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, 52, 52], fill="#C00000")
    d.text((64, 22), "LOGO SAMPLE", fill="white")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


LOGO = make_logo()
(OUT / "logo.png").write_bytes(LOGO)


# ── PDF ────────────────────────────────────────────────────────────────
def theme_css(t: dict) -> str:
    m = t["margin_mm"]
    logo_uri = "data:image/png;base64," + base64.b64encode(LOGO).decode()
    page_size = f'{t["page_size"]} {t["orientation"]}'
    font_faces = ""
    for path, weight in ((FONT, 400), (FONT_B, 700)):
        uri = "data:font/ttf;base64," + base64.b64encode(path.read_bytes()).decode()
        font_faces += f"@font-face {{ font-family: 'Pretendard'; font-weight: {weight}; src: url({uri}); }}\n"
    logo_box = "@top-left" if t["logo_position"] == "left" else "@top-right"
    text_box = "@top-right" if t["logo_position"] == "left" else "@top-left"
    return f"""
{font_faces}
@page {{
  size: {page_size};
  margin: {m['top']}mm {m['right']}mm {m['bottom']}mm {m['left']}mm;
  {logo_box} {{ content: url({logo_uri}); width: 40mm; vertical-align: bottom; }}
  {text_box} {{ content: "{t['header_text']}"; font-family: '{t['font_body']}'; font-size: 8pt; color: #666; vertical-align: bottom; }}
  @bottom-left {{ content: "{t['footer_text']}"; font-family: '{t['font_body']}'; font-size: 8pt; color: #666; }}
  @bottom-right {{ content: counter(page) " / " counter(pages); font-family: '{t['font_body']}'; font-size: 8pt; color: #666; }}
}}
html {{ font-family: '{t['font_body']}', 'Noto Sans CJK KR', sans-serif; font-size: {t['size_body_pt']}pt; line-height: {t['line_height']}; }}
h1 {{ font-size: {t['h1']['size_pt']}pt; color: {t['color_heading']}; font-weight: 700; }}
h2 {{ font-size: {t['h2']['size_pt']}pt; color: {t['color_heading']}; font-weight: 700; }}
h3 {{ font-size: {t['h3']['size_pt']}pt; color: {t['color_heading']}; font-weight: 700; }}
strong {{ color: {t['color_accent']}; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 0.5pt solid #999; padding: 3pt 5pt; }}
thead th {{ background: {t['table_header_bg']}; color: {t['table_header_fg']}; }}
"""


def build_pdf() -> dict:
    from weasyprint import CSS, HTML
    from mcp_doc_convert_server.converters.html_pdf import DEFAULT_STYLESHEET
    html = f"<html><head><meta charset='utf-8'><style>{theme_css(THEME)}</style></head><body>{HTML_BODY}</body></html>"
    pdf = HTML(string=html).write_pdf(stylesheets=[CSS(string=DEFAULT_STYLESHEET)])
    (OUT / "themed.pdf").write_bytes(pdf)
    return inspect_pdf(pdf, "themed.pdf")


def inspect_pdf(pdf: bytes, name: str) -> dict:
    import fitz
    doc = fitz.open(stream=pdf, filetype="pdf")
    res = {"pages": doc.page_count}
    p0 = doc[0]
    res["page_size_mm"] = [round(p0.rect.width / 72 * 25.4, 1), round(p0.rect.height / 72 * 25.4, 1)]
    fonts = set()
    heading_colors, strong_colors = set(), set()
    top_texts, bottom_texts = [], []
    min_x = 9999
    for pi, page in enumerate(doc):
        for f in page.get_fonts():
            fonts.add(f[3])
        d = page.get_text("dict")
        for b in d["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    y = s["bbox"][1]
                    txt = s["text"].strip()
                    if not txt:
                        continue
                    if y < 25 / 25.4 * 72:
                        top_texts.append((pi + 1, txt))
                    elif y > page.rect.height - 25 / 25.4 * 72:
                        bottom_texts.append((pi + 1, txt))
                    else:
                        min_x = min(min_x, s["bbox"][0])
                    if txt.startswith(("여신 심사", "1. 개요", "2. 주요")):
                        heading_colors.add((txt[:6], f"#{s['color']:06X}", round(s["size"], 1)))
                    if txt == "강조 문구":
                        strong_colors.add(f"#{s['color']:06X}")
        if pi == 0:
            res["images_page1"] = len(page.get_images())
    res["fonts"] = sorted(fonts)
    res["heading_spans"] = sorted(heading_colors)
    res["strong_color"] = sorted(strong_colors)
    res["header_texts_p1_p2"] = [t for t in top_texts if t[0] <= 2]
    res["footer_texts_p1_p2"] = [t for t in bottom_texts if t[0] <= 2]
    res["body_left_margin_mm"] = round(min_x / 72 * 25.4, 1)
    for i in range(min(2, doc.page_count)):
        doc[i].get_pixmap(dpi=70).save(str(OUT / f"{name}.p{i + 1}.png"))
    return res


# ── Word ───────────────────────────────────────────────────────────────
def hex_rgb(h):
    from docx.shared import RGBColor
    return RGBColor.from_string(h.lstrip("#"))


def set_font(style_or_run, name):
    from docx.oxml.ns import qn
    style_or_run.font.name = name
    rpr = style_or_run.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(k), name)
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rfonts.attrib.pop(qn(k), None)


def add_page_field(paragraph):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


def build_base_docx(t: dict, word_font: str) -> bytes:
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.shared import Mm, Pt
    doc = Document()
    sec = doc.sections[0]
    w, h = (Mm(210), Mm(297)) if t["page_size"] == "A4" else (Mm(215.9), Mm(279.4))
    if t["orientation"] == "landscape":
        sec.orientation = WD_ORIENT.LANDSCAPE
        w, h = h, w
    sec.page_width, sec.page_height = w, h
    m = t["margin_mm"]
    sec.top_margin, sec.bottom_margin = Mm(m["top"]), Mm(m["bottom"])
    sec.left_margin, sec.right_margin = Mm(m["left"]), Mm(m["right"])

    normal = doc.styles["Normal"]
    set_font(normal, word_font)
    normal.font.size = Pt(t["size_body_pt"])
    normal.paragraph_format.line_spacing = t["line_height"]
    for lvl in (1, 2, 3):
        st = doc.styles[f"Heading {lvl}"]
        set_font(st, word_font)
        st.font.size = Pt(t[f"h{lvl}"]["size_pt"])
        st.font.bold = t[f"h{lvl}"]["bold"]
        st.font.color.rgb = hex_rgb(t["color_heading"])
    # 강조색: Strong 문자 스타일
    try:
        doc.styles["Strong"].font.color.rgb = hex_rgb(t["color_accent"])
    except KeyError:
        pass

    usable = w - sec.left_margin - sec.right_margin
    hp = sec.header.paragraphs[0]
    hp.paragraph_format.tab_stops.add_tab_stop(usable, WD_TAB_ALIGNMENT.RIGHT)
    hp.add_run().add_picture(io.BytesIO(LOGO), width=Mm(40))
    r = hp.add_run("\t" + t["header_text"])
    r.font.size = Pt(8)
    fp = sec.footer.paragraphs[0]
    fp.paragraph_format.tab_stops.add_tab_stop(usable, WD_TAB_ALIGNMENT.RIGHT)
    fr = fp.add_run(t["footer_text"] + "\t")
    fr.font.size = Pt(8)
    add_page_field(fp)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def shade_header_rows(document, t):
    """보정: 표 첫 행 배경·글자색 (htmldocx가 못 하는 경우 대비)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    for table in document.tables:
        for cell in table.rows[0].cells:
            tcpr = cell._tc.get_or_add_tcPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), t["table_header_bg"].lstrip("#"))
            tcpr.append(shd)
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.color.rgb = hex_rgb(t["table_header_fg"])
                    run.font.bold = True


def build_docx(word_font: str, with_fix: bool, label: str) -> dict:
    from docx import Document
    from htmldocx import HtmlToDocx
    base = build_base_docx(THEME, word_font)
    (OUT / f"base_{label}.docx").write_bytes(base)
    document = Document(io.BytesIO(base))
    parser = HtmlToDocx()
    parser.table_style = "Table Grid"
    parser.add_html_to_document(HTML_BODY, document)
    if with_fix:
        shade_header_rows(document, THEME)
    buf = io.BytesIO()
    document.save(buf)
    data = buf.getvalue()
    (OUT / f"themed_{label}.docx").write_bytes(data)
    return inspect_docx(data, label)


def inspect_docx(data: bytes, label: str) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    d = Document(io.BytesIO(data))
    sec = d.sections[0]
    res = {
        "page_mm": [round(sec.page_width.mm, 1), round(sec.page_height.mm, 1)],
        "margins_mm": [round(x.mm, 1) for x in (sec.top_margin, sec.bottom_margin, sec.left_margin, sec.right_margin)],
        "header_text": sec.header.paragraphs[0].text,
        "header_images": len(sec.header.part.related_parts),
        "footer_xml_has_PAGE": "PAGE" in sec.footer._element.xml,
    }
    para_styles = {}
    direct_fmt = []
    for p in d.paragraphs:
        para_styles.setdefault(p.style.name, 0)
        para_styles[p.style.name] += 1
        for r in p.runs:
            rpr = r._r.rPr
            if rpr is not None and (rpr.find(qn("w:rFonts")) is not None or rpr.find(qn("w:sz")) is not None or rpr.find(qn("w:color")) is not None):
                direct_fmt.append((p.style.name, r.text[:12], rpr.xml[:160].replace("\n", "")))
    res["paragraph_styles"] = para_styles
    res["runs_with_direct_font_size_color"] = direct_fmt[:6]
    res["direct_fmt_count"] = len(direct_fmt)
    strong_runs = [(r.text, r.bold, r.style.name if r.style else None) for p in d.paragraphs for r in p.runs if r.text == "강조 문구"]
    res["strong_runs"] = strong_runs[:2]
    if d.tables:
        tb = d.tables[0]
        hdr = tb.rows[0].cells[0]
        res["table_style"] = tb.style.name if tb.style else None
        res["th_xml_shd"] = "w:shd" in hdr._tc.xml
        res["th_bold"] = [r.bold for p in hdr.paragraphs for r in p.runs]
        res["th_text"] = hdr.text
    return res


def render_docx(label: str):
    import subprocess
    import fitz
    src = OUT / f"themed_{label}.docx"
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(src)],
                   check=True, capture_output=True, timeout=120)
    pdf = OUT / f"themed_{label}.pdf"
    doc = fitz.open(str(pdf))
    for i in range(min(2, doc.page_count)):
        doc[i].get_pixmap(dpi=70).save(str(OUT / f"themed_{label}.docx.p{i + 1}.png"))
    return {"pages": doc.page_count, "fonts": sorted({f[3] for p in doc for f in p.get_fonts()})}


if __name__ == "__main__":
    report = {"pdf": build_pdf()}
    report["docx_raw"] = build_docx("Malgun Gothic", with_fix=False, label="raw")
    report["docx_fix"] = build_docx("Malgun Gothic", with_fix=True, label="fix")
    for label in ("raw", "fix"):
        try:
            report[f"render_{label}"] = render_docx(label)
        except Exception as e:  # noqa: BLE001
            report[f"render_{label}"] = f"ERR {e!r}"
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
