import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { useAuthStore } from '@/store/authStore';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import DocumentThemesPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

beforeEach(() => {
  // PdfPreviewView가 blob URL을 만든다 (jsdom 미구현)
  URL.createObjectURL = vi.fn(() => 'blob:preview');
  URL.revokeObjectURL = vi.fn();
  useAuthStore.setState({
    user: {
      id: 7, email: 'a@t.com', role: 'user', status: 'approved',
      departments: [{ id: 'dept-1', name: '여신심사부', is_primary: true }],
    },
  });
});

const renderPage = () => render(<DocumentThemesPage />, { wrapper: createWrapper() });

describe('DocumentThemesPage', () => {
  it('F1: 내 테마 목록과 첫 테마 편집 폼을 보여준다', async () => {
    renderPage();
    const list = await screen.findByRole('list', { name: '테마 목록' });
    expect(within(list).getByText('여신 보고서 기본')).toBeInTheDocument();
    expect(within(list).getByText('사용 2')).toBeInTheDocument();
    expect(await screen.findByLabelText('이름')).toHaveValue('여신 보고서 기본');
    expect(screen.getByLabelText('머리글 문구')).toHaveValue('대외비');
  });

  it('F2: 새 테마를 기본값으로 만든다', async () => {
    let body: Record<string, unknown> | null = null;
    server.use(
      http.post('*/api/v1/document-themes', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 'theme-new' }, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    await user.click(screen.getByRole('button', { name: '새 테마' }));
    expect(screen.getByLabelText('이름')).toHaveValue('');
    await user.type(screen.getByLabelText('이름'), '대외 공문 테마');
    await user.click(screen.getByRole('button', { name: '저장' }));

    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({
      name: '대외 공문 테마',
      spec: DEFAULT_THEME_SPEC,
      visibility: 'private',
      logo_data_url: null,
    });
  });

  it('F3: 범위 밖 값은 오류와 함께 저장을 막는다', async () => {
    renderPage();
    const top = await screen.findByLabelText('위 여백(mm)');
    fireEvent.change(top, { target: { value: '60' } });
    expect(await screen.findByText('5~50mm 사이로 입력하세요.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '저장' })).toBeDisabled();
  });

  it('F4: 200KB를 넘는 로고는 거부한다', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    const big = new File([new Uint8Array(250 * 1024)], 'logo.png', { type: 'image/png' });
    await user.upload(screen.getByLabelText('로고 파일'), big);
    expect(await screen.findByText(/200KB 이하만/)).toBeInTheDocument();
  });

  it('F5: 미리보기는 현재 값으로 견본 PDF를 요청해 표시한다', async () => {
    let body: Record<string, unknown> | null = null;
    server.use(
      http.post('*/api/v1/document-themes/preview', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return new HttpResponse(new Blob(['%PDF']), {
          headers: { 'Content-Type': 'application/pdf' },
        });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    const header = await screen.findByLabelText('머리글 문구');
    await user.clear(header);
    await user.type(header, '사내 한정');
    await user.click(screen.getByRole('button', { name: '미리보기' }));

    expect(await screen.findByTitle('theme-preview.pdf 미리보기')).toBeInTheDocument();
    expect((body as unknown as { spec: { header_text: string } }).spec.header_text).toBe('사내 한정');
  });

  it('F6: 남의 공개 테마는 읽기 전용이다', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    await user.click(screen.getByRole('tab', { name: '사용 가능' }));
    await user.click(await screen.findByRole('button', { name: /대외 공문/ }));
    await waitFor(() => expect(screen.getByLabelText('이름')).toHaveValue('대외 공문'));
    expect(screen.getByLabelText('이름')).toBeDisabled();
    expect(screen.queryByRole('button', { name: '저장' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '삭제' })).not.toBeInTheDocument();
  });

  it('F7: 삭제 전에 사용 수를 알려주고 확인 후 삭제한다', async () => {
    let deleted = false;
    server.use(
      http.delete('*/api/v1/document-themes/:id', () => {
        deleted = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    await user.click(screen.getByRole('button', { name: '삭제' }));
    expect(screen.getByText(/문서 유형 2개/)).toBeInTheDocument();
    expect(deleted).toBe(false);
    await user.click(screen.getByRole('button', { name: '삭제 확인' }));
    await waitFor(() => expect(deleted).toBe(true));
  });

  it('새 테마: 이름을 건드리기 전에는 이름 오류를 보이지 않고, 미리보기는 이름과 무관하다', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    await user.click(screen.getByRole('button', { name: '새 테마' }));
    expect(screen.queryByText('이름을 입력하세요.')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '미리보기' })).toBeEnabled();
    expect(screen.getByRole('button', { name: '저장' })).toBeDisabled();

    const name = screen.getByLabelText('이름');
    await user.type(name, 'a');
    await user.clear(name);
    expect(screen.getByText('이름을 입력하세요.')).toBeInTheDocument();
  });

  it('사용 0인 테마의 삭제 확인 문구는 사용 수를 말하지 않는다', async () => {
    server.use(
      http.get('*/api/v1/document-themes/:id', () =>
        HttpResponse.json({
          id: 'theme-1', name: '미사용 테마', description: '', spec: DEFAULT_THEME_SPEC,
          logo_data_url: null, visibility: 'private', department_id: null, owner_user_id: '7',
          can_edit: true, can_delete: true, usage_count: 0,
          created_at: '2026-11-27T00:00:00', updated_at: '2026-11-27T00:00:00',
        }),
      ),
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByLabelText('이름')).toHaveValue('미사용 테마'));
    await user.click(screen.getByRole('button', { name: '삭제' }));
    expect(screen.getByText('이 테마를 쓰는 문서 유형이 없습니다. 삭제할까요?')).toBeInTheDocument();
    expect(screen.queryByText(/0개/)).not.toBeInTheDocument();
  });

  it('부서 공개를 고르면 내 부서가 기본으로 들어간다', async () => {
    let body: Record<string, unknown> | null = null;
    server.use(
      http.post('*/api/v1/document-themes', async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 'theme-new' }, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByLabelText('이름');
    await user.click(screen.getByRole('button', { name: '새 테마' }));
    await user.type(screen.getByLabelText('이름'), '부서 테마');
    await user.selectOptions(screen.getByLabelText('공개 범위'), 'department');
    await user.click(screen.getByRole('button', { name: '저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({ visibility: 'department', department_id: 'dept-1' });
  });
});
