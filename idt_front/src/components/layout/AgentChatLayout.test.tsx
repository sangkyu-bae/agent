// sidebar-agent-folders Design §8.3 F13 — 채팅 헤더의 선택 에이전트를 사이드바 라이브러리(전체)에서 찾는다.
// 이전에는 /agents/my 첫 페이지(20개)만 받아 21번째 이후를 고르면 첫 에이전트로 바뀌었다.
import type { ReactNode } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { MemoryRouter, Route, Routes, useOutletContext } from 'react-router-dom';
import AgentChatLayout from './AgentChatLayout';
import { useLayoutStore } from '@/store/layoutStore';
import { useAuthStore } from '@/store/authStore';
import type { User } from '@/types/auth';
import { server } from '@/__tests__/mocks/server';
import { mockSidebarAgent, resetAgentLibrary, seedAgentLibrary } from '@/__tests__/mocks/agentLibraryMocks';
import type { AgentChatOutletContext } from '@/types/agent';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const Probe = () => {
  const { selectedAgent } = useOutletContext<AgentChatOutletContext>();
  return <div data-testid="selected-agent">{selectedAgent?.name ?? '-'}</div>;
};

const renderLayout = (ui: ReactNode = <Probe />) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/chatpage']}>
        <Routes>
          <Route element={<AgentChatLayout />}>
            <Route path="/chatpage" element={ui} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
};

beforeEach(() => {
  resetAgentLibrary();
  seedAgentLibrary({
    agents: Array.from({ length: 25 }, (_, i) =>
      mockSidebarAgent({ agent_id: `a${i + 1}`, name: `에이전트 ${i + 1}`, description: '' }),
    ),
  });
});

afterEach(() => {
  useLayoutStore.setState({ selectedAgentId: 'super', collapsedAgentGroups: [] });
  localStorage.clear();
});

describe('AgentChatLayout — 사이드바 라이브러리 연결 (F13)', () => {
  it('21번째 이후 에이전트를 선택해도 헤더가 그 에이전트를 찾는다', async () => {
    useLayoutStore.setState({ selectedAgentId: 'a25' });
    renderLayout();
    expect(await screen.findByText('에이전트 25', { selector: '[data-testid="selected-agent"]' })).toBeInTheDocument();
  });

  it('사이드바에 라이브러리 전체(25개)를 넘긴다', async () => {
    renderLayout();
    await screen.findByRole('button', { name: '에이전트 25 메뉴' });
    expect(screen.getAllByRole('button', { name: /^에이전트 \d+ 메뉴$/ })).toHaveLength(25);
  });

  it('선택한 에이전트가 목록에 없으면 첫 에이전트로 대체한다 (기존 동작)', async () => {
    useLayoutStore.setState({ selectedAgentId: 'gone' });
    renderLayout();
    expect(await screen.findByText('에이전트 1', { selector: '[data-testid="selected-agent"]' })).toBeInTheDocument();
  });
});

// new-chat-session-keep Design §8.2 — 서버 첫 대화 자동 선택은 에이전트마다 1회,
// 사용자가 고른 대화(새 대화 포함)는 세션 목록 재조회에도 유지된다.
describe('AgentChatLayout — 새 대화 유지 (new-chat-session-keep)', () => {
  const testUser: User = { id: 1, email: 'u@test.com', role: 'user', status: 'approved' };
  let sessionsByAgent: Record<string, string[]> = {};
  let gate: Promise<void> | null = null;

  const mockSessions = () =>
    server.use(
      http.get('*/api/v1/conversations/agents/:agentId/sessions', async ({ params }) => {
        if (gate) await gate;
        const agentId = params.agentId as string;
        return HttpResponse.json({
          user_id: '1',
          agent_id: agentId,
          sessions: (sessionsByAgent[agentId] ?? []).map((id) => ({
            session_id: id,
            message_count: 1,
            last_message: `질문 ${id}`,
            last_message_at: '2026-12-04T00:00:00Z',
          })),
        });
      }),
    );

  const SessionProbe = () => {
    const { activeSessionId, handleNewChat, refetchSessions, sessions } =
      useOutletContext<AgentChatOutletContext>();
    return (
      <div>
        <div data-testid="active-session">{activeSessionId ?? '-'}</div>
        <div data-testid="session-ids">{sessions.map((s) => s.id).join(',')}</div>
        <button type="button" onClick={handleNewChat}>probe-new</button>
        <button type="button" onClick={refetchSessions}>probe-refetch</button>
      </div>
    );
  };

  const active = () => screen.getByTestId('active-session').textContent;
  const listed = () => screen.getByTestId('session-ids').textContent ?? '';

  beforeEach(() => {
    useAuthStore.setState({ user: testUser, isAuthenticated: true });
    useLayoutStore.setState({ selectedAgentId: 'a1' });
    sessionsByAgent = { a1: ['s1', 's2'] };
    gate = null;
    mockSessions();
  });

  afterEach(() => {
    useAuthStore.setState({ user: null, isAuthenticated: false });
  });

  it('T-1 처음 목록이 오면 최근 대화(첫 서버 세션)를 고른다', async () => {
    renderLayout(<SessionProbe />);
    await waitFor(() => expect(active()).toBe('s1'));
  });

  it('T-2 새 대화 후 목록을 다시 받아도 새 대화가 유지된다', async () => {
    renderLayout(<SessionProbe />);
    await waitFor(() => expect(active()).toBe('s1'));
    await userEvent.click(screen.getByRole('button', { name: 'probe-new' }));
    const draftId = active();
    expect(draftId).not.toBe('s1');
    // 답변 완료 invalidate 처럼 내용이 바뀐 목록(순서 변경)이 다시 온다
    sessionsByAgent = { a1: ['s2', 's1'] };
    await userEvent.click(screen.getByRole('button', { name: 'probe-refetch' }));
    await waitFor(() => expect(listed()).toMatch(/s2,s1$/));
    expect(active()).toBe(draftId);
  });

  it('T-3 목록이 오기 전에 누른 새 대화가 목록 도착 뒤에도 유지된다', async () => {
    let release: () => void = () => {};
    gate = new Promise<void>((r) => { release = r; });
    renderLayout(<SessionProbe />);
    await userEvent.click(screen.getByRole('button', { name: 'probe-new' }));
    const draftId = active();
    await act(async () => {
      release();
      await new Promise((r) => setTimeout(r, 50));
    });
    await waitFor(() => expect(listed()).toMatch(/s1,s2$/));
    expect(active()).toBe(draftId);
  });

  it('T-4 새 대화가 서버 목록에 들어와도(첫 메시지 후) 같은 대화가 선택돼 있다', async () => {
    renderLayout(<SessionProbe />);
    await waitFor(() => expect(active()).toBe('s1'));
    await userEvent.click(screen.getByRole('button', { name: 'probe-new' }));
    const draftId = active() as string;
    sessionsByAgent = { a1: ['s1', draftId, 's2'] };
    await userEvent.click(screen.getByRole('button', { name: 'probe-refetch' }));
    await waitFor(() => expect(listed().endsWith(`s1,${draftId},s2`)).toBe(true));
    expect(active()).toBe(draftId);
  });

  it('T-5 첫 목록이 비어 있으면 기회가 남아 다음 목록에서 고른다', async () => {
    sessionsByAgent = { a1: [] };
    renderLayout(<SessionProbe />);
    const firstDraft = active();
    await new Promise((r) => setTimeout(r, 50));
    expect(active()).toBe(firstDraft);
    sessionsByAgent = { a1: ['s9'] };
    await userEvent.click(screen.getByRole('button', { name: 'probe-refetch' }));
    await waitFor(() => expect(active()).toBe('s9'));
  });

  it('T-6 에이전트를 바꾸면 그 에이전트의 최근 대화를 다시 한 번 고른다', async () => {
    sessionsByAgent = { a1: ['s1'], a2: ['t1', 't2'] };
    renderLayout(<SessionProbe />);
    await waitFor(() => expect(active()).toBe('s1'));
    await userEvent.click(screen.getByRole('button', { name: 'probe-new' }));
    act(() => useLayoutStore.getState().selectAgent('a2'));
    await waitFor(() => expect(active()).toBe('t1'));
  });
});
