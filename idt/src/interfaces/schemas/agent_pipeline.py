"""agent-create-pipeline API 스키마 — Design §4.2/§4.3.

steps 는 항상 5단계 전체(고정 순서)로 직렬화된다 — 화면이 단계 바를 고정
렌더하는 계약 (§5). degraded_stages 는 steps 에서 파생되는 편의 필드다.
"""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# wizard-template-request §4.2 — 기존 생성 요청 모델을 재사용한다 (CreateAgentRequest
# 와 같은 위치의 application 스키마, kb_defaults 선례).
from src.application.agent_builder.schemas import DocumentTemplateRequest


class PipelineTurnIn(BaseModel):
    """대화 이력 1턴 (intent/compose 의 Turn 계약과 동일)."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class PipelineAnswerIn(BaseModel):
    """되묻기 답변 에코백 — stateless 왕복 (Design §2.2)."""

    slot_key: str = Field(..., min_length=1)
    value: str = Field(..., min_length=1)


class IntentEchoIn(BaseModel):
    """확정된 의도 에코백 (agent-create-wizard §4.2 / D2).

    `IntentSummaryOut` 을 그대로 되돌려 보내는 형태다 — 서버가 자신이 낸
    산출물을 다시 받는 stateless HITL 관례와 같은 계열.

    `complete`/`missing_slots` 는 **받지 않는다**: 계산 필드를 외부 입력으로
    받으면 오염값이 판정을 뒤집는다. 서버가 spec 으로 재계산한다.
    """

    label: str | None = Field(None, max_length=100)
    filled_slots: dict[str, str] = Field(default_factory=dict)
    degraded: bool = False


class RoleIn(BaseModel):
    """담당 1개 — 요청 에코(R3)·응답 role_plan 공용 (wizard-role-subagents §3.3)."""

    name: str = Field(..., min_length=1, max_length=40)
    description: str = Field("", max_length=500)
    tool_ids: list[str] = Field(..., min_length=1, max_length=10)
    instruction: str = Field(..., min_length=1, max_length=4000)


class RolePlanOut(BaseModel):
    mode: Literal["explicit", "suggested"]
    roles: list[RoleIn]
    parent_tool_ids: list[str] = Field(default_factory=list)
    note: str = ""
    # wizard-tool-dependencies §4: parent_tool_ids 중 담당에 배정되지 않은 수집 도구
    direct_tool_ids: list[str] = Field(default_factory=list)


class ExistingSubAgentIn(BaseModel):
    """위저드가 체크한 기존 에이전트 에코 — wizard-existing-subagent-recommend §4.2.

    서버는 신뢰하지 않는다: 접근 가능 목록과 다시 대조하고 이름·설명은 서버 값을 쓴다.
    """

    agent_id: str = Field(..., min_length=1, max_length=36)
    task: str = Field("", max_length=200)


class SubAgentSuggestionOut(BaseModel):
    """하위로 쓸 만한 기존 에이전트 — 추천·확정본 공용 (§4.2)."""

    agent_id: str
    name: str
    description: str
    source_type: str
    task: str


class AgentPipelineRequest(BaseModel):
    """두 엔드포인트(동기/SSE) 공용 요청. 검증 규칙: Design §4.2."""

    user_request: str = Field(..., min_length=1, max_length=1000)
    # prompt_composer 요청 스키마와 동일 상한 — 다운스트림 절단(20턴)과 별개로
    # 요청 파싱 비용을 상한한다 (Analysis G-08)
    history: list[PipelineTurnIn] = Field(default_factory=list, max_length=20)
    answers: list[PipelineAnswerIn] = Field(default_factory=list)
    round: int = Field(0, ge=0)
    tool_ids: list[str] = Field(default_factory=list, max_length=50)
    name: str | None = Field(None, max_length=200)
    llm_model_id: str | None = None
    session_id: str | None = None

    # --- agent-create-wizard §4.2 (위저드 전용, 전부 no-op 기본값) ---
    stop_after: Literal["tools", "prompt"] | None = None
    """지정 단계 직후 정지. 미지정이면 기존 논스톱 실행과 완전히 동일하다."""

    tools_confirmed: bool = False
    """true 면 `tool_ids` 가 사용자 확정 목록이므로 셀렉터를 돌리지 않는다 (D1)."""

    intent: IntentEchoIn | None = None
    """확정된 의도 재사용. 서버가 spec 으로 재검증한 뒤에만 신뢰한다 (D2)."""

    kb_id: str | None = Field(None, max_length=36)
    """agent-kb-quick-setup FR-12 — 위저드가 만든 KB.

    CREATE 단계가 RAG 도구와 tool_configs 를 주입한다.
    """

    # --- wizard-role-subagents §3.3 (위저드 전용, 기본값이면 기존 동작) ---
    roles_decided: bool = False
    """true 면 roles 가 사용자 확정 값 — 서버는 LLM 재계획 없이 재검증만 한다."""

    roles: list[RoleIn] = Field(default_factory=list, max_length=5)
    """확정 담당. roles_decided 이고 빈 배열이면 "나누지 않기"."""

    # --- wizard-existing-subagent-recommend §4.2 (위저드 전용, 기본값=기존 동작) ---
    existing_sub_agents: list[ExistingSubAgentIn] = Field(
        default_factory=list, max_length=3
    )
    """도구 카드에서 체크한 기존 에이전트. 하위 합계 상한 3."""

    wizard_id: UUID | None = None
    """pipeline-trace-tree §4.2 — 위저드 1회를 묶는 추적용 ID. 결과에 영향 없음."""

    document_template: DocumentTemplateRequest | None = None
    """wizard-template-request §4.2 — 위저드 양식 카드가 확정한 템플릿.

    CREATE 단계가 CreateAgentRequest.document_template 로 그대로 넘긴다.
    검증·저장은 기존 document_template_binding 경로(우회 없음). 확정 도구에
    문서추출기가 없으면 422.
    """


class DocumentRequestOut(BaseModel):
    """확정 도구가 필요로 하는 문서 요청 1건 (wizard-template-request §4.2)."""

    tool_id: str
    kind: Literal["form_template"]
    message: str
    accept: list[str] = Field(default_factory=list)


class StageRecordOut(BaseModel):
    """단계 1개의 wire 표현 — steps[] 원소이자 SSE 이벤트 payload."""

    stage: str
    status: str
    reason: str | None = None
    elapsed_ms: int = 0


class QuestionOut(BaseModel):
    slot_key: str
    question: str
    options: list[str] = Field(default_factory=list)
    allow_free_text: bool = True


class IntentSummaryOut(BaseModel):
    """화면 표시용 의도 요약 — 판정 원본 전체를 노출하지 않는다."""

    label: str | None = None
    filled_slots: dict[str, str] = Field(default_factory=dict)
    missing_slots: list[str] = Field(default_factory=list)
    degraded: bool = False


class AgentPipelineResponse(BaseModel):
    """동기 200 응답 = SSE 최종 이벤트 payload (FR-15)."""

    status: Literal[
        "need_input", "tools_proposed", "roles_proposed", "prompt_ready", "created",
        "intent_failed",
    ]
    round: int = 0
    steps: list[StageRecordOut]
    degraded_stages: list[str] = Field(default_factory=list)
    questions: list[QuestionOut] = Field(default_factory=list)
    intent: IntentSummaryOut | None = None
    recommended_tool_ids: list[str] = Field(default_factory=list)
    final_tool_ids: list[str] = Field(default_factory=list)
    # 카탈로그에 없거나 비활성이라 반영되지 않은 tool_id 에코백 (Plan FR-03)
    unknown_tool_ids: list[str] = Field(default_factory=list)
    session_id: str | None = None
    version_id: str | None = None
    agent_id: str | None = None
    agent_name: str | None = None
    assembled_prompt: str | None = None
    bind_ok: bool | None = None
    # --- agent-create-wizard §4.3 (정지 응답 전용, optional) ---
    suggested_name: str | None = None
    prompt_clamp_reason: str | None = None
    # agent-kb-quick-setup FR-12 — 요청 kb_id 에코백 (additive)
    kb_id: str | None = None
    # --- wizard-template-request §4.2 (additive, 기본값으로 기존 소비자 무영향) ---
    document_requests: list[DocumentRequestOut] = Field(default_factory=list)
    """확정 도구가 필요로 하는 문서 요청. 모든 status 에서 계산.

    need_input 은 빈 배열.
    """
    document_template_attached: bool = False
    """요청에 document_template 이 실려 있었는지 에코백 (D7)."""
    # --- wizard-role-subagents §3.3 (additive) ---
    role_plan: RolePlanOut | None = None
    """roles_proposed: 제안 계획 / prompt_ready: 확정 계획 에코. 분할 없으면 null."""
    # --- wizard-existing-subagent-recommend §4.2 (additive) ---
    sub_agent_suggestions: list[SubAgentSuggestionOut] = Field(default_factory=list)
    """tools_proposed: 하위로 쓸 만한 기존 에이전트 추천(최대 3). 그 외 빈 배열."""
    existing_sub_agents: list[SubAgentSuggestionOut] = Field(default_factory=list)
    """roles_proposed / prompt_ready: 접근 권한을 다시 확인한 확정 기존 에이전트."""
