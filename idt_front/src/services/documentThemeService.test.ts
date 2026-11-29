import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import { documentThemeService } from './documentThemeService';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe('documentThemeService.previewTheme (G-9)', () => {
  it('blob 요청의 오류 detail을 메시지로 풀어 준다', async () => {
    server.use(
      http.post('*/api/v1/document-themes/preview', () =>
        HttpResponse.json({ detail: '변환 MCP 도구가 지정되지 않았습니다.' }, { status: 503 }),
      ),
    );
    await expect(
      documentThemeService.previewTheme({ spec: DEFAULT_THEME_SPEC, logo_data_url: null }),
    ).rejects.toMatchObject({ message: '변환 MCP 도구가 지정되지 않았습니다.', status: 503 });
  });

  it('성공하면 PDF blob을 돌려준다', async () => {
    const blob = await documentThemeService.previewTheme({
      spec: DEFAULT_THEME_SPEC,
      logo_data_url: null,
    });
    expect(blob).toBeInstanceOf(Blob);
  });
});
