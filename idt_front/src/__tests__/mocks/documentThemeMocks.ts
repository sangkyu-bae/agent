// document-theme MSW 핸들러 (Design §8.4)
import { http, HttpResponse } from 'msw';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import type {
  DocumentThemeDetail,
  DocumentThemeSummary,
} from '@/types/documentTheme';

export const mockThemeSummary = (
  overrides: Partial<DocumentThemeSummary> = {},
): DocumentThemeSummary => ({
  id: 'theme-1',
  name: '여신 보고서 기본',
  description: '여신심사부 보고서 공통 모양',
  visibility: 'department',
  department_id: 'dept-1',
  owner_user_id: '7',
  has_logo: true,
  usage_count: 2,
  can_edit: true,
  can_delete: true,
  updated_at: '2026-11-27T00:00:00',
  ...overrides,
});

export const mockThemeDetail = (
  overrides: Partial<DocumentThemeDetail> = {},
): DocumentThemeDetail => ({
  id: 'theme-1',
  name: '여신 보고서 기본',
  description: '여신심사부 보고서 공통 모양',
  spec: { ...DEFAULT_THEME_SPEC, header_text: '대외비' },
  logo_data_url: null,
  visibility: 'department',
  department_id: 'dept-1',
  owner_user_id: '7',
  can_edit: true,
  can_delete: true,
  usage_count: 2,
  created_at: '2026-11-27T00:00:00',
  updated_at: '2026-11-27T00:00:00',
  ...overrides,
});

export const documentThemeHandlers = [
  http.get('*/api/v1/document-themes', () =>
    HttpResponse.json({
      themes: [
        mockThemeSummary(),
        mockThemeSummary({
          id: 'theme-2', name: '대외 공문', owner_user_id: '9', visibility: 'public',
          has_logo: false, usage_count: 0, can_edit: false, can_delete: false,
        }),
      ],
      total: 2,
      page: 1,
      size: 50,
    }),
  ),
  http.post('*/api/v1/document-themes/preview', () =>
    new HttpResponse(new Blob(['%PDF-1.7 mock'], { type: 'application/pdf' }), {
      headers: { 'Content-Type': 'application/pdf' },
    }),
  ),
  http.get('*/api/v1/document-themes/:id', ({ params }) =>
    HttpResponse.json(
      params.id === 'theme-2'
        ? mockThemeDetail({
            id: 'theme-2', name: '대외 공문', owner_user_id: '9', visibility: 'public',
            can_edit: false, can_delete: false, usage_count: 0,
          })
        : mockThemeDetail({ id: String(params.id) }),
    ),
  ),
  http.post('*/api/v1/document-themes', () =>
    HttpResponse.json(mockThemeDetail({ id: 'theme-new', name: '새 테마' }), { status: 201 }),
  ),
  http.put('*/api/v1/document-themes/:id', ({ params }) =>
    HttpResponse.json(mockThemeDetail({ id: String(params.id) })),
  ),
  http.delete('*/api/v1/document-themes/:id', () => new HttpResponse(null, { status: 204 })),
];
