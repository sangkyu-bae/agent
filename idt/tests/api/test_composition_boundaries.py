"""조립 파일 경계 계약 — main-di-split §2.1, §3.2 (T-3, T-4).

- 어떤 `*_di.py` 도 `main.py` 를 import 하지 않는다 (순환 참조, 전역 이중화 방지)
- 공용 파일은 아래 방향으로만 의존한다: runtime → llm → pii → core
- 바뀌는 전역(슬롯·싱글턴)은 소유 파일 밖에서 이름으로 가져오지 않는다
"""
import ast
from pathlib import Path

import pytest

from tests.api._composition_sources import composition_trees

_SRC = Path(__file__).resolve().parents[2] / "src"
_PKG = "src.api"

# 파일 → import 해도 되는 공용 조립 파일
_SHARED_ALLOWED = {
    "core_di": set(),
    "clients_di": set(),
    "pii_di": {"core_di"},
    "llm_di": {"core_di", "pii_di"},
    "runtime_di": {"core_di", "pii_di", "llm_di", "clients_di"},
}


def _api_imports(tree: ast.Module) -> set[str]:
    """`src.api` 바로 아래 모듈 이름. 함수 안 import 와 `from src.api import x` 포함."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == _PKG:
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(f"{_PKG}."):
                found.add(node.module.split(".")[2])
        elif isinstance(node, ast.Import):
            found.update(
                alias.name.split(".")[2]
                for alias in node.names
                if alias.name.startswith(f"{_PKG}.")
            )
    return found


def _mutable_globals(tree: ast.Module) -> set[str]:
    """함수 안에서 `global` 로 다시 대입되는 이름."""
    return {
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Global)
        for name in node.names
    }


def test_no_di_module_imports_main():
    offenders = [
        name
        for name, tree in composition_trees().items()
        if name != "main.py" and "main" in _api_imports(tree)
    ]
    assert offenders == []


@pytest.mark.parametrize("module", sorted(_SHARED_ALLOWED))
def test_shared_module_depends_downward_only(module: str):
    trees = composition_trees()
    assert f"{module}.py" in trees, f"{module}.py 가 없다"
    shared = _api_imports(trees[f"{module}.py"]) & set(_SHARED_ALLOWED)
    assert shared <= _SHARED_ALLOWED[module]


def test_mutable_globals_are_not_imported_by_name():
    """이름으로 가져오면 import 시점의 값(None)이 고정된다 — getter/setter 만 쓴다."""
    owned = {
        f"{_PKG}.{name.removesuffix('.py')}": _mutable_globals(tree)
        for name, tree in composition_trees().items()
    }
    assert "_attachment_store" in owned.get(f"{_PKG}.runtime_di", set())
    offenders = [
        f"{path.relative_to(_SRC).as_posix()}: {node.module}.{alias.name}"
        for path in _SRC.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module in owned
        for alias in node.names
        if alias.name in owned[node.module]
    ]
    assert offenders == []


def test_import_scan_detects_nested_and_package_imports():
    tree = ast.parse(
        "def f():\n    from src.api.main import app\n"
        "from src.api import llm_di\nimport src.api.pii_di\n"
    )
    assert _api_imports(tree) == {"main", "llm_di", "pii_di"}
