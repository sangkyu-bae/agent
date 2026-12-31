"""앱 배선 스냅샷 — 조립 코드를 옮기기 전후의 결과를 비교한다.

Design Ref: main-di-split §8.1. 결과는 로컬 .env(킬스위치)에 따라 달라지므로
커밋하지 않고, 같은 환경에서 전후로 만들어 diff 한다.

사용법 (idt/ 에서):
    python scripts/dump_app_wiring.py before.json
    # 코드 이동 후
    python scripts/dump_app_wiring.py after.json
    diff before.json after.json

lifespan 을 실행하지 않으므로 백그라운드 작업은 시작되지 않는다.
"""
import ast
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _operations(app) -> list[str]:
    """등록 순서 그대로의 (메서드, 경로, operationId). app.routes 는 순회하지 않는다."""
    return [
        f"{method.upper()} {path} {operation.get('operationId')}"
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if method in _HTTP_METHODS
    ]


def _router_order() -> list[str]:
    """main.py 의 라우터 등록·wire 호출 순서 (OpenAPI 에 없는 WebSocket 포함)."""
    tree = ast.parse((_ROOT / "src/api/main.py").read_text(encoding="utf-8"))
    create_app = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "create_app"
    )
    calls = [node for node in ast.walk(create_app) if isinstance(node, ast.Call)]
    ordered = sorted(calls, key=lambda node: (node.lineno, node.col_offset))
    result = []
    for call in ordered:
        if isinstance(call.func, ast.Attribute) and call.func.attr == "include_router":
            result.append(f"include_router {ast.unparse(call.args[0])}")
        elif isinstance(call.func, ast.Name) and call.func.id.startswith("wire_"):
            result.append(call.func.id)
    return result


def _overrides(app) -> list[str]:
    """의존성 등록 대상 → 팩토리 이름. 모듈 경로는 이동하면 바뀌므로 뺀다."""
    return sorted(
        f"{key.__module__}.{key.__qualname__} -> "
        f"{getattr(value, '__qualname__', type(value).__name__)}"
        for key, value in app.dependency_overrides.items()
    )


def main(output: str) -> None:
    from src.api.main import app

    snapshot = {
        "operations": _operations(app),
        "router_order": _router_order(),
        "overrides": _overrides(app),
    }
    Path(output).write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    counts = ", ".join(f"{name}={len(items)}" for name, items in snapshot.items())
    sys.stdout.write(f"{output}: {counts}\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/dump_app_wiring.py <output.json>")
    main(sys.argv[1])
