"""대화 요약기·대화 LLM의 llm_guard 주입 — pii-masking-integration §11.1 (FR-06).

llm-routing-hardcoded-openai §8.2 S-1~S-3: 보조 LLM 공급자를 먼저 쓰고,
공급자가 모델을 못 주면 llm_guard 를 씌운 폴백 ChatOpenAI 를 쓴다.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from src.infrastructure.conversation.langchain_llm import LangChainConversationLLM
from src.infrastructure.conversation.langchain_summarizer import LangChainSummarizer

_ADAPTERS = [LangChainSummarizer, LangChainConversationLLM]


class _Wrapped:
    def __init__(self, inner) -> None:
        self.inner = inner
        self.ainvoke = AsyncMock(return_value=MagicMock(content="ok"))


def _provider(model):
    provider = MagicMock()
    provider.get = AsyncMock(return_value=model)
    return provider


def _message():
    message = MagicMock()
    message.role.value = "user"
    message.content = "010-1234-5678"
    return message


async def _call(adapter):
    if isinstance(adapter, LangChainSummarizer):
        return await adapter.summarize([_message()], "r1")
    return await adapter.generate([{"role": "user", "content": "안녕"}], "r1")


@pytest.mark.parametrize("cls", _ADAPTERS)
async def test_guard_applied_to_fallback_model(cls):
    seen = []

    def guard(llm):
        seen.append(llm)
        return _Wrapped(llm)

    adapter = cls(
        model_name="gpt-4o-mini", api_key="sk-test", logger=MagicMock(), llm_guard=guard
    )
    llm = await adapter._resolver.llm()
    assert isinstance(llm, _Wrapped)
    assert llm.inner is seen[0]


@pytest.mark.parametrize("cls", _ADAPTERS)
async def test_without_guard_fallback_model_unchanged(cls):
    adapter = cls(model_name="gpt-4o-mini", api_key="sk-test", logger=MagicMock())
    assert type(await adapter._resolver.llm()).__name__ == "ChatOpenAI"


async def test_summarizer_calls_guarded_model():
    adapter = LangChainSummarizer(
        model_name="gpt-4o-mini",
        api_key="sk-test",
        logger=MagicMock(),
        llm_guard=_Wrapped,
    )
    assert await adapter.summarize([_message()], "r1") == "ok"
    (await adapter._resolver.llm()).ainvoke.assert_awaited_once()


@pytest.mark.parametrize("cls", _ADAPTERS)
async def test_s1_provider_model_used_and_no_chatopenai_built(cls):
    provider_llm = _Wrapped(None)
    module = cls.__module__
    with patch(f"{module}.ChatOpenAI") as chat_openai:
        adapter = cls(
            model_name="gpt-4o-mini",
            api_key="sk-test",
            logger=MagicMock(),
            llm_guard=_Wrapped,
            llm_provider=_provider(provider_llm),
        )
        assert await _call(adapter) == "ok"
    provider_llm.ainvoke.assert_awaited_once()
    chat_openai.assert_not_called()


@pytest.mark.parametrize("cls", _ADAPTERS)
async def test_s2_provider_none_uses_guarded_fallback_and_warns(cls):
    logger = MagicMock()
    adapter = cls(
        model_name="gpt-4o-mini",
        api_key="sk-test",
        logger=logger,
        llm_guard=_Wrapped,
        llm_provider=_provider(None),
    )
    assert await _call(adapter) == "ok"
    llm = await adapter._resolver.llm()
    assert isinstance(llm, _Wrapped)
    assert type(llm.inner).__name__ == "ChatOpenAI"
    logger.warning.assert_called()


@pytest.mark.parametrize("cls", _ADAPTERS)
def test_constructor_does_not_build_chatopenai(cls):
    """OpenAI 키가 없는 배포에서도 생성자가 실패하지 않도록 지연 생성 (FR-03)."""
    module = cls.__module__
    with patch(f"{module}.ChatOpenAI") as chat_openai:
        cls(model_name="m", api_key="", logger=MagicMock(), llm_provider=MagicMock())
    chat_openai.assert_not_called()
