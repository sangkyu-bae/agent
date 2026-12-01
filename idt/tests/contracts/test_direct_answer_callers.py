"""direct_answer 호출자 opt-in 계약 — reference-direct-answer T15 (Design §7).

reference_context 계약과 같은 규칙:
- `RunAgentRequest(direct_answer=...)` 를 만드는 곳은 시장 분석 어댑터뿐이다
- HTTP·WS 라우트는 이 필드를 만들지 않는다 (요청 스키마로도 들어올 수 없다)
- `_prepare_graph` 가 compile 에 전달한다
"""

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_ALLOWED = {"infrastructure/market_analysis/adapters/agent_runner.py"}


def _request_callers() -> set[str]:
    found = set()
    for path in _SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            if name == "RunAgentRequest" and any(
                kw.arg == "direct_answer" for kw in node.keywords
            ):
                found.add(path.relative_to(_SRC).as_posix())
    return found


def test_only_market_analysis_adapter_builds_request_with_it():
    assert _request_callers() == _ALLOWED


def test_http_routes_never_set_it():
    for rel in ("api/routes/agent_builder_router.py", "api/routes/ws_router.py"):
        assert "direct_answer" not in (_SRC / rel).read_text(encoding="utf-8"), rel


def test_prepare_graph_passes_it_to_compile():
    tree = ast.parse(
        (_SRC / "application/agent_builder/run_agent_use_case.py").read_text(
            encoding="utf-8"
        )
    )
    prepare = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_prepare_graph"
    )
    assert "direct_answer" in ast.unparse(prepare)


def _request_callers_with(field: str) -> set[str]:
    found = set()
    for path in _SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            if name == "RunAgentRequest" and any(
                kw.arg == field for kw in node.keywords
            ):
                found.add(path.relative_to(_SRC).as_posix())
    return found


def test_only_market_analysis_adapter_sets_grounding():
    """direct-answer-grounding-policy T12: 판정 끄기도 어댑터 1곳만."""
    assert _request_callers_with("direct_answer_grounding") == _ALLOWED


def test_http_routes_never_set_grounding():
    for rel in ("api/routes/agent_builder_router.py", "api/routes/ws_router.py"):
        text = (_SRC / rel).read_text(encoding="utf-8")
        assert "direct_answer_grounding" not in text, rel
