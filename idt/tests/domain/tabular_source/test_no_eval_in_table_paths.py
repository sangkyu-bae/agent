"""Analysis G-1 — 표 추출 경로에 문자열 평가가 없음을 고정 (Design §7, S1 보강).

PR-A의 `test_no_eval_in_excel_paths.py`는 엑셀 연산·수식 경로만 본다. 도구 결과(외부
입력)를 직접 읽는 표 추출 경로도 같은 규칙을 지킨다 — json.loads·정규식만 쓴다.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3] / "src"
PATHS = [
    "domain/tabular_source",
    "application/agent_builder/tool_table_sources.py",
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
            if FORBIDDEN.search(line.split("#", 1)[0]):
                hits.append(f"{path.relative_to(ROOT)}:{n}")
    assert hits == []
