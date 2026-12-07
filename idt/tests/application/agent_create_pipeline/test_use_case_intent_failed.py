"""의도 판정 실패 시 위저드 정지 — wizard-role-subagents module-5 후속(사용자 A안).

LLM 장애로 의도 판정이 degraded 면 예전에는 "의도 없이 진행"해 도구 추천까지
빈손으로 넘어갔다. 위저드(stop_after 있음)는 여기서 멈추고 intent_failed 를 돌려
화면이 [다시 시도]를 띄운다. 논스톱 경로는 기존 계약(진행)을 그대로 둔다.
"""

from src.domain.agent_create_pipeline.policies import PipelinePolicy
from src.domain.agent_create_pipeline.stages import PipelineStop, StageStatus
from src.domain.intent.schemas import IntentResult

from tests.application.agent_create_pipeline.test_use_case import (
    FakeIntentUC,
    _drain,
    _intent_ok,
    _outcome,
    _pipeline,
)


def _degraded() -> FakeIntentUC:
    return FakeIntentUC(
        IntentResult(complete=False, degraded=True, reason="LLM 호출 실패: 429")
    )


def _step(outcome, stage: str):
    return {s.stage.value: s for s in outcome.steps}[stage]


class TestPolicy:
    def test_wizard_halts_on_degraded_intent(self):
        assert PipelinePolicy.halts_on_intent_failure(
            degraded=True, stop=PipelineStop.TOOLS
        ) is True

    def test_nonstop_keeps_proceeding(self):
        assert PipelinePolicy.halts_on_intent_failure(
            degraded=True, stop=None
        ) is False

    def test_ok_intent_never_halts(self):
        assert PipelinePolicy.halts_on_intent_failure(
            degraded=False, stop=PipelineStop.PROMPT
        ) is False


async def test_wizard_degraded_intent_returns_intent_failed() -> None:
    use_case, fakes = _pipeline(intent=_degraded())
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))

    assert outcome.status == "intent_failed"
    assert _step(outcome, "intent").status == StageStatus.DEGRADED
    assert _step(outcome, "intent").reason == "LLM 호출 실패: 429"
    assert _step(outcome, "tools").status == StageStatus.SKIPPED
    assert _step(outcome, "tools").reason == "intent_failed"
    assert len(outcome.steps) == 6
    # 도구 추천·프롬프트·생성 어느 것도 돌지 않는다
    assert fakes["selector"].calls == []
    assert fakes["compose"].compose_calls == []
    assert fakes["create"].calls == []


async def test_wizard_degraded_intent_keeps_round() -> None:
    """재시도는 같은 라운드로 다시 보낸다 — round 를 올리지 않는다."""
    use_case, _ = _pipeline(intent=_degraded())
    outcome = _outcome(
        await _drain(use_case, stop_after=PipelineStop.TOOLS, round_=1)
    )
    assert outcome.status == "intent_failed"
    assert outcome.round == 1


async def test_nonstop_degraded_intent_still_proceeds() -> None:
    use_case, _ = _pipeline(intent=_degraded())
    outcome = _outcome(await _drain(use_case))
    assert outcome.status == "created"


async def test_reused_intent_echo_does_not_halt() -> None:
    """확정 의도 재사용(LLM 미호출)은 실패가 아니다."""
    use_case, fakes = _pipeline(intent=_degraded())
    outcome = _outcome(
        await _drain(
            use_case,
            stop_after=PipelineStop.PROMPT,
            tools_confirmed=True,
            intent_echo=_intent_ok(),
        )
    )
    assert fakes["intent"].calls == []
    assert outcome.status == "prompt_ready"
