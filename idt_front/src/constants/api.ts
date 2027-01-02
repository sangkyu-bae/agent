export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';

// WebSocket base URL — VITE_WS_URL (e.g. ws://localhost:8000)
export const WS_BASE_URL = import.meta.env.VITE_WS_URL ?? 'ws://localhost:8000';

// WebSocket endpoint paths (combine with wsUrl() in @/utils/wsUrl).
// Mirror to backend src/api/routes/ws_router.py.
export const WS_ENDPOINTS = {
  WS_ECHO: '/ws/echo',
  WS_AGENT_RUN: (runId: string) => `/ws/agent/${runId}`,
  WS_CHAT: (sessionId: string) => `/ws/chat/${sessionId}`,
} as const;

export const API_ENDPOINTS = {
  // General Chat (CHAT-001: POST /api/v1/chat)
  GENERAL_CHAT: '/api/v1/chat',

  // Conversation (CONV-001: POST /api/v1/conversation/chat)
  CONVERSATION_CHAT: '/api/v1/conversation/chat',

  // Chat (legacy — session management is client-side only)
  CHAT_SESSIONS: '/api/chat/sessions',
  CHAT_MESSAGE: '/api/chat/message',
  CHAT_STREAM: '/api/chat/stream',

  // Conversation History (CHAT-HIST-001)
  CONVERSATION_SESSIONS: '/api/v1/conversations/sessions',
  CONVERSATION_SESSION_MESSAGES: (sessionId: string) =>
    `/api/v1/conversations/sessions/${sessionId}/messages`,

  // Conversation History — Agent-scoped
  CONVERSATION_AGENT_SESSIONS: (agentId: string) =>
    `/api/v1/conversations/agents/${agentId}/sessions`,
  CONVERSATION_AGENT_SESSION_MESSAGES: (agentId: string, sessionId: string) =>
    `/api/v1/conversations/agents/${agentId}/sessions/${sessionId}/messages`,
  // agent-run-source-citations §4.1 — 인증 필수 (authClient)
  CONVERSATION_AGENT_SESSION_SOURCES: (agentId: string, sessionId: string) =>
    `/api/v1/conversations/agents/${agentId}/sessions/${sessionId}/sources`,
  // agent-run-tool-trace §4.1 — 인증 필수 (authClient)
  CONVERSATION_AGENT_SESSION_TOOL_TRACES: (agentId: string, sessionId: string) =>
    `/api/v1/conversations/agents/${agentId}/sessions/${sessionId}/tool-traces`,

  // Agent
  AGENT_RUN: '/api/agent/run',
  AGENT_RUN_STATUS: (runId: string) => `/api/agent/run/${runId}`,
  AGENT_STREAM: (runId: string) => `/api/agent/run/${runId}/stream`,
  AGENT_CHAT_RUN: (agentId: string) => `/api/v1/agents/${agentId}/run`,

  // Agent Attachment (ws-agent-excel-attachment) — 엑셀 업로드 → file_id 발급
  AGENT_ATTACHMENT_UPLOAD: '/api/v1/agent/attachments',

  // RAG / Documents
  DOCUMENTS: '/api/rag/documents',
  DOCUMENT_UPLOAD: '/api/rag/documents/upload',
  DOCUMENT_DELETE: (docId: string) => `/api/rag/documents/${docId}`,
  RETRIEVE: '/api/rag/retrieve',
  DOCUMENT_CHUNKS: (docId: string) => `/api/rag/documents/${docId}/chunks`,

  // Unified Document Upload
  DOCUMENT_UPLOAD_ALL: '/api/v1/documents/upload-all',

  // 평가 허브 (eval-hub) — /api/ragas
  RAGAS_TESTSETS: '/api/ragas/testsets',
  RAGAS_TESTSET_DETAIL: (testsetId: string) => `/api/ragas/testsets/${testsetId}`,
  RAGAS_TESTSET_UPLOAD: '/api/ragas/testsets/upload',
  RAGAS_TESTSET_GENERATE: '/api/ragas/testsets/generate',
  RAGAS_METRICS: '/api/ragas/metrics',
  RAGAS_BATCH: '/api/ragas/batch',
  RAGAS_RUNS: '/api/ragas/runs',
  RAGAS_RUN_DETAIL: (runId: string) => `/api/ragas/runs/${runId}`,
  RAGAS_RUN_RESULTS: (runId: string) => `/api/ragas/runs/${runId}/results`,
  // agent-model-benchmark: 모델 스윕
  RAGAS_SWEEPS: '/api/ragas/sweeps',
  RAGAS_SWEEP_ESTIMATE: '/api/ragas/sweeps/estimate',
  RAGAS_SWEEP_DETAIL: (sweepId: string) => `/api/ragas/sweeps/${sweepId}`,

  // Tools
  TOOL_CATALOG: '/api/v1/tool-catalog',
  TOOL_CATALOG_BUILTIN: '/api/v1/tool-catalog/builtin',
  // mcp-tool-category-routing FR-13: 도구 분류·호출 상한 지정 (admin 전용)
  TOOL_CATALOG_METADATA: '/api/v1/tool-catalog/metadata',
  // mcp-tool-auto-sync FR-11: MCP 서버별 도구 재동기화 (admin 전용)
  TOOL_CATALOG_SYNC: '/api/v1/tool-catalog/sync',

  // Middleware Catalog (builtin-middleware)
  MIDDLEWARE_CATALOG: '/api/v1/middleware-catalog',
  MIDDLEWARE_CATALOG_DETAIL: (middlewareType: string) =>
    `/api/v1/middleware-catalog/${middlewareType}`,
  TOOLS: '/api/tools',
  TOOL_TOGGLE: (toolId: string) => `/api/tools/${toolId}/toggle`,

  // Admin Tools (도구 관리)
  ADMIN_TOOLS: '/api/admin/tools',
  ADMIN_TOOL_DETAIL: (toolId: string) => `/api/admin/tools/${toolId}`,

  // Auth
  AUTH_REGISTER: '/api/v1/auth/register',
  AUTH_LOGIN: '/api/v1/auth/login',
  AUTH_REFRESH: '/api/v1/auth/refresh',
  AUTH_LOGOUT: '/api/v1/auth/logout',
  AUTH_ME: '/api/v1/auth/me',

  // Agent Subscription (legacy — used by agentSubscriptionService)
  AGENT_MY: '/api/v1/agents/my',
  AGENT_SUBSCRIBE: (agentId: string) => `/api/v1/agents/${agentId}/subscribe`,
  AGENT_FORK: (agentId: string) => `/api/v1/agents/${agentId}/fork`,
  AGENT_FORK_STATS: (agentId: string) => `/api/v1/agents/${agentId}/forks`,

  // sidebar-agent-folders §4.1 — 사이드바 즐겨찾기·폴더
  AGENT_SIDEBAR: '/api/v1/agents/my/sidebar',
  AGENT_FAVORITE: (agentId: string) => `/api/v1/agents/${agentId}/favorite`,
  AGENT_FOLDERS: (agentId: string) => `/api/v1/agents/${agentId}/folders`,
  AGENT_FOLDER_LIST: '/api/v1/agent-folders',
  AGENT_FOLDER: (folderId: string) => `/api/v1/agent-folders/${folderId}`,

  // Agent Store
  AGENT_STORE_LIST: '/api/v1/agents',
  AGENT_STORE_DETAIL: (agentId: string) => `/api/v1/agents/${agentId}`,
  AGENT_STORE_SUBSCRIBE: (agentId: string) => `/api/v1/agents/${agentId}/subscribe`,
  AGENT_STORE_FORK: (agentId: string) => `/api/v1/agents/${agentId}/fork`,
  AGENT_STORE_MY: '/api/v1/agents/my',
  AGENT_STORE_FORK_STATS: (agentId: string) => `/api/v1/agents/${agentId}/forks`,

  // RAG Tools (Custom RAG Config)
  RAG_TOOL_COLLECTIONS: '/api/v1/rag-tools/collections',
  RAG_TOOL_METADATA_KEYS: '/api/v1/rag-tools/metadata-keys',

  // Knowledge Bases (kb-rag-filter / kb-management-ui)
  KNOWLEDGE_BASES: '/api/v1/knowledge-bases',
  // agent-kb-quick-setup: 원스톱 생성 + 기본 임베딩 모델 설정
  KNOWLEDGE_BASE_QUICK: '/api/v1/knowledge-bases/quick',
  KB_DEFAULTS: '/api/v1/kb-defaults',
  ADMIN_KB_DEFAULTS: '/api/v1/admin/kb-defaults',
  KNOWLEDGE_BASE_DETAIL: (kbId: string) => `/api/v1/knowledge-bases/${kbId}`,
  KNOWLEDGE_BASE_DOCUMENTS: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents`,
  // kb-document-management: 문서 단건 삭제
  KNOWLEDGE_BASE_DOCUMENT_DETAIL: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}`,
  // kb-custom-chunking D7: 청킹 설정 전체 교체
  KNOWLEDGE_BASE_CHUNKING: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/chunking`,
  // kb-scope-publish-sync §4.2: KB 공개 범위 변경
  KNOWLEDGE_BASE_SCOPE: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/scope`,
  // KB 저장 내용 조회 (kb-content-browser)
  KNOWLEDGE_BASE_DOCUMENT_SUMMARY: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/summary`,
  KNOWLEDGE_BASE_SECTION_SUMMARIES: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/section-summaries`,
  KNOWLEDGE_BASE_DOCUMENT_CHUNKS: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/chunks`,
  /** source-passage-viewer §4 — 원문 뷰어 원본(pdf/docx). 서버 킬스위치 off 면 404 */
  SOURCE_VIEWER_ORIGINAL: (kbId: string, docId: string) =>
    `/api/v1/source-viewer/kb/${kbId}/documents/${docId}/original`,
  KNOWLEDGE_BASE_SECTION_SUMMARY_STATUS: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/section-summary`,
  KNOWLEDGE_BASE_SECTION_SUMMARY_RETRY: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/section-summary/retry`,
  // KB 리트리버 테스트 (kb-retrieval-test)
  KNOWLEDGE_BASE_SEARCH: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/search`,
  KNOWLEDGE_BASE_SEARCH_HISTORY: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/search-history`,
  // 문서 개정 (document-revision Design §4.1)
  KNOWLEDGE_BASE_REVISION_CHECK: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/revision-check`,
  KNOWLEDGE_BASE_DOCUMENT_VERSIONS: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/versions`,
  KNOWLEDGE_BASE_REVISION_ROLLBACK: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/revision-rollback`,
  KNOWLEDGE_BASE_REVISION_LINK: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/revision-link`,
  KNOWLEDGE_BASE_REVISION_META: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/revision-meta`,
  KNOWLEDGE_BASE_REVISION_SYNC: (kbId: string, docId: string) =>
    `/api/v1/knowledge-bases/${kbId}/documents/${docId}/revision-sync`,
  KNOWLEDGE_BASE_REVISION_MODE: (kbId: string) =>
    `/api/v1/knowledge-bases/${kbId}/revision-mode`,

  // LLM Models
  LLM_MODELS: '/api/v1/llm-models',
  LLM_MODEL_DETAIL: (id: string) => `/api/v1/llm-models/${id}`,
  LLM_MODEL_PRICING: (id: string) => `/api/v1/llm-models/${id}/pricing`,

  // Admin — Multimodal extraction (multimodal-extractor Design §4.1)
  ADMIN_MULTIMODAL_SETTINGS: '/api/v1/admin/multimodal/settings',
  // Admin — 근거 판정 모델 (answer-citation-verification Design §4.1)
  ADMIN_GROUNDING_JUDGE_SETTINGS: '/api/v1/admin/grounding-judge/settings',
  ADMIN_MULTIMODAL_TEST: '/api/v1/admin/multimodal/test',
  PREVIEW_MULTIMODAL: '/api/v1/preview/multimodal',
  // graph-rag-foundation (Design §4.1) — 모듈 미등록이면 전부 404
  GRAPH_RAG_CAPABILITIES: '/api/v1/graph-rag/capabilities',
  ADMIN_GRAPH_RAG_SETTINGS: '/api/v1/admin/graph-rag/settings',
  ADMIN_GRAPH_RAG_STAGE: '/api/v1/admin/graph-rag/stage',
  ADMIN_GRAPH_RAG_HEALTH: '/api/v1/admin/graph-rag/health',
  ADMIN_GRAPH_RAG_KB_DOCUMENTS: (kbId: string) =>
    `/api/v1/admin/graph-rag/kbs/${kbId}/documents`,
  ADMIN_GRAPH_RAG_EXTRACT: (documentId: string) =>
    `/api/v1/admin/graph-rag/documents/${documentId}/extract`,
  ADMIN_GRAPH_RAG_REVIEW: '/api/v1/admin/graph-rag/review',
  ADMIN_GRAPH_RAG_REVIEW_APPROVE: (id: string) =>
    `/api/v1/admin/graph-rag/review/${id}/approve`,
  ADMIN_GRAPH_RAG_REVIEW_REJECT: (id: string) =>
    `/api/v1/admin/graph-rag/review/${id}/reject`,
  ADMIN_GRAPH_RAG_TOPICS: '/api/v1/admin/graph-rag/topics',
  ADMIN_GRAPH_RAG_TOPIC: (id: string) => `/api/v1/admin/graph-rag/topics/${id}`,
  ADMIN_GRAPH_RAG_ENTITIES: '/api/v1/admin/graph-rag/entities',
  ADMIN_GRAPH_RAG_ENTITY: (id: string) => `/api/v1/admin/graph-rag/entities/${id}`,
  ADMIN_GRAPH_RAG_SEARCH_TEST: '/api/v1/admin/graph-rag/search-test',
  ADMIN_GRAPH_RAG_INTEGRITY: '/api/v1/admin/graph-rag/integrity',
  // golden-sample-blueprint (Design §4.1)
  ADMIN_BLUEPRINTS: '/api/v1/admin/blueprints',
  ADMIN_BLUEPRINTS_EXTRACT: '/api/v1/admin/blueprints/extract',
  ADMIN_BLUEPRINTS_FONTS: '/api/v1/admin/blueprints/fonts',
  ADMIN_BLUEPRINT_DETAIL: (id: string) => `/api/v1/admin/blueprints/${id}`,
  ADMIN_BLUEPRINT_ASSET: (id: string, assetId: string) =>
    `/api/v1/admin/blueprints/${id}/assets/${assetId}`,
  BLUEPRINT_OPTIONS: '/api/v1/blueprints/options',

  // Admin — Chunking Profiles (chunking-profile-admin-ui)
  ADMIN_CHUNKING_PROFILES: '/api/v1/admin/chunking/profiles',
  ADMIN_CHUNKING_PROFILE_DETAIL: (id: string) =>
    `/api/v1/admin/chunking/profiles/${id}`,
  ADMIN_CHUNKING_PROFILE_DEFAULT: (id: string) =>
    `/api/v1/admin/chunking/profiles/${id}/default`,
  // 일반 사용자 조회 (kb-profile-selector)
  CHUNKING_PROFILES: '/api/v1/chunking/profiles',

  // Admin — User approval
  ADMIN_USERS_PENDING: '/api/v1/admin/users/pending',
  ADMIN_USER_APPROVE: (userId: number) => `/api/v1/admin/users/${userId}/approve`,
  ADMIN_USER_REJECT: (userId: number) => `/api/v1/admin/users/${userId}/reject`,

  // Admin — User management (admin-user-registration)
  ADMIN_USERS_LIST: '/api/v1/admin/users',   // GET (?status=&q=&limit=&offset=)
  ADMIN_USERS_CREATE: '/api/v1/admin/users', // POST
  // mcp-identity-header: 사내 메일함 UPN 설정·해제
  ADMIN_USER_MAILBOX: (userId: number) => `/api/v1/admin/users/${userId}/mailbox`, // PATCH

  // Admin — RAGAS Evaluation
  ADMIN_RAGAS_DASHBOARD: '/api/v1/admin/ragas/dashboard',
  ADMIN_RAGAS_RUNS: '/api/v1/admin/ragas/runs',
  ADMIN_RAGAS_RUN_DETAIL: (runId: string) => `/api/v1/admin/ragas/runs/${runId}`,
  ADMIN_RAGAS_TESTSETS: '/api/v1/admin/ragas/testsets',

  // Admin — Department
  ADMIN_DEPARTMENTS: '/api/v1/departments',
  ADMIN_DEPARTMENT_DETAIL: (deptId: string) => `/api/v1/departments/${deptId}`,
  ADMIN_USER_DEPT_ASSIGN: (userId: number) => `/api/v1/users/${userId}/departments`,
  ADMIN_USER_DEPT_REMOVE: (userId: number, deptId: string) =>
    `/api/v1/users/${userId}/departments/${deptId}`,

  // Admin — Tool Access (tool-access-control §4.1, admin 전용 GET/PUT 전체 교체)
  ADMIN_TOOL_ACCESS_DEFAULT: '/api/v1/admin/tool-access/default',
  ADMIN_TOOL_ACCESS_DEPARTMENT: (deptId: string) =>
    `/api/v1/admin/tool-access/departments/${deptId}`,
  ADMIN_TOOL_ACCESS_USER: (userId: number) => `/api/v1/admin/tool-access/users/${userId}`,

  // Admin — Firewall (firewall-admin-console §4.1, admin 전용. 백엔드에서 꺼져 있으면 전 경로 404)
  ADMIN_FIREWALL_STATUS: '/api/v1/admin/firewall/status',
  ADMIN_FIREWALL_BLOCKS: '/api/v1/admin/firewall/blocks',
  ADMIN_FIREWALL_BLOCK_DETAIL: (ip: string) =>
    `/api/v1/admin/firewall/blocks/${encodeURIComponent(ip)}`,
  ADMIN_FIREWALL_ALERTS: '/api/v1/admin/firewall/alerts',
  ADMIN_FIREWALL_EVENTS: '/api/v1/admin/firewall/events',
  ADMIN_FIREWALL_AUDIT: '/api/v1/admin/firewall/audit',
  /** firewall-agent: 보안 에이전트 자동 점검 상태·토글 */
  ADMIN_FIREWALL_AUTOMATION: '/api/v1/admin/firewall/automation',

  // Admin — MCP Server Registry
  MCP_SERVERS: '/api/v1/mcp-registry',
  MCP_SERVER_DETAIL: (id: string) => `/api/v1/mcp-registry/${id}`,
  MCP_SERVER_TEST: (id: string) => `/api/v1/mcp-registry/${id}/test`,

  // Admin — Skill Builder
  SKILLS: '/api/v1/skills',
  SKILLS_LIST: '/api/v1/skills/list',
  SKILLS_MY: '/api/v1/skills/my',
  SKILL_DETAIL: (id: string) => `/api/v1/skills/${id}`,
  SKILL_FORK: (id: string) => `/api/v1/skills/${id}/fork`,

  // document-theme Design §4.1: 문서 테마 라이브러리 (로그인 사용자)
  DOCUMENT_THEMES: '/api/v1/document-themes',
  DOCUMENT_THEME_DETAIL: (id: string) => `/api/v1/document-themes/${id}`,
  DOCUMENT_THEME_PREVIEW: '/api/v1/document-themes/preview',

  // Admin — Agent Run Observability (M5 dashboard)
  ADMIN_AGENT_RUN_DETAIL: (runId: string) => `/api/v1/agents/runs/${runId}`,
  ADMIN_AGENT_RUNS: '/api/v1/admin/runs',
  ADMIN_USAGE_BY_USER: '/api/v1/admin/usage/users',
  ADMIN_USAGE_BY_LLM: '/api/v1/admin/usage/llm-models',
  ADMIN_USAGE_BY_NODE: '/api/v1/admin/usage/by-node',
  ADMIN_USAGE_SUMMARY: '/api/v1/admin/usage/summary',
  ADMIN_USAGE_TIMESERIES: '/api/v1/admin/usage/timeseries',

  // Admin — 운영 대시보드 (admin-dashboard)
  ADMIN_DASHBOARD_STATS: '/api/v1/admin/dashboard/stats',
  ADMIN_DASHBOARD_KB_BREAKDOWN: '/api/v1/admin/dashboard/kb-breakdown',
  ADMIN_DASHBOARD_RECENT_DOCUMENTS: '/api/v1/admin/dashboard/recent-documents',
  ADMIN_DASHBOARD_HEALTH: '/api/v1/admin/dashboard/health',

  // User — My Usage
  USAGE_ME: '/api/v1/usage/me',
  USAGE_ME_RUNS: '/api/v1/usage/me/runs',
  USAGE_ME_TIMESERIES: '/api/v1/usage/me/timeseries',

  // Agent Builder (CRUD)
  AGENT_BUILDER_CREATE: '/api/v1/agents',
  AGENT_BUILDER_DETAIL: (agentId: string) => `/api/v1/agents/${agentId}`,
  AGENT_BUILDER_UPDATE: (agentId: string) => `/api/v1/agents/${agentId}`,
  AGENT_BUILDER_DELETE: (agentId: string) => `/api/v1/agents/${agentId}`,
  // sub-agent-reference-integrity §4.2: 이 에이전트를 하위로 쓰는 에이전트
  AGENT_USAGES: (agentId: string) => `/api/v1/agents/${agentId}/usages`,
  AGENT_AVAILABLE_SUB_AGENTS: '/api/v1/agents/available-sub-agents',
  // fix-agent-composer: 자연어 → 에이전트 초안 조합 (무저장)
  AGENT_COMPOSE: '/api/v1/agents/compose',

  // agent-create-wizard: 의도→도구→프롬프트 파이프라인 (정지 지점 포함)
  // ⚠️ 서버에서 AGENT_PIPELINE_ENABLED 가 꺼져 있으면 404 다 (킬스위치).
  AGENT_PIPELINE: '/api/v1/agents/pipeline',
  AGENT_PIPELINE_STREAM: '/api/v1/agents/pipeline/stream',
  // 프롬프트 세션 — 사람 편집본 버전 저장 / 에이전트 바인딩
  PROMPT_SESSION_VERSIONS: (sessionId: string) =>
    `/api/v1/prompt-composer/sessions/${sessionId}/versions`,
  PROMPT_SESSION_BIND: (sessionId: string) =>
    `/api/v1/prompt-composer/sessions/${sessionId}`,

  // Document Generator (builder-doc-type-guard §4.1): 문서 유형 초안 (무저장)
  DOCUMENT_GENERATOR_OUTLINE_DRAFT: '/api/v1/document-generator/outline-draft',

  // Document Extractor (document-template-extractor)
  DOCUMENT_EXTRACTOR_EXTRACT: '/api/v1/document-extractor/extract',
  DOCUMENT_EXTRACTOR_REFINE: '/api/v1/document-extractor/refine',
  DOCUMENT_EXTRACTOR_FILE: (fileId: string) =>
    `/api/v1/document-extractor/files/${fileId}`,
  // excel-preview Design §4.1: 산출 .xlsx 프리뷰
  DOCUMENT_EXTRACTOR_FILE_PREVIEW: (fileId: string) =>
    `/api/v1/document-extractor/files/${fileId}/preview`,

  // extractor-template-preview: 빌더 수정 화면용 저장 양식 조회
  AGENT_DOCUMENT_TEMPLATE: (agentId: string) =>
    `/api/v1/agents/${agentId}/document-template`,

  // Agent-Skill Attach (skill-agent-integration Phase A)
  AGENT_SKILLS: (agentId: string) => `/api/v1/agents/${agentId}/skills`,
  AGENT_SKILL_DETACH: (agentId: string, skillId: string) =>
    `/api/v1/agents/${agentId}/skills/${skillId}`,

  // Agent Schedule (agent-schedule)
  AGENT_SCHEDULES: (agentId: string) => `/api/v1/agents/${agentId}/schedules`,
  AGENT_SCHEDULE_DETAIL: (agentId: string, scheduleId: string) =>
    `/api/v1/agents/${agentId}/schedules/${scheduleId}`,
  AGENT_SCHEDULE_ENABLED: (agentId: string, scheduleId: string) =>
    `/api/v1/agents/${agentId}/schedules/${scheduleId}/enabled`,
  AGENT_SCHEDULE_RUNS: (agentId: string, scheduleId: string) =>
    `/api/v1/agents/${agentId}/schedules/${scheduleId}/runs`,

  // Background Jobs (background-jobs)
  AGENT_JOBS: (agentId: string) => `/api/v1/agents/${agentId}/jobs`,
  JOBS: '/api/v1/jobs',
  JOBS_UNSEEN_COUNT: '/api/v1/jobs/unseen-count',
  JOBS_SEEN_ALL: '/api/v1/jobs/seen-all',
  /** 완료된 작업 일괄 정리 (jobs-page-revamp FR-05) */
  JOBS_CLEANUP: '/api/v1/jobs/cleanup',
  JOB_DETAIL: (jobId: string) => `/api/v1/jobs/${jobId}`,

  // Approval Gate (approval-gate Design §4.1)
  APPROVALS: '/api/v1/approvals',
  APPROVAL_DETAIL: (approvalId: string) => `/api/v1/approvals/${approvalId}`,
  APPROVAL_APPROVE: (approvalId: string) =>
    `/api/v1/approvals/${approvalId}/approve`,
  APPROVAL_REJECT: (approvalId: string) =>
    `/api/v1/approvals/${approvalId}/reject`,
  APPROVAL_SEEN: (approvalId: string) => `/api/v1/approvals/${approvalId}/seen`,
  /** 에이전트별 승인 게이트 설정 (approval-gate Check G3) */
  AGENT_APPROVAL_GATE: (agentId: string) =>
    `/api/v1/agents/${agentId}/approval-gate`,
  JOB_SEEN: (jobId: string) => `/api/v1/jobs/${jobId}/seen`,
  /** 내 스케줄 정의 전체 (jobs-page-revamp FR-15) — 관리는 AGENT_SCHEDULE_* 사용 */
  MY_SCHEDULES: '/api/v1/schedules',

  // Agent Webhook (agent-webhook) — 관리(JWT) + 공개 inbound 경로
  AGENT_WEBHOOK: (agentId: string) => `/api/v1/agents/${agentId}/webhook`,
  AGENT_WEBHOOK_ROTATE: (agentId: string) =>
    `/api/v1/agents/${agentId}/webhook/rotate`,
  AGENT_WEBHOOK_DELIVERIES: (agentId: string) =>
    `/api/v1/agents/${agentId}/webhook/deliveries`,
  /** 공개 inbound 경로 — API_BASE_URL과 조합해 외부 시스템에 전달할 URL 표시용 */
  WEBHOOK_INBOUND: (agentId: string) => `/api/v1/webhooks/agents/${agentId}`,
  /** firewall-agent: 알림(Alertmanager 웹훅) 수신 설정 — 소유자 전용 */
  AGENT_ALERT_RECEIVER: (agentId: string) => `/api/v1/agents/${agentId}/alert-receiver`,
  AGENT_ALERT_RECEIVER_TOKEN: (agentId: string) =>
    `/api/v1/agents/${agentId}/alert-receiver/token`,
  AGENT_ALERT_RECEIVER_RECEIPTS: (agentId: string) =>
    `/api/v1/agents/${agentId}/alert-receiver/receipts`,

  // Embedding Models
  EMBEDDING_MODELS: '/api/v1/embedding-models',

  // Collections (COLLECTION-MGMT)
  COLLECTIONS: '/api/v1/collections',
  COLLECTION_DETAIL: (name: string) => `/api/v1/collections/${name}`,
  COLLECTION_RENAME: (name: string) => `/api/v1/collections/${name}`,
  COLLECTION_DELETE: (name: string) => `/api/v1/collections/${name}`,
  COLLECTION_PERMISSION: (name: string) => `/api/v1/collections/${name}/permission`,
  COLLECTION_DOCUMENTS: (name: string) =>
    `/api/v1/collections/${name}/documents`,
  COLLECTION_DOCUMENT_CHUNKS: (name: string, documentId: string) =>
    `/api/v1/collections/${name}/documents/${documentId}/chunks`,
  COLLECTION_SEARCH: (name: string) =>
    `/api/v1/collections/${name}/search`,
  COLLECTION_SEARCH_HISTORY: (name: string) =>
    `/api/v1/collections/${name}/search-history`,
  COLLECTION_DOCUMENT_DELETE: (name: string, documentId: string) =>
    `/api/v1/collections/${name}/documents/${documentId}`,
  COLLECTION_DOCUMENTS_BATCH_DELETE: (name: string) =>
    `/api/v1/collections/${name}/documents`,
  COLLECTION_ACTIVITY_LOG: '/api/v1/collections/activity-log',
  COLLECTION_ACTIVITY_LOG_BY_NAME: (name: string) =>
    `/api/v1/collections/${name}/activity-log`,

  // ── Wiki (LLM-WIKI-001) ─────────────────────────────────
  WIKI_DISTILL: '/api/v1/wiki/distill',
  WIKI_LIST: '/api/v1/wiki',
  WIKI_DETAIL: (id: string) => `/api/v1/wiki/${id}`,
  WIKI_APPROVE: (id: string) => `/api/v1/wiki/${id}/approve`,
  WIKI_REJECT: (id: string) => `/api/v1/wiki/${id}/reject`,
  WIKI_DEPRECATE: (id: string) => `/api/v1/wiki/${id}/deprecate`,
  WIKI_RESTORE: (id: string) => `/api/v1/wiki/${id}/restore`,
  WIKI_UPDATE: (id: string) => `/api/v1/wiki/${id}`,
  // wiki-user-facing: 소유자 직접 작성 + 지식 트리
  WIKI_CREATE: '/api/v1/wiki',
  WIKI_TREE: '/api/v1/wiki/tree',

  // ── Memory (agent-memory) ───────────────────────────────
  MEMORIES: '/api/v1/memories',
  MEMORY_DETAIL: (id: number) => `/api/v1/memories/${id}`,
  // agent-memory-extraction: 추출 후보 승인 게이트
  MEMORY_APPROVE: (id: number) => `/api/v1/memories/${id}/approve`,
  MEMORY_REJECT: (id: number) => `/api/v1/memories/${id}/reject`,
  // agent-memory-org-scope: 부서 공유 메모리 + 승격
  MEMORY_ORG: '/api/v1/memories/org',
  MEMORY_PROMOTE: (id: number) => `/api/v1/memories/${id}/promote`,

  // ── Eval Gate (agent-eval-gate) ─────────────────────────
  MESSAGE_FEEDBACK: (messageId: number) =>
    `/api/v1/conversations/messages/${messageId}/feedback`,
  ADMIN_EVAL_AGENTS: '/api/v1/admin/eval/agents',
  ADMIN_EVAL_RECENT_NEGATIVE: '/api/v1/admin/eval/recent-negative',
  ADMIN_EVAL_NEGATIVE_DRILLDOWN: (messageId: number) =>
    `/api/v1/admin/eval/negative/${messageId}/drilldown`,

  // ── Market Analysis (stock-analysis-agents §5.1) ───────
  // 백엔드 MARKET_ANALYSIS_ENABLED=false 면 전 경로 404 (메뉴는 /access 로 판단)
  MARKET_ANALYSIS_ACCESS: '/api/v1/market-analysis/access',
  MARKET_ANALYSIS_DASHBOARD: '/api/v1/market-analysis/dashboard',
  MARKET_ANALYSIS_INDEX_CHART: '/api/v1/market-analysis/index-chart',
  MARKET_ANALYSIS_POSITIONS: '/api/v1/market-analysis/positions',
  MARKET_ANALYSIS_POSITION: (id: number) => `/api/v1/market-analysis/positions/${id}`,
  MARKET_ANALYSIS_DECISIONS: '/api/v1/market-analysis/decisions',
  MARKET_ANALYSIS_GATE_STATS: '/api/v1/market-analysis/decisions/gate-stats',
  // ma-outcome-tracking §4 — 매수 판단 사후 성과 집계 · 수동 갱신
  MARKET_ANALYSIS_OUTCOME_STATS: '/api/v1/market-analysis/decisions/outcome-stats',
  MARKET_ANALYSIS_OUTCOME_RUN_NOW: '/api/v1/market-analysis/outcomes/run-now',
  MARKET_ANALYSIS_REPORTS: '/api/v1/market-analysis/reports',
  MARKET_ANALYSIS_REPORT: (id: number) => `/api/v1/market-analysis/reports/${id}`,
  MARKET_ANALYSIS_INSIGHTS: '/api/v1/market-analysis/insights',
  MARKET_ANALYSIS_PRINCIPLE: (id: number) => `/api/v1/market-analysis/principles/${id}`,
  MARKET_ANALYSIS_ROUNDS: '/api/v1/market-analysis/rounds',
  MARKET_ANALYSIS_ROUND: (id: number) => `/api/v1/market-analysis/rounds/${id}`,
  MARKET_ANALYSIS_RUN_NOW: '/api/v1/market-analysis/rounds/run-now',
  MARKET_ANALYSIS_SETTINGS: '/api/v1/market-analysis/settings',
  MARKET_ANALYSIS_SETTINGS_ENABLED: '/api/v1/market-analysis/settings/enabled',
  MARKET_ANALYSIS_ROLE_AGENTS: '/api/v1/market-analysis/role-agents',
  MARKET_ANALYSIS_BOOTSTRAP: '/api/v1/market-analysis/bootstrap-agents',
  // ma-judgement-criteria §4.2 — 역할 에이전트 지침을 기본값으로
  MARKET_ANALYSIS_RESET_PROMPT: (role: string) =>
    `/api/v1/market-analysis/role-agents/${encodeURIComponent(role)}/reset-prompt`,
} as const;
