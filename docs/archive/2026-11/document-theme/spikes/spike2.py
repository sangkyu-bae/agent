"""스파이크 2: MCP가 테마 값을 몰라도 되는지 확인.

- 기준 docx에 'ThemeTable' 표 스타일(firstRow 조건부 서식: 배경·글자색·굵게)을 정의
- htmldocx parser.table_style = 'ThemeTable' 로 변환
- 굵은 run → 기준 docx의 'Strong' 문자 스타일 적용(일반 규칙, 테마 값 불필요)
- 머리글: 기본 Header 스타일 탭(가운데·오른쪽) 정리 후 오른쪽 정렬 확인
"""
import io
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/tmp/spike")
import spike  # noqa: E402
from docx import Document  # noqa: E402
from docx.oxml import parse_xml  # noqa: E402
from docx.oxml.ns import nsdecls, qn  # noqa: E402

OUT = Path("/tmp/spike/out2")
OUT.mkdir(parents=True, exist_ok=True)
T = spike.THEME

TABLE_STYLE_XML = f"""
<w:style {nsdecls('w')} w:type="table" w:customStyle="1" w:styleId="ThemeTable">
  <w:name w:val="ThemeTable"/>
  <w:basedOn w:val="TableGrid"/>
  <w:tblPr>
    <w:tblBorders>
      <w:top w:val="single" w:sz="4" w:color="999999"/><w:left w:val="single" w:sz="4" w:color="999999"/>
      <w:bottom w:val="single" w:sz="4" w:color="999999"/><w:right w:val="single" w:sz="4" w:color="999999"/>
      <w:insideH w:val="single" w:sz="4" w:color="999999"/><w:insideV w:val="single" w:sz="4" w:color="999999"/>
    </w:tblBorders>
  </w:tblPr>
  <w:tblStylePr w:type="firstRow">
    <w:rPr><w:b/><w:color w:val="{T['table_header_fg'].lstrip('#')}"/></w:rPr>
    <w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{T['table_header_bg'].lstrip('#')}"/></w:tcPr>
  </w:tblStylePr>
</w:style>
"""


def build_base() -> bytes:
    raw = spike.build_base_docx(T, "Malgun Gothic")
    doc = Document(io.BytesIO(raw))
    doc.styles.element.append(parse_xml(TABLE_STYLE_XML))
    # Strong 문자 스타일 보장 + 강조색
    try:
        strong = doc.styles["Strong"]
    except KeyError:
        from docx.enum.style import WD_STYLE_TYPE
        strong = doc.styles.add_style("Strong", WD_STYLE_TYPE.CHARACTER)
    strong.font.bold = True
    strong.font.color.rgb = spike.hex_rgb(T["color_accent"])
    # 머리글/바닥글: 스타일 기본 탭 제거 → 오른쪽 탭 하나만
    for st_name in ("Header", "Footer"):
        ppr = doc.styles[st_name].element.pPr
        if ppr is not None:
            tabs = ppr.find(qn("w:tabs"))
            if tabs is not None:
                ppr.remove(tabs)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def mcp_convert(base: bytes, html: str, table_style: str) -> bytes:
    """MCP 쪽에서 할 일 — 테마 값 없이 기준 docx 규칙만 사용."""
    from htmldocx import HtmlToDocx
    document = Document(io.BytesIO(base))
    style_names = {s.name for s in document.styles}
    parser = HtmlToDocx()
    parser.table_style = table_style if table_style in style_names else "Table Grid"
    parser.add_html_to_document(html, document)
    has_strong = "Strong" in style_names
    for p in document.paragraphs:
        for r in p.runs:
            if r.bold and has_strong and p.style.name.startswith(("Normal", "List")):
                r.style = document.styles["Strong"]
                r.bold = None  # 스타일에 맡김
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


base = build_base()
(OUT / "base.docx").write_bytes(base)
data = mcp_convert(base, spike.HTML_BODY, "ThemeTable")
(OUT / "themed.docx").write_bytes(data)

d = Document(io.BytesIO(data))
tb = d.tables[0]
report = {
    "table_style": tb.style.name,
    "tblLook": tb._tbl.tblPr.xml.split("tblLook")[1][:120] if "tblLook" in tb._tbl.tblPr.xml else None,
    "strong_runs": [(r.text, r.style.name) for p in d.paragraphs for r in p.runs if r.text == "강조 문구"][:1],
    "header": d.sections[0].header.paragraphs[0].text,
}
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(OUT / "themed.docx")],
               check=True, capture_output=True, timeout=120)
import fitz  # noqa: E402
pdf = fitz.open(str(OUT / "themed.pdf"))
pdf[0].get_pixmap(dpi=70).save(str(OUT / "themed.docx.p1.png"))
# 표 머리행 첫 셀의 글자색 측정
for b in pdf[0].get_text("dict")["blocks"]:
    for l in b.get("lines", []):
        for s in l["spans"]:
            if s["text"].strip() in ("구분", "강조 문구"):
                report.setdefault("rendered_colors", []).append((s["text"].strip(), f"#{s['color']:06X}"))
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=True, indent=1))
