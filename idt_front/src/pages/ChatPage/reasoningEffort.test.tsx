/* eslint-disable @typescript-eslint/no-explicit-any -- 훅 mock 인자 (imageAttachment.test 와 동일 패턴) */
/**
 * ChatPage 추론 강도 — agent-reasoning-effort §5.2.
 * - 지원 모델 에이전트만 메뉴 노출, 미지원·일반 채팅은 숨김
 * - 고른 값이 useAgentRunStream 으로 전달되고, 전송 뒤에도 유지
 * - 에이전트를 바꾸면 '에이전트 기본'으로 초기화
 */
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes, Outlet } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import ChatPage from './index';
import type { AgentChatOutletContext } from '@/types/agent';

const agentRunCalls: Array<{ enabled?: boolean; reasoningEffort?: string | null }> = [];

vi.mock('@/hooks/useChatStream', () => ({
  useChatStream: (opts: any) => ({
    status: 'idle', tokens: '', toolEvents: [], answer: null, sources: [], wasSummarized: false,
    error: null, isDone: false, isReplayed: false, streamId: opts.streamId ?? '',
  }),
}));

vi.mock('@/hooks/useAgentRunStream', () => ({
  useAgentRunStream: (opts: any) => {
    agentRunCalls.push({ enabled: opts.enabled, reasoningEffort: opts.reasoningEffort });
    return {
      status: 'idle', steps: [], tokens: '', answer: null, error: null, isDone: false,
      streamId: opts.streamId ?? '',
    };
  },
}));

vi.mock('@/store/authStore', () => ({
  useAuthStore: (selector: any) =>
    selector({ user: { id: 1, email: 't@t.com', role: 'user', status: 'approved' }, accessToken: 't', refreshToken: 'r', isAuthenticated: true }),
}));
vi.mock('@/store/chatPreferencesStore', () => ({
  useChatPreferencesStore: (selector: any) =>
    selector({ showToolPreview: true, setShowToolPreview: vi.fn(), toggleShowToolPreview: vi.fn() }),
}));
vi.mock('@/hooks/useChat', () => ({ useAgentSessionMessages: () => ({ data: [] }) }));
vi.mock('@/hooks/useBackgroundJobs', () => ({
  useEnqueueJob: () => ({ mutate: vi.fn(), isPending: false }),
  useJobHistory: () => ({ data: undefined }),
  extractJobError: () => '',
  isJobConflictError: () => false,
}));

const llmModels = [
  { id: 'model-claude', reasoning_efforts: ['low', 'medium', 'high', 'xhigh', 'max'] },
  { id: 'model-4o', reasoning_efforts: [] },
];
vi.mock('@/hooks/useLlmModels', () => ({ useLlmModels: () => ({ data: llmModels }) }));

window.HTMLElement.prototype.scrollIntoView = vi.fn();

const agent = (id: string, llmModelId: string) => ({
  id,
  name: `agent-${id.slice(0, 4)}`,
  description: 'd',
  category: 'user',
  isDefault: false,
  llmModelId,
});
const CLAUDE_AGENT = agent('11111111-2222-3333-4444-555555555555', 'model-claude');
const OTHER_CLAUDE_AGENT = agent('99999999-2222-3333-4444-555555555555', 'model-claude');
const GPT4O_AGENT = agent('22222222-2222-3333-4444-555555555555', 'model-4o');

function tree(selectedAgent: any, queryClient: QueryClient) {
  const ctx: AgentChatOutletContext = {
    selectedAgent,
    activeSessionId: 'sess-1',
    setActiveSessionId: vi.fn(),
    handleNewChat: vi.fn(),
    sessions: [],
    refetchSessions: vi.fn(),
  };
  return (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/chatpage']}>
        <Routes>
          <Route element={<Outlet context={ctx} />}>
            <Route path="/chatpage" element={<ChatPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function renderChatPage(selectedAgent: any) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const utils = render(tree(selectedAgent, queryClient));
  return { ...utils, rerenderWith: (a: any) => utils.rerender(tree(a, queryClient)) };
}

const sendMessage = (text: string) => {
  const textarea = screen.getByPlaceholderText('상플AI에게 메시지 보내기...');
  fireEvent.change(textarea, { target: { value: text } });
  fireEvent.keyDown(textarea, { key: 'Enter', shiftKey: false });
};

const pick = async (label: string) => {
  await userEvent.click(screen.getByRole('button', { name: /추론 강도/ }));
  await userEvent.click(screen.getByRole('menuitemradio', { name: label }));
};

beforeEach(() => {
  agentRunCalls.length = 0;
});
afterEach(() => vi.clearAllMocks());

describe('ChatPage — 추론 강도', () => {
  it('추론 미지원 모델 에이전트·일반 채팅에서는 메뉴가 없다', () => {
    const { rerenderWith } = renderChatPage(GPT4O_AGENT);
    expect(screen.queryByRole('button', { name: /추론 강도/ })).not.toBeInTheDocument();
    rerenderWith(null);
    expect(screen.queryByRole('button', { name: /추론 강도/ })).not.toBeInTheDocument();
  });

  it('고른 값이 실행 요청으로 전달되고, 전송 뒤에도 선택이 유지된다', async () => {
    renderChatPage(CLAUDE_AGENT);
    await pick('낮음');
    sendMessage('질문');
    const last = agentRunCalls[agentRunCalls.length - 1];
    expect(last.enabled).toBe(true);
    expect(last.reasoningEffort).toBe('low');
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('낮음');
  });

  it('기본 상태로 보내면 덮어쓰기 값이 없다', () => {
    renderChatPage(CLAUDE_AGENT);
    sendMessage('질문');
    const last = agentRunCalls[agentRunCalls.length - 1];
    expect(last.enabled).toBe(true);
    expect(last.reasoningEffort ?? null).toBeNull();
  });

  it('에이전트를 바꾸면 에이전트 기본으로 돌아간다', async () => {
    const { rerenderWith } = renderChatPage(CLAUDE_AGENT);
    await pick('높음');
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('높음');
    rerenderWith(OTHER_CLAUDE_AGENT);
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('기본');
  });
});

describe('ChatPage — 추론 강도 초기화 (Act-1 I-1)', () => {
  it('A 에서 고른 뒤 B 를 거쳐 A 로 돌아오면 에이전트 기본이다', async () => {
    const { rerenderWith } = renderChatPage(CLAUDE_AGENT);
    await pick('높음');
    rerenderWith(OTHER_CLAUDE_AGENT);
    rerenderWith(CLAUDE_AGENT);
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('기본');
    sendMessage('질문');
    expect(agentRunCalls[agentRunCalls.length - 1].reasoningEffort ?? null).toBeNull();
  });
});
