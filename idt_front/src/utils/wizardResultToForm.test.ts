import { describe, expect, it } from 'vitest';
import { wizardResultToForm } from './wizardResultToForm';
import { applyToolsToForm } from './agentFormPrefill';
import { RAG_CATALOG_TOOL_ID } from './agentDetailMapping';
import type { AgentBuilderFormData } from '@/types/agentBuilder';
import type { WizardResult } from '@/store/agentDraftStore';
import type { CatalogTool } from '@/types/toolCatalog';

const FORM: AgentBuilderFormData = {
  name: '',
  description: '',
  model: 'gpt-4o',
  systemPrompt: '',
  tools: [],
  temperature: 0.7,
  toolConfigs: {},
  subAgents: [],
  skills: [],
  schedules: [],
  excludedBuiltinTools: ['internal:builtin_x'],
  excludedBuiltinMiddlewares: [],
  middlewares: [],
  maxIterations: 25,
  tokenLimit: 50000,
  openers: [],
};

const tool = (id: string, isBuiltin = false): CatalogTool => ({
  tool_id: id,
  source: 'internal',
  name: id,
  description: '',
  mcp_server_id: null,
  mcp_server_name: null,
  requires_env: [],
  is_builtin: isBuiltin,
});

const CATALOG = [
  tool('internal:a'),
  tool('internal:builtin_x', true),
  tool(RAG_CATALOG_TOOL_ID),
];

const result = (overrides: Partial<WizardResult> = {}): WizardResult => ({
  systemPrompt: '당신은 문서를 찾는 에이전트입니다.',
  promptEdited: false,
  toolIds: ['internal:a'],
  suggestedName: '문서 봇',
  sessionId: 'ps1',
  versionId: 'pv1',
  ...overrides,
});

describe('wizardResultToForm', () => {
  it('이름과 지침을 프리필한다', () => {
    const form = wizardResultToForm(result(), FORM, { catalogTools: CATALOG });
    expect(form.name).toBe('문서 봇');
    expect(form.systemPrompt).toBe('당신은 문서를 찾는 에이전트입니다.');
  });

  it('확정 도구를 그대로 반영한다 (매핑 없음)', () => {
    const form = wizardResultToForm(result(), FORM, { catalogTools: CATALOG });
    expect(form.tools).toEqual(['internal:a']);
  });

  it('빌트인 도구는 form.tools 에서 제외한다', () => {
    // 서버가 주입하므로 칩이 중복된다 (builtin-tools D8).
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a', 'internal:builtin_x'] }),
      FORM,
      { catalogTools: CATALOG },
    );
    expect(form.tools).toEqual(['internal:a']);
  });

  it('excludedBuiltinTools 는 건드리지 않는다', () => {
    const form = wizardResultToForm(result(), FORM, { catalogTools: CATALOG });
    expect(form.excludedBuiltinTools).toEqual(['internal:builtin_x']);
  });

  it('RAG 도구가 들어오면 기본 설정을 만든다', () => {
    const form = wizardResultToForm(
      result({ toolIds: [RAG_CATALOG_TOOL_ID] }),
      FORM,
      { catalogTools: CATALOG },
    );
    expect(form.toolConfigs[RAG_CATALOG_TOOL_ID]).toBeDefined();
  });

  it('RAG 도구가 빠지면 설정을 지운다', () => {
    const withConfig = {
      ...FORM,
      toolConfigs: { [RAG_CATALOG_TOOL_ID]: { top_k: 5 } as never },
    };
    const form = wizardResultToForm(result(), withConfig, {
      catalogTools: CATALOG,
    });
    expect(form.toolConfigs[RAG_CATALOG_TOOL_ID]).toBeUndefined();
  });

  it('모델과 온도는 건드리지 않는다', () => {
    // 위저드는 이름만 제안하고 모델·온도는 스튜디오 기본값을 쓴다.
    const form = wizardResultToForm(result(), FORM, { catalogTools: CATALOG });
    expect(form.model).toBe('gpt-4o');
    expect(form.temperature).toBe(0.7);
  });

  it('카탈로그가 아직 없으면 도구를 걸러내지 않는다', () => {
    // 호출부는 settled 후에 부르는 것이 원칙이지만(G5), 방어적으로 원본 유지.
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a', 'internal:builtin_x'] }),
      FORM,
      {},
    );
    expect(form.tools).toEqual(['internal:a', 'internal:builtin_x']);
  });

  it('도구 0개도 유효하다', () => {
    const form = wizardResultToForm(result({ toolIds: [] }), FORM, {
      catalogTools: CATALOG,
    });
    expect(form.tools).toEqual([]);
  });
});

describe('applyToolsToForm — compose 경로와 공유되는 계약', () => {
  it('빌트인 필터·RAG 동기화를 한 번에 처리한다', () => {
    const slice = applyToolsToForm(
      ['internal:a', 'internal:builtin_x', RAG_CATALOG_TOOL_ID],
      FORM,
      CATALOG,
    );
    expect(slice.tools).toEqual(['internal:a', RAG_CATALOG_TOOL_ID]);
    expect(slice.toolConfigs[RAG_CATALOG_TOOL_ID]).toBeDefined();
  });

  it('입력 순서를 보존한다', () => {
    const slice = applyToolsToForm([RAG_CATALOG_TOOL_ID, 'internal:a'], FORM, CATALOG);
    expect(slice.tools).toEqual([RAG_CATALOG_TOOL_ID, 'internal:a']);
  });
});

describe('wizardResultToForm — kbId (agent-kb-quick-setup FR-13)', () => {
  const base: WizardResult = {
    systemPrompt: 'p',
    promptEdited: false,
    toolIds: ['internal:a'],
    suggestedName: '봇',
    sessionId: null,
    versionId: null,
  };

  it('kbId 가 있으면 RAG 도구와 kb_id 가 프리필된다', () => {
    const form = wizardResultToForm({ ...base, kbId: 'kb-1' }, FORM, { catalogTools: CATALOG });
    expect(form.tools).toContain(RAG_CATALOG_TOOL_ID);
    expect(form.toolConfigs[RAG_CATALOG_TOOL_ID]?.kb_id).toBe('kb-1');
  });

  it('kbId 가 없으면 기존 결과와 동일하다', () => {
    const form = wizardResultToForm(base, FORM, { catalogTools: CATALOG });
    expect(form.tools).toEqual(['internal:a']);
    expect(form.toolConfigs[RAG_CATALOG_TOOL_ID]).toBeUndefined();
  });
});

// ── wizard-template-request FR-12 (D2) — 양식 드래프트 핸드오프 ──────────────

const confirmedDraft = () => ({
  sourceFileId: 'file-1',
  sourceFormat: 'docx' as const,
  html: '<p>ㅇㅇ상사</p>',
  slots: [
    {
      key: 'company',
      label: '회사명',
      slot_type: 'value' as const,
      description: '',
      fill_hint: '',
      sample_value: 'ㅇㅇ상사',
    },
  ],
  mcpPdfToHtmlToolId: 'mcp:pdf',
  mcpHtmlToDocToolId: 'mcp:doc',
  regenCount: 0,
  confirmed: true,
  templateName: '여신심의서',
  htmlSkeleton: '<p>{{company}}</p>',
});

describe('wizardResultToForm — 양식 드래프트 (wizard-template-request)', () => {
  const EXTRACTOR = 'internal:document_extractor';
  const catalog = [...CATALOG, tool(EXTRACTOR)];

  it('추출기 도구 + 확정 드래프트면 폼에 그대로 꽂힌다', () => {
    const draft = confirmedDraft();
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a', EXTRACTOR], documentExtractorDraft: draft }),
      FORM,
      { catalogTools: catalog },
    );
    expect(form.documentExtractorDraft).toBe(draft);
    expect(form.tools).toContain(EXTRACTOR);
  });

  it('추출기 도구가 빠졌으면 드래프트를 꽂지 않는다 (고아 방지)', () => {
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a'], documentExtractorDraft: confirmedDraft() }),
      FORM,
      { catalogTools: catalog },
    );
    expect(form.documentExtractorDraft ?? null).toBeNull();
  });

  it('미확정 드래프트는 꽂지 않는다', () => {
    const form = wizardResultToForm(
      result({
        toolIds: [EXTRACTOR],
        documentExtractorDraft: { ...confirmedDraft(), confirmed: false },
      }),
      FORM,
      { catalogTools: catalog },
    );
    expect(form.documentExtractorDraft ?? null).toBeNull();
  });

  it('드래프트가 없으면 기존 동작과 같다', () => {
    const form = wizardResultToForm(result({ toolIds: [EXTRACTOR] }), FORM, {
      catalogTools: catalog,
    });
    expect(form.documentExtractorDraft ?? null).toBeNull();
  });
});

// builder-doc-type-guard Design §8.3 F-6 — 문서 유형 드래프트
describe('wizardResultToForm — 문서 유형 드래프트 (builder-doc-type-guard)', () => {
  const GENERATOR = 'internal:document_generator';
  const catalog = [...CATALOG, tool(GENERATOR)];
  const genDraft = () => ({
    name: '투자 검토 보고서',
    description: '',
    sections: [{ title: '개요', guidance: '' }],
    outputFormat: 'docx' as const,
    mcpHtmlToDocToolId: '',
    themeId: null,
  });

  it('문서생성기 도구 + 드래프트면 폼에 꽂힌다', () => {
    const draft = genDraft();
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a', GENERATOR], documentGeneratorDraft: draft }),
      FORM,
      { catalogTools: catalog },
    );
    expect(form.documentGeneratorDraft).toBe(draft);
  });

  it('문서생성기 도구가 빠졌으면 꽂지 않는다', () => {
    const form = wizardResultToForm(
      result({ toolIds: ['internal:a'], documentGeneratorDraft: genDraft() }),
      FORM,
      { catalogTools: catalog },
    );
    expect(form.documentGeneratorDraft ?? null).toBeNull();
  });
});

describe('wizardResultToForm — 역할 분담 초안 (wizard-role-subagents §5.2)', () => {
  const base: WizardResult = {
    systemPrompt: '부모 지침',
    promptEdited: false,
    toolIds: ['internal:a'],
    suggestedName: '투자 보고서',
    sessionId: null,
    versionId: null,
  };
  const drafts = [
    { name: '공시 담당', description: '공시 조사', systemPrompt: '공시 지침', toolIds: ['internal:b'] },
    { name: '시세 담당', description: '주가', systemPrompt: '시세 지침', toolIds: ['internal:c'] },
  ];

  it('roleDrafts 를 newSubAgents 로 꽂는다', () => {
    const form = wizardResultToForm({ ...base, roleDrafts: drafts }, FORM, {
      catalogTools: CATALOG,
    });
    expect(form.newSubAgents).toEqual(drafts);
    expect(form.subAgents).toEqual([]);
  });

  it('roleDrafts 가 없으면 newSubAgents 를 비운다', () => {
    const form = wizardResultToForm(base, { ...FORM, newSubAgents: drafts }, {
      catalogTools: CATALOG,
    });
    expect(form.newSubAgents ?? []).toEqual([]);
  });
});

describe('wizardResultToForm — 기존 에이전트 하위 (wizard-existing-subagent-recommend)', () => {
  const base: WizardResult = {
    systemPrompt: '부모 지침',
    promptEdited: false,
    toolIds: ['internal:a'],
    suggestedName: '심사 메모',
    sessionId: null,
    versionId: null,
  };
  const existing = [
    { ref_agent_id: 'ag-1', name: '여신규정 담당', description: '규정 조항 확인' },
  ];

  it('existingSubAgents 를 subAgents 로 꽂는다', () => {
    const form = wizardResultToForm({ ...base, existingSubAgents: existing }, FORM, {
      catalogTools: CATALOG,
    });
    expect(form.subAgents).toEqual(existing);
  });

  it('existingSubAgents 가 없으면 subAgents 를 비운다', () => {
    const form = wizardResultToForm(base, { ...FORM, subAgents: existing }, {
      catalogTools: CATALOG,
    });
    expect(form.subAgents).toEqual([]);
  });
});
