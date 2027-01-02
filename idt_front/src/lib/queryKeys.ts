/**
 * TanStack Query 키 팩토리
 *
 * 모든 queryKey는 이 파일에서 중앙 관리합니다.
 * 계층적 구조로 정의하여 특정 도메인 전체 무효화가 가능합니다.
 *
 * 사용 예시:
 *   useQuery({ queryKey: queryKeys.chat.sessions() })
 *   queryClient.invalidateQueries({ queryKey: queryKeys.documents.all })
 */

export const queryKeys = {
  // ── Chat ───────────────────────────────────────────────
  chat: {
    /** 채팅 도메인 전체 키 — invalidateQueries 용 */
    all: ['chat'] as const,
    /** 세션 목록 */
    sessions: () => [...queryKeys.chat.all, 'sessions'] as const,
    /** 특정 세션 상세 */
    session: (sessionId: string) =>
      [...queryKeys.chat.sessions(), sessionId] as const,
    /** CHAT-HIST-001: 사용자별 대화 세션 목록 */
    history: (userId: string) =>
      [...queryKeys.chat.all, 'history', userId] as const,
    /** CHAT-HIST-001: 세션별 메시지 */
    sessionMessages: (sessionId: string, userId: string) =>
      [...queryKeys.chat.all, 'sessionMessages', sessionId, userId] as const,
    /** 에이전트별 세션 목록 */
    agentHistory: (agentId: string, userId: string) =>
      [...queryKeys.chat.all, 'agentHistory', agentId, userId] as const,
    /** 에이전트별 세션 메시지 */
    agentSessionMessages: (agentId: string, sessionId: string, userId: string) =>
      [...queryKeys.chat.all, 'agentSessionMessages', agentId, sessionId, userId] as const,
  },

  // ── Documents ──────────────────────────────────────────
  documents: {
    /** 문서 도메인 전체 키 */
    all: ['documents'] as const,
    /** 문서 목록 */
    list: () => [...queryKeys.documents.all, 'list'] as const,
    /** 특정 문서 상세 */
    detail: (docId: string) =>
      [...queryKeys.documents.list(), docId] as const,
    /** 특정 문서의 청킹 결과 */
    chunks: (docId: string) =>
      [...queryKeys.documents.all, 'chunks', docId] as const,
    /** 벡터 검색 결과 */
    vectorSearch: (query: string, topK: number) =>
      [...queryKeys.documents.all, 'vectorSearch', query, topK] as const,
  },

  // ── Agent ──────────────────────────────────────────────
  agent: {
    /** Agent 도메인 전체 키 */
    all: ['agent'] as const,
    /** 특정 Agent 실행 상태 */
    run: (runId: string) =>
      [...queryKeys.agent.all, 'run', runId] as const,
    /** 내 에이전트 통합 목록 */
    my: (params?: import('@/types/agent').MyAgentsParams) =>
      [...queryKeys.agent.all, 'my', params] as const,
    /**
     * sidebar-agent-folders §10: 사이드바 라이브러리. 'my' 아래에 두지 않아 agent.my() 와 겹치지 않고,
     * 기존 agent.all 무효화(구독·해지·수정)가 사이드바도 갱신한다.
     */
    library: () => [...queryKeys.agent.all, 'library'] as const,
  },

  // ── Auth ───────────────────────────────────────────────
  auth: {
    /** 인증 도메인 전체 키 */
    all: ['auth'] as const,
    /** 현재 사용자 정보 */
    me: () => [...queryKeys.auth.all, 'me'] as const,
    /** 앱 초기 토큰 복원 */
    init: () => [...queryKeys.auth.all, 'init'] as const,
  },

  // ── Tool Catalog ───────────────────────────────────────
  toolCatalog: {
    all: ['toolCatalog'] as const,
    list: () => [...queryKeys.toolCatalog.all, 'list'] as const,
  },

  // ── Middleware Catalog (builtin-middleware) ────────────
  middlewareCatalog: {
    all: ['middlewareCatalog'] as const,
    list: () => [...queryKeys.middlewareCatalog.all, 'list'] as const,
  },

  // ── LLM Models ─────────────────────────────────────────
  llmModels: {
    all: ['llmModels'] as const,
    list: (includeInactive?: boolean) =>
      [...queryKeys.llmModels.all, 'list', { includeInactive }] as const,
    detail: (id: string) => [...queryKeys.llmModels.all, 'detail', id] as const,
  },

  // ── Multimodal extraction (admin) ─────────────────────
  // ── Graph RAG (graph-rag-foundation, admin) ───────────
  groundingJudge: {
    all: ['groundingJudge'] as const,
    settings: () => [...queryKeys.groundingJudge.all, 'settings'] as const,
  },
  graphRag: {
    all: ['graphRag'] as const,
    capabilities: () => [...queryKeys.graphRag.all, 'capabilities'] as const,
    settings: () => [...queryKeys.graphRag.all, 'settings'] as const,
    health: () => [...queryKeys.graphRag.all, 'health'] as const,
    kbDocuments: (kbId: string) =>
      [...queryKeys.graphRag.all, 'kbDocuments', kbId] as const,
    review: (status: string) => [...queryKeys.graphRag.all, 'review', status] as const,
    topics: (includeRetired: boolean) =>
      [...queryKeys.graphRag.all, 'topics', includeRetired] as const,
    entities: (params: Record<string, unknown>) =>
      [...queryKeys.graphRag.all, 'entities', params] as const,
    entity: (id: string) => [...queryKeys.graphRag.all, 'entity', id] as const,
  },

  multimodal: {
    all: ['multimodal'] as const,
    settings: () => [...queryKeys.multimodal.all, 'settings'] as const,
  },

  // ── Blueprints (golden-sample-blueprint) ──────────────
  blueprints: {
    all: ['blueprints'] as const,
    list: (includeInactive: boolean) =>
      [...queryKeys.blueprints.all, 'list', { includeInactive }] as const,
    detail: (id: string) => [...queryKeys.blueprints.all, 'detail', id] as const,
    fonts: () => [...queryKeys.blueprints.all, 'fonts'] as const,
    options: () => [...queryKeys.blueprints.all, 'options'] as const,
  },

  // ── Chunking Profiles ──────────────────────────────────
  chunkingProfiles: {
    all: ['chunkingProfiles'] as const,
    list: () => [...queryKeys.chunkingProfiles.all, 'list'] as const,
    active: () => [...queryKeys.chunkingProfiles.all, 'active'] as const,
  },

  // ── RAG Tools ──────────────────────────────────────────
  ragTools: {
    all: ['ragTools'] as const,
    collections: () => [...queryKeys.ragTools.all, 'collections'] as const,
    metadataKeys: (collectionName?: string) =>
      [...queryKeys.ragTools.all, 'metadataKeys', collectionName] as const,
  },

  // ── Knowledge Bases (kb-rag-filter / kb-management-ui) ─
  knowledgeBases: {
    all: ['knowledgeBases'] as const,
    list: () => [...queryKeys.knowledgeBases.all, 'list'] as const,
    detail: (kbId: string) =>
      [...queryKeys.knowledgeBases.all, 'detail', kbId] as const,
    documents: (kbId: string, params?: { offset?: number; limit?: number }) =>
      [...queryKeys.knowledgeBases.all, 'documents', kbId, params] as const,
    // KB 저장 내용 조회 (kb-content-browser)
    documentSummary: (kbId: string, docId: string, source: string) =>
      [...queryKeys.knowledgeBases.all, 'documentSummary', kbId, docId, source] as const,
    sectionSummaries: (kbId: string, docId: string, source: string) =>
      [...queryKeys.knowledgeBases.all, 'sectionSummaries', kbId, docId, source] as const,
    chunks: (kbId: string, docId: string, params?: unknown) =>
      [...queryKeys.knowledgeBases.all, 'chunks', kbId, docId, params] as const,
    sectionSummaryStatus: (kbId: string, docId: string) =>
      [...queryKeys.knowledgeBases.all, 'sectionSummaryStatus', kbId, docId] as const,
    // KB 리트리버 테스트 (kb-retrieval-test)
    searchHistory: (kbId: string, params?: { limit?: number; offset?: number }) =>
      [...queryKeys.knowledgeBases.all, 'searchHistory', kbId, params] as const,
    // 문서 개정 이력 (document-revision §4.2 #4)
    versions: (kbId: string, docId: string) =>
      [...queryKeys.knowledgeBases.all, 'versions', kbId, docId] as const,
  },

  // ── KB 기본값 (agent-kb-quick-setup) ───────────────────
  kbDefaults: {
    all: ['kbDefaults'] as const,
    user: () => [...queryKeys.kbDefaults.all, 'user'] as const,
    admin: () => [...queryKeys.kbDefaults.all, 'admin'] as const,
  },

  // ── Embedding Models ────────────────────────────────────
  embeddingModels: {
    all: ['embeddingModels'] as const,
    list: () => [...queryKeys.embeddingModels.all, 'list'] as const,
  },

  // ── Collections ────────────────────────────────────────
  collections: {
    all: ['collections'] as const,
    list: () => [...queryKeys.collections.all, 'list'] as const,
    detail: (name: string) =>
      [...queryKeys.collections.all, 'detail', name] as const,
    activityLog: (filters?: import('@/types/collection').ActivityLogFilters) =>
      [...queryKeys.collections.all, 'activityLog', filters] as const,
    collectionActivityLog: (name: string) =>
      [...queryKeys.collections.all, 'collectionActivityLog', name] as const,
    documents: (name: string, params?: import('@/types/collection').CollectionDocumentsParams) =>
      [...queryKeys.collections.all, 'documents', name, params] as const,
    chunks: (name: string, documentId: string, params?: import('@/types/collection').DocumentChunksParams) =>
      [...queryKeys.collections.all, 'chunks', name, documentId, params] as const,
    searchHistory: (name: string, params?: { limit?: number; offset?: number }) =>
      [...queryKeys.collections.all, 'searchHistory', name, params] as const,
  },

  // ── Wiki (LLM-WIKI-001) ─────────────────────────────────
  wiki: {
    all: ['wiki'] as const,
    list: (params?: { agent_id?: string; status?: string }) =>
      [...queryKeys.wiki.all, 'list', params] as const,
    detail: (id: string) => [...queryKeys.wiki.all, 'detail', id] as const,
    tree: (agentId: string) => [...queryKeys.wiki.all, 'tree', agentId] as const,
  },

  // ── Memory (agent-memory) ───────────────────────────────
  memories: {
    all: ['memories'] as const,
    list: (status?: string) =>
      [...queryKeys.memories.all, 'list', status ?? 'active'] as const,
    org: () => [...queryKeys.memories.all, 'org'] as const,
  },

  // ── Eval (agent-eval-gate 피드백 + eval-hub 평가 허브) ──
  eval: {
    all: ['eval'] as const,
    // agent-eval-gate: 답변 피드백
    feedback: (messageId: number) =>
      [...queryKeys.eval.all, 'feedback', messageId] as const,
    agents: () => [...queryKeys.eval.all, 'agents'] as const,
    recentNegative: () => [...queryKeys.eval.all, 'recentNegative'] as const,
    negativeDrilldown: (messageId: number) =>
      [...queryKeys.eval.all, 'negativeDrilldown', messageId] as const,
    // eval-hub: 평가 허브 (테스트셋·실행·메트릭·대시보드)
    testsets: (params?: { limit?: number; offset?: number }) =>
      [...queryKeys.eval.all, 'testsets', params] as const,
    testsetDetail: (testsetId: string) =>
      [...queryKeys.eval.all, 'testsetDetail', testsetId] as const,
    metrics: () => [...queryKeys.eval.all, 'metrics'] as const,
    runs: (params?: { limit?: number; offset?: number }) =>
      [...queryKeys.eval.all, 'runs', params] as const,
    runDetail: (runId: string) =>
      [...queryKeys.eval.all, 'runDetail', runId] as const,
    runResults: (runId: string, params?: { limit?: number; offset?: number }) =>
      [...queryKeys.eval.all, 'runResults', runId, params] as const,
    adminDashboard: () =>
      [...queryKeys.eval.all, 'adminDashboard'] as const,
    // agent-model-benchmark: 모델 스윕
    sweeps: (params?: { limit?: number; offset?: number }) =>
      [...queryKeys.eval.all, 'sweeps', params] as const,
    sweepDetail: (sweepId: string) =>
      [...queryKeys.eval.all, 'sweepDetail', sweepId] as const,
  },

  // ── Agent Builder ──────────────────────────────────────
  agentBuilder: {
    all: ['agentBuilder'] as const,
    list: (params?: { search?: string; page?: number; size?: number }) =>
      [...queryKeys.agentBuilder.all, 'list', params] as const,
    detail: (agentId: string) =>
      [...queryKeys.agentBuilder.all, 'detail', agentId] as const,
    /** 에이전트에 부착된 Skill 목록 */
    skills: (agentId: string) =>
      [...queryKeys.agentBuilder.all, 'skills', agentId] as const,
    /** extractor-template-preview: 문서추출기 저장 양식 (저장 성공 시 all 무효화로 함께 갱신) */
    documentTemplate: (agentId: string) =>
      [...queryKeys.agentBuilder.all, 'documentTemplate', agentId] as const,
  },

  /**
   * 하위 에이전트 사용처 (sub-agent-reference-integrity §5.2).
   * agentBuilder.all 밖에 둔다 — 삭제 성공 뒤 무효화가 방금 지운 에이전트를 다시 조회하지 않게.
   */
  agentUsages: (agentId: string) => ['agentUsages', agentId] as const,

  // ── Agent Schedules (agent-schedule) ───────────────────
  agentSchedules: {
    all: ['agentSchedules'] as const,
    /** 에이전트별 스케줄 목록 */
    list: (agentId: string) =>
      [...queryKeys.agentSchedules.all, 'list', agentId] as const,
    /** 스케줄 실행 이력 */
    runs: (agentId: string, scheduleId: string) =>
      [...queryKeys.agentSchedules.all, 'runs', agentId, scheduleId] as const,
  },

  // ── Approval Gate (approval-gate) ──────────────────────
  approvals: {
    all: ['approvals'] as const,
    list: (params: { statuses?: string[]; page?: number; size?: number }) =>
      [...queryKeys.approvals.all, 'list', params] as const,
    detail: (approvalId: string) =>
      [...queryKeys.approvals.all, 'detail', approvalId] as const,
    gateSettings: (agentId: string) =>
      [...queryKeys.approvals.all, 'gateSettings', agentId] as const,
  },

  // ── Background Jobs (background-jobs) ──────────────────
  backgroundJobs: {
    all: ['backgroundJobs'] as const,
    /** 통합 작업 이력 (작업함) — 필터별로 캐시를 분리한다 */
    list: (params?: {
      status?: string;
      type?: string;
      period?: string;
      limit?: number;
      offset?: number;
    }) => [...queryKeys.backgroundJobs.all, 'list', params] as const,
    /** 단건 조회 */
    detail: (jobId: string) =>
      [...queryKeys.backgroundJobs.all, 'detail', jobId] as const,
    /** 미확인 완료/실패 카운트 (벨 배지) */
    unseenCount: () =>
      [...queryKeys.backgroundJobs.all, 'unseenCount'] as const,
    /** 내 스케줄 정의 (작업함 스케줄 작업 탭, jobs-page-revamp FR-15) */
    mySchedules: () =>
      [...queryKeys.backgroundJobs.all, 'mySchedules'] as const,
  },

  // ── Agent Alert Receiver (firewall-agent) ─────────────
  agentAlertReceiver: {
    all: ['agentAlertReceiver'] as const,
    config: (agentId: string) =>
      [...queryKeys.agentAlertReceiver.all, 'config', agentId] as const,
    receipts: (agentId: string) =>
      [...queryKeys.agentAlertReceiver.all, 'receipts', agentId] as const,
  },

  // ── Agent Webhook (agent-webhook) ──────────────────────
  agentWebhook: {
    all: ['agentWebhook'] as const,
    /** 에이전트별 웹훅 설정 */
    config: (agentId: string) =>
      [...queryKeys.agentWebhook.all, 'config', agentId] as const,
    /** outbound 발송 이력 (M2) */
    deliveries: (agentId: string) =>
      [...queryKeys.agentWebhook.all, 'deliveries', agentId] as const,
  },

  // ── Agent Store ────────────────────────────────────────
  agentStore: {
    all: ['agentStore'] as const,
    list: (params: import('@/types/agentStore').AgentListParams) =>
      [...queryKeys.agentStore.all, 'list', params] as const,
    detail: (agentId: string) =>
      [...queryKeys.agentStore.all, 'detail', agentId] as const,
    my: (params: import('@/types/agentStore').MyAgentListParams) =>
      [...queryKeys.agentStore.all, 'my', params] as const,
    forkStats: (agentId: string) =>
      [...queryKeys.agentStore.all, 'forkStats', agentId] as const,
  },

  // ── Admin ──────────────────────────────────────────────
  admin: {
    /** 관리자 도메인 전체 키 */
    all: ['admin'] as const,
    /** 승인 대기 사용자 목록 */
    pendingUsers: () => [...queryKeys.admin.all, 'pendingUsers'] as const,
    /** 전체 사용자 목록 (admin-user-registration) */
    allUsers: (params?: import('@/types/auth').AdminUserListParams) =>
      [...queryKeys.admin.all, 'allUsers', params] as const,
    /** 부서 목록 */
    departments: () => [...queryKeys.admin.all, 'departments'] as const,
    /** 특정 부서 상세 */
    department: (deptId: string) => [...queryKeys.admin.departments(), deptId] as const,
    /** MCP 서버 목록 */
    mcpServers: () => [...queryKeys.admin.all, 'mcpServers'] as const,
    /** 특정 MCP 서버 상세 */
    mcpServer: (id: string) => [...queryKeys.admin.mcpServers(), id] as const,
    /** tool-access-control: 도구 권한 (기본 세트·부서·사용자) */
    toolAccess: () => [...queryKeys.admin.all, 'toolAccess'] as const,
    toolAccessDefault: () => [...queryKeys.admin.toolAccess(), 'default'] as const,
    toolAccessDepartment: (deptId: string) =>
      [...queryKeys.admin.toolAccess(), 'department', deptId] as const,
    toolAccessUser: (userId: number) =>
      [...queryKeys.admin.toolAccess(), 'user', userId] as const,
    /** firewall-admin-console: 방화벽 관리 (상태·차단 목록) */
    firewall: () => [...queryKeys.admin.all, 'firewall'] as const,
    firewallStatus: () => [...queryKeys.admin.firewall(), 'status'] as const,
    firewallBlocks: () => [...queryKeys.admin.firewall(), 'blocks'] as const,
    firewallAlerts: () => [...queryKeys.admin.firewall(), 'alerts'] as const,
    /** firewall-agent: 자동 점검 */
    firewallAutomation: () => [...queryKeys.admin.firewall(), 'automation'] as const,
    firewallEvents: (params: { range: string; action: string }) =>
      [...queryKeys.admin.firewall(), 'events', params] as const,
    firewallAudit: (params: { range: string; event: string; ip?: string; actor?: string }) =>
      [...queryKeys.admin.firewall(), 'audit', params] as const,
    /** Skill 목록 (scope 별) */
    skills: (params?: import('@/types/skill').ListSkillsRequest) =>
      [...queryKeys.admin.all, 'skills', params] as const,
    /** 특정 Skill 상세 */
    skill: (id: string) => [...queryKeys.admin.all, 'skill', id] as const,
    /** RAGAS 대시보드 통계 */
    ragasDashboard: () => [...queryKeys.admin.all, 'ragasDashboard'] as const,
    /** RAGAS 실행 목록 */
    ragasRuns: (params?: import('@/types/adminRagas').AdminRagasRunsParams) =>
      [...queryKeys.admin.all, 'ragasRuns', params] as const,
    /** RAGAS 실행 상세 */
    ragasRunDetail: (runId: string) =>
      [...queryKeys.admin.all, 'ragasRunDetail', runId] as const,
    /** RAGAS 테스트셋 목록 */
    ragasTestsets: (params?: { limit?: number; offset?: number }) =>
      [...queryKeys.admin.all, 'ragasTestsets', params] as const,
  },

  // ── Agent Run Admin Dashboard (M5) ────────────────────
  agentRunAdmin: {
    /** 도메인 전체 키 */
    all: ['agentRunAdmin'] as const,
    /** 카드 4종 요약 */
    summary: (from?: string, to?: string) =>
      [...queryKeys.agentRunAdmin.all, 'summary', { from, to }] as const,
    /** 일자별 시계열 */
    timeseries: (from?: string, to?: string) =>
      [...queryKeys.agentRunAdmin.all, 'timeseries', { from, to }] as const,
    /** Run 목록 + 필터 */
    runs: (params?: import('@/types/agentRunAdmin').AdminRunsParams) =>
      [...queryKeys.agentRunAdmin.all, 'runs', params] as const,
    /** Run 상세 */
    runDetail: (runId: string) =>
      [...queryKeys.agentRunAdmin.all, 'runDetail', runId] as const,
    /** 사용자별 집계 */
    byUser: (from?: string, to?: string) =>
      [...queryKeys.agentRunAdmin.all, 'byUser', { from, to }] as const,
    /** LLM별 집계 */
    byLlm: (from?: string, to?: string) =>
      [...queryKeys.agentRunAdmin.all, 'byLlm', { from, to }] as const,
    /** 노드별 집계 */
    byNode: (from?: string, to?: string) =>
      [...queryKeys.agentRunAdmin.all, 'byNode', { from, to }] as const,
  },

  // ── 운영 대시보드 (admin-dashboard) ────────────────────
  adminDashboard: {
    /** 도메인 전체 키 — 새로고침 invalidate 대상 */
    all: ['adminDashboard'] as const,
    stats: () => [...queryKeys.adminDashboard.all, 'stats'] as const,
    kbBreakdown: () =>
      [...queryKeys.adminDashboard.all, 'kbBreakdown'] as const,
    recentDocuments: (limit?: number) =>
      [...queryKeys.adminDashboard.all, 'recentDocuments', { limit }] as const,
    health: () => [...queryKeys.adminDashboard.all, 'health'] as const,
  },

  // ── My Usage (M5) ────────────────────────────────────
  usageMe: {
    /** 도메인 전체 키 */
    all: ['usageMe'] as const,
    /** 본인 LLM 모델별 집계 (M4 reuse) */
    summary: (from?: string, to?: string) =>
      [...queryKeys.usageMe.all, 'summary', { from, to }] as const,
    /** 본인 시계열 */
    timeseries: (from?: string, to?: string) =>
      [...queryKeys.usageMe.all, 'timeseries', { from, to }] as const,
    /** 본인 Run 목록 */
    runs: (params?: import('@/types/usageMe').MyRunsParams) =>
      [...queryKeys.usageMe.all, 'runs', params] as const,
  },

  // ── Excel Preview (excel-preview) ───────────────────────
  excelPreview: {
    all: ['excelPreview'] as const,
    detail: (fileId: string) =>
      [...queryKeys.excelPreview.all, 'detail', fileId] as const,
  },

  // ── Generated File Blob (document-file-preview) ─────────
  generatedFile: {
    all: ['generatedFile'] as const,
    blob: (fileId: string) =>
      [...queryKeys.generatedFile.all, 'blob', fileId] as const,
  },

  // ── Source Viewer Original (source-passage-viewer §11.2 F5) ──
  sourceViewer: {
    all: ['sourceViewer'] as const,
    original: (kbId: string, documentId: string) =>
      [...queryKeys.sourceViewer.all, 'original', kbId, documentId] as const,
  },

  // ── Document Theme (document-theme §5) ─────────────────
  documentTheme: {
    all: ['documentTheme'] as const,
    lists: () => [...queryKeys.documentTheme.all, 'list'] as const,
    list: (params: import('@/types/documentTheme').ListDocumentThemesRequest) =>
      [...queryKeys.documentTheme.lists(), params] as const,
    detail: (id: string) => [...queryKeys.documentTheme.all, 'detail', id] as const,
  },

  // ── Market Analysis (stock-analysis-agents §9) ─────────
  marketAnalysis: {
    all: ['marketAnalysis'] as const,
    access: () => [...queryKeys.marketAnalysis.all, 'access'] as const,
    dashboard: () => [...queryKeys.marketAnalysis.all, 'dashboard'] as const,
    indexChart: () => [...queryKeys.marketAnalysis.all, 'indexChart'] as const,
    positions: (params: { status: string; page: number }) =>
      [...queryKeys.marketAnalysis.all, 'positions', params] as const,
    position: (id: number) => [...queryKeys.marketAnalysis.all, 'position', id] as const,
    decisions: (params: { kind: string; decision: string; page: number }) =>
      [...queryKeys.marketAnalysis.all, 'decisions', params] as const,
    gateStats: (params: object) => [...queryKeys.marketAnalysis.all, 'gateStats', params] as const,
    decisionsAll: () => [...queryKeys.marketAnalysis.all, 'decisions'] as const,
    outcomeStatsAll: () => [...queryKeys.marketAnalysis.all, 'outcomeStats'] as const,
    outcomeStats: (params: object) =>
      [...queryKeys.marketAnalysis.all, 'outcomeStats', params] as const,
    reports: (params: { symbol?: string; date?: string; page: number }) =>
      [...queryKeys.marketAnalysis.all, 'reports', params] as const,
    report: (id: number) => [...queryKeys.marketAnalysis.all, 'report', id] as const,
    insights: () => [...queryKeys.marketAnalysis.all, 'insights'] as const,
    rounds: (page: number) => [...queryKeys.marketAnalysis.all, 'rounds', page] as const,
    round: (id: number) => [...queryKeys.marketAnalysis.all, 'round', id] as const,
    settings: () => [...queryKeys.marketAnalysis.all, 'settings'] as const,
    roleAgents: () => [...queryKeys.marketAnalysis.all, 'roleAgents'] as const,
  },
} as const;
