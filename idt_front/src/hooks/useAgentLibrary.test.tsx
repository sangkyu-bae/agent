import type { ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import {
  mockSidebarAgent,
  mockSidebarFolder,
  resetAgentLibrary,
  seedAgentLibrary,
} from '@/__tests__/mocks/agentLibraryMocks';
import {
  useAgentLibrary,
  useCreateFolder,
  useDeleteFolder,
  useRenameFolder,
  useSetAgentFolders,
  useToggleFavorite,
} from '@/hooks/useAgentLibrary';
import { queryKeys } from '@/lib/queryKeys';
import type { SidebarLibraryResponse } from '@/types/agentLibrary';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const setup = () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const cached = () => queryClient.getQueryData<SidebarLibraryResponse>(queryKeys.agent.library());
  return { queryClient, wrapper, cached };
};

/** 서버 응답을 늦춰 낙관적 갱신 직후의 캐시를 본다 */
const holdResponses = () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => {
    release = r;
  });
  return { gate, release };
};

beforeEach(() => {
  resetAgentLibrary();
  seedAgentLibrary({
    agents: [
      mockSidebarAgent({ agent_id: 'a1' }),
      mockSidebarAgent({ agent_id: 'a2', source_type: 'subscribed', folder_ids: ['F1'] }),
    ],
    folders: [mockSidebarFolder({ folder_id: 'F1', name: '심사' })],
  });
});

describe('useAgentLibrary', () => {
  it('사이드바 라이브러리를 agent.library 키로 받는다', async () => {
    const { wrapper, cached } = setup();
    const { result } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.agents.map((a) => a.agent_id)).toEqual(['a1', 'a2']);
    expect(result.current.data?.folders[0].name).toBe('심사');
    expect(cached()?.total).toBe(2);
  });
});

describe('useToggleFavorite — 낙관적 갱신', () => {
  it('F6: 응답 전에 캐시가 바뀌고 성공 후 유지된다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));

    const { gate, release } = holdResponses();
    server.use(
      http.put('*/api/v1/agents/:agentId/favorite', async ({ params }) => {
        await gate;
        return HttpResponse.json({ agent_id: params.agentId, is_favorite: true });
      }),
    );
    const { result } = renderHook(() => useToggleFavorite(), { wrapper });
    act(() => result.current.mutate({ agentId: 'a1', isFavorite: true }));

    await waitFor(() =>
      expect(cached()?.agents.find((a) => a.agent_id === 'a1')?.is_favorite).toBe(true),
    );
    expect(cached()?.agents.find((a) => a.agent_id === 'a1')?.is_pinned).toBe(true);
    release();
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
  });

  it('F7: 실패하면 원래 값으로 되돌린다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    server.use(
      http.put('*/api/v1/agents/:agentId/favorite', () =>
        HttpResponse.json({ detail: 'boom' }, { status: 500 }),
      ),
      // 실패 후 재조회도 원래 상태를 돌려준다
    );
    const { result } = renderHook(() => useToggleFavorite(), { wrapper });
    act(() => result.current.mutate({ agentId: 'a1', isFavorite: true }));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(cached()?.agents.find((a) => a.agent_id === 'a1')?.is_favorite).toBe(false);
  });
});

describe('useSetAgentFolders', () => {
  it('F8: 체크 집합을 본문으로 보내고 캐시에 즉시 반영한다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));

    let body: unknown;
    const { gate, release } = holdResponses();
    server.use(
      http.put('*/api/v1/agents/:agentId/folders', async ({ request, params }) => {
        body = await request.json();
        await gate;
        return HttpResponse.json({ agent_id: params.agentId, folder_ids: ['F1'] });
      }),
    );
    const { result } = renderHook(() => useSetAgentFolders(), { wrapper });
    act(() => result.current.mutate({ agentId: 'a1', folderIds: ['F1'] }));

    await waitFor(() =>
      expect(cached()?.agents.find((a) => a.agent_id === 'a1')?.folder_ids).toEqual(['F1']),
    );
    release();
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(body).toEqual({ folder_ids: ['F1'] });
  });

  it('실패(404)하면 되돌린다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    const { result } = renderHook(() => useSetAgentFolders(), { wrapper });
    act(() => result.current.mutate({ agentId: 'a2', folderIds: ['gone'] }));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error?.message).toBe('폴더를 찾을 수 없습니다');
    expect(cached()?.agents.find((a) => a.agent_id === 'a2')?.folder_ids).toEqual(['F1']);
  });
});

describe('폴더 생성·이름 변경·삭제', () => {
  it('생성 성공 시 캐시 폴더 목록에 이름순으로 넣고 새 폴더를 돌려준다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    const { result } = renderHook(() => useCreateFolder(), { wrapper });
    let created: { folder_id: string } | undefined;
    await act(async () => {
      created = await result.current.mutateAsync('마케팅');
    });
    expect(created?.folder_id).toBe('folder-new-1');
    expect(cached()?.folders.map((f) => f.name)).toEqual(['마케팅', '심사']);
  });

  it('F10: 같은 이름이면 422 사유 문구를 ApiError.message로 준다', async () => {
    const { wrapper } = setup();
    const { result } = renderHook(() => useCreateFolder(), { wrapper });
    act(() => result.current.mutate('심사'));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error?.message).toBe('같은 이름의 폴더가 이미 있습니다');
  });

  it('이름 변경 성공 시 캐시 이름을 바꾸고 다시 정렬한다', async () => {
    seedAgentLibrary({
      agents: [],
      folders: [
        mockSidebarFolder({ folder_id: 'F1', name: '가' }),
        mockSidebarFolder({ folder_id: 'F2', name: '나' }),
      ],
    });
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    const { result } = renderHook(() => useRenameFolder(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ folderId: 'F1', name: '하' });
    });
    expect(cached()?.folders.map((f) => f.name)).toEqual(['나', '하']);
  });

  it('F11: 삭제하면 폴더와 에이전트의 소속 ID를 캐시에서 즉시 뺀다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    const { result } = renderHook(() => useDeleteFolder(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync('F1');
    });
    expect(cached()?.folders).toEqual([]);
    expect(cached()?.agents.find((a) => a.agent_id === 'a2')?.folder_ids).toEqual([]);
    expect(cached()?.agents).toHaveLength(2);
  });

  it('삭제 실패 시 되돌린다', async () => {
    const { wrapper, cached } = setup();
    const { result: lib } = renderHook(() => useAgentLibrary(), { wrapper });
    await waitFor(() => expect(lib.current.isSuccess).toBe(true));
    server.use(
      http.delete('*/api/v1/agent-folders/:folderId', () =>
        HttpResponse.json({ detail: 'boom' }, { status: 500 }),
      ),
    );
    const { result } = renderHook(() => useDeleteFolder(), { wrapper });
    act(() => result.current.mutate('F1'));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(cached()?.folders.map((f) => f.folder_id)).toEqual(['F1']);
    expect(cached()?.agents.find((a) => a.agent_id === 'a2')?.folder_ids).toEqual(['F1']);
  });
});
