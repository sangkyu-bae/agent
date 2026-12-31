"""runtime_di.get_prompt_guard() — Design §4.4, FR-10 (탈착형 이음매).

킬스위치 off → None, on → PromptGuardService, judge off → judge=None, 조립 실패 → None.
"""
import pytest
from src.application.prompt_guard.service import PromptGuardService


@pytest.fixture
def runtime(monkeypatch):
    from src.api import runtime_di

    monkeypatch.setattr(runtime_di, "_prompt_guard", None)
    monkeypatch.setattr(runtime_di, "_prompt_guard_built", False)
    return runtime_di


def test_disabled_returns_none(runtime, monkeypatch):
    monkeypatch.setattr(runtime.settings, "prompt_guard_enabled", False)
    assert runtime.get_prompt_guard() is None


def test_enabled_returns_service_with_judge(runtime, monkeypatch):
    monkeypatch.setattr(runtime.settings, "prompt_guard_enabled", True)
    monkeypatch.setattr(runtime.settings, "prompt_guard_judge_enabled", True)
    guard = runtime.get_prompt_guard()
    assert isinstance(guard, PromptGuardService)
    assert guard._judge is not None
    assert runtime.get_prompt_guard() is guard  # 싱글톤


def test_judge_disabled_builds_service_without_judge(runtime, monkeypatch):
    monkeypatch.setattr(runtime.settings, "prompt_guard_enabled", True)
    monkeypatch.setattr(runtime.settings, "prompt_guard_judge_enabled", False)
    guard = runtime.get_prompt_guard()
    assert isinstance(guard, PromptGuardService)
    assert guard._judge is None


def test_both_chat_use_cases_receive_prompt_guard_kwarg():
    """Check G-7: 두 유스케이스 생성에 prompt_guard=get_prompt_guard() 가 넘어간다.

    런타임 조립은 DB·LLM 이 필요해 여기선 소스 계약으로 고정한다
    (ast-source-contract-tests).
    """
    import ast

    from tests.api._composition_sources import composition_calls

    for name in ("GeneralChatUseCase", "RunAgentUseCase"):
        for call in composition_calls(name):
            values = [kw.value for kw in call.keywords if kw.arg == "prompt_guard"]
            assert [ast.unparse(v) for v in values] == ["get_prompt_guard()"], name


def test_assembly_failure_returns_none_and_warns(runtime, monkeypatch):
    monkeypatch.setattr(runtime.settings, "prompt_guard_enabled", True)
    # 잘못된 mode → PromptGuardService 생성자 ValueError → 조립 실패 경로
    monkeypatch.setattr(runtime.settings, "prompt_guard_mode", "whatever")
    assert runtime.get_prompt_guard() is None
    assert runtime.get_prompt_guard() is None  # 재시도하지 않고 None 유지
