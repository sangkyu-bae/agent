"""module-3 컨테이너 확인: 새 HtmlDocxConverter(base_docx·table_style·Strong)로 견본 변환 → soffice 렌더."""
import base64
import io
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/tmp/m3/src")      # worktree 변환기 코드
sys.path.insert(1, "/tmp/m3")          # 스파이크 헬퍼
import spike  # noqa: E402
from docx import Document  # noqa: E402
from docx.oxml import parse_xml  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from mcp_doc_convert_server.converters import HtmlDocxConverter  # noqa: E402
import mcp_doc_convert_server.converters.html_docx as mod  # noqa: E402

OUT = Path("/tmp/m3/out")
OUT.mkdir(parents=True, exist_ok=True)
T = spike.THEME

TABLE = spike.TABLE_STYLE_XML if hasattr(spike, "TABLE_STYLE_XML") else None


def build_base() -> bytes:
    from docx.oxml.ns import nsdecls
    raw = spike.build_base_docx(T, "Malgun Gothic")
    doc = Document(io.BytesIO(raw))
    doc.styles.element.append(parse_xml(f"""
<w:style {nsdecls('w')} w:type="table" w:customStyle="1" w:styleId="ThemeTable">
  <w:name w:val="ThemeTable"/><w:basedOn w:val="TableGrid"/>
  <w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>
  <w:tblStylePr w:type="firstRow">
    <w:rPr><w:b/><w:color w:val="{T['table_header_fg'][1:]}"/></w:rPr>
    <w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{T['table_header_bg'][1:]}"/></w:tcPr>
  </w:tblStylePr>
</w:style>"""))
    doc.styles["Strong"].font.color.rgb = spike.hex_rgb(T["color_accent"])
    for name in ("Header", "Footer"):
        ppr = doc.styles[name].element.pPr
        tabs = ppr.find(qn("w:tabs")) if ppr is not None else None
        if tabs is not None:
            ppr.remove(tabs)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


out, warnings = HtmlDocxConverter().convert(
    spike.HTML_BODY.encode("utf-8"),
    options={"base_docx": base64.b64encode(build_base()).decode(), "table_style": "ThemeTable"},
)
(OUT / "m3.docx").write_bytes(out)
d = Document(io.BytesIO(out))
report = {
    "module_file": mod.__file__,
    "warnings": warnings,
    "table_style": d.tables[0].style.name,
    "strong_style": [r.style.name for p in d.paragraphs for r in p.runs if r.text == "강조 문구"][:1],
    "margins_mm": [round(x.mm) for x in (d.sections[0].top_margin, d.sections[0].left_margin)],
    "header": d.sections[0].header.paragraphs[0].text.strip(),
}
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(OUT / "m3.docx")],
               check=True, capture_output=True, timeout=120)
import fitz  # noqa: E402
fitz.open(str(OUT / "m3.pdf"))[0].get_pixmap(dpi=70).save(str(OUT / "m3.p1.png"))
print(json.dumps(report, ensure_ascii=True))
