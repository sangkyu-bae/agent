import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import DocumentThemeSelect from './DocumentThemeSelect';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const renderSelect = (props: Partial<Parameters<typeof DocumentThemeSelect>[0]> = {}) => {
  const onChange = vi.fn();
  render(
    <DocumentThemeSelect themeId={null} onChange={onChange} {...props} />,
    { wrapper: createWrapper() },
  );
  return onChange;
};

describe('DocumentThemeSelect (F8·F9)', () => {
  it('사용 가능한 테마를 고르면 id를 알린다', async () => {
    const onChange = renderSelect();
    const select = screen.getByLabelText('문서 테마');
    await screen.findByRole('option', { name: '여신 보고서 기본' });
    await userEvent.setup().selectOptions(select, 'theme-1');
    expect(onChange).toHaveBeenCalledWith('theme-1');
  });

  it('테마 없음을 고르면 null', async () => {
    const onChange = renderSelect({ themeId: 'theme-1' });
    await screen.findByRole('option', { name: '여신 보고서 기본' });
    await userEvent.setup().selectOptions(screen.getByLabelText('문서 테마'), '');
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it('테마 관리 링크는 새 탭으로 연다', () => {
    renderSelect();
    const link = screen.getByRole('link', { name: /테마 관리/ });
    expect(link).toHaveAttribute('href', '/document-themes');
    expect(link).toHaveAttribute('target', '_blank');
  });

  it('사용할 수 없는 연결 테마는 경고하고 선택지에 남긴다', async () => {
    renderSelect({ themeId: 'theme-gone', themeName: '옛 테마', themeAvailable: false });
    expect(screen.getByText(/기본 모양으로 생성됩니다/)).toBeInTheDocument();
    expect(await screen.findByRole('option', { name: '옛 테마 (사용 불가)' })).toBeInTheDocument();
  });

  it('창으로 돌아오면 목록을 다시 불러온다 (G-3, Design §5.2)', async () => {
    const { focusManager } = await import('@tanstack/react-query');
    const { http, HttpResponse } = await import('msw');
    let calls = 0;
    server.use(
      http.get('*/api/v1/document-themes', () => {
        calls += 1;
        return HttpResponse.json({ themes: [], total: 0, page: 1, size: 200 });
      }),
    );
    // 앱 전역 설정(lib/queryClient.ts)과 같게: 포커스 리패치 끔 + staleTime 1분
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false, staleTime: 60_000 } },
    });
    render(
      <QueryClientProvider client={client}>
        <DocumentThemeSelect themeId={null} onChange={vi.fn()} />
      </QueryClientProvider>,
    );
    await vi.waitFor(() => expect(calls).toBe(1));
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await vi.waitFor(() => expect(calls).toBe(2));
    focusManager.setFocused(undefined);
  });

  it('PDF·Word 차이를 안내한다', () => {
    renderSelect({ themeId: 'theme-1' });
    expect(screen.getByText(/맑은 고딕/)).toBeInTheDocument();
  });
});
