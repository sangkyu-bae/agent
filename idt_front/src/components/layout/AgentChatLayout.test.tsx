// sidebar-agent-folders Design §8.3 F13 — 채팅 헤더의 선택 에이전트를 사이드바 라이브러리(전체)에서 찾는다.
// 이전에는 /agents/my 첫 페이지(20개)만 받아 21번째 이후를 고르면 첫 에이전트로 바뀌었다.
import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { MemoryRouter, Route, Routes, useOutletContext } from 'react-router-dom';
import AgentChatLayout from './AgentChatLayout';
import { useLayoutStore } from '@/store/layoutStore';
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
