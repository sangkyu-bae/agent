// Design Ref: sidebar-agent-folders §5.4 — 사이드바 스크롤 영역에 잘리지 않도록 document.body 에 띄우는 메뉴.
// 연 순간의 트리거 위치(getBoundingClientRect)에 붙인다. 폴더 지정으로 항목이 다른 그룹으로 옮겨져
// 트리거가 사라져도 메뉴는 남는다. Escape·바깥 클릭으로 닫고, 트리거가 남아 있으면 포커스를 돌려준다.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

interface SidebarMenuPopoverProps {
  anchor: HTMLElement;
  onClose: () => void;
  label: string;
  children: ReactNode;
}

const MENU_WIDTH = 224;
const GAP = 4;
const EDGE = 8;

const placeBelow = (anchor: HTMLElement) => {
  const rect = anchor.getBoundingClientRect();
  const left = Math.max(EDGE, Math.min(rect.right - MENU_WIDTH, window.innerWidth - MENU_WIDTH - EDGE));
  return { top: rect.bottom + GAP, left };
};

const SidebarMenuPopover = ({ anchor, onClose, label, children }: SidebarMenuPopoverProps) => {
  const menuRef = useRef<HTMLDivElement>(null);
  // 연 순간 한 번만 계산한다 (트리거가 이동·제거돼도 메뉴 자리는 그대로)
  const [position] = useState(() => placeBelow(anchor));

  useEffect(() => {
    menuRef.current?.querySelector<HTMLElement>('[role^="menuitem"]')?.focus();
  }, []);

  useEffect(() => {
    const handlePointer = (e: MouseEvent) => {
      const target = e.target as Node;
      if (menuRef.current?.contains(target) || anchor.contains(target)) return;
      onClose();
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      onClose();
      if (anchor.isConnected) anchor.focus();
    };
    document.addEventListener('mousedown', handlePointer);
    document.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('mousedown', handlePointer);
      document.removeEventListener('keydown', handleKey);
    };
  }, [anchor, onClose]);

  return createPortal(
    <div
      ref={menuRef}
      role="menu"
      aria-label={label}
      style={{ top: position.top, left: position.left, width: MENU_WIDTH }}
      className="fixed z-50 max-h-[60vh] overflow-y-auto rounded-lg border border-sidebar-border bg-sidebar py-1 text-sidebar-fg shadow-xl"
    >
      {children}
    </div>,
    document.body,
  );
};

export default SidebarMenuPopover;
