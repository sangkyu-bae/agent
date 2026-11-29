"""내부 판단용 LLM 호출은 채팅 토큰 스트림에 흐르지 않는다 (계약 테스트).

배경(2026-11-29 실측): OpenAI 모델은 `with_structured_output` 기본 방식이
json_schema 라 결정 JSON 이 본문 토큰으로 스트리밍된다. 수퍼바이저·딥서치
plan/extract/evaluate 의 JSON 515토큰이 실행 중 채팅에 그대로 보였다.
`_map_chat_stream` 은 INTERNAL_LLM_TAG 가 붙은 호출만 거르므로, 사람에게
보여 줄 문장이 아닌 호출은 모두 이 태그를 config 로 넘겨야 한다.

규칙:
  1. 실행 경로의 `with_structured_output(...)` 결과로 부르는 `ainvoke` 는 전부
     `config=` 를 넘긴다 (구조화 출력은 사람용 문장이 아니다).
  2. 지정한 내부 호출(검색 결과 압축·문서생성기 HTML 작성)도 `config=` 를 넘긴다.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[3] / "src"

RUN_PATH_DIRS = [
    SRC / "application" / "agent_builder",
    SRC / "application" / "deep_search",
]


def _is_structured_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "with_structured_output"
    )


def _structured_names(func: ast.AST) -> set[str]:
    """함수 안에서 with_structured_output 결과를 담은 변수 이름."""
    names: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and _is_structured_call(node.value):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return names


def _has_config(call: ast.Call) -> bool:
    return any(kw.arg == "config" for kw in call.keywords)


def _structured_ainvokes_without_config(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    missing: list[str] = []
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for func in funcs:
        names = _structured_names(func)
        for node in ast.walk(func):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "ainvoke":
                continue
            receiver = node.func.value
            structured = _is_structured_call(receiver) or (
                isinstance(receiver, ast.Name) and receiver.id in names
            )
            if structured and not _has_config(node):
                missing.append(f"{path.relative_to(SRC)}:{node.lineno}")
    return sorted(set(missing))


def _run_path_files() -> list[Path]:
    return sorted(p for d in RUN_PATH_DIRS for p in d.rglob("*.py"))


def test_structured_output_calls_pass_internal_config():
    missing = [m for p in _run_path_files() for m in _structured_ainvokes_without_config(p)]
    assert missing == [], f"INTERNAL_LLM_TAG config 없는 구조화 출력 호출: {missing}"


def test_contract_detects_known_structured_sites():
    """감지기가 실제로 호출을 찾는지 확인 (빈 검사로 통과하지 않게)."""
    tree_hits = 0
    for p in _run_path_files():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        tree_hits += sum(1 for n in ast.walk(tree) if _is_structured_call(n))
    assert tree_hits >= 8


def _func(path: Path, name: str) -> ast.AST:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in {path}")


def _llm_ainvokes(func: ast.AST) -> list[ast.Call]:
    return [
        n for n in ast.walk(func)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == "ainvoke"
        and isinstance(n.func.value, ast.Name) and n.func.value.id == "llm"
    ]


@pytest.mark.parametrize(
    "rel, func_name",
    [
        ("application/agent_builder/search_pipeline.py", "_compress_result"),
        ("application/agent_builder/collect_pipeline.py", "_maybe_compress"),
    ],
)
def test_compress_calls_pass_internal_config(rel: str, func_name: str):
    calls = _llm_ainvokes(_func(SRC / rel, func_name))
    assert calls, f"{rel}::{func_name} 에서 llm.ainvoke 를 찾지 못함"
    assert all(_has_config(c) for c in calls)
