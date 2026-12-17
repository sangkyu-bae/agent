/**
 * 에이전트 생성 파이프라인 API 계약.
 *
 * Design Ref: agent-create-wizard §3.5 — 백엔드
 * `src/interfaces/schemas/agent_pipeline.py` 와 1:1 대응한다.
 *
 * 상수 객체가 컴포넌트 파일이 아니라 여기 있는 이유(tsx-authoring-pitfalls 위키):
 * 컴포넌트 파일의 런타임 export 는 react-refresh 린트 위반이며, 이 프로젝트에서
 * 실제로 Do 단계 재작업을 유발한 함정이다.
 */

import type { DocumentTemplateRequest } from './documentExtractor';
import { MAX_SYSTEM_PROMPT_CHARS } from './agentBuilder';

/**
 * 고정 6단계. 화면은 항상 이 순서로 진행바를 렌더한다 (백엔드 STAGE_ORDER).
 * wizard-role-subagents: ROLES 는 생략(skipped)·미도달이면 진행바에서 감춘다.
 */
export const PIPELINE_STAGE = {
  INTENT: 'intent',
  TOOLS: 'tools',
  ROLES: 'roles',
  PROMPT: 'prompt',
  CREATE: 'create',
  BIND: 'bind',
} as const;

export type PipelineStage =
  (typeof PIPELINE_STAGE)[keyof typeof PIPELINE_STAGE];

/** 화면이 렌더하는 순서. 백엔드 steps[] 순서와 동일하다. */
export const PIPELINE_STAGE_ORDER: readonly PipelineStage[] = [
  PIPELINE_STAGE.INTENT,
  PIPELINE_STAGE.TOOLS,
  PIPELINE_STAGE.ROLES,
  PIPELINE_STAGE.PROMPT,
  PIPELINE_STAGE.CREATE,
  PIPELINE_STAGE.BIND,
] as const;

/** 단계 라벨 — 진행바 표기의 단일 소스. */
export const PIPELINE_STAGE_LABEL: Record<PipelineStage, string> = {
  [PIPELINE_STAGE.INTENT]: '의도 파악',
  [PIPELINE_STAGE.TOOLS]: '도구 추천',
  [PIPELINE_STAGE.ROLES]: '역할 분담',
  [PIPELINE_STAGE.PROMPT]: '프롬프트 생성',
  [PIPELINE_STAGE.CREATE]: '에이전트 생성',
  [PIPELINE_STAGE.BIND]: '프롬프트 연결',
};

export const PIPELINE_STAGE_STATUS = {
  OK: 'ok',
  DEGRADED: 'degraded',
  FAILED: 'failed',
  SKIPPED: 'skipped',
} as const;

export type PipelineStageStatus =
  (typeof PIPELINE_STAGE_STATUS)[keyof typeof PIPELINE_STAGE_STATUS];

/**
 * 응답 상태.
 * - `need_input` 되묻기 필요 · `tools_proposed` 도구 확인 대기
 * - `prompt_ready` 프롬프트 검토 대기 · `created` 논스톱 생성 완료
 * - `failed` 는 SSE 레이어가 합성하는 값이다(동기 경로에는 없다).
 */
export type PipelineStatus =
  | 'need_input'
  | 'tools_proposed'
  | 'roles_proposed'
  | 'prompt_ready'
  | 'created'
  /** wizard-role-subagents 후속(A안): 위저드 의도 판정 실패 정지. */
  | 'intent_failed'
  | 'failed';

/** 위저드가 사용하는 정지 지점. create/bind 는 정지할 수 없다(서버 422). */
export const PIPELINE_STOP = {
  TOOLS: 'tools',
  PROMPT: 'prompt',
} as const;

export type PipelineStop = (typeof PIPELINE_STOP)[keyof typeof PIPELINE_STOP];

export interface PipelineStepOut {
  stage: PipelineStage;
  status: PipelineStageStatus;
  reason: string | null;
  elapsed_ms: number;
}

export interface PipelineQuestion {
  slot_key: string;
  question: string;
  options: string[];
  allow_free_text: boolean;
}

export interface PipelineIntentSummary {
  label: string | null;
  filled_slots: Record<string, string>;
  missing_slots: string[];
  degraded: boolean;
}

/** 되묻기 답변 에코백 1건 (stateless HITL). */
export interface PipelineAnswer {
  slot_key: string;
  value: string;
}

export interface PipelineHistoryTurn {
  role: 'user' | 'assistant';
  content: string;
}

/**
 * 의도 에코백 (D2).
 * `complete`/`missing_slots` 는 **보내지 않는다** — 계산 필드는 서버가 재계산한다.
 */
export interface PipelineIntentEcho {
  label: string | null;
  filled_slots: Record<string, string>;
  degraded: boolean;
}

/**
 * wizard-template-request §4.2 — 확정 도구가 필요로 하는 문서 종류 (서버 wire 값).
 * 지금은 양식(문서추출기) 하나뿐이며, 카드는 kind 로 분기한다.
 */
export const DOCUMENT_REQUEST_KIND = {
  FORM_TEMPLATE: 'form_template',
} as const;

export type DocumentRequestKind =
  (typeof DOCUMENT_REQUEST_KIND)[keyof typeof DOCUMENT_REQUEST_KIND];

/** 서버가 계산한 문서 요청 1건 — 문구는 서버 소유라 화면은 표시만 한다. */
export interface PipelineDocumentRequest {
  tool_id: string;
  kind: DocumentRequestKind;
  message: string;
  accept: string[];
}

/**
 * 스튜디오 추출기 패널의 "양식 미등록" 안내 (wizard-template-request FR-13 / D5).
 * 스튜디오 직접 추가·`?edit` 경로에는 서버 문구가 없어 세 경로 공통 상수를 쓴다.
 */
export const FORM_TEMPLATE_EMPTY_NOTICE =
  '양식 미등록 — 이 에이전트가 채울 양식 파일(PDF 또는 DOCX)을 올려주세요. ' +
  '양식의 빈칸을 찾아 채움 항목으로 만듭니다.';

/**
 * Act-1 (G3): 서버에 이미 저장된 양식이 있을 때의 안내. 상세 응답에는 템플릿 본문이
 * 없어 드래프트로 되돌리지 못하므로, "미등록"이 아니라 "등록됨·교체 가능"을 알린다.
 */
export const FORM_TEMPLATE_REPLACE_NOTICE =
  '양식이 등록되어 있습니다. 새 파일을 올리면 기존 양식이 교체됩니다.';

/** 담당 1개 — 요청 에코·응답 role_plan 공용 (wizard-role-subagents §3.3). */
export interface PipelineRole {
  name: string;
  description: string;
  tool_ids: string[];
  instruction: string;
}

export type RoleSplitMode = 'explicit' | 'suggested';

/** 역할 계획 — roles_proposed 에선 제안, prompt_ready 에선 확정 에코. */
export interface PipelineRolePlan {
  mode: RoleSplitMode;
  roles: PipelineRole[];
  /** 하위에 배정되지 않은 도구 — 이 에이전트(부모)가 직접 쓴다. */
  parent_tool_ids: string[];
  /** 담당을 합쳤을 때의 안내(없으면 빈 문자열). */
  note: string;
  /** parent_tool_ids 중 담당에 배정되지 않은 수집 도구 — "직접 사용" 표시. */
  direct_tool_ids?: string[];
}

/** wizard-existing-subagent-recommend: 하위로 붙일 기존 에이전트의 출처. */
export const SUB_AGENT_SOURCE_LABEL = {
  owned: '내 것',
  department: '부서 공개',
  public: '전체 공개',
} as const;

/** 요청에 쓸 만하다고 고른 기존 에이전트 — 이름·설명은 서버 값이다. */
export interface PipelineSubAgentSuggestion {
  agent_id: string;
  name: string;
  description: string;
  /** owned | department | public */
  source_type: string;
  /** 이 에이전트에 맡길 일 (≤200자). */
  task: string;
}

/** 사용자가 체크한 기존 에이전트 에코 — 서버가 매 호출 다시 검증한다. */
export interface PipelineExistingSubAgent {
  agent_id: string;
  task: string;
}

export interface AgentPipelineRequest {
  user_request: string;
  history?: PipelineHistoryTurn[];
  answers?: PipelineAnswer[];
  round?: number;
  tool_ids?: string[];
  name?: string | null;
  llm_model_id?: string | null;
  session_id?: string | null;
  /** 지정 단계 직후 정지. 미지정이면 서버가 생성까지 논스톱 실행한다. */
  stop_after?: PipelineStop | null;
  /** true 면 `tool_ids` 가 사용자 확정 목록이라 셀렉터를 돌리지 않는다 (D1). */
  tools_confirmed?: boolean;
  /** 확정된 의도 재사용 (D2). 서버가 spec 으로 재검증한다. */
  intent?: PipelineIntentEcho | null;
  /** pipeline-trace-tree §4.2: 위저드 1회를 묶는 추적용 ID(UUID). 결과에 영향 없음. */
  wizard_id?: string | null;
  /** agent-kb-quick-setup FR-11/12: 문서 단계에서 만든 KB — CREATE 가 RAG 도구를 주입한다. */
  kb_id?: string | null;
  /**
   * wizard-template-request FR-04: 양식 카드가 확정한 템플릿. CREATE 가
   * CreateAgentRequest.document_template 로 그대로 넘긴다. 확정 도구에
   * 문서추출기가 없으면 서버 422.
   */
  document_template?: DocumentTemplateRequest | null;
  /** wizard-role-subagents: true 면 roles 가 사용자 확정 값(빈 배열 = 나누지 않기). */
  roles_decided?: boolean;
  roles?: PipelineRole[];
  /** wizard-existing-subagent-recommend: 체크한 기존 에이전트(최대 3). */
  existing_sub_agents?: PipelineExistingSubAgent[];
}

export interface AgentPipelineResponse {
  status: PipelineStatus;
  round: number;
  /** 항상 5개 — 미도달 단계는 `skipped` 로 채워져 온다. */
  steps: PipelineStepOut[];
  degraded_stages: string[];
  questions: PipelineQuestion[];
  intent: PipelineIntentSummary | null;
  recommended_tool_ids: string[];
  final_tool_ids: string[];
  /** 카탈로그에 없거나 비활성이라 반영되지 않은 tool_id 에코백. */
  unknown_tool_ids: string[];
  session_id: string | null;
  version_id: string | null;
  agent_id: string | null;
  agent_name: string | null;
  /** 4000자 clamp 가 적용된 값 — 화면에 보이는 것이 저장될 것이다 (D3). */
  assembled_prompt: string | null;
  suggested_name: string | null;
  /** 절단이 일어났을 때의 사유. null 이면 절단 없음. */
  prompt_clamp_reason: string | null;
  bind_ok: boolean | null;
  /** agent-kb-quick-setup FR-12: 요청 kb_id 에코백 (additive, 구형 응답에는 없음). */
  kb_id?: string | null;
  /** wizard-template-request §4.2: 확정 도구가 필요로 하는 문서 요청 (additive, 기본 []). */
  document_requests?: PipelineDocumentRequest[];
  /** wizard-template-request D7: 요청에 document_template 이 실려 있었는지 에코백. */
  document_template_attached?: boolean;
  /** wizard-role-subagents: roles_proposed 는 제안, prompt_ready 는 확정 계획 (additive). */
  role_plan?: PipelineRolePlan | null;
  /** wizard-existing-subagent-recommend: tools_proposed 의 추천(기본 체크 해제). */
  sub_agent_suggestions?: PipelineSubAgentSuggestion[];
  /** 서버가 다시 확인한 체크 목록 — roles_proposed/prompt_ready 에서 온다. */
  existing_sub_agents?: PipelineSubAgentSuggestion[];
  /** status='failed'(SSE 합성) 일 때만 존재한다. */
  error?: { message: string };
}

/** SSE 이벤트 이름 — 백엔드 `_sse()` 의 event 필드. */
export const PIPELINE_SSE_EVENT = {
  STAGE_STARTED: 'stage_started',
  STAGE_COMPLETED: 'stage_completed',
  STAGE_FAILED: 'stage_failed',
  RESULT: 'pipeline_result',
} as const;

export type PipelineSseEventName =
  (typeof PIPELINE_SSE_EVENT)[keyof typeof PIPELINE_SSE_EVENT];

export type PipelineSseEvent =
  | { event: 'stage_started'; data: { stage: PipelineStage } }
  | { event: 'stage_completed' | 'stage_failed'; data: PipelineStepOut }
  | { event: 'pipeline_result'; data: AgentPipelineResponse };

/** 사람이 편집한 프롬프트 버전 저장 (prompt-composer §4.5). */
export interface AppendPromptVersionRequest {
  assembled: string;
  tool_ids?: string[];
}

export interface AppendPromptVersionResponse {
  session_id: string;
  version_id: string;
  version_no: number;
  source: string;
}

/**
 * `assembled` 상한 — 서버 CreateAgentRequest.system_prompt 와 동일해야 한다.
 *
 * prompt-depth FR-23 — 4000 → 8000. 서버(`PipelinePolicy.PROMPT_MAX_CHARS` /
 * `MAX_ASSEMBLED_CHARS`)보다 작으면 저장 가능한 프롬프트를 화면이 막고, 크면
 * 저장에서 422 가 난다.
 */
export const MAX_ASSEMBLED_CHARS = MAX_SYSTEM_PROMPT_CHARS;

/**
 * 되묻기 라운드 상한 — 서버 `SlotLimits.max_rounds`(INTENT_MAX_CLARIFICATION_ROUNDS)
 * 와 맞춘 값 (FR-24).
 *
 * 서버가 상한에 도달하면 질문을 아예 내려주지 않으므로 화면은 자연히 다음
 * 단계로 넘어간다 — 이 값은 "남은 라운드" 안내 표기용이다. 어긋나면 안내가
 * 거짓말이 된다.
 */
export const MAX_CLARIFY_ROUNDS = 3;

/** 설명 입력 상한 — 서버 `user_request` 와 동일. */
export const MAX_PIPELINE_USER_REQUEST_CHARS = 1000;
