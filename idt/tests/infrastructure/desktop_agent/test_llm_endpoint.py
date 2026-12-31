"""windows-desktop-agent §8.2 6 — 실제 LLMFactory 로 만든 모델의 접속 주소.

SDK 내부 속성을 읽으므로 SDK 를 올려 깨지면 이 테스트가 먼저 실패해야 한다.
"""

from datetime import datetime

import pytest
from src.domain.llm_model.entity import LlmModel
from src.infrastructure.desktop_agent.llm_endpoint import actual_host
from src.infrastructure.llm.llm_factory import LLMFactory

NOW = datetime(2026, 12, 30)


def _host(provider, name, base_url=None):
    return actual_host(
        LLMFactory().create(
            LlmModel(
                id="m",
                provider=provider,
                model_name=name,
                display_name=name,
                description=None,
                api_key_env="DESKTOP_TEST_KEY",
                max_tokens=None,
                is_active=True,
                is_default=False,
                created_at=NOW,
                updated_at=NOW,
                base_url=base_url,
            )
        )
    )


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("DESKTOP_TEST_KEY", "fake")
    for name in (
        "OPENAI_BASE_URL",
        "OPENAI_API_BASE",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_API_URL",
        "OLLAMA_HOST",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    ("provider", "name", "base_url", "expected"),
    [
        ("openai", "gpt-4o-mini", None, "api.openai.com"),
        ("openai", "local", "http://llm.internal:8001/v1", "llm.internal"),
        ("anthropic", "claude-3-5-haiku-latest", None, "api.anthropic.com"),
        ("anthropic", "claude-opus-5-6", None, "api.anthropic.com"),
        # F3: LLMFactory 는 anthropic 의 base_url 을 쓰지 않는다. DB 값으로 판정하면 내부로 오판한다.
        (
            "anthropic",
            "claude-3-5-haiku-latest",
            "http://llm.internal",
            "api.anthropic.com",
        ),
        ("ollama", "llama3", "http://llm.internal:11434", "llm.internal"),
    ],
)
def test_actual_host(provider, name, base_url, expected):
    assert _host(provider, name, base_url) == expected


def test_environment_override_is_seen(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "https://proxy.example.test/v1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.example.test")
    assert _host("openai", "gpt-4o-mini") == "proxy.example.test"
    assert _host("anthropic", "claude-3-5-haiku-latest") == "proxy.example.test"


def test_unknown_client_is_none():
    assert actual_host(object()) is None
