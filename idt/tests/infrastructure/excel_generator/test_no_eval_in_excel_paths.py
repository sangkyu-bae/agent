"""S1 — 엑셀 연산·수식 경로에 문자열 평가가 없음을 고정.

excel-report-pivot-sources Design §7.

derive 식·엑셀 수식은 토큰 파서로만 해석한다. eval/exec, DataFrame.eval/query가
들어오면 LLM이 쓴 명세가 코드로 실행될 수 있다.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3] / "src"
PATHS = [
    "domain/excel_generator",
    "domain/excel_preview",
    "infrastructure/excel_generator",
    "infrastructure/excel_export/styled_excel_exporter.py",
    "infrastructure/excel/formula_cache_filler.py",
    "infrastructure/excel/preview_reader.py",
]
FORBIDDEN = re.compile(r"(?<![\w.])(eval|exec)\s*\(|\.(eval|query)\s*\(")


def _files():
    for rel in PATHS:
        path = ROOT / rel
        yield from (path.rglob("*.py") if path.is_dir() else [path])


def test_paths_exist():
    assert all((ROOT / rel).exists() for rel in PATHS)


def test_no_string_evaluation():
    hits = []
    for path in _files():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if FORBIDDEN.search(code):
                hits.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()}")
    assert hits == []
