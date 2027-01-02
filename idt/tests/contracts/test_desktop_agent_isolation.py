"""windows-desktop-agent 격리 계약 (설계서 §8.2 16, §9.1) — 방화벽 모듈과 같은 I1~I4.

I1  기존 코드는 desktop_agent 를 import 하지 않는다
I2  main.py 는 조립 파일(desktop_agent_di)만 안다
I3  레이어 방향: domain 은 표준 라이브러리만, application 은 infrastructure 를 모른다
I4  기본값은 꺼짐이고 외부 LLM 예외 목록은 비어 있다
"""

import ast
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_PKG = "desktop_agent"
_OWNED = {
    "api/desktop_agent_di.py",
    "api/routes/desktop_agent_router.py",
    "interfaces/schemas/desktop_agent.py",
}


def _imports(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
            found.extend(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
    return found


def _layer(layer: str) -> list[tuple[str, str]]:
    files = list((_SRC / layer / _PKG).rglob("*.py"))
    assert files, layer
    return [(p.name, m) for p in files for m in _imports(p)]


def test_I1_core_does_not_import_the_module():
    offenders = []
    for path in _SRC.rglob("*.py"):
        rel = path.relative_to(_SRC).as_posix()
        if f"/{_PKG}/" in f"/{rel}" or rel in _OWNED or rel == "api/main.py":
            continue
        offenders += [f"{rel} -> {m}" for m in _imports(path) if _PKG in m]
    assert offenders == []


def test_I2_main_only_knows_the_di_module():
    mods = [m for m in _imports(_SRC / "api" / "main.py") if _PKG in m]
    assert mods and all(m.startswith("src.api.desktop_agent_di") for m in mods), mods


def test_I3_domain_uses_stdlib_only():
    assert [
        (f, m)
        for f, m in _layer("domain")
        if not m.startswith(f"src.domain.{_PKG}")
        and m.split(".")[0] not in sys.stdlib_module_names
    ] == []


def test_I3_application_and_infrastructure_direction():
    web = ("fastapi", "httpx")
    assert [
        (f, m)
        for f, m in _layer("application")
        if m.startswith(("src.infrastructure", "src.api", "src.interfaces"))
        or m.split(".")[0] in web
    ] == []
    assert [
        (f, m)
        for f, m in _layer("infrastructure")
        if m.startswith(("src.application", "src.api", "src.interfaces"))
        or m.split(".")[0] == "fastapi"
    ] == []


def test_I4_defaults():
    defaults = {
        n.target.id: n.value.value
        for n in ast.walk(ast.parse((_SRC / "config.py").read_text(encoding="utf-8")))
        if isinstance(n, ast.AnnAssign)
        and isinstance(n.target, ast.Name)
        and n.target.id.startswith("desktop_agent_")
        and isinstance(n.value, ast.Constant)
    }
    assert defaults == {
        "desktop_agent_enabled": False,
        "desktop_agent_llm_model_id": "",
        "desktop_agent_external_llm_test_devices": "",
        "desktop_agent_internal_llm_hosts": "",
    }
