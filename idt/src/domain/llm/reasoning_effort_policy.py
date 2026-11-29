"""추론 강도(reasoning effort) 지원 판정과 최종값 해석 (domain 순수 함수).

Design Ref: agent-reasoning-effort §3.1 — 모델 이름으로 받는 단계를 판정한다
(사용자 결정: 관리자 체크 대신 이름 판정, sampling_policy.py 선례).

출처(2026-11-27 확인):
- Anthropic: Claude API 문서 Thinking & Effort 표 — Opus 4.5 는 low~high,
  Opus 4.6·Sonnet 4.6 은 low~high + max, `xhigh` 는 Opus 4.7 부터.
  Sonnet 4.5·Haiku 4.5 이하는 effort 를 보내면 오류.
- OpenAI: gpt-5.1 모델 페이지 — reasoning.effort none(기본)·low·medium·high.
  추론 가이드 — gpt-5.1 이전 모델은 none 미지원(gpt-5 는 minimal~high),
  gpt-5-pro 는 high 만, o 계열은 low~high.

판정이 틀리면 공급사가 400 을 돌려주므로 모르는 이름은 "미지원"(빈 튜플)으로 둔다.
표에 없는 새 OpenAI 모델(gpt-5.2 등)은 단계가 모델마다 달라 추측하지 않는다 —
새 모델은 이 표를 고치고 테스트에 대표 이름을 추가한다(Design §10.4).
"""
import re
from dataclasses import dataclass
from typing import Any

REASONING_EFFORT_VALUES: tuple[str, ...] = (
    "none", "minimal", "low", "medium", "high", "xhigh", "max",
)

_ANTHROPIC_FULL = ("low", "medium", "high", "xhigh", "max")
_ANTHROPIC_4_6 = ("low", "medium", "high", "max")
_ANTHROPIC_4_5 = ("low", "medium", "high")

# claude-<family>-<major>[-<minor>][-<yyyymmdd>]
_CLAUDE = re.compile(
    r"^claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$"
)
_FIRST_FULL_VERSION = (4, 7)

# (이름 정규식, 단계) — 위에서부터 먼저 맞는 것을 쓴다
_OPENAI_RULES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"^gpt-5\.1(?:-.+)?$"), ("none", "low", "medium", "high")),
    (re.compile(r"^gpt-5-pro(?:-.+)?$"), ("high",)),
    (re.compile(r"^gpt-5(?:-(?:mini|nano))?(?:-\d{4}-\d{2}-\d{2})?$"),
     ("minimal", "low", "medium", "high")),
    (re.compile(r"^o(?:1|3|4)(?:-mini)?(?:-\d{4}-\d{2}-\d{2})?$"),
     ("low", "medium", "high")),
)


def supported_reasoning_efforts(
    provider: str, model_name: str, base_url: str | None = None,
) -> tuple[str, ...]:
    """이 모델이 받는 effort 단계(낮은 순). 미지원이면 빈 튜플."""
    name = (model_name or "").strip()
    if provider == "anthropic":
        return _anthropic_levels(name)
    if provider == "openai" and not base_url:
        return _openai_levels(name)
    # ollama(qwen 등 로컬)·self-host·기타 provider — 사용자 결정으로 미지원
    return ()


def _anthropic_levels(name: str) -> tuple[str, ...]:
    match = _CLAUDE.match(name)
    if match is None:
        return ()
    family = match.group(1)
    version = (int(match.group(2)), int(match.group(3) or 0))
    if family in ("fable", "mythos") or version >= _FIRST_FULL_VERSION:
        return _ANTHROPIC_FULL
    if family in ("opus", "sonnet") and version == (4, 6):
        return _ANTHROPIC_4_6
    if family == "opus" and version == (4, 5):
        return _ANTHROPIC_4_5
    return ()


def _openai_levels(name: str) -> tuple[str, ...]:
    for pattern, levels in _OPENAI_RULES:
        if pattern.match(name):
            return levels
    return ()


@dataclass(frozen=True)
class EffortResolution:
    """최종 effort 와, 모델이 받지 않아 버린 값(경고 로그용)."""

    effort: str | None
    dropped_override: str | None = None
    dropped_stored: str | None = None


def resolve_effective_effort(
    override: str | None, stored: str | None, supported: tuple[str, ...],
) -> EffortResolution:
    """덮어쓰기 → 에이전트 저장값 → 없음 순으로 정한다 (Design §2.2).

    모델이 받지 않는 값은 실패시키지 않고 버린다 — 실행은 기본값으로 계속된다.
    """
    dropped_override = None
    if override is not None:
        if override in supported:
            return EffortResolution(effort=override)
        dropped_override = override
    if stored is not None and stored not in supported:
        return EffortResolution(None, dropped_override, stored)
    return EffortResolution(stored, dropped_override)


class ReasoningEffortNotSupportedError(ValueError):
    """에이전트 모델이 받지 않는 effort 를 저장하려 할 때 (Design §4.2 — 422)."""

    def __init__(self, effort: str, model_name: str, supported: tuple[str, ...]):
        self.effort = effort
        self.model_name = model_name
        self.supported = supported
        allowed = ", ".join(supported) if supported else "없음"
        super().__init__(
            f"모델 '{model_name}' 은 추론 강도 '{effort}' 를 지원하지 않습니다 "
            f"(지원: {allowed})"
        )


def ensure_effort_supported(effort: str | None, llm_model: Any) -> None:
    """저장 시점 검증 — None 은 항상 통과(모델 기본값)."""
    if effort is None:
        return
    supported = supported_reasoning_efforts(
        llm_model.provider, llm_model.model_name, getattr(llm_model, "base_url", None),
    )
    if effort not in supported:
        raise ReasoningEffortNotSupportedError(effort, llm_model.model_name, supported)
