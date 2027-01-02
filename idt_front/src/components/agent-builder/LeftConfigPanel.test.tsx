// LeftConfigPanel — 도구 옵션 모달화 테스트 (tool-config-modal Design §2.4/§2.5)
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeAll, afterEach, afterAll, describe, it, expect, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { API_ENDPOINTS } from '@/constants/api';
import type { CatalogTool } from '@/types/toolCatalog';
import type { LlmModel } from '@/types/llmModel';
import type { AgentBuilderFormData } from '@/types/agentBuilder';
import type { DocumentExtractorDraft } from '@/types/documentExtractor';
import { DOCUMENT_EXTRACTOR_TOOL_ID } from '@/types/documentExtractor';
import { DEFAULT_RAG_CONFIG } from '@/types/ragToolConfig';
import { DRAFT_STORAGE_KEY } from '@/utils/documentTemplate';
import LeftConfigPanel from './LeftConfigPanel';

beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  sessionStorage.clear();
});
afterAll(() => server.close());

const RAG_TOOL_ID = 'internal:internal_document_search';

const catalogTool = (overrides: Partial<CatalogTool>): CatalogTool => ({
  tool_id: '',
  source: 'internal',
  name: '',
  description: '',
  mcp_server_id: null,
  mcp_server_name: null,
  requires_env: [],
  is_builtin: false,
  ...overrides,
});

const CATALOG_TOOLS: CatalogTool[] = [
  catalogTool({ tool_id: RAG_TOOL_ID, name: '내부 문서 검색', description: 'RAG 검색' }),
  catalogTool({ tool_id: DOCUMENT_EXTRACTOR_TOOL_ID, name: '문서추출기', description: '양식 자동화' }),
  catalogTool({ tool_id: 'internal:web_search', name: '웹 검색', description: '웹 검색 지원' }),
];

const BASE_FORM: AgentBuilderFormData = {
  name: '테스트',
  description: '',
  model: '',
  systemPrompt: '',
  tools: [],
  temperature: 0.7,
  toolConfigs: {},
  subAgents: [],
  skills: [],
  schedules: [],
  excludedBuiltinTools: [],
  excludedBuiltinMiddlewares: [],
  middlewares: [],
};

const DRAFT: DocumentExtractorDraft = {
  sourceFileId: 'a'.repeat(32),
  sourceFormat: 'pdf',
  html: '<p>금액: 5억 원</p>',
  slots: [
    {
      key: 'loan_amount', label: '여신금액', slot_type: 'value',
      description: '', fill_hint: '', sample_value: '5억 원',
    },
  ],
  mcpPdfToHtmlToolId: 'mcp_p2h',
  mcpHtmlToDocToolId: 'mcp_h2d',
  regenCount: 0,
  confirmed: false,
  templateName: '여신심의서',
  htmlSkeleton: '',
};

const renderPanel = (formOverrides: Partial<AgentBuilderFormData> = {}, onChange = vi.fn(), extra: Partial<Parameters<typeof LeftConfigPanel>[0]> = {}) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const form = { ...BASE_FORM, ...formOverrides };
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <LeftConfigPanel
        form={form}
        onChange={onChange}
        onToolToggle={vi.fn()}
        onSkillToggle={vi.fn()}
        onRagConfigChange={vi.fn()}
        onBuiltinToggle={vi.fn()}
        onMiddlewareToggle={vi.fn()}
        isEditMode={false}
        catalogTools={CATALOG_TOOLS}
        isToolsLoading={false}
        isToolsError={false}
        onRetryTools={vi.fn()}
        models={[]}
        isModelsLoading={false}
        isModelsError={false}
        onRetryModels={vi.fn()}
        {...extra}
      />
    </QueryClientProvider>,
  );
  return { ...utils, onChange };
};

const LLM_MODELS: LlmModel[] = [
  {
    id: 'model-uuid-1',
    provider: 'openai',
    model_name: 'gpt-4o',
    display_name: 'GPT-4o',
    description: null,
    max_tokens: null,
    is_active: true,
    is_default: true,
  },
];

describe('LeftConfigPanel — 모델 라벨 (agent-builder-edit-mapping)', () => {
  it('form.model이 models에 매칭되면 provider:model_name을 표시한다', () => {
    renderPanel({ model: 'gpt-4o' }, vi.fn(), { models: LLM_MODELS });
    expect(screen.getByText('openai:gpt-4o')).toBeInTheDocument();
  });

  it('매칭 실패(raw id 잔존) 시 미등록 모델 안내를 표시한다', () => {
    renderPanel({ model: 'ghost-uuid' }, vi.fn(), { models: LLM_MODELS });
    expect(screen.getByText('ghost-uuid (미등록 모델)')).toBeInTheDocument();
  });

  it('model이 비어 있으면 "모델 미선택"을 표시한다', () => {
    renderPanel({ model: '' }, vi.fn(), { models: LLM_MODELS });
    expect(screen.getByText('모델 미선택')).toBeInTheDocument();
  });
});

describe('LeftConfigPanel — 수정 모드 도구 저장 안내 (FR-6 유예 방어)', () => {
  it('isEditMode=true면 도구함에 미저장 안내 배너를 표시한다', () => {
    renderPanel({}, vi.fn(), { isEditMode: true });
    expect(
      screen.getByText(/도구 구성 변경은 아직 저장되지 않습니다/),
    ).toBeInTheDocument();
  });

  it('생성 모드에서는 배너가 없다', () => {
    renderPanel({}, vi.fn(), { isEditMode: false });
    expect(
      screen.queryByText(/도구 구성 변경은 아직 저장되지 않습니다/),
    ).toBeNull();
  });
});

describe('LeftConfigPanel — 지침 필수 (agent-instruction-required)', () => {
  it('지침 placeholder에 자동 생성 안내 문구가 없다 (생성 모드)', () => {
    renderPanel({}, vi.fn(), { isEditMode: false });
    const textarea = screen.getByLabelText('지침');
    expect(textarea).toHaveAttribute(
      'placeholder',
      '에이전트의 시스템 프롬프트/지침을 입력하세요...',
    );
    expect(screen.queryByPlaceholderText(/자동 생성/)).toBeNull();
  });

  it('지침 섹션에 "필수" 뱃지가 표시된다', () => {
    renderPanel();
    expect(screen.getByText('필수')).toBeInTheDocument();
  });

  it('systemPromptError 전달 시 role=alert 에러 메시지를 표시한다', () => {
    renderPanel({}, vi.fn(), { systemPromptError: '지침을 입력해주세요.' });
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('지침을 입력해주세요.');
    expect(screen.getByLabelText('지침')).toHaveAttribute('aria-invalid', 'true');
  });

  it('에러가 없으면 글자 수 카운터를 표시한다', () => {
    renderPanel({ systemPrompt: '안녕' });
    // builder-save-robustness FR-02 — 상한을 함께 보인다
    expect(screen.getByText('2 / 8,000자')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('지침이 8,000자를 넘으면 글자 수를 경고색으로 표시한다', () => {
    renderPanel({ systemPrompt: '가'.repeat(8001) });
    const counter = screen.getByText('8,001 / 8,000자');
    expect(counter.className).toContain('text-danger');
  });
});

describe('LeftConfigPanel — 인라인 패널 제거', () => {
  it('RAG 도구 선택 시 인라인 설정 패널이 렌더되지 않는다', () => {
    renderPanel({
      tools: [RAG_TOOL_ID],
      toolConfigs: { [RAG_TOOL_ID]: { ...DEFAULT_RAG_CONFIG } },
    });
    // 인라인 패널의 고유 레이블이 없어야 함
    expect(screen.queryByText('검색 대상 컬렉션')).toBeNull();
  });

  it('문서추출기 선택 시 인라인 양식 패널이 렌더되지 않는다', () => {
    renderPanel({ tools: [DOCUMENT_EXTRACTOR_TOOL_ID] });
    expect(screen.queryByLabelText('양식 문서 업로드')).toBeNull();
  });
});

describe('LeftConfigPanel — 설정 버튼/배지', () => {
  it('설정형 도구 행에는 설정 버튼이, 일반 도구 행에는 없다', () => {
    renderPanel({
      tools: [RAG_TOOL_ID, 'internal:web_search'],
      toolConfigs: { [RAG_TOOL_ID]: { ...DEFAULT_RAG_CONFIG } },
    });
    expect(screen.getByRole('button', { name: '내부 문서 검색 설정' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '웹 검색 설정' })).toBeNull();
  });

  it('RAG 행에 컬렉션·모드·top_k 요약 배지가 표시된다', () => {
    renderPanel({
      tools: [RAG_TOOL_ID],
      toolConfigs: {
        [RAG_TOOL_ID]: { ...DEFAULT_RAG_CONFIG, search_mode: 'hybrid', top_k: 5 },
      },
    });
    expect(screen.getByText(/전체 · 하이브리드 · top_k 5/)).toBeInTheDocument();
  });

  it('문서추출기 드래프트 없음 → "양식 미등록" 배지', () => {
    renderPanel({ tools: [DOCUMENT_EXTRACTOR_TOOL_ID] });
    expect(screen.getByText(/양식 미등록/)).toBeInTheDocument();
  });

  it('미확정 드래프트 → "작성 중" 배지 (슬롯 수 포함)', () => {
    renderPanel({
      tools: [DOCUMENT_EXTRACTOR_TOOL_ID],
      documentExtractorDraft: DRAFT,
    });
    expect(screen.getByText(/작성 중 · 슬롯 1/)).toBeInTheDocument();
  });

  it('확정 드래프트 → "양식 확정됨" 배지', () => {
    renderPanel({
      tools: [DOCUMENT_EXTRACTOR_TOOL_ID],
      documentExtractorDraft: { ...DRAFT, confirmed: true },
    });
    expect(screen.getByText(/양식 확정됨/)).toBeInTheDocument();
  });
});

describe('LeftConfigPanel — 설정 모달 오픈', () => {
  it('RAG 설정 버튼 클릭 시 설정 모달이 열린다', async () => {
    renderPanel({
      tools: [RAG_TOOL_ID],
      toolConfigs: { [RAG_TOOL_ID]: { ...DEFAULT_RAG_CONFIG } },
    });
    await userEvent.click(screen.getByRole('button', { name: '내부 문서 검색 설정' }));
    expect(
      screen.getByRole('dialog', { name: '내부 문서 검색 설정' }),
    ).toBeInTheDocument();
  });

  it('문서추출기 설정 버튼 클릭 시 양식 등록 모달이 열린다', async () => {
    renderPanel({ tools: [DOCUMENT_EXTRACTOR_TOOL_ID] });
    await userEvent.click(screen.getByRole('button', { name: '문서추출기 설정' }));
    expect(
      screen.getByRole('dialog', { name: '문서추출기 — 양식 등록' }),
    ).toBeInTheDocument();
  });
});

describe('LeftConfigPanel — picker에서 설정형 도구 추가 시 자동 오픈', () => {
  it('문서추출기 추가 → picker 닫힘 + 양식 등록 모달 자동 오픈', async () => {
    // onToolToggle이 부모에서 form을 갱신하는 것을 흉내내기 위해 rerender 없이
    // 추가 직전 상태(tools=[])로 렌더하고 토글 후 모달 오픈만 검증
    renderPanel({ tools: [] });

    await userEvent.click(screen.getByRole('button', { name: /도구$/ })); // "+ 도구" 버튼
    expect(screen.getByText('도구 추가')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /문서추출기/ }));

    // picker가 닫히고 설정 모달이 열림
    expect(screen.queryByText('도구 추가')).toBeNull();
    expect(
      screen.getByRole('dialog', { name: '문서추출기 — 양식 등록' }),
    ).toBeInTheDocument();
  });
});

describe('LeftConfigPanel — sessionStorage 복원 (R4 이관)', () => {
  it('추출기 도구 선택 + 드래프트 없음 + 저장본 존재 → 복원 onChange 호출', async () => {
    sessionStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(DRAFT));
    const onChange = vi.fn();
    renderPanel({ tools: [DOCUMENT_EXTRACTOR_TOOL_ID] }, onChange);

    await waitFor(() => expect(onChange).toHaveBeenCalled());
    const updated = onChange.mock.calls[0][0] as AgentBuilderFormData;
    expect(updated.documentExtractorDraft?.templateName).toBe('여신심의서');
  });

  it('드래프트가 null로 바뀌면 sessionStorage도 정리된다', () => {
    sessionStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(DRAFT));
    renderPanel({ tools: [], documentExtractorDraft: null });
    expect(sessionStorage.getItem(DRAFT_STORAGE_KEY)).toBeNull();
  });
});

// approval-gate-run-termination Design §5.2 (F1, F4) — 승인 필요 도구의 본문 인자
describe('LeftConfigPanel — 승인 필요 도구 본문 인자', () => {
  const GATED_ID = 'mcp:6ea2f615-515e-4f65-aabe-388970dbafbe:submit_reply';
  const gatedCatalog: CatalogTool[] = [
    ...CATALOG_TOOLS,
    catalogTool({
      tool_id: GATED_ID, source: 'mcp', name: 'submit_reply',
      description: '답변 등록', requires_approval: true,
    }),
  ];

  it('승인 필요 도구에 배지와 본문 인자 입력을 보여준다', () => {
    renderPanel({ tools: [GATED_ID] }, vi.fn(), { catalogTools: gatedCatalog });
    expect(screen.getByText('승인 필요')).toBeInTheDocument();
    expect(screen.getByLabelText('submit_reply 본문 인자')).toBeInTheDocument();
  });

  it('저장된 본문 인자를 입력값으로 보여준다', () => {
    renderPanel(
      { tools: [GATED_ID], draftArgKeys: { [GATED_ID]: 'reply_content' } },
      vi.fn(),
      { catalogTools: gatedCatalog },
    );
    expect(screen.getByLabelText('submit_reply 본문 인자')).toHaveValue('reply_content');
  });

  it('입력하면 도구 id 와 값을 알린다', async () => {
    const onDraftArgKeyChange = vi.fn();
    renderPanel({ tools: [GATED_ID] }, vi.fn(), {
      catalogTools: gatedCatalog, onDraftArgKeyChange,
    });
    await userEvent.type(screen.getByLabelText('submit_reply 본문 인자'), 'r');
    expect(onDraftArgKeyChange).toHaveBeenLastCalledWith(GATED_ID, 'r');
  });

  it('승인 필요가 아닌 도구 행은 그대로다', () => {
    renderPanel({ tools: ['internal:web_search'] });
    expect(screen.queryByText('승인 필요')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/본문 인자/)).not.toBeInTheDocument();
  });
});

describe('LeftConfigPanel — 권한 없는 붙은 도구 (tool-access-control FR-13)', () => {
  const TOOL_ACCESS = [
    { tool_id: 'internal:web_search', name: '웹 검색', permitted: true },
    { tool_id: 'internal:python_code_executor', name: 'Python 코드 실행', permitted: false },
  ];

  it('카탈로그에 없는 붙은 도구를 tool_access 이름 + "권한 없음" 칩으로 보인다', () => {
    renderPanel(
      { tools: ['internal:web_search', 'python_code_executor'] },
      vi.fn(),
      { isEditMode: true, toolAccess: TOOL_ACCESS },
    );
    expect(screen.getByText('Python 코드 실행')).toBeInTheDocument();
    expect(screen.getByText('권한 없음')).toBeInTheDocument();
    expect(screen.queryByText('추가된 도구가 없습니다')).not.toBeInTheDocument();
  });

  it('제거 버튼은 폼의 원래 id 로 토글한다', async () => {
    const onToolToggle = vi.fn();
    renderPanel(
      { tools: ['python_code_executor'] },
      vi.fn(),
      { isEditMode: true, toolAccess: TOOL_ACCESS, onToolToggle },
    );
    await userEvent.click(screen.getByRole('button', { name: 'Python 코드 실행 제거' }));
    expect(onToolToggle).toHaveBeenCalledWith('python_code_executor');
  });

  it('카탈로그 로딩 중에는 그리지 않는다', () => {
    renderPanel(
      { tools: ['python_code_executor'] },
      vi.fn(),
      { isEditMode: true, toolAccess: TOOL_ACCESS, catalogTools: undefined, isToolsLoading: true },
    );
    expect(screen.queryByText('권한 없음')).not.toBeInTheDocument();
  });
});

describe('LeftConfigPanel — 지식 문서 블록 (agent-kb-quick-setup FR-06)', () => {
  it('생성 모드 + 핸들러가 있으면 도구함에 지식 문서 블록이 렌더된다', async () => {
    renderPanel({}, vi.fn(), { onKbAttached: vi.fn(), onKbDetached: vi.fn() });
    expect(await screen.findByRole('region', { name: '지식 문서' })).toBeInTheDocument();
    expect(screen.getByLabelText('지식 문서 파일 선택')).toBeInTheDocument();
    expect(screen.queryByText('지식 문서 연결은 새 에이전트 생성 시 가능합니다')).not.toBeInTheDocument();
  });

  it('편집 모드에서는 블록 대신 안내 한 줄만 보인다', () => {
    renderPanel({}, vi.fn(), { isEditMode: true, onKbAttached: vi.fn(), onKbDetached: vi.fn() });
    expect(screen.getByText('지식 문서 연결은 새 에이전트 생성 시 가능합니다')).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: '지식 문서' })).not.toBeInTheDocument();
  });

  it('KB 가 연결돼 있으면 연결 배지에 KB 이름이 보인다', async () => {
    renderPanel(
      {
        tools: [RAG_TOOL_ID],
        toolConfigs: { [RAG_TOOL_ID]: { ...DEFAULT_RAG_CONFIG, kb_id: 'kb-public-1' } },
      },
      vi.fn(),
      { onKbAttached: vi.fn(), onKbDetached: vi.fn() },
    );
    expect(await screen.findByText(/연결됨: 전사 규정/)).toBeInTheDocument();
  });
});


// ── wizard-template-request Act-1 (G3) — 저장된 양식이 있으면 "미등록"이 아니다 ──

describe('LeftConfigPanel — 저장된 양식 배지 (G3)', () => {
  it('드래프트 없음 + savedTemplateId 있음 → "양식 등록됨" 배지, 미등록 배지 없음', () => {
    renderPanel({ tools: [DOCUMENT_EXTRACTOR_TOOL_ID], savedTemplateId: 'tpl-1' });
    expect(screen.getByText(/양식 등록됨/)).toBeInTheDocument();
    expect(screen.queryByText(/양식 미등록/)).toBeNull();
  });

  it('드래프트가 있으면 savedTemplateId 와 무관하게 드래프트 상태를 보여준다', () => {
    renderPanel({
      tools: [DOCUMENT_EXTRACTOR_TOOL_ID],
      savedTemplateId: 'tpl-1',
      documentExtractorDraft: { ...DRAFT, confirmed: true },
    });
    expect(screen.getByText(/양식 확정됨/)).toBeInTheDocument();
  });
});

// ── extractor-template-preview §5.4 (F10) — 저장 양식 이름 배지·보기 모드 ──

const SAVED_TEMPLATE = {
  template_id: 'tpl-1',
  name: '여신 승인 신청서',
  source_format: 'docx',
  html_skeleton: '<p>{{borrower_name}}</p>',
  slots: [
    {
      key: 'borrower_name', label: '차주명', slot_type: 'value',
      description: '', sample_value: '홍길동',
    },
  ],
  samples_hidden: false,
  is_inherited: false,
  updated_at: '2026-11-09T00:00:00',
};

describe('LeftConfigPanel — 저장 양식 이름 배지 (extractor-template-preview)', () => {
  it('F10: 수정 화면에서 저장 양식을 조회해 배지에 이름·슬롯 수·포맷을 보여준다', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.AGENT_DOCUMENT_TEMPLATE(':agentId')}`, () =>
        HttpResponse.json(SAVED_TEMPLATE),
      ),
    );
    renderPanel(
      { tools: [DOCUMENT_EXTRACTOR_TOOL_ID], savedTemplateId: 'tpl-1' },
      vi.fn(),
      { agentId: 'agent-1', isEditMode: true },
    );

    expect(await screen.findByText(/여신 승인 신청서 · 슬롯 1 · DOCX/)).toBeInTheDocument();
  });

  it('조회 실패 시 기존 "양식 등록됨" 배지로 폴백한다', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.AGENT_DOCUMENT_TEMPLATE(':agentId')}`, () =>
        HttpResponse.json({ detail: 'Document template not found' }, { status: 404 }),
      ),
    );
    renderPanel(
      { tools: [DOCUMENT_EXTRACTOR_TOOL_ID], savedTemplateId: 'tpl-1' },
      vi.fn(),
      { agentId: 'agent-1', isEditMode: true },
    );

    expect(await screen.findByText(/양식 등록됨/)).toBeInTheDocument();
  });

  it('F3: 드래프트가 있으면 저장 양식을 조회하지 않고 드래프트 배지를 보여준다', async () => {
    let calls = 0;
    server.use(
      http.get(`*${API_ENDPOINTS.AGENT_DOCUMENT_TEMPLATE(':agentId')}`, () => {
        calls += 1;
        return HttpResponse.json(SAVED_TEMPLATE);
      }),
    );
    renderPanel(
      {
        tools: [DOCUMENT_EXTRACTOR_TOOL_ID],
        savedTemplateId: 'tpl-1',
        documentExtractorDraft: { ...DRAFT, confirmed: true },
      },
      vi.fn(),
      { agentId: 'agent-1', isEditMode: true },
    );

    expect(screen.getByText(/양식 확정됨/)).toBeInTheDocument();
    // 조회가 나갔다면 이 사이에 핸들러가 불린다
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(calls).toBe(0);
  });

  it('설정 모달을 열면 저장된 양식 보기 모드로 열린다', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.AGENT_DOCUMENT_TEMPLATE(':agentId')}`, () =>
        HttpResponse.json(SAVED_TEMPLATE),
      ),
    );
    renderPanel(
      { tools: [DOCUMENT_EXTRACTOR_TOOL_ID], savedTemplateId: 'tpl-1' },
      vi.fn(),
      { agentId: 'agent-1', isEditMode: true },
    );
    await screen.findByText(/여신 승인 신청서 · 슬롯 1/);

    await userEvent.click(screen.getByRole('button', { name: '문서추출기 설정' }));

    expect(await screen.findByRole('heading', { name: '저장된 양식' })).toBeInTheDocument();
    expect(screen.getByTitle('저장된 양식 미리보기')).toBeInTheDocument();
  });
});

describe('LeftConfigPanel — 저장 시 생성할 하위 에이전트 (wizard-role-subagents F-5)', () => {
  const DRAFTS = [
    { name: '공시 담당', description: '공시 조사', systemPrompt: '공시 지침', toolIds: ['internal:a'] },
    { name: '시세 담당', description: '주가 분석', systemPrompt: '시세 지침', toolIds: ['internal:b'] },
  ];

  it('초안을 "저장 시 생성"으로 보여주고 개수에 더한다', () => {
    renderPanel({ newSubAgents: DRAFTS });
    expect(screen.getByText('서브에이전트 (2)')).toBeInTheDocument();
    expect(screen.getByText('공시 담당')).toBeInTheDocument();
    expect(screen.getByText('시세 담당')).toBeInTheDocument();
    expect(screen.getAllByText('저장 시 생성')).toHaveLength(2);
    expect(screen.queryByText('서브에이전트가 없습니다')).not.toBeInTheDocument();
  });

  it('[빼기]는 해당 초안만 지운다', async () => {
    const { onChange } = renderPanel({ newSubAgents: DRAFTS });
    await userEvent.setup().click(screen.getByRole('button', { name: '공시 담당 빼기' }));
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ newSubAgents: [DRAFTS[1]] }),
    );
  });
});

describe('LeftConfigPanel — 삭제된 하위 에이전트 (sub-agent-reference-integrity FR-08)', () => {
  const LIVE = { ref_agent_id: 'c', name: 'C', description: '' };
  const GONE = { ref_agent_id: 'b', name: 'B', description: '', deleted: true };
  const HINT = '삭제된 에이전트는 실행할 때 제외됩니다. 제거하거나 다른 에이전트로 바꿔 주세요.';

  it('삭제된 하위에만 배지를 붙이고 안내한다', () => {
    renderPanel({ subAgents: [LIVE, GONE] });
    expect(screen.getAllByText('삭제됨')).toHaveLength(1);
    expect(screen.getByText('B').closest('li')).toHaveTextContent('삭제됨');
    expect(screen.getByText(HINT)).toBeInTheDocument();
  });

  it('제거하면 폼에서 빠진다', async () => {
    const { onChange } = renderPanel({ subAgents: [LIVE, GONE] });
    await userEvent.setup().click(screen.getByRole('button', { name: 'B 제거' }));
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ subAgents: [LIVE] }));
  });

  it('삭제된 하위가 없으면 배지와 안내가 없다', () => {
    renderPanel({ subAgents: [LIVE] });
    expect(screen.queryByText('삭제됨')).not.toBeInTheDocument();
    expect(screen.queryByText(HINT)).not.toBeInTheDocument();
  });
});
