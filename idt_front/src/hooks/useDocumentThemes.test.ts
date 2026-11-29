import { renderHook, waitFor } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import {
  useCreateDocumentTheme,
  useDeleteDocumentTheme,
  useDocumentTheme,
  useDocumentThemes,
  usePreviewDocumentTheme,
  useUpdateDocumentTheme,
} from './useDocumentThemes';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe('useDocumentThemes hooks', () => {
  it('목록: scope·search를 쿼리로 보낸다 (GET, D16)', async () => {
    let url: URL | null = null;
    server.use(
      http.get('*/api/v1/document-themes', ({ request }) => {
        url = new URL(request.url);
        return HttpResponse.json({ themes: [], total: 0, page: 1, size: 50 });
      }),
    );
    const { result } = renderHook(
      () => useDocumentThemes({ scope: 'accessible', search: '여신' }),
      { wrapper: createWrapper() },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(url!.searchParams.get('scope')).toBe('accessible');
    expect(url!.searchParams.get('search')).toBe('여신');
  });

  it('목록: 기본 목 데이터', async () => {
    const { result } = renderHook(() => useDocumentThemes({ scope: 'mine' }), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.themes[0].name).toBe('여신 보고서 기본');
  });

  it('상세: id가 null이면 호출하지 않는다', () => {
    const { result } = renderHook(() => useDocumentTheme(null), { wrapper: createWrapper() });
    expect(result.current.fetchStatus).toBe('idle');
  });

  it('상세: 불러온다', async () => {
    const { result } = renderHook(() => useDocumentTheme('theme-1'), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.usage_count).toBe(2);
  });

  it('생성·수정·삭제', async () => {
    const wrapper = createWrapper();
    const create = renderHook(() => useCreateDocumentTheme(), { wrapper });
    create.result.current.mutate({ name: '새 테마', spec: DEFAULT_THEME_SPEC });
    await waitFor(() => expect(create.result.current.isSuccess).toBe(true));
    expect(create.result.current.data?.id).toBe('theme-new');

    let body: Record<string, unknown> | null = null;
    server.use(
      http.put('*/api/v1/document-themes/:id', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 'theme-1' });
      }),
    );
    const update = renderHook(() => useUpdateDocumentTheme(), { wrapper });
    update.result.current.mutate({ id: 'theme-1', data: { logo_data_url: null } });
    await waitFor(() => expect(update.result.current.isSuccess).toBe(true));
    expect(body).toEqual({ logo_data_url: null }); // null(삭제)이 그대로 전송

    const remove = renderHook(() => useDeleteDocumentTheme(), { wrapper });
    remove.result.current.mutate('theme-1');
    await waitFor(() => expect(remove.result.current.isSuccess).toBe(true));
  });

  it('미리보기: PDF blob을 돌려준다', async () => {
    const { result } = renderHook(() => usePreviewDocumentTheme(), {
      wrapper: createWrapper(),
    });
    result.current.mutate({ spec: DEFAULT_THEME_SPEC, logo_data_url: null });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeInstanceOf(Blob);
  });
});
