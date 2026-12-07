// doc-generator Design §5-1: 백엔드 application/agent_builder/schemas.py 와 1:1

export type GeneratorOutputFormat = 'pdf' | 'docx';

export interface DocumentSectionRequest {
  title: string;
  guidance: string;
}

// 에이전트 생성/수정 payload에 동봉되는 문서 유형 (백엔드 DocumentGenerationTypeRequest)
export interface DocumentGenerationTypeRequest {
  name: string;
  description: string;
  sections: DocumentSectionRequest[];
  output_format: GeneratorOutputFormat;
  mcp_html_to_doc_tool_id: string;
  // document-theme §4.1: 연결 테마 (null = 테마 없음)
  theme_id?: string | null;
}

// GET detail 응답의 프리필 스냅샷 (백엔드 DocumentGenerationTypeInfo — FR-12)
export interface DocumentGenerationTypeInfo extends DocumentGenerationTypeRequest {
  /** document-theme: 연결 테마 이름 (열람 권한이 없으면 null) */
  theme_name?: string | null;
  /** document-theme: false면 삭제됐거나 권한이 없어 기본 모양으로 생성된다 */
  theme_available?: boolean;
}

/** 빌더 폼이 보유하는 문서 유형 드래프트 (저장 시 request로 변환). */
export interface DocumentGeneratorDraft {
  name: string;
  description: string;
  sections: DocumentSectionRequest[];
  outputFormat: GeneratorOutputFormat;
  mcpHtmlToDocToolId: string;
  /** document-theme: 선택한 테마 id (null = 테마 없음) */
  themeId: string | null;
  /** 편집 진입 시 표시용 (저장에는 쓰지 않음) */
  themeName?: string | null;
  themeAvailable?: boolean;
}

// ToolCatalog 상 문서생성기 도구 id (내부 도구 prefix 규약)
export const DOCUMENT_GENERATOR_TOOL_ID = 'internal:document_generator';

// 백엔드 SectionPolicy 상한과 동일 (document_generator_max_sections 기본값)
export const MAX_SECTIONS = 20;

// D1·D3 안내: 소스 지정 UI 없음 — 검색 워커 구성이 곧 근거 소스
export const SOURCE_GUIDANCE_NOTICE =
  '검색 도구(웹 검색·내부 문서 검색)를 함께 선택하면 근거 조사 후 작성합니다. ' +
  '없으면 대화 내용만으로 작성됩니다.';

export const EMPTY_GENERATOR_DRAFT: DocumentGeneratorDraft = {
  name: '',
  description: '',
  sections: [],
  outputFormat: 'docx',
  mcpHtmlToDocToolId: '',
  themeId: null,
};

// document-theme D11: 테마 관리 화면 경로 (빌더 모달에서 새 탭으로 연다)
export const DOCUMENT_THEMES_PATH = '/document-themes';
export const THEME_UNAVAILABLE_WARNING =
  '연결된 테마를 사용할 수 없어 기본 모양으로 생성됩니다. 다른 테마를 고르거나 테마 없음으로 바꾸세요.';

// ── builder-doc-type-guard §4.2: 문서 유형 초안 (백엔드 OutlineDraftRequest/Response) ──

export interface OutlineDraftRequest {
  user_request: string;
  purpose?: string;
  agent_name?: string;
}

export interface OutlineDraftResponse {
  name: string;
  description: string;
  sections: DocumentSectionRequest[];
  output_format: GeneratorOutputFormat;
  /** LLM 실패·0섹션 — 빈 카드 + 직접 입력 안내 (Plan FR-04) */
  degraded: boolean;
}

// builder-doc-type-guard §5: 화면 문구 (서버 422 GENERATION_TYPE_REQUIRED 와 같은 의미)
export const GENERATOR_TYPE_REQUIRED_MESSAGE =
  '문서생성기: 문서 유형 섹션을 1개 이상 등록하세요';
export const OUTLINE_DEGRADED_MESSAGE =
  '초안을 만들지 못했습니다. 섹션을 직접 입력하세요.';
export const OUTLINE_LOADING_MESSAGE = '목차 초안을 만드는 중…';
export const GENERATOR_SKIPPED_NOTICE =
  '건너뜀 — 스튜디오에서 문서 유형을 등록해야 저장할 수 있습니다.';

/** 초안 요청 길이 상한 — 서버 OutlineDraftRequest 와 같다 (builder-doc-type-guard Act-1 G-2). */
export const OUTLINE_REQUEST_LIMITS = {
  userRequest: 1000,
  purpose: 300,
  agentName: 200,
} as const;
