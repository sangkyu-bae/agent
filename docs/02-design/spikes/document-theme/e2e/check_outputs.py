"""E2E 산출물 검사: SC-1(PDF) / SC-2(Word) / FR-09(삭제 후 기본 모양). agent_mcp venv(fitz·python-docx)로 실행."""
import io
import json
import sys
from pathlib import Path

import fitz
from docx import Document

D = Path(sys.argv[1])
report = {}


def pdf_info(path: Path):
    doc = fitz.open(str(path))
    p0 = doc[0]
    spans = [s for b in p0.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
    texts = [s["text"] for s in spans]
    h_spans = [s for s in spans if s["size"] >= 19]
    non_theme = sorted({s["font"] for s in spans if "Pretendard" not in s["font"] and s["text"].strip()})
    for i in range(min(2, doc.page_count)):
        doc[i].get_pixmap(dpi=70).save(str(D / f"{path.stem}.p{i + 1}.png"))
    return {
        "pages": doc.page_count,
        "page_mm": [round(p0.rect.width / 72 * 25.4), round(p0.rect.height / 72 * 25.4)],
        "fonts": sorted({f[3].split("+")[-1] for p in doc for f in p.get_fonts()}),
        "non_pretendard_text_fonts": non_theme,
        "header": any("대외비" in t for t in texts),
        "footer": any("상상인플러스저축은행" in t for t in texts),
        "page_number": [t for t in texts if " / " in t][:1],
        "title_color": sorted({f"#{s['color']:06X}" for s in h_spans}),
        "images_p1": len(p0.get_images()),
        "replacement_chars": sum(t.count("�") for t in texts),
    }


for name in ("preview.pdf", "run_pdf.pdf", "run_after_delete.pdf"):
    if (D / name).exists():
        report[name] = pdf_info(D / name)

d = Document(str(D / "run_docx.docx"))
sec = d.sections[0]
h1 = d.styles["Heading 1"]
strong_runs = [r for p in d.paragraphs for r in p.runs if r.style is not None and r.style.name == "Strong"]
report["run_docx.docx"] = {
    "page_mm": [round(sec.page_width.mm), round(sec.page_height.mm)],
    "margins_mm": [round(x.mm) for x in (sec.top_margin, sec.bottom_margin, sec.left_margin, sec.right_margin)],
    "header_text": sec.header.paragraphs[0].text.strip(),
    "header_has_logo": "graphicData" in sec.header._element.xml,
    "footer_has_PAGE": "PAGE" in sec.footer._element.xml,
    "heading1": {"size": h1.font.size.pt if h1.font.size else None,
                 "color": str(h1.font.color.rgb) if h1.font.color and h1.font.color.rgb else None},
    "normal_font": d.styles["Normal"].font.name,
    "table_styles": [t.style.name for t in d.tables],
    "strong_runs": len(strong_runs),
    "heading_styles_used": sorted({p.style.name for p in d.paragraphs if p.style.name.startswith("Heading")}),
}
(D / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=True, indent=1))
