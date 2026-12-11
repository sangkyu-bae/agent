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
    # agent-stream-noise-fix §4.2: 그래프 노드 안의 infra 생성기
    SRC / "infrastructure" / "excel_generator",
    SRC / "infrastructure" / "document_extractor",
    SRC / "infrastructure" / "search_decision",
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
        # sub-agent-handoff-quality FR-07: 하위 결과 요약은 내부 호출
        ("application/agent_builder/sub_agent_answer_condenser.py", "_summarize"),
    ],
)
def test_compress_calls_pass_internal_config(rel: str, func_name: str):
    calls = _llm_ainvokes(_func(SRC / rel, func_name))
    assert calls, f"{rel}::{func_name} 에서 llm.ainvoke 를 찾지 못함"
    assert all(_has_config(c) for c in calls)


# ── 규칙 3 (agent-stream-noise-fix §4.2) ─────────────────────────────────
# 실행 경로 infrastructure 생성기의 내부 호출 지점은 INTERNAL_LLM_TAG 를 참조한다.
# 2026-12-01 화면 시연: 엑셀 생성기 계획 JSON이 채팅에 흘렀다(태그 누락).
# 함수 이름이 바뀌면 이 테스트가 실패한다 — 목록을 함께 고칠 것.
INTERNAL_CALL_SITES = [
    ("infrastructure/excel_generator/generator.py", "_invoke"),
    ("infrastructure/document_extractor/composer.py", "_build_trace_config"),
    ("infrastructure/document_extractor/slot_extractor.py", "_build_trace_config"),
    ("infrastructure/search_decision/adapter.py", "decide"),
]

# 사람에게 보일 문장을 만드는 호출 — 태그를 달면 답변이 화면에서 사라진다.
USER_FACING_CALL_SITES = [
    ("application/workflows/excel_analysis_workflow.py", "_invoke_llm"),
]


def _references_internal_tag(func: ast.AST) -> bool:
    return any(
        isinstance(n, ast.Name) and n.id == "INTERNAL_LLM_TAG" for n in ast.walk(func)
    )


@pytest.mark.parametrize("rel, func_name", INTERNAL_CALL_SITES)
def test_infra_internal_calls_reference_tag(rel: str, func_name: str):
    assert _references_internal_tag(_func(SRC / rel, func_name)), (
        f"{rel}::{func_name} 가 INTERNAL_LLM_TAG 를 넘기지 않는다"
    )


@pytest.mark.parametrize("rel, func_name", USER_FACING_CALL_SITES)
def test_user_facing_calls_are_not_tagged(rel: str, func_name: str):
    assert not _references_internal_tag(_func(SRC / rel, func_name))


@pytest.mark.parametrize("rel, func_name", INTERNAL_CALL_SITES)
def test_rule3_detects_missing_tag(rel: str, func_name: str):
    """메타: 태그 참조를 지운 함수는 검사에 걸린다 (빈 검사로 통과하지 않게).

    Analysis G-3: 4곳 모두 — 원본에서는 참조가 있고, 지우면 없어야 한다.
    """
    assert _references_internal_tag(_func(SRC / rel, func_name))
    source = (SRC / rel).read_text(encoding="utf-8")
    stripped = source.replace("INTERNAL_LLM_TAG", "OTHER_TAG")
    tree = ast.parse(stripped)
    func = next(
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == func_name
    )
    assert not _references_internal_tag(func)
