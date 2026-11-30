import type { ReactNode } from 'react';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import AgentList from './AgentList';
import { useLayoutStore } from '@/store/layoutStore';
import { useAgentLibrary } from '@/hooks/useAgentLibrary';
import { server } from '@/__tests__/mocks/server';
import {
  mockSidebarAgent,
  mockSidebarFolder,
  resetAgentLibrary,
  seedAgentLibrary,
} from '@/__tests__/mocks/agentLibraryMocks';
import type { SidebarAgent } from '@/types/agentLibrary';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const AGENTS: SidebarAgent[] = [
  mockSidebarAgent({ agent_id: 'p1', name: '여신 심사 보조', description: '심사 의견 초안', is_favorite: true, is_pinned: true }),
  mockSidebarAgent({ agent_id: 'o1', name: '금리 비교 분석가', description: '금리 비교표', folder_ids: ['F1'] }),
  mockSidebarAgent({ agent_id: 'o2', name: '회의록 정리', description: '' }),
  mockSidebarAgent({ agent_id: 's1', name: '공시 요약', description: '공시', source_type: 'subscribed' }),
  mockSidebarAgent({ agent_id: 'f1', name: 'FAQ 생성기', description: 'FAQ 추출', source_type: 'forked' }),
];
const FOLDERS = [
  mockSidebarFolder({ folder_id: 'F1', name: '심사' }),
  mockSidebarFolder({ folder_id: 'F2', name: '마케팅' }),
];

const LocationDisplay = () => <div data-testid="location">{useLocation().pathname}</div>;

const withProviders = (ui: ReactNode) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/agent-store']}>
        {ui}
        <Routes>
          <Route path="*" element={<LocationDisplay />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
};

/** AgentChatLayout 처럼 사이드바 라이브러리 조회 결과를 props 로 넘긴다 */
const LiveList = ({ onSelectAgent = vi.fn() }: { onSelectAgent?: (id: string) => void }) => {
  const { data, isLoading } = useAgentLibrary();
  return (
    <AgentList
      agents={data?.agents ?? []}
      folders={data?.folders ?? []}
      truncated={data?.truncated}
      isLoading={isLoading}
      selectedAgentId={null}
      onSelectAgent={onSelectAgent}
    />
  );
};

const renderLive = async () => {
  render(withProviders(<LiveList />));
  // 그 외 그룹 항목 — 폴더를 접어 둔 테스트에서도 보인다
  await screen.findByRole('button', { name: /그 외/ });
};

const renderStatic = (props: Partial<React.ComponentProps<typeof AgentList>> = {}) => {
  const onSelectAgent = vi.fn();
  render(
    withProviders(
      <AgentList agents={AGENTS} folders={FOLDERS} selectedAgentId={null} onSelectAgent={onSelectAgent} {...props} />,
    ),
  );
  return { onSelectAgent };
};

const groupButtons = () =>
  screen
    .getAllByRole('button', { expanded: true })
    .concat(screen.queryAllByRole('button', { expanded: false }))
    .filter((b) => !b.getAttribute('aria-haspopup'));

beforeEach(() => {
  resetAgentLibrary();
  seedAgentLibrary({ agents: AGENTS, folders: FOLDERS });
});

afterEach(() => {
  useLayoutStore.setState({ collapsedAgentGroups: [] });
  localStorage.clear();
});

describe('AgentList — 그룹 (sidebar-agent-folders §5.2)', () => {
  it('AL1: 즐겨찾기 → 폴더(주어진 순서) → 그 외 순서로 개수와 함께 표시한다', () => {
    renderStatic({ folders: [FOLDERS[1], FOLDERS[0]] });
    const labels = groupButtons().map((b) => b.textContent?.replace(/\s+/g, ' ').trim());
    expect(labels).toEqual(['즐겨찾기 1', '마케팅 0', '심사 1', '그 외 3']);
  });

  it('AL1b: 빈 폴더는 "비어 있음"을 보여 준다', () => {
    renderStatic();
    expect(screen.getByText('비어 있음')).toBeInTheDocument();
  });

  it('AL1c: 출처 배지 — 구독·포크만 표시한다', () => {
    renderStatic();
    expect(within(screen.getByText('공시 요약').closest('button')!).getByText('구독')).toBeInTheDocument();
    expect(within(screen.getByText('FAQ 생성기').closest('button')!).getByText('포크')).toBeInTheDocument();
    const owned = screen.getByText('회의록 정리').closest('button')!;
    expect(within(owned).queryByText('구독')).not.toBeInTheDocument();
    expect(within(owned).queryByText('포크')).not.toBeInTheDocument();
  });

  it('AL2: 그룹 토글을 누르면 항목이 숨겨지고 스토어에 저장된다', async () => {
    renderStatic();
    const toggle = screen.getByRole('button', { name: /그 외/ });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('회의록 정리')).not.toBeInTheDocument();
    expect(useLayoutStore.getState().collapsedAgentGroups).toEqual(['other']);
    await userEvent.click(toggle);
    expect(screen.getByText('회의록 정리')).toBeInTheDocument();
  });

  it('AL3: 스토어에 접힌 폴더 그룹은 처음부터 숨겨진다', () => {
    useLayoutStore.setState({ collapsedAgentGroups: ['folder:F1'] });
    renderStatic();
    expect(screen.getByRole('button', { name: /심사 1/ })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('금리 비교 분석가')).not.toBeInTheDocument();
  });

  it('AL11: 없는 그룹의 접힘 키가 저장돼 있어도 다른 그룹은 펼쳐진다', () => {
    useLayoutStore.setState({ collapsedAgentGroups: ['folder:gone'] });
    renderStatic();
    expect(screen.getByRole('button', { name: /그 외/ })).toHaveAttribute('aria-expanded', 'true');
  });

  it('F5: 20개를 넘어도 전부 렌더한다', () => {
    const many = Array.from({ length: 25 }, (_, i) =>
      mockSidebarAgent({ agent_id: `a${i}`, name: `에이전트 ${i}`, description: '' }),
    );
    renderStatic({ agents: many, folders: [] });
    expect(screen.getAllByRole('button', { name: /^에이전트 \d+ 메뉴$/ })).toHaveLength(25);
  });

  it('truncated 이면 500개 안내를 보여 준다', () => {
    renderStatic({ truncated: true });
    expect(screen.getByText(/500개까지만 표시합니다/)).toBeInTheDocument();
  });
});

describe('AgentList — 검색', () => {
  it('이름·설명으로 거르고 빈 그룹은 숨긴다, 지우기 버튼으로 되돌린다', async () => {
    renderStatic();
    await userEvent.type(screen.getByRole('searchbox', { name: '에이전트 검색' }), '금리');
    expect(screen.getByText('금리 비교 분석가')).toBeInTheDocument();
    expect(screen.queryByText('회의록 정리')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /그 외/ })).not.toBeInTheDocument();
    expect(screen.queryByText('비어 있음')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '검색어 지우기' }));
    expect(screen.getByText('회의록 정리')).toBeInTheDocument();
  });

  it('검색 중에는 접힌 그룹도 펼쳐 보인다', async () => {
    useLayoutStore.setState({ collapsedAgentGroups: ['folder:F1'] });
    renderStatic();
    await userEvent.type(screen.getByRole('searchbox'), '금리');
    expect(screen.getByText('금리 비교 분석가')).toBeInTheDocument();
    expect(useLayoutStore.getState().collapsedAgentGroups).toEqual(['folder:F1']);
  });

  it('결과가 없으면 안내 문구', async () => {
    renderStatic();
    await userEvent.type(screen.getByRole('searchbox'), 'zzz');
    expect(screen.getByText('검색 결과가 없습니다')).toBeInTheDocument();
  });
});

describe('AgentList — 항목 ⋯ 메뉴', () => {
  it('F6: 즐겨찾기에 추가하면 메뉴가 닫히고 항목이 즐겨찾기 그룹으로 옮겨진다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '회의록 정리 메뉴' }));
    await userEvent.click(screen.getByRole('menuitem', { name: '즐겨찾기에 추가' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /즐겨찾기 2/ })).toBeInTheDocument(),
    );
    expect(screen.getByRole('button', { name: /그 외 2/ })).toBeInTheDocument();
  });

  it('F7: 실패하면 되돌리고 한 줄 안내를 띄운다', async () => {
    server.use(
      http.put('*/api/v1/agents/:agentId/favorite', () =>
        HttpResponse.json({ detail: 'boom' }, { status: 500 }),
      ),
    );
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '회의록 정리 메뉴' }));
    await userEvent.click(screen.getByRole('menuitem', { name: '즐겨찾기에 추가' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('변경하지 못했습니다. 다시 시도하세요.');
    expect(screen.getByRole('button', { name: /즐겨찾기 1/ })).toBeInTheDocument();
  });

  it('F8: 폴더를 체크하면 메뉴가 열린 채로 남고, 체크 집합을 보낸다', async () => {
    // 기본 핸들러(상태 갱신)를 그대로 두고 요청 본문만 엿본다
    const bodies: unknown[] = [];
    const listener = ({ request }: { request: Request }) => {
      if (request.method === 'PUT' && request.url.endsWith('/folders')) {
        void request.clone().json().then((b) => bodies.push(b));
      }
    };
    server.events.on('request:start', listener);
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '금리 비교 분석가 메뉴' }));
    const menu = screen.getByRole('menu');
    expect(within(menu).getByRole('menuitemcheckbox', { name: '심사' })).toHaveAttribute('aria-checked', 'true');
    await userEvent.click(within(menu).getByRole('menuitemcheckbox', { name: '마케팅' }));
    expect(screen.getByRole('menu')).toBeInTheDocument();
    // 낙관적 갱신은 진행 중 조회 취소(await) 뒤에 적용된다
    await waitFor(() =>
      expect(within(screen.getByRole('menu')).getByRole('menuitemcheckbox', { name: '마케팅' })).toHaveAttribute(
        'aria-checked',
        'true',
      ),
    );
    await waitFor(() => expect(bodies).toEqual([{ folder_ids: ['F1', 'F2'] }]));
    server.events.removeListener('request:start', listener);
  });

  it('F8b: 그 외 항목을 폴더에 넣어 그룹이 바뀌어도 메뉴는 닫히지 않는다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '회의록 정리 메뉴' }));
    await userEvent.click(screen.getByRole('menuitemcheckbox', { name: '마케팅' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /마케팅 1/ })).toBeInTheDocument());
    expect(screen.getByRole('menu')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('menuitemcheckbox', { name: '심사' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /심사 2/ })).toBeInTheDocument());
  });

  it('F9: 키보드로 열고 Escape 로 닫으면 트리거로 포커스가 돌아온다', async () => {
    await renderLive();
    const trigger = screen.getByRole('button', { name: '회의록 정리 메뉴' });
    trigger.focus();
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('menuitem', { name: '즐겨찾기에 추가' })).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('메뉴의 새 폴더 만들기는 폴더를 만들고 그 에이전트를 바로 넣는다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '회의록 정리 메뉴' }));
    await userEvent.click(screen.getByRole('menuitem', { name: '새 폴더 만들기' }));
    await userEvent.type(screen.getByRole('textbox', { name: '새 폴더 이름' }), '회의{Enter}');
    await waitFor(() => expect(screen.getByRole('button', { name: /회의 1/ })).toBeInTheDocument());
  });

  it('즐겨찾기이면서 폴더에 있으면 안내 문구를 보여 준다', async () => {
    seedAgentLibrary({
      agents: [
        mockSidebarAgent({ agent_id: 'x', name: '금리 비교 분석가', is_favorite: true, folder_ids: ['F1'] }),
        mockSidebarAgent({ agent_id: 'y', name: '회의록 정리' }),
      ],
      folders: FOLDERS,
    });
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '금리 비교 분석가 메뉴' }));
    expect(screen.getByText('즐겨찾기에 있어 폴더에는 표시되지 않습니다')).toBeInTheDocument();
  });
});

describe('AgentList — 폴더 관리', () => {
  it('[+폴더]로 폴더를 만든다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '새 폴더' }));
    await userEvent.type(screen.getByRole('textbox', { name: '새 폴더 이름' }), '보고서{Enter}');
    expect(await screen.findByRole('button', { name: /보고서 0/ })).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: '새 폴더 이름' })).not.toBeInTheDocument();
  });

  it('F10: 같은 이름이면 서버 사유를 입력칸 아래에 보여 준다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '새 폴더' }));
    await userEvent.type(screen.getByRole('textbox', { name: '새 폴더 이름' }), '심사{Enter}');
    expect(await screen.findByRole('alert')).toHaveTextContent('같은 이름의 폴더가 이미 있습니다');
    expect(screen.getByRole('textbox', { name: '새 폴더 이름' })).toBeInTheDocument();
  });

  it('폴더 이름 입력칸은 30자까지만 받고 Escape 로 취소한다', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '새 폴더' }));
    const input = screen.getByRole('textbox', { name: '새 폴더 이름' });
    expect(input).toHaveAttribute('maxLength', '30');
    await userEvent.type(input, 'abc{Escape}');
    expect(screen.queryByRole('textbox', { name: '새 폴더 이름' })).not.toBeInTheDocument();
  });

  it('폴더 ⋯ → 이름 변경', async () => {
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '심사 폴더 메뉴' }));
    await userEvent.click(screen.getByRole('menuitem', { name: '이름 변경' }));
    const input = screen.getByRole('textbox', { name: '폴더 이름 변경' });
    await userEvent.clear(input);
    await userEvent.type(input, '심사 2팀{Enter}');
    expect(await screen.findByRole('button', { name: /심사 2팀 1/ })).toBeInTheDocument();
  });

  it('F11: 폴더 ⋯ → 삭제 → 확인하면 폴더만 사라지고 에이전트는 그 외로 간다', async () => {
    useLayoutStore.setState({ collapsedAgentGroups: ['folder:F1'] });
    await renderLive();
    await userEvent.click(screen.getByRole('button', { name: '심사 폴더 메뉴' }));
    await userEvent.click(screen.getByRole('menuitem', { name: '삭제' }));
    expect(screen.getByText(/폴더만 삭제되고 안의 에이전트는 그대로 남습니다/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '삭제' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: /^심사/ })).not.toBeInTheDocument());
    expect(screen.getByText('금리 비교 분석가')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /그 외 4/ })).toBeInTheDocument();
    await waitFor(() => expect(useLayoutStore.getState().collapsedAgentGroups).toEqual([]));
  });
});

describe('AgentList — 항목 (기존 동작 유지)', () => {
  it('AL4: 항목을 누르면 onSelectAgent 호출 후 /chatpage로 이동한다', async () => {
    const { onSelectAgent } = renderStatic();
    await userEvent.click(screen.getByText('회의록 정리'));
    expect(onSelectAgent).toHaveBeenCalledWith('o2');
    expect(screen.getByTestId('location')).toHaveTextContent('/chatpage');
  });

  it('AL5: 선택된 항목은 aria-current="true"를 가진다', () => {
    renderStatic({ selectedAgentId: 'o2' });
    expect(screen.getByText('회의록 정리').closest('button')!).toHaveAttribute('aria-current', 'true');
    expect(screen.getByText('FAQ 생성기').closest('button')!).not.toHaveAttribute('aria-current');
  });

  it('AL6: showAvatar에 따라 첫 글자 아바타를 표시하거나 숨긴다', () => {
    const { unmount } = render(
      withProviders(<AgentList agents={AGENTS} selectedAgentId={null} onSelectAgent={vi.fn()} showAvatar />),
    );
    expect(within(screen.getByText('회의록 정리').closest('button')!).getByText('회')).toBeInTheDocument();
    unmount();
    render(
      withProviders(<AgentList agents={AGENTS} selectedAgentId={null} onSelectAgent={vi.fn()} showAvatar={false} />),
    );
    expect(within(screen.getByText('회의록 정리').closest('button')!).queryByText('회')).not.toBeInTheDocument();
  });

  it('AL7: 설명이 있으면 2줄, 비어 있으면 이름만 표시하고 설명은 title로 제공한다', () => {
    renderStatic();
    expect(screen.getByText('금리 비교표')).toBeInTheDocument();
    expect(screen.getByText('금리 비교 분석가').closest('button')!).toHaveAttribute('title', '금리 비교표');
    const noDesc = screen.getByText('회의록 정리').closest('button')!;
    expect(noDesc.querySelectorAll('[data-slot="agent-desc"]')).toHaveLength(0);
  });

  it('AL7b: 즐겨찾기 항목은 별 아이콘을 표시한다', () => {
    renderStatic();
    expect(within(screen.getByText('여신 심사 보조').closest('button')!).getByLabelText('즐겨찾기')).toBeInTheDocument();
  });

  it('AL10: 이름이 비어 있으면 아바타에 ?를 표시한다', () => {
    render(
      withProviders(
        <AgentList
          agents={[mockSidebarAgent({ agent_id: 'x', name: '  ', description: '이름 없음' })]}
          selectedAgentId={null}
          onSelectAgent={vi.fn()}
          showAvatar
        />,
      ),
    );
    expect(within(screen.getByText('이름 없음').closest('button')!).getByText('?')).toBeInTheDocument();
  });
});

describe('AgentList — 헤더와 상태', () => {
  it('AL8: onRetry가 있으면 새로고침 버튼이 호출하고, 없으면 버튼이 없다', async () => {
    const onRetry = vi.fn();
    const { unmount } = render(
      withProviders(<AgentList agents={AGENTS} selectedAgentId={null} onSelectAgent={vi.fn()} onRetry={onRetry} />),
    );
    await userEvent.click(screen.getByRole('button', { name: '에이전트 목록 새로고침' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    unmount();
    renderStatic();
    expect(screen.queryByRole('button', { name: '에이전트 목록 새로고침' })).not.toBeInTheDocument();
  });

  it('AL9: 로딩·오류·빈 상태를 기존 문구로 표시한다 (빈 상태에는 검색·새 폴더 없음)', async () => {
    const { unmount } = render(
      withProviders(<AgentList agents={[]} selectedAgentId={null} onSelectAgent={vi.fn()} isLoading />),
    );
    expect(screen.getByRole('status', { name: '불러오는 중' })).toBeInTheDocument();
    unmount();

    const onRetry = vi.fn();
    const r2 = render(
      withProviders(<AgentList agents={[]} selectedAgentId={null} onSelectAgent={vi.fn()} isError onRetry={onRetry} />),
    );
    expect(screen.getByText('에이전트 목록을 불러오지 못했습니다')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '다시 시도' }));
    expect(onRetry).toHaveBeenCalled();
    r2.unmount();

    renderStatic({ agents: [] });
    expect(screen.getByText('등록된 에이전트가 없습니다')).toBeInTheDocument();
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '새 폴더' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '에이전트 만들기' }));
    expect(screen.getByTestId('location')).toHaveTextContent('/agent-builder');
  });
});
