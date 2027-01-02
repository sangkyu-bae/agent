/**
 * sub-agent-reference-integrity (Design §8.3 F3~F5) — 삭제 확인창의 사용처 안내와
 * 삭제된 하위가 붙은 에이전트의 저장.
 */
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { QueryClientProvider } from '@tanstack/react-query';
import { queryClient } from '@/lib/queryClient';
import AgentBuilderPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const SUMMARY = {
  agent_id: 'a-9', name: '시세 봇', description: '', visibility: 'private',
  department_name: null, owner_user_id: '1', owner_email: null, temperature: 0.7,
  can_edit: true, can_delete: true, created_at: '2026-12-30T00:00:00Z',
};

const DETAIL = {
  ...SUMMARY, system_prompt: '기존 지침', tool_ids: [], skill_ids: [],
  workers: [
    { tool_id: 'sub_agent_c', worker_id: 'w0', description: 'C 역할', sort_order: 0, tool_config: null, worker_type: 'sub_agent', ref_agent_id: 'c', ref_agent_name: 'C', ref_agent_deleted: false },
    { tool_id: 'sub_agent_b', worker_id: 'w1', description: 'B 역할', sort_order: 1, tool_config: null, worker_type: 'sub_agent', ref_agent_id: 'b', ref_agent_name: 'B', ref_agent_deleted: true },
  ],
  flow_hint: '', llm_model_id: 'model-1', status: 'active', department_id: null,
  max_iterations: 25, token_limit: 50000, middleware_types: [], openers: [],
  updated_at: '2026-12-30T00:00:00Z',
};

const USAGES = '*/api/v1/agents/a-9/usages';
let deleted: string[];
let patched: { sub_agent_configs: unknown }[];

beforeEach(() => {
  deleted = [];
  patched = [];
  server.use(
    http.get('*/api/v1/tool-catalog', () => HttpResponse.json({ tools: [] })),
    http.get('*/api/v1/llm-models', () => HttpResponse.json([])),
    http.get('*/api/v1/agents', () =>
      HttpResponse.json({ agents: [SUMMARY], total: 1, page: 1, size: 20 }),
    ),
    http.get('*/api/v1/agents/a-9', () => HttpResponse.json(DETAIL)),
    http.delete('*/api/v1/agents/a-9', () => {
      deleted.push('a-9');
      return new HttpResponse(null, { status: 204 });
    }),
    http.patch('*/api/v1/agents/a-9', async ({ request }) => {
      patched.push((await request.json()) as { sub_agent_configs: unknown });
      return HttpResponse.json({
        agent_id: 'a-9', name: '시세 봇', system_prompt: '기존 지침',
        updated_at: '2026-12-30T00:00:00Z',
      });
    }),
  );
});

const renderAt = (entry: string) =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <AgentBuilderPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );

const openDelete = async () => {
  const user = userEvent.setup();
  renderAt('/agent-builder');
  await user.click(await screen.findByRole('button', { name: '시세 봇 삭제' }));
  return user;
};
const confirmButton = () => screen.getByRole('button', { name: '삭제' });

describe('삭제 확인창 — 하위로 쓰는 에이전트 안내', () => {
  it('조회 중에는 알리고 삭제를 잠시 막는다', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => { release = resolve; });
    server.use(http.get(USAGES, async () => {
      await gate;
      return HttpResponse.json({ owned: [], other_count: 0 });
    }));
    await openDelete();
    expect(screen.getByText('사용 중인 에이전트를 확인하고 있습니다')).toBeInTheDocument();
    expect(confirmButton()).toBeDisabled();
    release();
    await waitFor(() => expect(confirmButton()).toBeEnabled());
  });

  it('내 에이전트는 이름, 다른 사람의 것은 수로 알리고 삭제할 수 있다', async () => {
    server.use(http.get(USAGES, () => HttpResponse.json({
      owned: [{ agent_id: 'p1', name: '시장 조사 도우미' }, { agent_id: 'p2', name: '주간 보고' }],
      other_count: 2,
    })));
    const user = await openDelete();
    expect(await screen.findByText('내 에이전트: 시장 조사 도우미, 주간 보고')).toBeInTheDocument();
    expect(screen.getByText('다른 사람의 에이전트 2개')).toBeInTheDocument();
    await user.click(confirmButton());
    await waitFor(() => expect(deleted).toEqual(['a-9']));
    await waitFor(() => expect(screen.queryByText('에이전트 삭제')).not.toBeInTheDocument());
  });

  it('한쪽만 있으면 그 줄만 보여 준다', async () => {
    server.use(http.get(USAGES, () => HttpResponse.json({ owned: [], other_count: 1 })));
    await openDelete();
    expect(await screen.findByText('다른 사람의 에이전트 1개')).toBeInTheDocument();
    expect(screen.queryByText(/내 에이전트:/)).not.toBeInTheDocument();
  });

  it('쓰는 곳이 없으면 안내가 없다', async () => {
    server.use(http.get(USAGES, () => HttpResponse.json({ owned: [], other_count: 0 })));
    await openDelete();
    await waitFor(() => expect(confirmButton()).toBeEnabled());
    expect(screen.queryByText(/하위로 쓰는 에이전트/)).not.toBeInTheDocument();
  });

  it('조회에 실패하면 알리고 삭제는 허용한다', async () => {
    let calls = 0;
    server.use(http.get(USAGES, () => {
      calls += 1;
      return HttpResponse.json({ detail: 'x' }, { status: 500 });
    }));
    const user = await openDelete();
    expect(await screen.findByText(/사용 중인 에이전트를 확인하지 못했습니다/)).toBeInTheDocument();
    expect(calls).toBe(1);
    await user.click(confirmButton());
    await waitFor(() => expect(deleted).toEqual(['a-9']));
  });

  it('창을 다시 열면 새로 조회한다', async () => {
    let calls = 0;
    server.use(http.get(USAGES, () => {
      calls += 1;
      return HttpResponse.json({ owned: [], other_count: calls });
    }));
    const user = await openDelete();
    expect(await screen.findByText('다른 사람의 에이전트 1개')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '취소' }));
    await user.click(screen.getByRole('button', { name: '시세 봇 삭제' }));
    expect(await screen.findByText('다른 사람의 에이전트 2개')).toBeInTheDocument();
    expect(screen.queryByText('다른 사람의 에이전트 1개')).not.toBeInTheDocument();
  });
});

describe('삭제된 하위가 붙은 에이전트 저장', () => {
  const openEdit = async () => {
    const user = userEvent.setup();
    renderAt('/agent-builder?edit=a-9');
    await screen.findByText('삭제됨');
    return user;
  };
  const save = (user: ReturnType<typeof userEvent.setup>) =>
    user.click(screen.getByRole('button', { name: /저장/ }));

  it('그대로 저장하면 참조를 유지하고 화면용 필드는 보내지 않는다', async () => {
    const user = await openEdit();
    await save(user);
    await waitFor(() => expect(patched).toHaveLength(1));
    expect(patched[0].sub_agent_configs).toEqual([
      { ref_agent_id: 'c', description: 'C 역할' },
      { ref_agent_id: 'b', description: 'B 역할' },
    ]);
  });

  it('제거하고 저장하면 요청에서 빠진다', async () => {
    const user = await openEdit();
    await user.click(screen.getByRole('button', { name: 'B 제거' }));
    await save(user);
    await waitFor(() => expect(patched).toHaveLength(1));
    expect(patched[0].sub_agent_configs).toEqual([{ ref_agent_id: 'c', description: 'C 역할' }]);
  });
});

describe('편집 화면을 본 뒤 하위를 삭제하고 다시 열기', () => {
  // 삭제 뒤 캐시 정리는 앱의 queryClient 에 대고 하므로 여기서는 그 캐시를 그대로 쓴다
  beforeEach(() => queryClient.clear());
  afterEach(() => queryClient.clear());

  it('예전 상세가 아니라 새 상세로 채워 삭제됨을 보여 준다', async () => {
    let gone = false;
    const child = { ...SUMMARY, agent_id: 'b', name: 'B' };
    server.use(
      http.get('*/api/v1/agents', () =>
        HttpResponse.json({ agents: gone ? [SUMMARY] : [SUMMARY, child], total: 2, page: 1, size: 20 }),
      ),
      http.get('*/api/v1/agents/a-9', () =>
        HttpResponse.json({
          ...DETAIL,
          workers: DETAIL.workers.map((w) =>
            w.ref_agent_id === 'b' ? { ...w, ref_agent_deleted: gone } : w),
        }),
      ),
      http.get('*/api/v1/agents/b/usages', () => HttpResponse.json({ owned: [], other_count: 0 })),
      http.delete('*/api/v1/agents/b', () => {
        gone = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/agent-builder']}><AgentBuilderPage /></MemoryRouter>
      </QueryClientProvider>,
    );
    await user.click(await screen.findByRole('button', { name: '시세 봇 수정' }));
    await screen.findByRole('button', { name: 'B 제거' });
    expect(screen.queryByText('삭제됨')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /목록|뒤로|취소/ }));
    await user.click(await screen.findByRole('button', { name: 'B 삭제' }));
    await waitFor(() => expect(confirmButton()).toBeEnabled());
    await user.click(confirmButton());
    await waitFor(() => expect(gone).toBe(true));
    await user.click(await screen.findByRole('button', { name: '시세 봇 수정' }));
    expect(await screen.findByText('삭제됨', {}, { timeout: 5000 })).toBeInTheDocument();
  }, 30000);
});
