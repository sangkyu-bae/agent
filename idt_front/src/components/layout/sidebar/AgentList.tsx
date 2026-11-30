// Design Ref: sidebar-agent-list §5 — 2줄 압축 항목 + 그룹 접기(persist) + 헤더 새로고침.
// Design Ref: sidebar-agent-folders §5 — 그룹은 즐겨찾기 → 폴더(이름순) → 그 외. 출처는 항목 배지로 표시.
// 검색·항목 ⋯ 메뉴(즐겨찾기·폴더 지정)·폴더 ⋯ 메뉴(이름 변경·삭제)·새 폴더. 로딩·오류·빈 상태 문구와 항목 클릭 동작은 기존과 같다.
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ChevronDown, Folder, FolderPlus, MoreHorizontal, RotateCw, Search, Sparkles, Star, X } from 'lucide-react';
import { useLayoutStore } from '@/store/layoutStore';
import { SHOW_AGENT_AVATAR } from '@/constants/sidebar';
import {
  useCreateFolder,
  useDeleteFolder,
  useRenameFolder,
  useSetAgentFolders,
  useToggleFavorite,
} from '@/hooks/useAgentLibrary';
import { folderGroupKey } from '@/utils/sidebarGroups';
import AgentItemMenu from '@/components/layout/sidebar/AgentItemMenu';
import FolderHeaderMenu from '@/components/layout/sidebar/FolderHeaderMenu';
import FolderNameInput from '@/components/layout/sidebar/FolderNameInput';
import { buildSidebarGroups } from '@/utils/sidebarGroups';
import { cn } from '@/utils/cn';
import type { SidebarAgent, SidebarFolder, SidebarGroup } from '@/types/agentLibrary';

interface AgentListProps {
  agents: SidebarAgent[];
  folders?: SidebarFolder[];
  /** 서버 상한(500)을 넘어 잘렸는지 */
  truncated?: boolean;
  selectedAgentId: string | null;
  onSelectAgent: (id: string) => void;
  isLoading?: boolean;
  isError?: boolean;
  onRetry?: () => void;
  /** 이름 첫 글자 아바타. 기본값은 SHOW_AGENT_AVATAR 상수 */
  showAvatar?: boolean;
}

const NOTICE_MS = 4000;
const CHANGE_FAILED = '변경하지 못했습니다. 다시 시도하세요.';
const DELETE_FAILED = '폴더를 삭제하지 못했습니다. 다시 시도하세요.';

const SOURCE_BADGE: Partial<Record<SidebarAgent['source_type'], string>> = {
  subscribed: '구독',
  forked: '포크',
};

interface AgentRowProps {
  agent: SidebarAgent;
  isSelected: boolean;
  showAvatar: boolean;
  isMenuOpen: boolean;
  onClick: () => void;
  onOpenMenu: (anchor: HTMLElement) => void;
}

const AgentRow = ({ agent, isSelected, showAvatar, isMenuOpen, onClick, onOpenMenu }: AgentRowProps) => {
  const badge = SOURCE_BADGE[agent.source_type];
  return (
    <div className="group relative flex items-start">
      <button
        type="button"
        onClick={onClick}
        title={agent.description || undefined}
        aria-current={isSelected ? 'true' : undefined}
        className={cn(
          'relative flex min-w-0 flex-1 items-start gap-2.5 rounded-md py-1.5 pl-3 pr-8 text-left transition-colors duration-150',
          isSelected ? 'bg-sidebar-active' : 'hover:bg-sidebar-hover',
        )}
      >
        {isSelected && (
          <span
            aria-hidden="true"
            className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-linear-to-b from-brand-500 to-brand-800"
          />
        )}
        {showAvatar && (
          <span
            aria-hidden="true"
            className="mt-0.5 flex h-5.5 w-5.5 shrink-0 items-center justify-center rounded-md bg-brand-500/15 text-xs font-semibold text-brand-300"
          >
            {agent.name.trim().charAt(0) || '?'}
          </span>
        )}
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1">
            <span className="truncate text-sm font-medium leading-snug text-sidebar-fg">{agent.name}</span>
            {agent.is_favorite && (
              <Star className="h-3 w-3 shrink-0 fill-current text-brand-400" aria-label="즐겨찾기" />
            )}
            {badge && (
              <span className="shrink-0 rounded px-1 text-[10px] leading-4 text-sidebar-fg-muted ring-1 ring-sidebar-border">
                {badge}
              </span>
            )}
          </span>
          {agent.description && (
            <span data-slot="agent-desc" className="block truncate text-xs leading-snug text-sidebar-fg-muted">
              {agent.description}
            </span>
          )}
        </span>
      </button>
      <button
        type="button"
        aria-label={`${agent.name} 메뉴`}
        aria-haspopup="menu"
        aria-expanded={isMenuOpen}
        onClick={(e) => onOpenMenu(e.currentTarget)}
        className={cn(
          'absolute right-1 top-1.5 flex h-6 w-6 items-center justify-center rounded-md text-sidebar-fg-muted transition-opacity hover:bg-sidebar-active hover:text-sidebar-fg focus:opacity-100',
          isMenuOpen ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
        )}
      >
        <MoreHorizontal className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
      </button>
    </div>
  );
};

const GroupIcon = ({ kind }: { kind: SidebarGroup['kind'] }) => {
  if (kind === 'favorite') return <Star className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />;
  if (kind === 'folder') return <Folder className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />;
  return null;
};

const AgentList = ({
  agents,
  folders = [],
  truncated = false,
  selectedAgentId,
  onSelectAgent,
  isLoading = false,
  isError = false,
  onRetry,
  showAvatar = SHOW_AGENT_AVATAR,
}: AgentListProps) => {
  const navigate = useNavigate();
  const collapsedGroups = useLayoutStore((s) => s.collapsedAgentGroups);
  const toggleAgentGroup = useLayoutStore((s) => s.toggleAgentGroup);
  const removeAgentGroup = useLayoutStore((s) => s.removeAgentGroup);
  // 변경 훅은 항상 마운트돼 있는 여기 둔다: 메뉴·폴더 제목은 낙관적 갱신으로 곧바로 사라질 수 있어
  // 거기서 mutate 하면 onError·onSuccess 콜백이 불리지 않는다.
  const toggleFavorite = useToggleFavorite();
  const setAgentFolders = useSetAgentFolders();
  const createFolder = useCreateFolder();
  const renameFolder = useRenameFolder();
  const deleteFolder = useDeleteFolder();

  const [search, setSearch] = useState('');
  const [creatingFolder, setCreatingFolder] = useState(false);
  const [renamingFolderId, setRenamingFolderId] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ agentId: string; anchor: HTMLElement } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const searching = search.trim().length > 0;
  const groups = useMemo(() => buildSidebarGroups(agents, folders, search), [agents, folders, search]);
  const menuAgent = menu ? agents.find((a) => a.agent_id === menu.agentId) : undefined;

  const handleToggleFavorite = (agent: SidebarAgent) =>
    toggleFavorite.mutate(
      { agentId: agent.agent_id, isFavorite: !agent.is_favorite },
      { onError: () => setNotice(CHANGE_FAILED) },
    );

  const handleSetFolders = (agentId: string, folderIds: string[]) =>
    setAgentFolders.mutate({ agentId, folderIds }, { onError: () => setNotice(CHANGE_FAILED) });

  const handleToggleFolder = (agent: SidebarAgent, folderId: string) =>
    handleSetFolders(
      agent.agent_id,
      agent.folder_ids.includes(folderId)
        ? agent.folder_ids.filter((id) => id !== folderId)
        : [...agent.folder_ids, folderId],
    );

  const handleCreateFolderFor = async (agent: SidebarAgent, name: string) => {
    const folder = await createFolder.mutateAsync(name);
    handleSetFolders(agent.agent_id, [...agent.folder_ids, folder.folder_id]);
  };

  const handleDeleteFolder = (folderId: string) =>
    deleteFolder.mutate(folderId, {
      onSuccess: () => removeAgentGroup(folderGroupKey(folderId)),
      onError: () => setNotice(DELETE_FAILED),
    });

  const renderGroupHeader = (group: SidebarGroup, isCollapsed: boolean) => {
    if (group.folderId && renamingFolderId === group.folderId) {
      const folderId = group.folderId;
      return (
        <FolderNameInput
          initialValue={group.label}
          ariaLabel="폴더 이름 변경"
          onSubmit={async (name) => {
            await renameFolder.mutateAsync({ folderId, name });
            setRenamingFolderId(null);
          }}
          onCancel={() => setRenamingFolderId(null)}
        />
      );
    }
    return (
      <div className="group flex items-center pr-1">
        <button
          type="button"
          onClick={() => toggleAgentGroup(group.key)}
          aria-expanded={!isCollapsed}
          className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-sidebar-fg-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg"
        >
          <ChevronDown
            className={cn('h-3 w-3 shrink-0 transition-transform duration-150', isCollapsed && '-rotate-90')}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <GroupIcon kind={group.kind} />
          <span className="truncate">{group.label}</span>{' '}
          <span className="tabular-nums">{group.agents.length}</span>
        </button>
        {group.folderId && (
          <FolderHeaderMenu
            folderName={group.label}
            onRename={() => setRenamingFolderId(group.folderId ?? null)}
            onDelete={() => group.folderId && handleDeleteFolder(group.folderId)}
          />
        )}
      </div>
    );
  };

  const renderBody = () => {
    if (isError) {
      return (
        <div className="mt-4 rounded-xl border border-danger/30 bg-danger/10 px-4 py-3 text-center">
          <p className="text-xs text-danger-border">에이전트 목록을 불러오지 못했습니다</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 rounded-md border border-sidebar-border px-3 py-1 text-xs text-sidebar-fg-muted transition-colors hover:bg-sidebar-hover hover:text-sidebar-fg"
            >
              다시 시도
            </button>
          )}
        </div>
      );
    }
    if (isLoading) {
      return (
        <div className="space-y-1" aria-label="불러오는 중" role="status">
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex w-full flex-col items-start rounded-md px-3 py-2">
              <span className="h-3 w-3/4 animate-pulse rounded-md bg-sidebar-active" />
              <span className="mt-2 h-2 w-1/2 animate-pulse rounded-md bg-sidebar-hover" />
            </div>
          ))}
        </div>
      );
    }
    if (agents.length === 0) {
      return (
        <div className="mt-6 text-center">
          <p className="text-xs text-sidebar-fg-muted">등록된 에이전트가 없습니다</p>
          <button
            type="button"
            onClick={() => navigate('/agent-builder')}
            className="mt-3 rounded-md border border-brand-500/40 px-3 py-1.5 text-xs text-brand-300 transition-colors hover:bg-brand-500/10"
          >
            에이전트 만들기
          </button>
        </div>
      );
    }
    return (
      <>
        <div className="relative mb-1.5 px-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-sidebar-fg-muted"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="에이전트 검색"
            aria-label="에이전트 검색"
            className="w-full rounded-md border border-sidebar-border bg-transparent py-1 pl-7 pr-7 text-sm text-sidebar-fg placeholder:text-sidebar-fg-muted focus:border-brand-500 focus:outline-none [&::-webkit-search-cancel-button]:hidden"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch('')}
              aria-label="검색어 지우기"
              className="absolute right-2 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-sidebar-fg-muted hover:text-sidebar-fg"
            >
              <X className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
            </button>
          )}
        </div>
        {creatingFolder && (
          <FolderNameInput
            ariaLabel="새 폴더 이름"
            onSubmit={async (name) => {
              await createFolder.mutateAsync(name);
              setCreatingFolder(false);
            }}
            onCancel={() => setCreatingFolder(false)}
          />
        )}
        {searching && groups.length === 0 && (
          <p className="mt-4 text-center text-xs text-sidebar-fg-muted">검색 결과가 없습니다</p>
        )}
        {groups.map((group) => {
          // 검색 중에는 접힌 그룹도 펼쳐 보인다 (접기 상태 자체는 그대로)
          const isCollapsed = !searching && collapsedGroups.includes(group.key);
          return (
            <div key={group.key} className="mb-1.5">
              {renderGroupHeader(group, isCollapsed)}
              {!isCollapsed && (
                <div className="mt-0.5 space-y-px">
                  {group.agents.length === 0 && (
                    <p className="py-1 pl-7 text-xs text-sidebar-fg-muted">비어 있음</p>
                  )}
                  {group.agents.map((agent) => (
                    <AgentRow
                      key={agent.agent_id}
                      agent={agent}
                      isSelected={agent.agent_id === selectedAgentId}
                      showAvatar={showAvatar}
                      isMenuOpen={menu?.agentId === agent.agent_id}
                      onOpenMenu={(anchor) =>
                        setMenu((current) =>
                          current?.agentId === agent.agent_id ? null : { agentId: agent.agent_id, anchor },
                        )
                      }
                      onClick={() => {
                        onSelectAgent(agent.agent_id);
                        navigate('/chatpage');
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          );
        })}
        {truncated && (
          <p className="mt-2 px-2 text-xs text-sidebar-fg-muted">
            에이전트가 많아 500개까지만 표시합니다. 검색을 이용하세요.
          </p>
        )}
      </>
    );
  };

  return (
    <>
      <div className="flex items-center justify-between py-1 pl-4 pr-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-brand-400" strokeWidth={1.75} aria-hidden="true" />
          <span className="text-sm font-medium text-sidebar-fg">에이전트</span>
        </div>
        <div className="flex items-center">
          {!isLoading && !isError && agents.length > 0 && (
            <button
              type="button"
              onClick={() => setCreatingFolder(true)}
              aria-label="새 폴더"
              title="새 폴더"
              className="flex h-7 w-7 items-center justify-center rounded-md text-sidebar-fg-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg"
            >
              <FolderPlus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </button>
          )}
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              aria-label="에이전트 목록 새로고침"
              title="에이전트 목록 새로고침"
              className="flex h-7 w-7 items-center justify-center rounded-md text-sidebar-fg-muted transition-colors duration-150 hover:bg-sidebar-hover hover:text-sidebar-fg"
            >
              <RotateCw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
      {notice && (
        <p role="alert" className="mx-3 mb-1 rounded-md bg-danger/15 px-2 py-1 text-xs text-red-300">
          {notice}
        </p>
      )}
      <div className="mt-1 px-2">{renderBody()}</div>
      {menu && menuAgent && (
        <AgentItemMenu
          agent={menuAgent}
          folders={folders}
          anchor={menu.anchor}
          onClose={() => setMenu(null)}
          onToggleFavorite={() => handleToggleFavorite(menuAgent)}
          onToggleFolder={(folderId) => handleToggleFolder(menuAgent, folderId)}
          onCreateFolder={(name) => handleCreateFolderFor(menuAgent, name)}
        />
      )}
    </>
  );
};

export default AgentList;
