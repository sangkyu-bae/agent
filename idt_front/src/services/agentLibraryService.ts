// Design Ref: sidebar-agent-folders §4 — 사이드바 즐겨찾기·폴더 API.
import authApiClient from '@/services/api/authClient';
import { API_ENDPOINTS } from '@/constants/api';
import type {
  AgentFoldersResponse,
  FavoriteResponse,
  FolderResponse,
  SidebarLibraryResponse,
} from '@/types/agentLibrary';

export const agentLibraryService = {
  getSidebar: () =>
    authApiClient.get<SidebarLibraryResponse>(API_ENDPOINTS.AGENT_SIDEBAR).then((r) => r.data),

  setFavorite: (agentId: string, isFavorite: boolean) =>
    (isFavorite
      ? authApiClient.put<FavoriteResponse>(API_ENDPOINTS.AGENT_FAVORITE(agentId))
      : authApiClient.delete<FavoriteResponse>(API_ENDPOINTS.AGENT_FAVORITE(agentId))
    ).then((r) => r.data),

  setAgentFolders: (agentId: string, folderIds: string[]) =>
    authApiClient
      .put<AgentFoldersResponse>(API_ENDPOINTS.AGENT_FOLDERS(agentId), { folder_ids: folderIds })
      .then((r) => r.data),

  createFolder: (name: string) =>
    authApiClient
      .post<FolderResponse>(API_ENDPOINTS.AGENT_FOLDER_LIST, { name })
      .then((r) => r.data),

  renameFolder: (folderId: string, name: string) =>
    authApiClient
      .patch<FolderResponse>(API_ENDPOINTS.AGENT_FOLDER(folderId), { name })
      .then((r) => r.data),

  deleteFolder: (folderId: string) =>
    authApiClient.delete(API_ENDPOINTS.AGENT_FOLDER(folderId)).then(() => undefined),
};
