"""라우트 우선순위 계약 — main-di-split §8.2 T-5.

`/agents/{agent_id}` 같은 변수 경로가 `/agents/my` 같은 고정 경로보다 먼저 등록되면
고정 경로 요청을 가로챈다. 특정 경로만 고르지 않고 앱 전체를 검사한다.
"""
import re

_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
_VARIABLE = re.compile(r"\{[^}]*\}")


def _pattern(path: str) -> re.Pattern[str]:
    parts = [re.escape(part) for part in _VARIABLE.split(path)]
    return re.compile("^" + "[^/]+".join(parts) + "$")


def _overlaps(operations: list[tuple[str, str]]) -> list[tuple[str, str, bool]]:
    """(더 구체적인 경로, 그것과도 맞는 변수 경로, 가로채이는지) 목록.

    operations 는 등록 순서의 (메서드, 경로).
    """
    found = []
    for i, (method, path) in enumerate(operations):
        sample = _VARIABLE.sub("x", path)
        for j, (other_method, other) in enumerate(operations):
            if method != other_method or path == other or "{" not in other:
                continue
            if _pattern(other).match(sample) and not _pattern(path).match(
                _VARIABLE.sub("y", other)
            ):
                found.append((f"{method} {path}", other, j < i))
    return found


def _app_operations() -> list[tuple[str, str]]:
    from src.api.main import app

    return [
        (method, path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if method in _HTTP_METHODS
    ]


def test_no_fixed_path_is_captured_by_earlier_variable_path():
    overlaps = _overlaps(_app_operations())
    assert ("get /api/v1/agents/my", "/api/v1/agents/{agent_id}", False) in overlaps
    captured = [f"{path} ← {other}" for path, other, is_captured in overlaps if is_captured]
    assert captured == [], "먼저 등록된 변수 경로가 고정 경로를 가로챈다"


def test_detects_captured_path_when_order_is_swapped():
    fixed, variable = ("get", "/agents/my"), ("get", "/agents/{agent_id}")
    assert _overlaps([fixed, variable]) == [("get /agents/my", "/agents/{agent_id}", False)]
    assert _overlaps([variable, fixed]) == [("get /agents/my", "/agents/{agent_id}", True)]


def test_ignores_other_methods_and_different_depth():
    assert _overlaps([("get", "/a/{id}"), ("post", "/a/my"), ("get", "/a/my/list")]) == []
