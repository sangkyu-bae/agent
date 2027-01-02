"""애플리케이션 레이어 요청/응답 스키마."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator
from pydantic.json_schema import SkipJsonSchema

from src.application.document_extractor.schemas import TemplateSlotDto
from src.application.tool_access.schemas import ExcludedToolInfo, ToolAccessInfo
from src.domain.agent_builder.policies import AgentBuilderPolicy

# builder-save-robustness FR-01 — 요청 스키마의 지침 상한 = 저장 정책 상한
_PROMPT_CAP = AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH

# agent-reasoning-effort §4.2: 스키마 단계에서 받는 값 — 모델별 허용은 정책이 판정한다.
# domain REASONING_EFFORT_VALUES 와 같은 집합(tests 가 대조).
ReasoningEffortValue = Literal[
    "none", "minimal", "low", "medium", "high", "xhigh", "max",
]



# agent-opener D4: 항목 길이 상한(strip 전 기준). 개수 상한은 각 요청의 Field(max_length=12).
# 정규화(strip·빈 항목·중복)는 도메인 OpenerPolicy — 상한 숫자는 그 정책 상수와 같아야 한다.
OpenerText = Annotated[str, StringConstraints(max_length=200)]

class DocumentTemplateRequest(BaseModel):
    """document-template-extractor Design §3-4: 확정 템플릿 저장 요청.

    프론트가 확정 시 sample_value를 {{key}}로 치환한 html_skeleton을 보낸다(D2).
    백엔드는 TemplateTokenPolicy로 검증만 수행. tool_configs와 분리된 전용 필드
    (기존 RAG 경로 무회귀).
    """

    name: str = Field(..., max_length=200)
    html_skeleton: str
    slots: list[TemplateSlotDto] = Field(..., min_length=1)
    source_file_id: str = Field(..., description="extract가 발급한 임시 file_id")
    source_format: str = Field(..., pattern="^(pdf|docx)$")
    mcp_pdf_to_html_tool_id: str
    mcp_html_to_doc_tool_id: str


class DocumentSectionRequest(BaseModel):
    """doc-generator: 섹션 아웃라인 한 항목. 상세 검증은 SectionPolicy(도메인)."""

    title: str
    guidance: str = ""


class DocumentGenerationTypeRequest(BaseModel):
    """doc-generator Design §4-3: 문서 유형 저장 요청.

    tool_configs와 분리된 전용 필드 (기존 경로 무회귀 — DocumentTemplateRequest 동형).
    상세 검증(섹션/이름/포맷)은 도메인 정책이 전담 — 위반 시 400.
    """

    name: str = Field(..., max_length=200)
    description: str = ""
    sections: list[DocumentSectionRequest] = Field(default_factory=list)
    output_format: str = "docx"                 # D4 기본값
    mcp_html_to_doc_tool_id: str = ""           # 빈 값 = settings 폴백 (D5)
    # document-theme Design §4.1: 연결할 문서 테마 (None = 테마 없음, 기존 동작)
    theme_id: str | None = None


class ImageGenerationConfigRequest(BaseModel):
    """image-generation-tool Design §4.2: image_generate 워커 설정 (영속 엔티티 없음).

    상세 검증은 ImageGenerationToolConfig(도메인) — 위반 시 422 IMAGE_CONFIG_INVALID.
    모델은 저장 UseCase 가 활성 image 종류인지 검증 — 위반 시 422 IMAGE_MODEL_INVALID.
    """

    llm_model_id: str = ""
    default_size: str = "1024x1024"
    quality: str = "standard"


class PresentationGeneratorConfigRequest(BaseModel):
    """golden-sample-blueprint D7: presentation_generator 워커 설정 (영속 엔티티 없음).

    상세 검증은 PresentationGeneratorToolConfig(도메인) — 위반 시 400.
    """

    blueprint_id: str = ""
    output_format: str = "pptx"
    mcp_pptx_to_pdf_tool_id: str = ""
    max_slides: int = 15


class RagToolConfigRequest(BaseModel):
    """RAG 도구 설정 요청 스키마."""
    collection_name: str | None = None
    es_index: str | None = None
    metadata_filter: dict[str, str] = Field(default_factory=dict)
    top_k: int = Field(5, ge=1, le=20)
    search_mode: str = Field("hybrid", pattern="^(hybrid|vector_only|bm25_only)$")
    rrf_k: int = Field(60, ge=1)
    tool_name: str = Field("내부 문서 검색", max_length=100)
    tool_description: str = Field("", max_length=500)
    # LLM-WIKI-001 Step6: 승인 위키 우선 검색 사용 여부
    use_wiki_first: bool = False
    # rag-routed-integration D1: 라우팅 검색 opt-in (기존 search_mode와 독립)
    use_routed_search: bool = False
    # graph-rag-foundation: 그래프 보조 검색 opt-in. 노출 대상이 아니면 저장 UseCase 가
    # 조용히 False 로 바꾼다(strip_unexposed_graph_flag). 이 필드가 없으면 값이 버려진다.
    use_graph: bool = False
    # kb-rag-filter: 논리 지식베이스 필터 opt-in — 지정 시 저장 UseCase가
    # 존재 검증 + 물리 컬렉션 고정(D1) + scope clamp(D7)를 수행한다.
    kb_id: str | None = None
    # action-category-compose-node Plan FR-07 / Analysis GAP-I1: action 워커의
    # 초안 인자 키. tool_config dict는 도구별 설정의 공용 자리라 이 스키마로
    # 함께 실린다. None = 관례 키 자동 탐색(ActionArgumentPolicy). RAG 도구는
    # 이 키를 무시한다(ToolFactory._parse_rag_config).
    draft_arg_key: str | None = Field(None, max_length=100)


class WorkerInfo(BaseModel):
    tool_id: str
    worker_id: str
    description: str
    sort_order: int
    tool_config: dict | None = None
    worker_type: str = "tool"
    ref_agent_id: str | None = None
    ref_agent_name: str | None = None
    # sub-agent-reference-integrity FR-08 (additive): 참조하던 하위가 삭제됐는지.
    ref_agent_deleted: bool = False
    # compose-tool-instructions FR-03: 도구별 사용 지침 (compose 초안 전달용)
    instruction: str = ""


class AgentUsageItem(BaseModel):
    agent_id: str
    name: str


class AgentUsagesResponse(BaseModel):
    """이 에이전트를 하위로 쓰는 에이전트 (sub-agent-reference-integrity §4.2).

    다른 사람의 에이전트는 이름·ID 를 싣지 않고 수만 준다.
    """
    owned: list[AgentUsageItem] = []
    other_count: int = 0


class SubAgentConfigRequest(BaseModel):
    """서브 에이전트 설정 요청 스키마."""
    ref_agent_id: str = Field(..., description="서브 에이전트로 사용할 에이전트 ID")
    description: str = Field("", max_length=500, description="상위 에이전트에서의 역할 설명")


class NewSubAgentRequest(BaseModel):
    """저장 시 함께 만들 하위 에이전트 초안 (wizard-role-subagents §3.3).

    생성 UseCase 가 같은 요청 세션에서 먼저 저장하고 부모가 참조한다.
    이름은 서버가 "{부모 이름} · {name}" 으로 만든다(D8).
    """

    name: str = Field(..., min_length=1, max_length=40)
    description: str = Field("", max_length=500)
    system_prompt: str = Field(..., min_length=1, max_length=_PROMPT_CAP)
    tool_ids: list[str] = Field(..., min_length=1, max_length=10)


class CreateAgentRequest(BaseModel):
    user_request: str = Field(..., max_length=1000)
    name: str = Field(..., max_length=200)
    user_id: str = ""
    llm_model_id: str | None = None
    visibility: str = Field("private", pattern="^(private|department|public)$")
    department_id: str | None = None
    temperature: float = Field(0.70, ge=0.0, le=2.0)
    # agent-reasoning-effort §4.1: None = 모델 기본값. 모델이 받지 않으면 422.
    reasoning_effort: ReasoningEffortValue | None = None
    # agent-recursion-limit D10: supervisor 반복 한도 (미전달 시 25)
    max_iterations: int = Field(25, ge=10, le=1000)
    # agent-token-limit D4: supervisor 토큰 예산 (미전달 시 50000, 범위 8000~500000)
    token_limit: int = Field(50000, ge=8000, le=500000)
    tool_ids: list[str] | None = None
    tool_configs: dict[str, RagToolConfigRequest] | None = None
    sub_agent_configs: list[SubAgentConfigRequest] | None = None
    # wizard-role-subagents §3.3: 새로 만들 하위 에이전트(최대 3). 미전송 = 기존 동작.
    new_sub_agents: list[NewSubAgentRequest] | None = Field(None, max_length=3)
    # agent-skill-toggle: 등록 시점 부착 스킬(목표 상태). None/[] = 부착 없음.
    skill_ids: list[str] | None = None
    # document-template-extractor GA4: 확정 템플릿 (document_extractor 도구 필요)
    document_template: DocumentTemplateRequest | None = None
    # doc-generator §4-3: 문서 유형 (document_generator 도구 필요)
    document_generation_type: DocumentGenerationTypeRequest | None = None
    # golden-sample-blueprint D7: 발표자료 설정 (presentation_generator 도구 필요)
    presentation_generator: PresentationGeneratorConfigRequest | None = None
    # image-generation-tool Design §4.2: 이미지 생성 설정 (image_generate 도구 필요)
    image_generation: ImageGenerationConfigRequest | None = None
    # agent-opener D4: 대화 시작 예시 질문. None/[] = 없음. 13개↑·201자↑는 여기서 422.
    openers: list[OpenerText] | None = Field(None, max_length=12)
    # agent-instruction-required: 지침 필수. None/빈 값이면 생성 시 에러(자동생성 제거).
    # 자동 구성은 Fix 에이전트(agent_composer)가 초안을 프리필하는 방식으로만 제공.
    #
    # prompt-depth FR-20 — 4000 → 8000. 7섹션 마크다운 프롬프트가 4000자를 넘어
    # 저장 자체가 실패했다. DB 컬럼은 Text 라 마이그레이션이 없다.
    # 상한 정합은 `tests/domain/agent_create_pipeline/test_spec.py` 가 강제한다.
    system_prompt: str | None = Field(None, max_length=_PROMPT_CAP)
    # builtin-tools D5: 빌트인 도구 수동 opt-out (생성 폼 전용 — Fix 채팅 경로는
    # 이 필드를 만들 수 없어 빌트인이 항상 포함된다). 카탈로그/저장 형식 모두 수용.
    exclude_builtin_tool_ids: list[str] | None = None
    # builtin-middleware D5: 빌트인 미들웨어 수동 opt-out (생성 폼 전용 —
    # 채팅 초안 경로는 이 필드를 만들 수 없어 빌트인이 항상 스냅샷된다).
    exclude_builtin_middleware_types: list[str] | None = None
    # prompt-fallback-visibility FR-01: 위저드가 생성한 프롬프트 버전 id.
    # 서버가 이 id 로 prompt_version 을 **재조회**해 degraded 여부를 판정한다
    # (클라이언트가 보내는 degraded 플래그는 믿지 않는다 — Design D2).
    # 미전달이면 게이트 skip — 수동 생성·Fix 경로·API 직접 사용은 무영향 (FR-06).
    prompt_version_id: str | None = Field(None, max_length=36)


class CreateAgentResponse(BaseModel):
    agent_id: str
    name: str
    system_prompt: str
    tool_ids: list[str]
    workers: list[WorkerInfo]
    flow_hint: str
    llm_model_id: str
    visibility: str
    visibility_clamped: bool = False
    max_visibility: str | None = None
    department_id: str | None = None
    temperature: float
    reasoning_effort: str | None = None
    max_iterations: int = 25
    # agent-token-limit D4
    token_limit: int = 50000
    # agent-opener D4: 저장된 오프너(정규화 후). 미주입·없음 = []
    openers: list[str] = []
    created_at: str
    has_sub_agents: bool = False


class UpdateAgentRequest(BaseModel):
    # prompt-depth FR-20 — CreateAgentRequest 와 같은 상한이어야 한다.
    system_prompt: str | None = Field(None, max_length=_PROMPT_CAP)
    name: str | None = Field(None, max_length=200)
    visibility: str | None = Field(None, pattern="^(private|department|public)$")
    department_id: str | None = None
    temperature: float | None = Field(None, ge=0.0, le=2.0)
    # agent-reasoning-effort §4.1: 생략 = 무변경, 명시적 null = 해제(모델 기본값).
    # 둘의 구분은 model_fields_set 으로 한다 (update use case).
    reasoning_effort: ReasoningEffortValue | None = None
    # agent-recursion-limit D10: None = 반복 한도 변경 안 함
    max_iterations: int | None = Field(None, ge=10, le=1000)
    # agent-token-limit D4: None = 토큰 예산 변경 안 함
    token_limit: int | None = Field(None, ge=8000, le=500000)
    # agent-update-tool-editing D §4.2: None = 도구 변경 안 함,
    # [] = 사용자 선택 도구 전부 해제(빌트인은 규칙에 따라 재주입),
    # [...] = 목표 상태 전체 교체. 카탈로그 표기(internal:x / mcp:srv:tool) 수용.
    tool_ids: list[str] | None = None
    # None = 설정 변경 안 함. 전달된 도구만 tool_config를 덮어쓰고, 나머지 유지
    # 도구는 기존 워커의 tool_config를 승계한다. tool_ids 없이 단독 전송은 400.
    tool_configs: dict[str, RagToolConfigRequest] | None = None
    # None = 서브에이전트 변경 안 함, [] = 모든 서브에이전트 제거
    sub_agent_configs: list[SubAgentConfigRequest] | None = None
    # agent-skill-toggle: None = 스킬 변경 안 함, [] = 전부 해제, [...] = 목표 상태
    skill_ids: list[str] | None = None
    # document-template-extractor: None = 템플릿 변경 안 함, 값 = 교체(기존 soft-delete)
    document_template: DocumentTemplateRequest | None = None
    # doc-generator: None = 문서 유형 변경 안 함, 값 = 교체(기존 soft-delete)
    document_generation_type: DocumentGenerationTypeRequest | None = None
    presentation_generator: PresentationGeneratorConfigRequest | None = None
    # image-generation-tool Design §4.2: 이미지 생성 설정 (image_generate 도구 필요)
    image_generation: ImageGenerationConfigRequest | None = None
    # agent-opener D4: None = 변경 안 함, [] = 전부 삭제, [...] = 목표 상태 전체 교체.
    openers: list[OpenerText] | None = Field(None, max_length=12)
    # agent-builder-edit-mapping FR-5: None = 모델 변경 안 함
    llm_model_id: str | None = None
    # builtin-middleware D5: None = 미들웨어 변경 안 함, 값 = 전체 교체
    # (enforced는 스냅샷과 무관하게 실행 시 병합되므로 여기서 빼도 적용됨)
    middleware_types: list[str] | None = None


class UpdateAgentResponse(BaseModel):
    agent_id: str
    name: str
    system_prompt: str
    updated_at: str
    # agent-update-tool-editing D §4.2: 도구 변경으로 KB/컬렉션 scope clamp가
    # 일어났는지 알린다. 기존 호출부 무회귀를 위해 전부 기본값을 갖는다.
    visibility: str = "private"
    visibility_clamped: bool = False
    max_visibility: str | None = None
    # agent-reasoning-effort: 수정 후 저장값
    reasoning_effort: str | None = None


class DocumentGenerationTypeInfo(BaseModel):
    """doc-generator FR-12: 수정 폼 프리필용 활성 문서 유형 스냅샷."""

    name: str
    description: str = ""
    sections: list[DocumentSectionRequest] = Field(default_factory=list)
    output_format: str = "docx"
    mcp_html_to_doc_tool_id: str = ""
    # document-theme Design §4.1: 연결 테마. theme_available=False면 화면이 경고한다
    # (삭제됐거나 조회자에게 열람 권한이 없음 — 실행 시 기본 모양으로 폴백).
    theme_id: str | None = None
    theme_name: str | None = None
    theme_available: bool = True


class SavedTemplateSlot(BaseModel):
    """extractor-template-preview §3.1: 저장 양식 슬롯.

    fill_hint 는 내부 작성 지침이라 내보내지 않는다.
    """

    key: str
    label: str
    slot_type: Literal["value", "generated"]
    description: str = ""
    # 양식 원작자가 아니면 "" (TemplateSampleExposurePolicy)
    sample_value: str = ""


class AgentDocumentTemplateResponse(BaseModel):
    """extractor-template-preview §3.1: 빌더 수정 화면용 저장 양식.

    서버 내부 경로(source_file_ref)는 내보내지 않는다.
    """

    template_id: str
    name: str
    source_format: str
    html_skeleton: str
    slots: list[SavedTemplateSlot]
    samples_hidden: bool
    is_inherited: bool
    updated_at: datetime


class GetAgentResponse(BaseModel):
    agent_id: str
    name: str
    description: str
    system_prompt: str
    tool_ids: list[str]
    # agent-skill-toggle: 부착된 스킬 id 목록(sort_order ASC) — edit 폼 프라임용
    skill_ids: list[str] = []
    workers: list[WorkerInfo]
    flow_hint: str
    llm_model_id: str
    status: str
    visibility: str
    department_id: str | None = None
    department_name: str | None = None
    temperature: float
    # agent-reasoning-effort: edit 폼 프라임용 (None = 모델 기본값)
    reasoning_effort: str | None = None
    # agent-recursion-limit D10: edit 폼 프라임용
    max_iterations: int = 25
    # agent-token-limit D4: edit 폼 프라임용
    token_limit: int = 50000
    # builtin-middleware D5: 적용 미들웨어 스냅샷 — edit 폼 프라임용
    middleware_types: list[str] = []
    # agent-opener D4: sort_order ASC — edit 폼 프라임용
    openers: list[str] = []
    # doc-generator FR-12: 활성 문서 유형 — edit 폼 프리필용 (없으면 None)
    document_generation_type: DocumentGenerationTypeInfo | None = None
    owner_user_id: str
    can_edit: bool
    can_delete: bool
    created_at: str
    updated_at: str
    # tool-access-control FR-13 (additive): 붙은 도구의 조회자 기준 허용 여부.
    # None = 판정 미배선(기존 응답과 동일). 빌더는 카탈로그에 없는 붙은 도구의 칩을 이걸로 그린다.
    tool_access: list[ToolAccessInfo] | None = None


class RunAgentRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    user_id: str
    session_id: str | None = None
    # analysis-node-agent: 분석 노드 입력용 첨부(엑셀 파일 경로 등).
    # 예: [{"type": "excel", "file_path": "/tmp/x.xlsx", "user_id": "u1"}]
    attachments: list[dict] | None = None
    # agent-model-benchmark D1: 에이전트 정의를 수정하지 않고 모델만 교체한다.
    # 모델 스윕에서만 사용하며, None이면 에이전트에 저장된 값을 그대로 따른다.
    llm_model_id_override: str | None = None
    # D9: 0.0은 falsy이므로 소비 측에서 반드시 `is not None`으로 판정해야 한다.
    temperature_override: float | None = Field(default=None, ge=0.0, le=2.0)
    # agent-reasoning-effort §4.1: 이번 실행만의 추론 강도(채팅 메뉴). HTTP 본문
    # (RunAgentHttpRequest)에도 노출되는 것이 의도다 — 허용 문자열만 받고, 실행
    # 모델이 받지 않으면 무시된다. 프롬프트에 들어가는 값이 아니다(C1 과 다름).
    reasoning_effort_override: ReasoningEffortValue | None = None
    # D2: 평가 실행은 conversation_message를 남기지 않는다 — 스윕 1회가
    # 모델 수 × 케이스 수만큼 세션을 만들어 사용자 대화 이력을 오염시킨다.
    persist_conversation: bool = True
    # stock-analysis-agents DD5: 내부 호출자 전용 참고 자료(섹션 본문·근거).
    # HTTP 스키마에 노출하지 않는다 — 넘기는 곳은 시장 분석 어댑터뿐
    # (tests/contracts/test_reference_context_callers). None 이면 기존 동작과
    # 같다. 마지막 사용자 메시지 뒤에 덧붙는다 (reference_context.py).
    reference_context: str | None = Field(default=None, max_length=40_000)
    # reference-direct-answer §3.1: 내부 호출자 전용. True 면 depth 0 그래프를
    # supervisor·워커 없이 direct_answer 노드 1개로 컴파일한다. HTTP 스키마에 노출하지
    # 않는다 — 넘기는 곳은 시장 분석 어댑터뿐
    # (tests/contracts/test_direct_answer_callers).
    direct_answer: bool = False
    # direct-answer-grounding-policy §3: 직답의 근거 판정 여부(내부 전용). 기본 True 는
    # 기존 동작. 끄는 곳은 시장 분석 어댑터뿐(판정 대상 역할 외) — 계약 테스트로 고정.
    direct_answer_grounding: bool = True


_INTERNAL_ONLY_FIELDS = (
    "reference_context",
    "direct_answer",
    "direct_answer_grounding",
)


class RunAgentHttpRequest(RunAgentRequest):
    """POST /agents/{id}/run 본문 — 내부 전용 reference_context 는 받지 않는다.

    stock-analysis-agents 중간 점검 C1: 이 필드는 프롬프트 가드(query 만 검사)를
    거치지 않고 프롬프트에 붙으므로, HTTP 로 들어오면 가드 없는 주입 통로가 된다.
    OpenAPI 에서 빼고, 보내도 버린다 (tests/api/test_run_agent_reference_context_http).
    """

    reference_context: SkipJsonSchema[None] = None
    # reference-direct-answer §7: 직답 플래그도 같은 방식으로 버린다
    direct_answer: SkipJsonSchema[bool] = False
    direct_answer_grounding: SkipJsonSchema[bool] = True

    @model_validator(mode="before")
    @classmethod
    def _drop_internal_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k not in _INTERNAL_ONLY_FIELDS}
        return data


class RunAgentResponse(BaseModel):
    agent_id: str
    query: str
    answer: str
    tools_used: list[str]
    request_id: str
    session_id: str
    run_id: str | None = None  # AGENT-OBS-001: ai_run.id (관측성)
    # agent-run-feedback-wiring Design §3.4 (D-05): 저장된 assistant 메시지 id —
    # 평가(👍/👎) 대상 키. persist_conversation=False 면 None (additive).
    assistant_message_id: int | None = None
    # tool-access-control FR-11 (additive): 실행자 권한이 없어 이번 실행에서 뺀 도구.
    excluded_tools: list[ExcludedToolInfo] = []
    # sub-agent-reference-integrity FR-05 (additive): 삭제되어 뺀 하위 에이전트 이름.
    # 실행자가 볼 수 없는 중첩 하위는 "비공개 하위 에이전트 N개" 항목으로 온다.
    missing_sub_agents: list[str] = []


class ToolMetaResponse(BaseModel):
    tool_id: str
    name: str
    description: str
    configurable: bool = False
    config_schema: dict | None = None


class AvailableToolsResponse(BaseModel):
    tools: list[ToolMetaResponse]


# ── Sub-Agent Candidate ───────────────────────────────────────


class SubAgentCandidate(BaseModel):
    agent_id: str
    name: str
    description: str
    source_type: str  # "owned" | "public" | "department"
    tool_ids: list[str]
    has_sub_agents: bool = False
    llm_model_id: str | None = None  # 프론트가 provider:model_name 배지로 변환
    visibility: str | None = None    # 배지/필터 표시용


class AvailableSubAgentsResponse(BaseModel):
    agents: list[SubAgentCandidate]


# ── List / Delete ─────────────────────────────────────────────────


class ListAgentsRequest(BaseModel):
    scope: str = Field("all", pattern="^(mine|department|public|all)$")
    search: str | None = None
    page: int = Field(1, ge=1)
    size: int = Field(20, ge=1, le=100)


class AgentSummary(BaseModel):
    agent_id: str
    name: str
    description: str
    visibility: str
    department_name: str | None = None
    owner_user_id: str
    owner_email: str | None = None
    temperature: float
    can_edit: bool
    can_delete: bool
    created_at: str


class ListAgentsResponse(BaseModel):
    agents: list[AgentSummary]
    total: int
    page: int
    size: int


# ── Subscription / Fork / My Agents ──────────────────────────────


class SubscribeResponse(BaseModel):
    subscription_id: str
    agent_id: str
    agent_name: str
    is_pinned: bool
    subscribed_at: str


class UpdateSubscriptionRequest(BaseModel):
    is_pinned: bool


class ForkAgentRequest(BaseModel):
    name: str | None = Field(None, max_length=200)


class ForkAgentResponse(BaseModel):
    agent_id: str
    name: str
    forked_from: str
    forked_at: str
    system_prompt: str
    workers: list[WorkerInfo]
    visibility: str
    temperature: float
    llm_model_id: str
    # tool-access-control FR-08 (additive): 권한이 없어 복제본에서 뺀 도구.
    excluded_tools: list[ExcludedToolInfo] = []


class MyAgentSummary(BaseModel):
    agent_id: str
    name: str
    description: str
    source_type: str
    visibility: str
    temperature: float
    owner_user_id: str
    forked_from: str | None = None
    is_pinned: bool = False
    # agent-opener D4: 채팅 빈 상태 노출용 — 목록 use case가 배치 1쿼리로 부착
    openers: list[str] = []
    # chat-image-attachment D-09: 프론트가 LLM 모델 목록과 대조해 비전 여부를 안내 (additive)
    llm_model_id: str | None = None
    created_at: str


class ListMyAgentsRequest(BaseModel):
    filter: str = Field("all", pattern="^(all|owned|subscribed|forked)$")
    search: str | None = None
    page: int = Field(1, ge=1)
    size: int = Field(20, ge=1, le=100)


class ListMyAgentsResponse(BaseModel):
    agents: list[MyAgentSummary]
    total: int
    page: int
    size: int


class ForkStatsResponse(BaseModel):
    agent_id: str
    fork_count: int
    subscriber_count: int
