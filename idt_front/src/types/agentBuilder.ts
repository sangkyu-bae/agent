import type { ReasoningEffort } from './reasoningEffort';
import type { RagToolConfig } from './ragToolConfig';
import type {
  DocumentExtractorDraft,
  DocumentTemplateRequest,
} from './documentExtractor';
import type {
  DocumentGenerationTypeRequest,
  DocumentGeneratorDraft,
} from './documentGenerator';
import type { StagedSchedule } from './agentSchedule';
import type {
  PresentationGeneratorConfigRequest,
  PresentationGeneratorDraft,
} from './presentationGenerator';
import type {
  ImageGenerationConfigRequest,
  ImageGenerationDraft,
} from './imageGeneration';

// ── Sub-Agent ──────────────────────────────────

/** 서버로 전송하는 서브에이전트 설정. */
export interface SubAgentConfigRequest {
  ref_agent_id: string;
  description: string;
}

/** 폼이 보유하는 서브에이전트 항목 (표시용 name 포함). */
/**
 * 저장 시 함께 만들 하위 에이전트 초안 (wizard-role-subagents §5.2).
 * 위저드 역할 분담에서 온다. 스튜디오는 확인·제거만 한다(편집은 저장 후).
 */
export interface NewSubAgentDraft {
  name: string;
  description: string;
  systemPrompt: string;
  toolIds: string[];
}

/** 생성 요청 new_sub_agents 원소 — 백엔드 NewSubAgentRequest 와 1:1. */
export interface NewSubAgentRequest {
  name: string;
  description: string;
  system_prompt: string;
  tool_ids: string[];
}

export interface SubAgentConfig {
  ref_agent_id: string;
  name: string;
  description: string;
  /** sub-agent-reference-integrity FR-08: 삭제된 하위 (표시용 — 서버로 보내지 않는다) */
  deleted?: boolean;
}

/** GET /agents/{id}/usages — 이 에이전트를 하위로 쓰는 에이전트. */
export interface AgentUsageItem {
  agent_id: string;
  name: string;
}

export interface AgentUsages {
  owned: AgentUsageItem[];
  /** 다른 사람의 에이전트는 이름 없이 수만 온다 */
  other_count: number;
}

/** 사용 가능한 서브에이전트 후보 (GET /available-sub-agents). */
export interface SubAgentCandidate {
  agent_id: string;
  name: string;
  description: string;
  source_type: 'owned' | 'public' | 'department';
  tool_ids: string[];
  has_sub_agents: boolean;
  llm_model_id?: string | null;
  visibility?: string | null;
}

export interface AvailableSubAgentsResponse {
  agents: SubAgentCandidate[];
}

// ── Create ─────────────────────────────────────

export interface CreateBuilderAgentRequest {
  user_request: string;
  name: string;
  // agent-instruction-required: 지침 필수 — 비우면 백엔드 422
  system_prompt: string;
  llm_model_id?: string;
  visibility?: 'private' | 'department' | 'public';
  department_id?: string;
  temperature?: number;
  // agent-reasoning-effort §4.1: 미전송·null = 모델 기본값. 모델이 받지 않으면 422
  reasoning_effort?: ReasoningEffort | null;
  tool_ids?: string[];
  tool_configs?: Record<string, ToolConfigPayload>;
  sub_agent_configs?: SubAgentConfigRequest[];
  // wizard-role-subagents: 저장 시 함께 만들 하위 에이전트(최대 3)
  new_sub_agents?: NewSubAgentRequest[];
  // builtin-tools D5: 빌트인 수동 opt-out (생성 폼 전용 — 카탈로그/저장 형식 모두 수용)
  exclude_builtin_tool_ids?: string[];
  // builtin-middleware D5: 빌트인 미들웨어 수동 opt-out (생성 폼 전용)
  exclude_builtin_middleware_types?: string[];
  // agent-skill-toggle: 등록 시점 부착 스킬(목표 상태)
  skill_ids?: string[];
  // document-template-extractor GA4: 확정 템플릿 (document_extractor 도구 필요)
  document_template?: DocumentTemplateRequest;
  // doc-generator: 문서 유형 (document_generator 도구 필요)
  document_generation_type?: DocumentGenerationTypeRequest;
  // golden-sample-blueprint D7: 발표자료 설정 (presentation_generator 도구 필요)
  presentation_generator?: PresentationGeneratorConfigRequest;
  // image-generation-tool Design §4.2: 이미지 생성 설정 (image_generate 도구 필요)
  image_generation?: ImageGenerationConfigRequest;
  // agent-settings-tab D5: supervisor 반복 한도 (백엔드 기본 25, 범위 10~1000)
  max_iterations?: number;
  // agent-token-limit D4: supervisor 토큰 예산 (백엔드 기본 50000, 범위 8000~500000)
  token_limit?: number;
  // agent-opener D4: 대화 시작 예시 질문 (최대 12개·200자). 미전달 = 없음
  openers?: string[];
  // prompt-fallback-visibility FR-01: 위저드가 생성한 프롬프트 버전 id.
  // 서버가 이 id 로 prompt_version 을 재조회해 degraded + 미편집이면 422 로 거부한다.
  // 미전달이면 게이트 skip (수동 생성·Fix 경로). 배선은 module-2.
  prompt_version_id?: string | null;
}

export interface CreateBuilderAgentResponse {
  agent_id: string;
  name: string;
  system_prompt: string;
  tool_ids: string[];
  workers: Array<{
    tool_id: string;
    worker_id: string;
    description: string;
    sort_order: number;
    tool_config: Record<string, unknown> | null;
  }>;
  flow_hint: string;
  llm_model_id: string;
  visibility: string;
  visibility_clamped: boolean;
  max_visibility: string | null;
  department_id: string | null;
  temperature: number;
  // agent-reasoning-effort: 저장된 추론 강도 (null = 모델 기본값, 구 서버는 부재)
  reasoning_effort?: string | null;
  // agent-opener D4: 저장된 오프너(정규화 후)
  openers?: string[];
  created_at: string;
}

// ── Update ─────────────────────────────────────

export interface UpdateBuilderAgentRequest {
  system_prompt?: string;
  name?: string;
  visibility?: 'private' | 'department' | 'public';
  department_id?: string;
  temperature?: number;
  // agent-reasoning-effort §4.1: undefined = 변경 안 함, null = 해제(모델 기본값)
  reasoning_effort?: ReasoningEffort | null;
  // agent-update-tool-editing D §4.2: undefined = 도구 변경 안 함,
  // [] = 사용자 선택 도구 전부 해제(빌트인은 서버가 규칙대로 재주입),
  // [...] = 목표 상태 전체 교체. 카탈로그 표기(internal:x / mcp:srv:tool).
  tool_ids?: string[];
  // undefined = 설정 변경 안 함. 전달된 도구만 덮어쓰고 나머지 유지 도구는
  // 기존 tool_config 를 승계한다. tool_ids 없이 단독 전송은 서버가 422 거부.
  tool_configs?: Record<string, ToolConfigPayload>;
  // undefined = 변경 안 함, [] = 모든 서브에이전트 제거
  sub_agent_configs?: SubAgentConfigRequest[];
  // agent-skill-toggle: undefined = 변경 안 함, [] = 전부 해제, [...] = 목표 상태
  skill_ids?: string[];
  // document-template-extractor: undefined = 변경 안 함, 값 = 템플릿 교체
  document_template?: DocumentTemplateRequest;
  // doc-generator: undefined = 변경 안 함, 값 = 문서 유형 교체
  document_generation_type?: DocumentGenerationTypeRequest;
  // golden-sample-blueprint D7: 발표자료 설정 (presentation_generator 도구 필요)
  presentation_generator?: PresentationGeneratorConfigRequest;
  // image-generation-tool Design §4.2: undefined = 변경 안 함, 값 = 교체
  image_generation?: ImageGenerationConfigRequest;
  // agent-builder-edit-mapping FR-5: undefined = 모델 변경 안 함
  llm_model_id?: string;
  // builtin-middleware D5: undefined = 변경 안 함, [] = 전부 해제, [...] = 전체 교체
  middleware_types?: string[];
  // agent-settings-tab D5: undefined = 변경 안 함 (폼은 프라임 값 기반으로 항상 전송)
  max_iterations?: number;
  // agent-token-limit D4: undefined = 변경 안 함
  token_limit?: number;
  // agent-opener D4: undefined = 변경 안 함, [] = 전부 삭제, [...] = 전체 교체
  openers?: string[];
}

export interface UpdateBuilderAgentResponse {
  agent_id: string;
  name: string;
  system_prompt: string;
  updated_at: string;
  // agent-update-tool-editing D §4.2: 도구 변경으로 공개 범위가 좁혀졌는지.
  // 구 서버 응답 호환을 위해 optional.
  visibility?: string;
  visibility_clamped?: boolean;
  max_visibility?: string | null;
  // agent-reasoning-effort: 수정 후 저장값 (null = 모델 기본값, 구 서버는 부재)
  reasoning_effort?: string | null;
}

/**
 * approval-gate-run-termination §5.1: tool_configs 값 — RAG 설정 또는 본문 인자만 담은 설정.
 * 서버 RagToolConfigRequest 는 모든 필드에 기본값이 있어 부분 설정을 수용한다.
 */
export type ToolConfigPayload = RagToolConfig | { draft_arg_key: string | null };

// ── Form (프론트엔드 전용) ─────────────────────

export interface AgentBuilderFormData {
  name: string;
  description: string;
  model: string;
  systemPrompt: string;
  tools: string[];
  temperature: number;
  /** agent-reasoning-effort: null·생략 = 모델 기본값 */
  reasoningEffort?: ReasoningEffort | null;
  toolConfigs: Record<string, RagToolConfig>;
  /**
   * approval-gate-run-termination §5.1: 승인 필요 도구의 본문 인자(카탈로그 tool_id → 인자 키).
   * 저장 시 tool_configs[tool_id].draft_arg_key 로 합쳐진다 (utils/toolConfigPayload).
   */
  draftArgKeys?: Record<string, string>;
  subAgents: SubAgentConfig[];
  /** wizard-role-subagents: 저장 시 생성할 하위 에이전트 초안 (생성 모드 전용) */
  newSubAgents?: NewSubAgentDraft[];
  // agent-skill-toggle: 부착 스킬 id 목록(단일 진실원, 저장 시 skill_ids로 전송)
  skills: string[];
  // document-template-extractor: 확정 전까지 프론트가 보유하는 드래프트 (R4)
  documentExtractorDraft?: DocumentExtractorDraft | null;
  /**
   * wizard-template-request Act-1 (G3): edit 모드 프라임 전용 — 서버에 이미 저장된
   * 양식 템플릿 id (추출기 워커 tool_config.template_id). 저장 요청에는 보내지 않는다.
   * 드래프트가 null 이어도 이 값이 있으면 "양식 미등록"이 아니라 "등록됨"이다.
   */
  savedTemplateId?: string | null;
  // doc-generator: 문서 유형 드래프트 (저장 시 document_generation_type으로 전송)
  documentGeneratorDraft?: DocumentGeneratorDraft | null;
  // golden-sample-blueprint: 발표자료 설정 드래프트 (저장 시 presentation_generator로 전송)
  presentationGeneratorDraft?: PresentationGeneratorDraft | null;
  // image-generation-tool: 이미지 생성 설정 드래프트 (저장 시 image_generation으로 전송)
  imageGenerationDraft?: ImageGenerationDraft | null;
  // agent-schedule: 생성 모드 전용 staged 스케줄 (생성 성공 후 순차 POST, edit에선 미사용)
  schedules: StagedSchedule[];
  // builtin-tools D8: 수동 해제된 빌트인 도구(카탈로그 형식) — ToolPickerModal에서만
  // 토글되며 Fix 초안 적용이 건드리지 않는다 (채팅 경로 빌트인 제거 차단의 프론트 절반)
  excludedBuiltinTools: string[];
  // builtin-middleware D10: 수동 해제된 빌트인 미들웨어 타입 (create 전용 —
  // Fix 초안 적용이 건드리지 않는다, excludedBuiltinTools 패턴 대칭)
  excludedBuiltinMiddlewares: string[];
  // builtin-middleware D10: 적용 미들웨어 타입 (edit 전용 — detail 프리필 후 전체 교체 전송)
  middlewares: string[];
  // agent-settings-tab: supervisor 반복 한도 (설정 탭 — 저장 시 max_iterations로 전송)
  maxIterations: number;
  // agent-token-limit D12: supervisor 토큰 예산 (설정 탭 — 저장 시 token_limit로 전송)
  tokenLimit: number;
  // agent-opener: 오프너 탭 staged 목록 (빈 행 포함 가능, 저장 시 빈 행 제거 후 openers로 전송)
  openers: string[];
}

/**
 * 지침(system_prompt) 상한 — 서버 AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH 와 같아야 한다.
 * Design Ref: builder-save-robustness §5 — 저장 전에 막아 422 를 보지 않게 한다.
 */
export const MAX_SYSTEM_PROMPT_CHARS = 8000;

// ── Studio UI (프론트엔드 전용) ────────────────
// agent-builder-studio-ui Design §3.1

/** 우측 패널 탭. 'file'만 비활성 placeholder (agent-opener: 'opener' 활성). */
export type RightTabId =
  | 'test'
  | 'skill'
  | 'fix'
  | 'opener'
  | 'file'
  | 'schedule'
  | 'settings';

/** 좌측 폼/비주얼 탭. 'visual'은 비활성 placeholder. */
export type LeftTabId = 'form' | 'visual';

/** 테스트 패널의 로컬 대화 메시지 (서버 영속 아님). */
export interface TestChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
}

/**
 * 모델 설정 모달이 form에 적용하는 값.
 * maxTokens/topP/topK는 UI 표시 전용(미저장) — Design §3.1.
 */
export interface ModelSettingsValue {
  model: string;
  temperature: number;
  /** agent-reasoning-effort: null·생략 = 모델 기본값 */
  reasoningEffort?: ReasoningEffort | null;
}
