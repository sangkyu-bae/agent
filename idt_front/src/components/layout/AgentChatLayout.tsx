import { useEffect, useMemo, useRef, useState } from 'react';
import { Outlet, useLocation, useSearchParams } from 'react-router-dom';
import AppSidebar from '@/components/layout/AppSidebar';
import ChatHistoryPanel from '@/components/layout/ChatHistoryPanel';
import { hasPersistedSidebarPreference, useLayoutStore } from '@/store/layoutStore';
import { useAuthStore } from '@/store/authStore';
import { NARROW_VIEWPORT_QUERY, useMediaQuery } from '@/hooks/useMediaQuery';
import { useAgentSessions } from '@/hooks/useChat';
import { useAgentLibrary } from '@/hooks/useAgentLibrary';
import { toAgentSummary } from '@/services/agentSubscriptionService';
import type { AgentSummary, AgentChatOutletContext } from '@/types/agent';
import type { ChatSession } from '@/types/chat';

const createDraftSession = (): ChatSession => ({
  id: crypto.randomUUID(),
  title: '새 대화',
  messages: [],
  createdAt: new Date().toISOString(),
  updatedAt: new Date().toISOString(),
});

const AgentChatLayout = () => {
  const location = useLocation();
  const isChatRoute = location.pathname === '/chatpage';

  const {
    isChatPanelOpen,
    selectedAgentId,
    toggleChatPanel,
    selectAgent,
    setSidebarCollapsed,
  } = useLayoutStore();

  // Design Ref: ui-redesign-chat §5.5 — ≤768 최초 진입 시 사이드바 접힘(저장값이 없을 때만), 히스토리 패널은 오버레이
  const isNarrow = useMediaQuery(NARROW_VIEWPORT_QUERY);
  useEffect(() => {
    if (isNarrow && !hasPersistedSidebarPreference()) {
      setSidebarCollapsed(true);
    }
    // 최초 마운트 1회만 판정한다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const user = useAuthStore((s) => s.user);
  const userId = user?.id != null ? String(user.id) : undefined;

  const [draftSessions, setDraftSessions] = useState<ChatSession[]>(() => [createDraftSession()]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(draftSessions[0]?.id ?? null);

  const prevAgentIdRef = useRef(selectedAgentId);
  // Design Ref: new-chat-session-keep §2.2 — 서버 첫 대화 자동 선택은 에이전트마다 1회.
  // 사용자 행동(새 대화·대화 선택·딥링크)이 먼저 있으면 쓰지 않는다.
  const autoPickRef = useRef<'pending' | 'used'>('pending');

  // background-jobs: 작업함/벨 딥링크(?agentId=&sessionId=) 소비 —
  // 에이전트 전환이 필요한 경우 전환 리셋 effect 가 draft 대신 이 세션을 선택한다
  const [searchParams, setSearchParams] = useSearchParams();
  const deepLinkSessionRef = useRef<string | null>(null);
  useEffect(() => {
    const qAgentId = searchParams.get('agentId');
    const qSessionId = searchParams.get('sessionId');
    if (!qAgentId || !qSessionId) return;
    if (qAgentId !== selectedAgentId) {
      deepLinkSessionRef.current = qSessionId;
      selectAgent(qAgentId);
    } else {
      autoPickRef.current = 'used';
      setActiveSessionId(qSessionId);
    }
    setSearchParams({}, { replace: true });
  }, [searchParams, selectedAgentId, selectAgent, setSearchParams]);

  const {
    data: serverSessions = [],
    isLoading: sessionsLoading,
    isError: sessionsError,
    refetch: refetchSessions,
  } = useAgentSessions(selectedAgentId, userId);

  // sidebar-agent-folders §5.4: 20개 페이지 대신 사이드바 라이브러리 전체(상한 500)와 폴더를 받는다
  const {
    data: libraryData,
    isLoading: agentsLoading,
    isError: agentsError,
    refetch: refetchAgents,
  } = useAgentLibrary();

  const myAgents = useMemo(() => libraryData?.agents ?? [], [libraryData]);
  const folders = useMemo(() => libraryData?.folders ?? [], [libraryData]);

  // 에이전트 전환 시 세션 초기화 (딥링크 전환이면 해당 세션 선택)
  useEffect(() => {
    if (prevAgentIdRef.current !== selectedAgentId) {
      prevAgentIdRef.current = selectedAgentId;
      if (deepLinkSessionRef.current) {
        autoPickRef.current = 'used';
        setDraftSessions([]);
        setActiveSessionId(deepLinkSessionRef.current);
        deepLinkSessionRef.current = null;
        return;
      }
      autoPickRef.current = 'pending';
      const newDraft = createDraftSession();
      setDraftSessions([newDraft]);
      setActiveSessionId(newDraft.id);
    }
  }, [selectedAgentId]);

  // 서버 세션이 처음 비어 있지 않게 오면 → 아직 아무도 고르지 않았을 때만 첫 번째 선택
  useEffect(() => {
    if (autoPickRef.current !== 'pending' || serverSessions.length === 0) return;
    const onServer = serverSessions.some((s) => s.id === activeSessionId);
    const isDraft = !onServer && draftSessions.some((d) => d.id === activeSessionId);
    if (!isDraft) return;
    autoPickRef.current = 'used';
    setActiveSessionId(serverSessions[0].id);
  }, [serverSessions, draftSessions, activeSessionId]);

  const sessions = useMemo<ChatSession[]>(() => {
    const serverIds = new Set(serverSessions.map((s) => s.id));
    const drafts = draftSessions.filter((s) => !serverIds.has(s.id));
    return [...drafts, ...serverSessions];
  }, [draftSessions, serverSessions]);

  const handleNewChat = () => {
    autoPickRef.current = 'used';
    const newSession = createDraftSession();
    setDraftSessions((prev) => [newSession, ...prev]);
    setActiveSessionId(newSession.id);
  };

  const handleSelectSession = (id: string) => {
    autoPickRef.current = 'used';
    setActiveSessionId(id);
  };

  const selectedAgent: AgentSummary | null = (() => {
    if (selectedAgentId === 'super') {
      return {
        id: 'super',
        name: 'SUPER AI Agent',
        description: 'Auto-routing meta agent for all your agents',
        category: 'system',
        isDefault: true,
      };
    }
    const found = myAgents.find((a) => a.agent_id === selectedAgentId);
    if (found) return toAgentSummary(found);
    if (myAgents.length > 0) return toAgentSummary(myAgents[0]);
    return null;
  })();

  const outletContext: AgentChatOutletContext = {
    selectedAgent,
    activeSessionId,
    setActiveSessionId,
    handleNewChat,
    sessions,
    refetchSessions: () => refetchSessions(),
  };

  return (
    <div style={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
      <AppSidebar
        agents={myAgents}
        folders={folders}
        truncated={libraryData?.truncated ?? false}
        selectedAgentId={selectedAgentId}
        onSelectAgent={selectAgent}
        isLoading={agentsLoading}
        isError={agentsError}
        onRetry={() => refetchAgents()}
      />

      {isChatRoute && (
        <ChatHistoryPanel
          isOpen={isChatPanelOpen}
          onToggle={toggleChatPanel}
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={handleSelectSession}
          onNewChat={handleNewChat}
          isLoading={sessionsLoading}
          isError={sessionsError}
          onRetry={() => refetchSessions()}
          overlay={isNarrow}
        />
      )}

      <main className="bg-surface" style={{ display: 'flex', flexDirection: 'column', flex: 1, overflow: 'hidden' }}>
        <Outlet context={outletContext} />
      </main>
    </div>
  );
};

export default AgentChatLayout;
