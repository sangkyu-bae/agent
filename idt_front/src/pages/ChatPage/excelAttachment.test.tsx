/* eslint-disable @typescript-eslint/no-explicit-any -- 훅 mock 인자 (imageAttachment.test 와 동일 패턴) */
/**
 * ChatPage 엑셀 다중 첨부 — excel-multi-source-join Design §5.4.
 * - 여러 파일을 한 번에 고르면 칩이 파일 수만큼, subscribe attachments 에 전부
 * - 이미 3개면 2개만 올리고 "최대 5개" 안내
 * - 칩 하나를 지워도 나머지 유지, 다시 추가 가능
 * - 한 파일 업로드 실패해도 다른 칩은 남고 사유 안내
 */
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes, Outlet } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import ChatPage from './index';
import type { AgentChatOutletContext } from '@/types/agent';

const agentRunCalls: Array<{ enabled?: boolean; attachments?: Array<{ type: string; file_id: string }> }> = [];
let agentRunResult: Record<string, unknown> = {};

vi.mock('@/hooks/useChatStream', () => ({
  useChatStream: (opts: any) => ({
    status: 'idle', tokens: '', toolEvents: [], answer: null, sources: [], wasSummarized: false,
    error: null, isDone: false, isReplayed: false, streamId: opts.streamId ?? '',
  }),
}));

vi.mock('@/hooks/useAgentRunStream', () => ({
  useAgentRunStream: (opts: any) => {
    agentRunCalls.push({ enabled: opts.enabled, attachments: opts.attachments });
    return {
      status: 'idle', steps: [], tokens: '', answer: null, error: null, isDone: false,
      streamId: opts.streamId ?? '',
      ...agentRunResult,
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

const llmModels: Array<{ id: string; supports_vision?: boolean }> = [];
vi.mock('@/hooks/useLlmModels', () => ({ useLlmModels: () => ({ data: llmModels }) }));

const uploadImage = vi.fn();
const uploadExcel = vi.fn();
vi.mock('@/services/agentAttachmentService', () => ({
  default: {
    uploadImage: (...a: unknown[]) => uploadImage(...a),
    uploadExcel: (...a: unknown[]) => uploadExcel(...a),
  },
}));

window.HTMLElement.prototype.scrollIntoView = vi.fn();
(globalThis.URL as any).createObjectURL = vi.fn(() => 'blob:preview');
(globalThis.URL as any).revokeObjectURL = vi.fn();

const AGENT = {
  id: '11111111-2222-3333-4444-555555555555',
  name: 'Vision Agent',
  description: 'd',
  category: 'user',
  isDefault: false,
  llmModelId: 'model-v',
};

function renderChatPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx: AgentChatOutletContext = {
    selectedAgent: AGENT,
    activeSessionId: 'sess-1',
    setActiveSessionId: vi.fn(),
    handleNewChat: vi.fn(),
    sessions: [],
    refetchSessions: vi.fn(),
  };
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/chatpage']}>
        <Routes>
          <Route element={<Outlet context={ctx} />}>
            <Route path="/chatpage" element={<ChatPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  agentRunCalls.length = 0;
  agentRunResult = {};
  llmModels.length = 0;
  llmModels.push({ id: 'model-v', supports_vision: true });
  uploadImage.mockReset().mockImplementation(async (f: File) => ({
    file_id: `id-${f.name}`, type: 'image', filename: f.name, size: 2, width: 10, height: 10,
  }));
  uploadExcel.mockReset().mockImplementation(async (f: File) => ({
    file_id: `xl-${f.name}`, type: 'excel', filename: f.name, size: 3,
  }));
});
afterEach(() => vi.clearAllMocks());

const sendMessage = (text: string) => {
  const textarea = screen.getByPlaceholderText('상플AI에게 메시지 보내기...');
  fireEvent.change(textarea, { target: { value: text } });
  fireEvent.keyDown(textarea, { key: 'Enter', shiftKey: false });
};

const xlsx = (name: string) => new File(['x'], name, { type: 'application/vnd.ms-excel' });
const excelInput = () => screen.getByTestId('excel-file-input');

describe('ChatPage — 엑셀 다중 첨부', () => {
  it('여러 엑셀을 한 번에 고르면 칩이 파일 수만큼 생기고 전송 시 전부 실린다', async () => {
    renderChatPage();
    expect(excelInput()).toHaveAttribute('multiple');
    await userEvent.upload(excelInput(), [xlsx('1월.xlsx'), xlsx('2월.xlsx'), xlsx('기준.xlsx')]);
    await screen.findByText('기준.xlsx');
    expect(screen.getByText('1월.xlsx')).toBeInTheDocument();

    sendMessage('합쳐서 분석해줘');

    const last = agentRunCalls[agentRunCalls.length - 1];
    expect(last.attachments).toEqual([
      { type: 'excel', file_id: 'xl-1월.xlsx' },
      { type: 'excel', file_id: 'xl-2월.xlsx' },
      { type: 'excel', file_id: 'xl-기준.xlsx' },
    ]);
  });

  it('이미 3개가 있을 때 3개를 더 고르면 2개만 올리고 최대 5개 안내', async () => {
    renderChatPage();
    await userEvent.upload(excelInput(), [xlsx('a.xlsx'), xlsx('b.xlsx'), xlsx('c.xlsx')]);
    await screen.findByText('c.xlsx');
    await userEvent.upload(excelInput(), [xlsx('d.xlsx'), xlsx('e.xlsx'), xlsx('f.xlsx')]);
    await screen.findByText('e.xlsx');
    expect(uploadExcel).toHaveBeenCalledTimes(5);
    expect(screen.queryByText('f.xlsx')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('최대 5개');
  });

  it('칩 하나를 지우면 나머지는 그대로이고 다시 추가할 수 있다', async () => {
    renderChatPage();
    await userEvent.upload(excelInput(), [xlsx('a.xlsx'), xlsx('b.xlsx')]);
    await screen.findByText('b.xlsx');
    await userEvent.click(screen.getByRole('button', { name: '첨부 제거: a.xlsx' }));
    expect(screen.queryByText('a.xlsx')).not.toBeInTheDocument();
    expect(screen.getByText('b.xlsx')).toBeInTheDocument();
    await userEvent.upload(excelInput(), [xlsx('c.xlsx')]);
    await screen.findByText('c.xlsx');
    expect(screen.getByText('b.xlsx')).toBeInTheDocument();
  });

  it('한 파일 업로드가 실패해도 다른 칩은 남고 사유를 안내한다', async () => {
    uploadExcel.mockImplementation(async (f: File) => {
      if (f.name === 'bad.xlsx') throw Object.assign(new Error('too big'), { status: 413 });
      return { file_id: `xl-${f.name}`, type: 'excel', filename: f.name, size: 3 };
    });
    renderChatPage();
    await userEvent.upload(excelInput(), [xlsx('ok1.xlsx'), xlsx('bad.xlsx'), xlsx('ok2.xlsx')]);
    await screen.findByText('ok2.xlsx');
    expect(screen.getByText('ok1.xlsx')).toBeInTheDocument();
    expect(screen.getByRole('status')).toBeInTheDocument();
  });
});
