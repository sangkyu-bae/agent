// document-theme Design §3.1·§4: 백엔드 application/document_theme/schemas.py 와 1:1
// spec 키는 백엔드 ThemeSpec 필드와 같은 snake_case를 그대로 쓴다(변환 없이 왕복).

export const THEME_FONT_OPTIONS = [
  { value: 'pretendard', label: 'Pretendard' },
  { value: 'noto_sans_kr', label: 'Noto Sans KR' },
] as const;
export type ThemeFontKey = (typeof THEME_FONT_OPTIONS)[number]['value'];

export const THEME_PAGE_SIZE_OPTIONS = [
  { value: 'A4', label: 'A4' },
  { value: 'LETTER', label: 'Letter' },
] as const;
export type ThemePageSize = (typeof THEME_PAGE_SIZE_OPTIONS)[number]['value'];

export const THEME_ORIENTATION_OPTIONS = [
  { value: 'portrait', label: '세로' },
  { value: 'landscape', label: '가로' },
] as const;
export type ThemeOrientation = (typeof THEME_ORIENTATION_OPTIONS)[number]['value'];

export const THEME_LOGO_POSITION_OPTIONS = [
  { value: 'left', label: '왼쪽' },
  { value: 'right', label: '오른쪽' },
  { value: 'none', label: '표시 안 함' },
] as const;
export type ThemeLogoPosition = (typeof THEME_LOGO_POSITION_OPTIONS)[number]['value'];

export const THEME_VISIBILITY_OPTIONS = [
  { value: 'private', label: '나만 보기' },
  { value: 'department', label: '부서 공개' },
  { value: 'public', label: '전체 공개' },
] as const;
export type ThemeVisibility = (typeof THEME_VISIBILITY_OPTIONS)[number]['value'];

export type ThemeListScope = 'mine' | 'accessible';

export interface ThemeHeadingSpec {
  size_pt: number;
  bold: boolean;
}

export interface ThemeMarginSpec {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

export interface ThemeSpec {
  schema_version: number;
  font: ThemeFontKey;
  body_size_pt: number;
  line_height: number;
  h1: ThemeHeadingSpec;
  h2: ThemeHeadingSpec;
  h3: ThemeHeadingSpec;
  color_heading: string;
  color_accent: string;
  table_header_bg: string;
  table_header_fg: string;
  page_size: ThemePageSize;
  orientation: ThemeOrientation;
  margin_mm: ThemeMarginSpec;
  header_text: string;
  logo_position: ThemeLogoPosition;
  footer_text: string;
  page_number: boolean;
}

/** 백엔드 ThemeSpec.default()와 같은 값 — 새 테마 초기값. */
export const DEFAULT_THEME_SPEC: ThemeSpec = {
  schema_version: 1,
  font: 'pretendard',
  body_size_pt: 10.5,
  line_height: 1.6,
  h1: { size_pt: 20, bold: true },
  h2: { size_pt: 14, bold: true },
  h3: { size_pt: 12, bold: true },
  color_heading: '#1F3864',
  color_accent: '#C00000',
  table_header_bg: '#D9E2F3',
  table_header_fg: '#1F3864',
  page_size: 'A4',
  orientation: 'portrait',
  margin_mm: { top: 25, bottom: 25, left: 20, right: 20 },
  header_text: '',
  logo_position: 'left',
  footer_text: '',
  page_number: true,
};

/** 백엔드 ThemeSpecPolicy·ThemeMetaPolicy·로고 상한과 같은 값 (양끝 포함). */
export const THEME_LIMITS = {
  bodySize: [8, 14],
  lineHeight: [1, 2.5],
  headingSize: [10, 32],
  margin: [5, 50],
  marginTextMax: 60,
  nameMax: 100,
  descriptionMax: 500,
  logoMaxKb: 200,
} as const;

export const THEME_COLOR_FIELDS = [
  { key: 'color_heading', label: '제목 색' },
  { key: 'color_accent', label: '강조 색' },
  { key: 'table_header_bg', label: '표 머리행 배경' },
  { key: 'table_header_fg', label: '표 머리행 글자' },
] as const;
export type ThemeColorField = (typeof THEME_COLOR_FIELDS)[number]['key'];

export const WORD_FONT_NOTICE =
  'Word 파일은 받는 사람 PC에서 보이도록 맑은 고딕으로 저장됩니다.';

export interface DocumentThemeDetail {
  id: string;
  name: string;
  description: string;
  spec: ThemeSpec;
  logo_data_url: string | null;
  visibility: ThemeVisibility;
  department_id: string | null;
  owner_user_id: string;
  can_edit: boolean;
  can_delete: boolean;
  usage_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentThemeSummary {
  id: string;
  name: string;
  description: string;
  visibility: ThemeVisibility;
  department_id: string | null;
  owner_user_id: string;
  has_logo: boolean;
  usage_count: number;
  can_edit: boolean;
  can_delete: boolean;
  updated_at: string;
}

export interface DocumentThemeListResponse {
  themes: DocumentThemeSummary[];
  total: number;
  page: number;
  size: number;
}

export interface ListDocumentThemesRequest {
  scope?: ThemeListScope;
  search?: string;
  page?: number;
  size?: number;
}

export interface CreateDocumentThemeRequest {
  name: string;
  description?: string;
  spec: ThemeSpec;
  logo_data_url?: string | null;
  visibility?: ThemeVisibility;
  department_id?: string | null;
}

/** logo_data_url: 키 없음 = 유지 / null = 삭제 / 값 = 교체 (백엔드 3상태). */
export type UpdateDocumentThemeRequest = Partial<CreateDocumentThemeRequest>;

/** 테마 편집 폼 값 (화면 전용). logoDataUrl: 현재 표시 중인 로고. */
export interface ThemeFormValues {
  name: string;
  description: string;
  spec: ThemeSpec;
  logoDataUrl: string | null;
  visibility: ThemeVisibility;
  departmentId: string | null;
}

export interface PreviewDocumentThemeRequest {
  spec: ThemeSpec;
  logo_data_url: string | null;
}
