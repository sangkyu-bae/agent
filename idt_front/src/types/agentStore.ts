export type AgentScope = 'all' | 'public' | 'department' | 'mine';

export interface AgentListParams {
  scope: AgentScope;
  search?: string;
  page?: number;
  size?: number;
}

export interface StoreAgentSummary {
  agent_id: string;
  name: string;
  description: string;
  visibility: 'private' | 'department' | 'public';
  department_name: string | null;
  owner_user_id: string;
  owner_email: string | null;
  temperature: number;
  can_edit: boolean;
  can_delete: boolean;
  created_at: string;
}

export interface AgentListResponse {
  agents: StoreAgentSummary[];
  total: number;
  page: number;
  size: number;
}

export interface WorkerInfo {
  tool_id: string;
  worker_id: string;
  description: string;
  sort_order: number;
  tool_config: Record<string, unknown> | null;
  worker_type?: 'tool' | 'sub_agent';
  ref_agent_id?: string | null;
  ref_agent_name?: string | null;
  /** sub-agent-reference-integrity FR-08: 참조하던 하위가 삭제됐는지 (구 서버는 필드 없음) */
  ref_agent_deleted?: boolean;
}

export interface AgentDetail {
  agent_id: string;
  name: string;
  description: string;
  system_prompt: string;
  tool_ids: string[];
  // agent-skill-toggle: 부착된 스킬 id 목록(edit 폼 프라임용)
  skill_ids?: string[];
  // builtin-middleware D5: 적용 미들웨어 스냅샷(edit 폼 프라임용)
  middleware_types?: string[];
  // agent-settings-tab: supervisor 반복 한도 (edit 폼 프라임용 — 서버는 항상 반환)
  max_iterations?: number;
  // agent-token-limit D4: supervisor 토큰 예산 (edit 폼 프라임용 — 구 서버는 부재)
  token_limit?: number;
  // agent-reasoning-effort: 추론 강도 (null = 모델 기본값, 구 서버는 부재)
  reasoning_effort?: string | null;
  // agent-opener D4: 오프너 목록 (edit 폼 프라임용, sort_order ASC)
  openers?: string[];
  // doc-generator FR-12: 활성 문서 유형 (edit 폼 프리필용 — 없으면 null/생략)
  document_generation_type?: import('./documentGenerator').DocumentGenerationTypeInfo | null;
  workers: WorkerInfo[];
  flow_hint: string;
  llm_model_id: string;
  status: string;
  visibility: 'private' | 'department' | 'public';
  department_id: string | null;
  department_name: string | null;
  temperature: number;
  owner_user_id: string;
  can_edit: boolean;
  can_delete: boolean;
  created_at: string;
  updated_at: string;
  /** tool-access-control FR-13: 붙은 도구의 조회자 기준 허용 여부 (판정 미배선·실패 시 null) */
  tool_access?: import('./toolAccess').ToolAccessInfo[] | null;
}

export interface SubscribeResponse {
  subscription_id: string;
  agent_id: string;
  agent_name: string;
  is_pinned: boolean;
  subscribed_at: string;
}

export interface UpdateSubscriptionRequest {
  is_pinned: boolean;
}

export interface ForkAgentRequest {
  name?: string;
}

export interface ForkAgentResponse {
  agent_id: string;
  name: string;
  forked_from: string;
  forked_at: string;
  system_prompt: string;
  workers: WorkerInfo[];
  visibility: string;
  temperature: number;
  llm_model_id: string;
  /** tool-access-control FR-08: 권한이 없어 복제본에서 뺀 도구 (없으면 빈 배열·생략) */
  excluded_tools?: import('./toolAccess').ExcludedTool[];
}

export type MyAgentFilter = 'all' | 'owned' | 'subscribed' | 'forked';

export interface MyAgentListParams {
  filter: MyAgentFilter;
  search?: string;
  page?: number;
  size?: number;
}

export interface MyAgentSummary {
  agent_id: string;
  name: string;
  description: string;
  source_type: 'owned' | 'subscribed' | 'forked';
  visibility: 'private' | 'department' | 'public';
  temperature: number;
  owner_user_id: string;
  forked_from: string | null;
  is_pinned: boolean;
  created_at: string;
}

export interface MyAgentListResponse {
  agents: MyAgentSummary[];
  total: number;
  page: number;
  size: number;
}

export interface ForkStatsResponse {
  agent_id: string;
  fork_count: number;
  subscriber_count: number;
}

export interface PublishAgentRequest {
  visibility: 'public' | 'department';
  department_id?: string;
}
