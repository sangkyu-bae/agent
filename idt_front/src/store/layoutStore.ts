import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { SidebarGroupKey } from '@/types/agentLibrary';
import { isSidebarGroupKey } from '@/utils/sidebarGroups';

const STORAGE_KEY = 'layout-preferences';

interface LayoutState {
  isChatPanelOpen: boolean;
  selectedAgentId: string | null;
  // Design Ref: ui-redesign-chat §3.1 — 사이드바 접기 상태. persist 키는 기존 그대로 유지한다.
  isSidebarCollapsed: boolean;
  // Design Ref: sidebar-agent-folders §5.2 — 접힌 그룹 키(favorite · other · folder:<id>). 기본 [] = 모두 펼침
  collapsedAgentGroups: SidebarGroupKey[];
  toggleChatPanel: () => void;
  setChatPanelOpen: (open: boolean) => void;
  selectAgent: (id: string | null) => void;
  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  toggleAgentGroup: (key: SidebarGroupKey) => void;
  /** 폴더 삭제 시 남은 접힘 키를 지운다 */
  removeAgentGroup: (key: SidebarGroupKey) => void;
}

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      isChatPanelOpen: false,
      selectedAgentId: 'super',
      isSidebarCollapsed: false,
      collapsedAgentGroups: [],
      toggleChatPanel: () => set((s) => ({ isChatPanelOpen: !s.isChatPanelOpen })),
      setChatPanelOpen: (open) => set({ isChatPanelOpen: open }),
      selectAgent: (id) => set({ selectedAgentId: id }),
      toggleSidebar: () => set((s) => ({ isSidebarCollapsed: !s.isSidebarCollapsed })),
      setSidebarCollapsed: (collapsed) => set({ isSidebarCollapsed: collapsed }),
      // Plan SC: FR-06 — persist로 저장되어 새로고침 후에도 유지된다
      toggleAgentGroup: (key) =>
        set((s) => ({
          collapsedAgentGroups: s.collapsedAgentGroups.includes(key)
            ? s.collapsedAgentGroups.filter((k) => k !== key)
            : [...s.collapsedAgentGroups, key],
        })),
      removeAgentGroup: (key) =>
        set((s) => ({
          collapsedAgentGroups: s.collapsedAgentGroups.filter((k) => k !== key),
        })),
    }),
    {
      name: STORAGE_KEY,
      // Design Ref: sidebar-agent-list §6 — 타입이 틀린 저장값이 초기값을 덮어써 사이드바가 깨지지 않도록 유효한 키만 남긴다.
      // sidebar-agent-folders: 구 출처 그룹 키(pinned·owned·subscribed·forked)는 여기서 버려진다.
      merge: (persisted, current) => {
        const saved = (persisted ?? {}) as Partial<LayoutState>;
        const raw: unknown = saved.collapsedAgentGroups;
        return {
          ...current,
          ...saved,
          collapsedAgentGroups: Array.isArray(raw)
            ? raw.filter(isSidebarGroupKey)
            : current.collapsedAgentGroups,
        };
      },
    }
  )
);

/**
 * 사용자가 사이드바 접기 상태를 한 번이라도 저장했는지.
 * Plan SC: FR-12 — 768 이하 최초 진입 시 기본 접힘은 저장값이 없을 때만 적용한다.
 */
export const hasPersistedSidebarPreference = (): boolean => {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return false;
    const parsed = JSON.parse(raw) as { state?: Record<string, unknown> };
    return typeof parsed.state?.isSidebarCollapsed === 'boolean';
  } catch {
    return false;
  }
};
