// kb-scope-publish-sync §5.2·§8.2 F-3~F-5 — 공개가 KB 범위로 막힐 때 확인 단계
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';
import PublishAgentModal from './PublishAgentModal';

const AGENT = {
  agent_id: 'a1', name: '여신봇', description: '', source_type: 'owned', visibility: 'private',
  temperature: 0.7, owner_user_id: '1', forked_from: null, is_pinned: false,
  created_at: '2026-12-05T00:00:00Z',
};

const tooNarrow = (overrides: Record<string, unknown> = {}) =>
  HttpResponse.json(
    {
      detail: {
        code: 'KB_SCOPE_TOO_NARROW',
        message: "컬렉션 scope 제한으로 visibility를 'department'로 설정할 수 없습니다. 최대 허용: 'private'",
        requested_visibility: 'department',
        max_visibility: 'private',
        required_scope: 'DEPARTMENT',
        target_department_id: 'dept-1',
        kbs: [{ kb_id: 'kb-1', name: '규정집', scope: 'PERSONAL', can_change: true }],
        ...overrides,
      },
    },
    { status: 409 },
  );

beforeAll(() => {
  server.listen();
  useAuthStore.setState({
    user: {
      id: 1, email: 'u@t.com', role: 'user', status: 'approved',
      departments: [{ id: 'dept-1', name: '여신팀', is_primary: true }],
    } as never,
    isAuthenticated: true,
  });
});
afterEach(() => server.resetHandlers());
afterAll(() => {
  server.close();
  useAuthStore.setState({ user: null, isAuthenticated: false });
});

const setup = (publish: Parameters<typeof http.patch>[1]) => {
  const scopeBodies: Record<string, unknown>[] = [];
  server.use(
    http.get(`*${API_ENDPOINTS.AGENT_STORE_MY}`, () =>
      HttpResponse.json({ agents: [AGENT], total: 1, page: 1, size: 20 }),
    ),
    http.patch(`*${API_ENDPOINTS.AGENT_STORE_DETAIL(':agentId')}`, publish),
    http.patch(`*${API_ENDPOINTS.KNOWLEDGE_BASE_SCOPE(':kbId')}`, async ({ request }) => {
      scopeBodies.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json({ kb_id: 'kb-1' });
    }),
  );
  const onClose = vi.fn();
  const view = render(<PublishAgentModal isOpen onClose={onClose} />, { wrapper: createWrapper() });
  return { onClose, scopeBodies, view };
};

const publishToDepartment = async (user: ReturnType<typeof userEvent.setup>) => {
  // 첫 테스트는 모듈 로딩으로 목록 조회가 1초를 넘길 수 있다
  await user.click(await screen.findByRole('radio', { name: /여신봇/ }, { timeout: 3000 }));
  await user.click(screen.getByRole('radio', { name: /부서 공개/ }));
  await user.click(screen.getByRole('button', { name: '등록하기' }));
};

// 부하가 큰 날 첫 테스트가 기본 5초를 넘긴다 — 흐름이 길어 15초
describe('PublishAgentModal — KB 범위 확인 단계', { timeout: 15000 }, () => {
  it('F-3 확인하면 KB 를 넓히고 다시 공개한다', async () => {
    const user = userEvent.setup();
    let calls = 0;
    const { onClose, scopeBodies } = setup(() => {
      calls += 1;
      return calls === 1 ? tooNarrow() : HttpResponse.json({});
    });
    await publishToDepartment(user);
    expect(await screen.findByText(/연결된 지식베이스 1개/)).toBeInTheDocument();
    expect(screen.getByText('규정집')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '넓히고 공개' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(scopeBodies).toEqual([{ scope: 'DEPARTMENT', department_id: 'dept-1' }]);
    expect(calls).toBe(2);
  });

  it('F-4 남의 KB 가 있으면 안내만 하고 범위를 바꾸지 않는다', async () => {
    const user = userEvent.setup();
    const { scopeBodies } = setup(() =>
      tooNarrow({ kbs: [{ kb_id: 'kb-9', name: '남의 KB', scope: 'PERSONAL', can_change: false }] }),
    );
    await publishToDepartment(user);
    expect(await screen.findByText(/다른 사용자의 지식베이스가 연결돼 있어/)).toBeInTheDocument();
    expect(screen.getByText('남의 KB')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '넓히고 공개' })).toBeNull();
    expect(scopeBodies).toEqual([]);
  });

  it('F-5 부서가 정해지지 않았으면 고른 뒤 진행한다', async () => {
    const user = userEvent.setup();
    let calls = 0;
    const { onClose, scopeBodies } = setup(() => {
      calls += 1;
      return calls === 1 ? tooNarrow({ target_department_id: null }) : HttpResponse.json({});
    });
    await publishToDepartment(user);
    const widen = await screen.findByRole('button', { name: '넓히고 공개' });
    expect(widen).toBeDisabled();
    await user.selectOptions(screen.getByLabelText('지식베이스를 공개할 부서'), 'dept-1');
    await user.click(widen);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(scopeBodies).toEqual([{ scope: 'DEPARTMENT', department_id: 'dept-1' }]);
  });

  it('그 밖의 오류는 기존처럼 메시지만 보인다', async () => {
    const user = userEvent.setup();
    setup(() => HttpResponse.json({ detail: '수정 권한 없음' }, { status: 403 }));
    await publishToDepartment(user);
    expect(await screen.findByText('수정 권한 없음')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '넓히고 공개' })).toBeNull();
  });

  it('G-3 취소하고 다시 열면 확인 단계가 남지 않는다', async () => {
    const user = userEvent.setup();
    const { onClose, view } = setup(() => tooNarrow());
    await publishToDepartment(user);
    await screen.findByRole('button', { name: '넓히고 공개' });
    await user.click(screen.getByRole('button', { name: '취소' }));
    expect(onClose).toHaveBeenCalled();
    view.rerender(<PublishAgentModal isOpen={false} onClose={onClose} />);
    view.rerender(<PublishAgentModal isOpen onClose={onClose} />);
    expect(screen.queryByRole('button', { name: '넓히고 공개' })).toBeNull();
    expect(screen.getByRole('button', { name: '등록하기' })).toBeInTheDocument();
  });

  it('G-4 소속 부서가 없으면 넓힐 수 없다는 안내를 보인다', async () => {
    const user = userEvent.setup();
    const before = useAuthStore.getState().user;
    useAuthStore.setState({ user: { ...before, departments: [] } as never });
    try {
      setup(() => tooNarrow({ target_department_id: null }));
      await publishToDepartment(user);
      expect(await screen.findByText(/소속 부서가 없어/)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: '넓히고 공개' })).toBeDisabled();
    } finally {
      useAuthStore.setState({ user: before });
    }
  });
});
