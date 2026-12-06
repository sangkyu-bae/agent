// kb-scope-publish-sync §5.1·§8.2 F-1·F-2 — KB 공개 범위 카드
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';
import type { KnowledgeBaseInfo } from '@/types/ragToolConfig';
import KbScopeCard from './KbScopeCard';

const KB: KnowledgeBaseInfo = {
  kb_id: 'kb-1',
  name: '규정집',
  description: null,
  scope: 'PERSONAL',
  department_id: null,
  collection_name: 'kb-12345678',
  owner_id: 1,
  created_at: '2026-12-05T00:00:00Z',
} as KnowledgeBaseInfo;

const setUser = (id: number, role: 'user' | 'admin' = 'user') =>
  useAuthStore.setState({
    user: {
      id,
      email: 'u@t.com',
      role,
      status: 'approved',
      departments: [{ id: 'dept-1', name: '여신팀', is_primary: true }],
    } as never,
    isAuthenticated: true,
  });

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => {
  server.close();
  useAuthStore.setState({ user: null, isAuthenticated: false });
});

const renderCard = (kb = KB) => render(<KbScopeCard kb={kb} />, { wrapper: createWrapper() });

describe('KbScopeCard', () => {
  it('F-1 소유자가 아니면 변경 버튼이 없다', () => {
    setUser(2);
    renderCard();
    expect(screen.getByText('개인')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '공개 범위 변경' })).toBeNull();
  });

  it('F-1 소유자는 부서를 골라 범위를 바꾼다', async () => {
    setUser(1);
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    server.use(
      http.patch(`*${API_ENDPOINTS.KNOWLEDGE_BASE_SCOPE(':kbId')}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...KB, scope: 'DEPARTMENT', department_id: 'dept-1' });
      }),
    );
    renderCard();
    await user.click(screen.getByRole('button', { name: '공개 범위 변경' }));
    await user.click(screen.getByRole('radio', { name: /부서 공개/ }));
    const save = screen.getByRole('button', { name: '범위 저장' });
    expect(save).toBeDisabled(); // 부서 미선택
    await user.selectOptions(screen.getByLabelText('공개할 부서'), 'dept-1');
    await user.click(save);
    await waitFor(() => expect(body).toEqual({ scope: 'DEPARTMENT', department_id: 'dept-1' }));
  });

  it('F-1 ADMIN 도 변경 버튼을 본다', () => {
    setUser(9, 'admin');
    renderCard();
    expect(screen.getByRole('button', { name: '공개 범위 변경' })).toBeInTheDocument();
  });

  it('F-2 좁히기가 막히면 에이전트 목록을 보인다', async () => {
    setUser(1);
    const user = userEvent.setup();
    server.use(
      http.patch(`*${API_ENDPOINTS.KNOWLEDGE_BASE_SCOPE(':kbId')}`, () =>
        HttpResponse.json(
          {
            detail: {
              code: 'KB_SCOPE_NARROWING_BLOCKED',
              message: '더 넓게 공개된 에이전트가 이 KB를 사용합니다',
              agents: [
                { agent_id: 'a1', name: '부서봇', visibility: 'department', owned: true },
                { agent_id: 'a2', name: '남의봇', visibility: 'public', owned: false },
              ],
            },
          },
          { status: 409 },
        ),
      ),
    );
    renderCard({ ...KB, scope: 'PUBLIC' });
    await user.click(screen.getByRole('button', { name: '공개 범위 변경' }));
    await user.click(screen.getByRole('radio', { name: /개인/ }));
    await user.click(screen.getByRole('button', { name: '범위 저장' }));
    expect(await screen.findByText(/더 넓게 공개된 에이전트가 이 지식베이스를 사용해/)).toBeInTheDocument();
    expect(screen.getByText(/부서봇/)).toBeInTheDocument();
    expect(screen.getByText(/남의봇/)).toBeInTheDocument();
  });
});
