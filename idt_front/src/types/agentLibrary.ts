// Design Ref: sidebar-agent-folders §4.2, §5.2 — 사이드바 즐겨찾기·폴더 API 계약과 그룹 키.
// 백엔드 SoT: idt/src/application/agent_folder/schemas.py
import type { MyAgent } from '@/types/agent';

/** 고정 그룹 키. 폴더 그룹 키는 `${FOLDER_GROUP_PREFIX}${folder_id}` 형식이다. */
export const SIDEBAR_GROUP = {
  FAVORITE: 'favorite',
  OTHER: 'other',
} as const;
export type SidebarStaticGroupKey = (typeof SIDEBAR_GROUP)[keyof typeof SIDEBAR_GROUP];

export const FOLDER_GROUP_PREFIX = 'folder:' as const;
export type SidebarFolderGroupKey = `${typeof FOLDER_GROUP_PREFIX}${string}`;
export type SidebarGroupKey = SidebarStaticGroupKey | SidebarFolderGroupKey;

export type SidebarGroupKind = 'favorite' | 'folder' | 'other';

/** 백엔드 FolderNamePolicy.MAX_LENGTH 와 같다 */
export const FOLDER_NAME_MAX_LENGTH = 30;

/** MyAgent 상속 — 채팅 헤더의 toAgentSummary()가 그대로 동작한다. is_pinned는 is_favorite와 같은 값. */
export interface SidebarAgent extends MyAgent {
  is_favorite: boolean;
  folder_ids: string[];
}

export interface SidebarFolder {
  folder_id: string;
  name: string;
  created_at: string;
}

export interface SidebarLibraryResponse {
  agents: SidebarAgent[];
  folders: SidebarFolder[];
  total: number;
  /** 서버 상한(500)을 넘어 잘렸는지 */
  truncated: boolean;
}

export interface FavoriteResponse {
  agent_id: string;
  is_favorite: boolean;
}

export interface SetAgentFoldersRequest {
  folder_ids: string[];
}

export interface AgentFoldersResponse {
  agent_id: string;
  folder_ids: string[];
}

export interface FolderNameRequest {
  name: string;
}

export type FolderResponse = SidebarFolder;

export interface SidebarGroup {
  key: SidebarGroupKey;
  kind: SidebarGroupKind;
  label: string;
  folderId?: string;
  agents: SidebarAgent[];
}
