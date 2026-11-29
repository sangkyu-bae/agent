"""module-4 실렌더(컨테이너 쪽): 운영 변환기와 같은 경로로 PDF·Word를 만들고 검사한다.

/tmp/m4/src = agent_mcp worktree 변환기 코드, /tmp/m4/in = m4_prepare 출력.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/tmp/m4/src")
import fitz  # noqa: E402
from mcp_doc_convert_server.converters import HtmlDocxConverter, WeasyPrintConverter  # noqa: E402

IN, OUT = Path("/tmp/m4/in"), Path("/tmp/m4/out")
OUT.mkdir(parents=True, exist_ok=True)
report = {}

pdf, _ = WeasyPrintConverter().convert((IN / "pdf_input.html").read_bytes(), options={})
(OUT / "weasy.pdf").write_bytes(pdf)
seen = {}
for _p in fitz.open(stream=pdf, filetype="pdf"):
    for _b in _p.get_text("dict")["blocks"]:
        for _l in _b.get("lines", []):
            for _s in _l["spans"]:
                if "Pretendard" not in _s["font"]:
                    seen.setdefault(_s["font"], set()).add(repr(_s["text"]))
report["pdf_non_theme_spans"] = {k: sorted(v)[:6] for k, v in seen.items()}
doc = fitz.open(stream=pdf, filetype="pdf")
p0 = doc[0]
texts = [s["text"].strip() for b in p0.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
report["pdf"] = {
    "pages": doc.page_count,
    "fonts": sorted({f[3] for p in doc for f in p.get_fonts()}),
    "has_header": any("대외비" in t for t in texts),
    "has_footer": any("상상인플러스" in t for t in texts),
    "page_no": [t for t in texts if "/" in t][:2],
    "images_p1": len(p0.get_images()),
    "notdef_chars": sum(t.count("�") for t in texts),
}
for i in range(min(2, doc.page_count)):
    doc[i].get_pixmap(dpi=70).save(str(OUT / f"pdf.p{i + 1}.png"))

opts = json.loads((IN / "docx_options.json").read_text())
docx, warnings = HtmlDocxConverter().convert((IN / "body.html").read_bytes(), options=opts)
(OUT / "theme.docx").write_bytes(docx)
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(OUT / "theme.docx")],
               check=True, capture_output=True, timeout=120)
d = fitz.open(str(OUT / "theme.pdf".replace("theme.pdf", "theme.pdf")))
dd = fitz.open(str(OUT / "theme.docx").replace(".docx", ".pdf"))
dd[0].get_pixmap(dpi=70).save(str(OUT / "docx.p1.png"))
report["docx"] = {"warnings": warnings, "pages": dd.page_count}
print(json.dumps(report, ensure_ascii=True))
