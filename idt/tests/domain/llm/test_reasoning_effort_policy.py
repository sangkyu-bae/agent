"""추론 강도(reasoning effort) 지원 판정·최종값 해석 정책 테스트.

Design Ref: agent-reasoning-effort §3.1 (단계 표), §2.2 (해석 순서).
"""
import pytest

from src.domain.llm.reasoning_effort_policy import (
    REASONING_EFFORT_VALUES,
    resolve_effective_effort,
    supported_reasoning_efforts,
)

FULL = ("low", "medium", "high", "xhigh", "max")


# ── T1: 단계 표 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", [
    "claude-opus-4-7", "claude-opus-4-8", "claude-opus-5", "claude-opus-5-5",
    "claude-sonnet-5", "claude-sonnet-5-5", "claude-haiku-5-5",
    "claude-opus-6",  # 표에 없는 신형도 4.7 이상이면 5단계
    "claude-fable-5", "claude-fable-5-2", "claude-mythos-5-2",
    "claude-opus-4-7-20260301",  # 날짜 접미사
])
def test_anthropic_new_models_full_set(name):
    assert supported_reasoning_efforts("anthropic", name) == FULL


@pytest.mark.parametrize("name", ["claude-opus-4-6", "claude-sonnet-4-6"])
def test_anthropic_4_6_has_max_but_no_xhigh(name):
    assert supported_reasoning_efforts("anthropic", name) == (
        "low", "medium", "high", "max",
    )


def test_anthropic_opus_4_5_three_levels():
    assert supported_reasoning_efforts("anthropic", "claude-opus-4-5-20251101") == (
        "low", "medium", "high",
    )


@pytest.mark.parametrize("name", [
    "claude-sonnet-4-5-20250929", "claude-haiku-4-5", "claude-opus-4-1",
    "claude-sonnet-4-20250514", "claude-3-5-sonnet-20241022", "claude-haiku-4-6",
    "my-claude", "",
])
def test_anthropic_unsupported(name):
    assert supported_reasoning_efforts("anthropic", name) == ()


@pytest.mark.parametrize("name", [
    "gpt-5.1", "gpt-5.1-2025-11-13", "gpt-5.1-mini", "gpt-5.1-chat-latest",
])
def test_openai_gpt_5_1(name):
    assert supported_reasoning_efforts("openai", name) == (
        "none", "low", "medium", "high",
    )


@pytest.mark.parametrize(
    "name", ["gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5-2025-08-07"],
)
def test_openai_gpt_5(name):
    assert supported_reasoning_efforts("openai", name) == (
        "minimal", "low", "medium", "high",
    )


def test_openai_gpt_5_pro_high_only():
    assert supported_reasoning_efforts("openai", "gpt-5-pro") == ("high",)


@pytest.mark.parametrize("name", ["o1", "o3", "o3-mini", "o4-mini", "o3-2025-04-16"])
def test_openai_o_series(name):
    assert supported_reasoning_efforts("openai", name) == ("low", "medium", "high")


@pytest.mark.parametrize("name", [
    "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-5.2", "gpt-image-1", "",
])
def test_openai_unsupported(name):
    assert supported_reasoning_efforts("openai", name) == ()


# ── T2: 로컬·self-host·기타 ──────────────────────────────────────────────


def test_openai_with_base_url_is_unsupported():
    # self-host(vLLM 등 OpenAI 호환)는 보장이 없어 보내지 않는다
    assert supported_reasoning_efforts("openai", "gpt-5.1", base_url="http://x") == ()


@pytest.mark.parametrize("provider,name", [
    ("ollama", "qwen3:8b"), ("ollama", "gpt-5.1"), ("perplexity", "sonar"),
    ("unknown", "claude-opus-5-5"),
])
def test_other_providers_unsupported(provider, name):
    assert supported_reasoning_efforts(provider, name) == ()


def test_value_set_order():
    assert REASONING_EFFORT_VALUES == (
        "none", "minimal", "low", "medium", "high", "xhigh", "max",
    )


# ── T8: 최종값 해석 진리표 ───────────────────────────────────────────────

SUPPORTED = ("low", "medium", "high")


@pytest.mark.parametrize("override,stored,expected", [
    (None, None, None),          # 둘 다 없음 → 미전달
    (None, "medium", "medium"),  # 저장값
    ("low", "medium", "low"),    # 덮어쓰기 우선
    ("low", None, "low"),
    ("xhigh", "medium", "medium"),  # 덮어쓰기 무효 → 저장값으로 낙하
    ("xhigh", None, None),
    (None, "max", None),         # 저장값 무효 → 미전달
    ("xhigh", "max", None),      # 둘 다 무효
])
def test_resolve_effective_effort(override, stored, expected):
    result = resolve_effective_effort(override, stored, SUPPORTED)
    assert result.effort == expected


def test_resolve_reports_dropped_values():
    result = resolve_effective_effort("xhigh", "max", SUPPORTED)
    assert result.dropped_override == "xhigh"
    assert result.dropped_stored == "max"


def test_resolve_does_not_report_unused_stored():
    # 덮어쓰기가 유효하면 저장값은 판정 대상이 아니다
    result = resolve_effective_effort("low", "max", SUPPORTED)
    assert result.effort == "low"
    assert result.dropped_stored is None
    assert result.dropped_override is None


def test_resolve_with_unsupported_model_drops_all():
    result = resolve_effective_effort("low", "medium", ())
    assert result.effort is None
