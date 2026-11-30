// Design Ref: sidebar-agent-folders §5.1, §5.3 — 에이전트 항목 ⋯ 메뉴 본문.
// AgentList 가 하나만 띄운다: 폴더 지정으로 항목이 다른 그룹으로 옮겨져도 메뉴가 열린 채 남아야 해서
// 항목(행) 안에 두지 않는다. agent 는 매 렌더 최신 캐시 값이 들어온다.
// 변경 훅은 AgentList 가 갖는다 — 메뉴가 닫힌(언마운트된) 뒤에도 실패 안내 콜백이 불려야 하기 때문.
import { useState } from 'react';
import { Check, FolderPlus, Star } from 'lucide-react';
import SidebarMenuPopover from '@/components/layout/sidebar/SidebarMenuPopover';
import FolderNameInput from '@/components/layout/sidebar/FolderNameInput';
import { cn } from '@/utils/cn';
import type { SidebarAgent, SidebarFolder } from '@/types/agentLibrary';

interface AgentItemMenuProps {
  agent: SidebarAgent;
  folders: SidebarFolder[];
  anchor: HTMLElement;
  onClose: () => void;
  onToggleFavorite: () => void;
  onToggleFolder: (folderId: string) => void;
  /** 새 폴더를 만들고 이 에이전트를 넣는다. 422 는 reject 로 돌려 입력칸이 사유를 보여 준다 */
  onCreateFolder: (name: string) => Promise<unknown>;
}

const itemClass =
  'flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-sidebar-fg transition-colors hover:bg-sidebar-hover focus:bg-sidebar-hover focus:outline-none';

const AgentItemMenu = ({
  agent,
  folders,
  anchor,
  onClose,
  onToggleFavorite,
  onToggleFolder,
  onCreateFolder,
}: AgentItemMenuProps) => {
  const [creating, setCreating] = useState(false);

  return (
    <SidebarMenuPopover anchor={anchor} onClose={onClose} label={`${agent.name} 정리`}>
      <button
        type="button"
        role="menuitem"
        onClick={() => {
          onToggleFavorite();
          onClose();
        }}
        className={itemClass}
      >
        <Star
          className={cn('h-3.5 w-3.5', agent.is_favorite && 'fill-current text-brand-400')}
          strokeWidth={1.75}
          aria-hidden="true"
        />
        {agent.is_favorite ? '즐겨찾기 해제' : '즐겨찾기에 추가'}
      </button>
      <div role="separator" className="my-1 border-t border-sidebar-border" />
      <p className="px-3 py-1 text-xs font-medium text-sidebar-fg-muted">폴더</p>
      {folders.map((folder) => {
        const checked = agent.folder_ids.includes(folder.folder_id);
        return (
          <button
            key={folder.folder_id}
            type="button"
            role="menuitemcheckbox"
            aria-checked={checked}
            onClick={() => onToggleFolder(folder.folder_id)}
            className={itemClass}
          >
            <span
              aria-hidden="true"
              className={cn(
                'flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-sm border',
                checked ? 'border-brand-500 bg-brand-500' : 'border-sidebar-fg-muted',
              )}
            >
              {checked && <Check className="h-2.5 w-2.5 text-white" strokeWidth={3} />}
            </span>
            <span className="truncate">{folder.name}</span>
          </button>
        );
      })}
      {creating ? (
        <FolderNameInput
          ariaLabel="새 폴더 이름"
          onSubmit={async (name) => {
            await onCreateFolder(name);
            setCreating(false);
          }}
          onCancel={() => setCreating(false)}
        />
      ) : (
        <button type="button" role="menuitem" onClick={() => setCreating(true)} className={itemClass}>
          <FolderPlus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />새 폴더 만들기
        </button>
      )}
      {agent.is_favorite && agent.folder_ids.length > 0 && (
        <p className="px-3 pb-1 pt-1.5 text-xs text-sidebar-fg-muted">
          즐겨찾기에 있어 폴더에는 표시되지 않습니다
        </p>
      )}
    </SidebarMenuPopover>
  );
};

export default AgentItemMenu;
