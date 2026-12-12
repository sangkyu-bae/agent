"""파이프라인 이벤트/결과 DTO — Design §3.1.

UseCase 의 async generator 가 yield 하는 두 타입. 라우터가 소비 방식만 바꾼다:
동기 POST 는 마지막 PipelineOutcome 만, SSE 는 StageEvent 를 실시간 송출 —
같은 제너레이터를 공유하므로 두 경로의 결과 의미가 구조적으로 동일하다 (FR-15).
"""
from dataclasses import dataclass
from typing import Literal

from src.domain.agent_create_pipeline.policies import DocumentRequest
from src.domain.agent_create_pipeline.roles import RolePlan
from src.domain.agent_create_pipeline.stages import StageRecord
from src.domain.agent_create_pipeline.sub_agent_match import SubAgentSuggestion
from src.domain.intent.schemas import IntentResult, SlotQuestion

EventKind = Literal["stage_started", "stage_completed", "stage_failed"]


@dataclass(frozen=True)
class StageEvent:
    """단계 진행 이벤트 — SSE 로 그대로 흘러간다.

    stage_started 의 record 는 진행 표시용이며 status 는 의미가 없다.
    stage_failed 는 UseCase 가 만들지 않는다 — 예외는 전파되고(§6.2),
    SSE 라우터가 마지막 started 기록으로 합성한다 (module-3).
    """

    kind: EventKind
    record: StageRecord


@dataclass(frozen=True)
class PipelineOutcome:
    """제너레이터의 마지막 yield — 동기 응답/SSE 최종 이벤트의 본문."""

    status: Literal[
        "need_input",
        # agent-create-wizard §3.3 — 위저드 정지 지점 2종 (additive).
        # 구형 소비자는 이 값을 받지 않는다: stop_after 를 보내야만 나온다.
        "tools_proposed",
        # wizard-role-subagents §2.2 — 역할 분담 확인 정지 (additive).
        "roles_proposed",
        "prompt_ready",
        "created",
        # wizard-role-subagents 후속(A안) — 위저드 의도 판정 실패 정지 (additive).
        "intent_failed",
    ]
    steps: tuple[StageRecord, ...]
    """항상 5단계 전체 (PipelinePolicy.finalize_steps 계약)."""

    questions: tuple[SlotQuestion, ...] = ()
    round: int = 0
    """need_input 이면 '다음 재호출에 실을 round', created 면 이번 라운드."""

    intent: IntentResult | None = None
    recommended_tool_ids: tuple[str, ...] = ()
    final_tool_ids: tuple[str, ...] = ()
    unknown_tool_ids: tuple[str, ...] = ()
    """카탈로그에 없거나 비활성이라 프롬프트에 반영되지 않은 tool_id (FR-03 에코백)."""
    session_id: str | None = None
    version_id: str | None = None
    agent_id: str | None = None
    agent_name: str | None = None
    assembled_prompt: str | None = None
    """에이전트에 실제 저장된 프롬프트 (PROMPT_MAX_CHARS clamp 반영값)."""

    bind_ok: bool | None = None

    # --- agent-create-wizard §3.3 (정지 응답 전용) ---
    suggested_name: str | None = None
    """스튜디오 프리필용 이름 후보. 위저드는 이름을 서버 제안으로 채운다."""

    prompt_clamp_reason: str | None = None
    # agent-kb-quick-setup FR-12 — 요청 kb_id 에코백 (additive).
    kb_id: str | None = None
    """prompt_ready 에서 상한(PROMPT_MAX_CHARS) 절단이 일어났을 때의 사유 (D3).

    `assembled_prompt` 는 절단된 값이므로 "보이는 것 = 저장될 것"이 성립하고,
    절단 사실은 이 필드로만 알 수 있다.
    """

    # --- wizard-template-request §4.2 (additive) ---
    document_requests: tuple[DocumentRequest, ...] = ()
    """확정 도구가 필요로 하는 문서 요청 (D1).

    모든 status 에서 계산한다. need_input 은 빈 튜플.
    """

    document_template_attached: bool = False
    """요청에 document_template 이 실려 있었는지 에코백 (D7)."""
    # --- wizard-role-subagents §3.3 (additive) ---
    role_plan: RolePlan | None = None
    """roles_proposed: 제안 계획 / prompt_ready: 확정 계획 에코. 분할 없으면 None."""
    # --- wizard-existing-subagent-recommend §4.2 (additive) ---
    sub_agent_suggestions: tuple[SubAgentSuggestion, ...] = ()
    """tools_proposed: 하위로 쓸 만한 기존 에이전트 추천. 그 외 빈 튜플."""
    existing_sub_agents: tuple[SubAgentSuggestion, ...] = ()
    """roles_proposed / prompt_ready: 접근 권한을 다시 확인한 확정 기존 에이전트."""
