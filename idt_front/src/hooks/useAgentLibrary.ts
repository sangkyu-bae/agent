// Design Ref: sidebar-agent-folders §2.2, §6.2 — 사이드바 라이브러리 조회와 정리 조작.
// 즐겨찾기·폴더 지정·폴더 삭제는 낙관적 갱신(실패 시 되돌림), 생성·이름 변경은 서버 검증(422) 후 반영.
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { agentLibraryService } from '@/services/agentLibraryService';
import { queryKeys } from '@/lib/queryKeys';
import type { ApiError } from '@/services/api/ApiError';
import type {
  AgentFoldersResponse,
  FavoriteResponse,
  FolderResponse,
  SidebarAgent,
  SidebarFolder,
  SidebarLibraryResponse,
} from '@/types/agentLibrary';

const libraryKey = queryKeys.agent.library();

type Snapshot = { previous?: SidebarLibraryResponse };

const sortFolders = (folders: SidebarFolder[]) =>
  [...folders].sort((a, b) => a.name.localeCompare(b.name));

const updateLibrary = (
  queryClient: QueryClient,
  update: (data: SidebarLibraryResponse) => SidebarLibraryResponse,
) => queryClient.setQueryData<SidebarLibraryResponse>(libraryKey, (old) => (old ? update(old) : old));

const updateAgent = (
  queryClient: QueryClient,
  agentId: string,
  patch: (agent: SidebarAgent) => SidebarAgent,
) =>
  updateLibrary(queryClient, (data) => ({
    ...data,
    agents: data.agents.map((a) => (a.agent_id === agentId ? patch(a) : a)),
  }));

/** 낙관적 갱신 공통: 진행 중 조회 취소 → 스냅샷 → 적용. 실패 시 스냅샷 복원, 끝나면 재조회. */
const optimistic = <TVars>(queryClient: QueryClient, apply: (vars: TVars) => void) => ({
  onMutate: async (vars: TVars): Promise<Snapshot> => {
    await queryClient.cancelQueries({ queryKey: libraryKey });
    const previous = queryClient.getQueryData<SidebarLibraryResponse>(libraryKey);
    apply(vars);
    return { previous };
  },
  onError: (_err: ApiError, _vars: TVars, context: Snapshot | undefined) => {
    if (context?.previous) queryClient.setQueryData(libraryKey, context.previous);
  },
  onSettled: () => queryClient.invalidateQueries({ queryKey: libraryKey }),
});

export const useAgentLibrary = () =>
  useQuery({
    queryKey: libraryKey,
    queryFn: agentLibraryService.getSidebar,
  });

interface ToggleFavoriteVars {
  agentId: string;
  isFavorite: boolean;
}

export const useToggleFavorite = () => {
  const queryClient = useQueryClient();
  return useMutation<FavoriteResponse, ApiError, ToggleFavoriteVars, Snapshot>({
    mutationFn: ({ agentId, isFavorite }) => agentLibraryService.setFavorite(agentId, isFavorite),
    ...optimistic<ToggleFavoriteVars>(queryClient, ({ agentId, isFavorite }) =>
      updateAgent(queryClient, agentId, (a) => ({
        ...a,
        is_favorite: isFavorite,
        is_pinned: isFavorite,
      })),
    ),
  });
};

interface SetAgentFoldersVars {
  agentId: string;
  folderIds: string[];
}

export const useSetAgentFolders = () => {
  const queryClient = useQueryClient();
  return useMutation<AgentFoldersResponse, ApiError, SetAgentFoldersVars, Snapshot>({
    mutationFn: ({ agentId, folderIds }) => agentLibraryService.setAgentFolders(agentId, folderIds),
    ...optimistic<SetAgentFoldersVars>(queryClient, ({ agentId, folderIds }) =>
      updateAgent(queryClient, agentId, (a) => ({ ...a, folder_ids: [...folderIds] })),
    ),
  });
};

export const useCreateFolder = () => {
  const queryClient = useQueryClient();
  return useMutation<FolderResponse, ApiError, string>({
    mutationFn: (name) => agentLibraryService.createFolder(name),
    onSuccess: (folder) =>
      updateLibrary(queryClient, (data) => ({
        ...data,
        folders: sortFolders([...data.folders, folder]),
      })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: libraryKey }),
  });
};

interface RenameFolderVars {
  folderId: string;
  name: string;
}

export const useRenameFolder = () => {
  const queryClient = useQueryClient();
  return useMutation<FolderResponse, ApiError, RenameFolderVars>({
    mutationFn: ({ folderId, name }) => agentLibraryService.renameFolder(folderId, name),
    onSuccess: (folder) =>
      updateLibrary(queryClient, (data) => ({
        ...data,
        folders: sortFolders(
          data.folders.map((f) => (f.folder_id === folder.folder_id ? folder : f)),
        ),
      })),
    onSettled: () => queryClient.invalidateQueries({ queryKey: libraryKey }),
  });
};

export const useDeleteFolder = () => {
  const queryClient = useQueryClient();
  return useMutation<void, ApiError, string, Snapshot>({
    mutationFn: (folderId) => agentLibraryService.deleteFolder(folderId),
    // Plan FR-08: 폴더와 소속만 지운다 — 에이전트는 남는다
    ...optimistic<string>(queryClient, (folderId) =>
      updateLibrary(queryClient, (data) => ({
        ...data,
        folders: data.folders.filter((f) => f.folder_id !== folderId),
        agents: data.agents.map((a) =>
          a.folder_ids.includes(folderId)
            ? { ...a, folder_ids: a.folder_ids.filter((id) => id !== folderId) }
            : a,
        ),
      })),
    ),
  });
};
