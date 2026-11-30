// Design Ref: sidebar-agent-folders §5.2 — 사이드바 그룹 규칙을 한곳에 모은 순수 함수.
import {
  FOLDER_GROUP_PREFIX,
  SIDEBAR_GROUP,
  type SidebarAgent,
  type SidebarFolder,
  type SidebarFolderGroupKey,
  type SidebarGroup,
  type SidebarGroupKey,
} from '@/types/agentLibrary';

const STATIC_KEYS: readonly string[] = Object.values(SIDEBAR_GROUP);

export const folderGroupKey = (folderId: string): SidebarFolderGroupKey =>
  `${FOLDER_GROUP_PREFIX}${folderId}`;

/** persist 복원값 검사용 — 알 수 없는 키(구 출처 그룹 키 포함)는 버린다. */
export const isSidebarGroupKey = (value: unknown): value is SidebarGroupKey =>
  typeof value === 'string' &&
  (STATIC_KEYS.includes(value) ||
    (value.startsWith(FOLDER_GROUP_PREFIX) && value.length > FOLDER_GROUP_PREFIX.length));

const matches = (agent: SidebarAgent, keyword: string) =>
  agent.name.toLowerCase().includes(keyword) ||
  (agent.description ?? '').toLowerCase().includes(keyword);

/**
 * 1. 검색어로 이름·설명을 거른다.
 * 2. 즐겨찾기가 폴더보다 우선한다 — 즐겨찾기면 폴더에 표시하지 않는다.
 * 3. 한 에이전트가 여러 폴더에 보일 수 있다.
 * 4. 그 외 = 즐겨찾기 아님 + 존재하는 폴더에 하나도 속하지 않음.
 * 5. 검색 중에는 빈 그룹을 모두 숨긴다. 검색이 없으면 폴더는 비어도 보이고 즐겨찾기·그 외는 숨긴다.
 */
export const buildSidebarGroups = (
  agents: SidebarAgent[],
  folders: SidebarFolder[],
  search: string,
): SidebarGroup[] => {
  const keyword = search.trim().toLowerCase();
  const searching = keyword.length > 0;
  const visible = searching ? agents.filter((a) => matches(a, keyword)) : agents;
  const folderIds = new Set(folders.map((f) => f.folder_id));

  const favorite: SidebarGroup = {
    key: SIDEBAR_GROUP.FAVORITE,
    kind: 'favorite',
    label: '즐겨찾기',
    agents: visible.filter((a) => a.is_favorite),
  };
  const folderGroups: SidebarGroup[] = folders.map((f) => ({
    key: folderGroupKey(f.folder_id),
    kind: 'folder',
    label: f.name,
    folderId: f.folder_id,
    agents: visible.filter((a) => !a.is_favorite && a.folder_ids.includes(f.folder_id)),
  }));
  const other: SidebarGroup = {
    key: SIDEBAR_GROUP.OTHER,
    kind: 'other',
    label: '그 외',
    agents: visible.filter((a) => !a.is_favorite && !a.folder_ids.some((id) => folderIds.has(id))),
  };

  return [favorite, ...folderGroups, other].filter((g) =>
    g.agents.length > 0 ? true : !searching && g.kind === 'folder',
  );
};
