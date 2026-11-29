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
