"""DraftGenerationOutlineUseCase — builder-doc-type-guard Design §4.2 (T-3, T-4)."""
import asyncio
from unittest.mock import MagicMock

import pytest
from src.application.document_generator.outline_draft_use_case import (
    DraftGenerationOutlineUseCase,
    _OutlineOutput,
    _SectionOutput,
)
from src.application.document_generator.schemas import OutlineDraftRequest
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG


class _FakeStructured:
    def __init__(self, result=None, exc=None, delay=0.0):
        self.result, self.exc, self.delay = result, exc, delay
        self.calls = []

    async def ainvoke(self, messages, config=None):
        self.calls.append((messages, config))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.result


class _FakeLlm:
    def __init__(self, structured):
        self.structured = structured

    def with_structured_output(self, schema):
        assert schema is _OutlineOutput
        return self.structured


def _output(n=4):
    return _OutlineOutput(
        name="투자 검토 보고서",
        description="종목 검토",
        sections=[
            _SectionOutput(title=f"섹션{i}", guidance=f"지침{i}") for i in range(n)
        ],
    )


class _FakeProvider:
    """UtilityLLMProviderPort 대역 — 관리자 설정 모델을 호출 시점에 공급."""

    def __init__(self, llm):
        self.llm = llm
        self.temperatures = []

    async def get(self, temperature: float = 0.0):
        self.temperatures.append(temperature)
        return self.llm


def _use_case(structured, timeout=5.0):
    return DraftGenerationOutlineUseCase(
        llm_provider=_FakeProvider(_FakeLlm(structured)),
        logger=MagicMock(),
        timeout_seconds=timeout,
    )


REQ = OutlineDraftRequest(
    user_request="종목 공시·재무·시세를 모아 Word 보고서로", purpose="투자 검토",
    agent_name="투자 검토 보고서",
)


@pytest.mark.asyncio
async def test_t3_success_returns_normalized_draft():
    fake = _FakeStructured(result=_output(4))
    res = await _use_case(fake).execute(REQ, "req-1")
    assert res.degraded is False
    assert [s.title for s in res.sections] == ["섹션0", "섹션1", "섹션2", "섹션3"]
    # 형식은 요청 키워드 규칙 — "Word" 언급
    assert res.output_format == "docx"
    assert res.name == "투자 검토 보고서"
    messages, config = fake.calls[0]
    assert INTERNAL_LLM_TAG in config["tags"]
    joined = " ".join(m["content"] for m in messages)
    assert "Word 보고서" in joined and "투자 검토" in joined


@pytest.mark.asyncio
async def test_t3_request_silent_defaults_docx():
    fake = _FakeStructured(result=_output(2))
    req = OutlineDraftRequest(user_request="종목 보고서 작성")
    res = await _use_case(fake).execute(req, "req-1")
    assert res.output_format == "docx"


@pytest.mark.asyncio
async def test_t3_pdf_keyword_in_purpose():
    fake = _FakeStructured(result=_output(2))
    req = OutlineDraftRequest(user_request="종목 보고서", purpose="PDF 로 배포")
    res = await _use_case(fake).execute(req, "req-1")
    assert res.output_format == "pdf"


@pytest.mark.asyncio
async def test_t4_llm_error_degraded():
    fake = _FakeStructured(exc=RuntimeError("boom"))
    res = await _use_case(fake).execute(REQ, "req-1")
    assert res.degraded is True
    assert res.sections == []
    assert res.output_format == "docx"


@pytest.mark.asyncio
async def test_t4_timeout_degraded():
    fake = _FakeStructured(result=_output(), delay=0.5)
    res = await _use_case(fake, timeout=0.05).execute(REQ, "req-1")
    assert res.degraded is True
    assert res.sections == []


@pytest.mark.asyncio
async def test_t4_zero_sections_degraded():
    fake = _FakeStructured(result=_output(0))
    res = await _use_case(fake).execute(REQ, "req-1")
    assert res.degraded is True
    assert res.sections == []


@pytest.mark.asyncio
async def test_provider_without_model_degraded():
    """공급자가 모델을 못 주면(None) LLM 호출 없이 degraded — 위저드는 계속 진행."""
    use_case = DraftGenerationOutlineUseCase(
        llm_provider=_FakeProvider(None), logger=MagicMock()
    )
    res = await use_case.execute(REQ, "req-1")
    assert res.degraded is True
    assert res.sections == []


@pytest.mark.asyncio
async def test_uses_provider_model_at_call_time_with_temperature_zero():
    fake = _FakeStructured(result=_output(2))
    provider = _FakeProvider(_FakeLlm(fake))
    use_case = DraftGenerationOutlineUseCase(llm_provider=provider, logger=MagicMock())
    await use_case.execute(REQ, "req-1")
    await use_case.execute(REQ, "req-2")
    assert provider.temperatures == [0.0, 0.0]
    assert len(fake.calls) == 2
