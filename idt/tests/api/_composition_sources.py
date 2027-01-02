"""조립 파일 소스 도우미 — `main.py` 와 `src/api/*_di.py` 를 함께 본다.

배선 계약 테스트가 `main.py` 만 읽으면, 조립 코드를 다른 파일로 옮긴 뒤
검사 대상이 없는데도 통과할 수 있다. 그래서 찾는 호출이 하나도 없으면 실패한다.
Design Ref: main-di-split §8.3.
"""
import ast
from pathlib import Path

API_DIR = Path(__file__).resolve().parents[2] / "src" / "api"


def composition_paths() -> list[Path]:
    """앱을 조립하는 파일 전체."""
    return [API_DIR / "main.py", *sorted(API_DIR.glob("*_di.py"))]


def composition_trees() -> dict[str, ast.Module]:
    """파일 이름 → 구문 트리."""
    return {
        path.name: ast.parse(path.read_text(encoding="utf-8"))
        for path in composition_paths()
    }


def callee_name(call: ast.Call) -> str | None:
    """`Cls(...)` 와 `mod.Cls(...)` 를 모두 인식한다."""
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def composition_calls(name: str) -> list[ast.Call]:
    """조립 파일 전체에서 `name(...)` 호출을 찾는다. 하나도 없으면 실패."""
    calls = [
        node
        for tree in composition_trees().values()
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and callee_name(node) == name
    ]
    assert calls, f"{name}(...) 호출이 조립 파일(main.py, *_di.py)에 없다"
    return calls


def composition_source() -> str:
    """문자열로 검사하는 테스트용 — 조립 파일 소스를 이어 붙인다."""
    return "\n".join(
        path.read_text(encoding="utf-8") for path in composition_paths()
    )
