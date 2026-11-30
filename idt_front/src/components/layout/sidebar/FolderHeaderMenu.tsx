// Design Ref: sidebar-agent-folders §5.3 — 폴더 제목 ⋯ 메뉴: 이름 변경 진입, 삭제(확인 단계).
// 삭제 실행은 AgentList 가 맡는다 — 낙관적 갱신으로 이 컴포넌트가 바로 사라져도 후처리가 불려야 하기 때문.
import { useCallback, useState } from 'react';
import { MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import ConfirmDialog from '@/components/common/ConfirmDialog';
import SidebarMenuPopover from '@/components/layout/sidebar/SidebarMenuPopover';
import { cn } from '@/utils/cn';

interface FolderHeaderMenuProps {
  folderName: string;
  onRename: () => void;
  onDelete: () => void;
}

const itemClass =
  'flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm transition-colors hover:bg-sidebar-hover focus:bg-sidebar-hover focus:outline-none';

const FolderHeaderMenu = ({ folderName, onRename, onDelete }: FolderHeaderMenuProps) => {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [confirming, setConfirming] = useState(false);

  const close = useCallback(() => setAnchor(null), []);

  return (
    <>
      <button
        type="button"
        aria-label={`${folderName} 폴더 메뉴`}
        aria-haspopup="menu"
        aria-expanded={anchor !== null}
        onClick={(e) => {
          const target = e.currentTarget;
          setAnchor((current) => (current ? null : target));
        }}
        className={cn(
          'flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-sidebar-fg-muted transition-opacity hover:bg-sidebar-active hover:text-sidebar-fg focus:opacity-100',
          anchor ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100',
        )}
      >
        <MoreHorizontal className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
      </button>
      {anchor && (
        <SidebarMenuPopover anchor={anchor} onClose={close} label={`${folderName} 폴더`}>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              close();
              onRename();
            }}
            className={cn(itemClass, 'text-sidebar-fg')}
          >
            <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            이름 변경
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              close();
              setConfirming(true);
            }}
            className={cn(itemClass, 'text-red-400')}
          >
            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            삭제
          </button>
        </SidebarMenuPopover>
      )}
      <ConfirmDialog
        isOpen={confirming}
        title="폴더 삭제"
        description={`'${folderName}' 폴더만 삭제되고 안의 에이전트는 그대로 남습니다.`}
        confirmLabel="삭제"
        onClose={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false);
          onDelete();
        }}
      />
    </>
  );
};

export default FolderHeaderMenu;
