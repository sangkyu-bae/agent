"""UtilityLLMResolver 단위 테스트 (llm-routing-hardcoded-openai Design §8.2 R-1~R-8)."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from src.application.llm_model.utility_llm_resolver import UtilityLLMResolver


def _provider(*models):
    provider = MagicMock()
    provider.get = AsyncMock(side_effect=list(models))
    return provider


def _model(name: str = "m"):
    model = MagicMock(name=name)
    model.with_structured_output = MagicMock(
        side_effect=lambda schema: ("chain", model, schema)
    )
    return model


class _Schema:
    pass


@pytest.mark.asyncio
async def test_r1_provider_model_is_used_without_fallback_or_warning():
    model = _model()
    fallback = MagicMock()
    logger = MagicMock()
    resolver = UtilityLLMResolver(_provider(model), fallback, logger, "composer")

    assert await resolver.llm("req") is model
    fallback.assert_not_called()
    logger.warning.assert_not_called()


@pytest.mark.asyncio
async def test_r2_provider_none_uses_fallback_and_warns_with_purpose():
    fb_model = _model("fb")
    logger = MagicMock()
    resolver = UtilityLLMResolver(
        _provider(None), lambda: fb_model, logger, "composer"
    )

    assert await resolver.llm("req-1") is fb_model
    logger.warning.assert_called_once()
    kwargs = logger.warning.call_args.kwargs
    assert kwargs["purpose"] == "composer"
    assert kwargs["request_id"] == "req-1"


@pytest.mark.asyncio
async def test_r3_fallback_is_built_once():
    fb_model = _model("fb")
    factory = MagicMock(return_value=fb_model)
    resolver = UtilityLLMResolver(
        _provider(None, None), factory, MagicMock(), "summarizer"
    )

    await resolver.llm()
    await resolver.llm()
    factory.assert_called_once()


@pytest.mark.asyncio
async def test_r4_no_provider_uses_fallback_and_warns():
    fb_model = _model("fb")
    logger = MagicMock()
    resolver = UtilityLLMResolver(None, lambda: fb_model, logger, "planner")

    assert await resolver.llm() is fb_model
    logger.warning.assert_called_once()


@pytest.mark.asyncio
async def test_r5_structured_chain_reused_for_same_model():
    model = _model()
    resolver = UtilityLLMResolver(
        _provider(model, model), MagicMock(), MagicMock(), "composer"
    )

    first = await resolver.structured(_Schema)
    second = await resolver.structured(_Schema)
    assert first is second
    model.with_structured_output.assert_called_once_with(_Schema)


@pytest.mark.asyncio
async def test_r6_structured_chain_rebuilt_when_model_changes():
    old, new = _model("old"), _model("new")
    resolver = UtilityLLMResolver(
        _provider(old, new), MagicMock(), MagicMock(), "composer"
    )

    first = await resolver.structured(_Schema)
    second = await resolver.structured(_Schema)
    assert first[1] is old and second[1] is new
    new.with_structured_output.assert_called_once_with(_Schema)


@pytest.mark.asyncio
async def test_r7_fixed_returns_same_model_without_warning():
    model = _model()
    logger = MagicMock()
    resolver = UtilityLLMResolver.fixed(model, logger, "test")

    assert await resolver.llm() is model
    assert await resolver.llm() is model
    logger.warning.assert_not_called()


@pytest.mark.asyncio
async def test_r8_no_provider_model_and_no_fallback_raises_and_logs_error():
    logger = MagicMock()
    resolver = UtilityLLMResolver(_provider(None), None, logger, "composer")

    with pytest.raises(RuntimeError):
        await resolver.llm("req")
    logger.error.assert_called_once()


@pytest.mark.asyncio
async def test_provider_exception_falls_back_defensively():
    provider = MagicMock()
    provider.get = AsyncMock(side_effect=ValueError("boom"))
    fb_model = _model("fb")
    logger = MagicMock()
    resolver = UtilityLLMResolver(provider, lambda: fb_model, logger, "composer")

    assert await resolver.llm() is fb_model
    logger.warning.assert_called()


@pytest.mark.asyncio
async def test_temperature_is_passed_to_provider():
    model = _model()
    provider = _provider(model)
    resolver = UtilityLLMResolver(
        provider, MagicMock(), MagicMock(), "composer", temperature=0.3
    )

    await resolver.llm()
    provider.get.assert_awaited_once_with(0.3)


class _OtherSchema:
    pass


@pytest.mark.asyncio
async def test_g1_alternating_schemas_reuse_chain_per_schema():
    """Act-1 G-1: composer·planner 가 resolver 를 공유해도 스키마별로 체인을 재사용."""
    model = _model()
    resolver = UtilityLLMResolver(
        _provider(model, model, model, model), MagicMock(), MagicMock(), "composer"
    )

    a1 = await resolver.structured(_Schema)
    b1 = await resolver.structured(_OtherSchema)
    a2 = await resolver.structured(_Schema)
    b2 = await resolver.structured(_OtherSchema)

    assert a1 is a2 and b1 is b2
    assert a1[2] is _Schema and b1[2] is _OtherSchema
    assert model.with_structured_output.call_count == 2
