/**
 * useAgentRunStream — Agent 실행 실시간 진행률 구독 hook.
 *
 * Wraps the generic `useWebSocket` and:
 *   - Builds the WS URL via `wsUrl()` with access token (Design §5.3)
 *   - Sends the initial `subscribe` payload on open
 *   - Maps incoming `AgentRunMessage`s into a small UI-friendly state machine
 *
 * Design fe-websocket-integration-guide §5.3.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import { WS_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';
import { useWebSocket, type WebSocketStatus } from '@/hooks/useWebSocket';
import type { AgentAttachmentRef } from '@/types/agentAttachment';
import type { ChartPayload } from '@/types/chart';
import type { DocumentSource } from '@/types/chat';
import type { ReasoningEffort } from '@/types/reasoningEffort';
import type { ToolTrace } from '@/types/toolTrace';
import type { ExcludedTool } from '@/types/toolAccess';
import type { LimitReason } from '@/types/websocket';
import type { AgentRunMessage } from '@/types/websocket';
import { wsUrl } from '@/utils/wsUrl';

export interface AgentRunStep {
  kind: 'node' | 'tool' | 'reasoning';
  name: string;
  durationMs?: number;
  // agent-chat-reasoning-display Design §3.3 — reasoning kind 전용 필드
  text?: string;
  nextWorker?: string;
}

export interface AgentRunStreamState {
  status: WebSocketStatus;
  steps: AgentRunStep[];
  tokens: string;
  answer: string | null;
  // supervisor-chart-builder-node: 답변 완료 시 함께 내려오는 Chart.js 페이로드.
  charts: ChartPayload[];
  // agent-run-feedback-wiring D-01: 저장된 assistant 메시지 id — 평가(👍/👎) 대상 키.
  // agent_answer_completed 에 assistant_message_id 가 없으면(미저장·구 서버) null.
  assistantMessageId: number | null;
  // agent-run-source-citations: 답변 근거 칩. 근거가 없으면 빈 배열.
  sources: DocumentSource[];
  // agent-run-tool-trace §2.2: 답변별 도구 실행 내역. 도구 호출이 없으면 null.
  toolTrace: ToolTrace | null;
  // tool-access-control FR-11: 실행자 권한이 없어 뺀 도구. 없으면 빈 배열.
  excludedTools: ExcludedTool[];
  // sub-agent-reference-integrity FR-05: 삭제되어 뺀 하위 에이전트 이름. 없으면 빈 배열.
  missingSubAgents: string[];
  // agent-token-limit D11: 한도 도달 플래그·사유. 없으면 false/null (구 서버 호환).
  limitReached: boolean;
  limitReason: LimitReason | null;
  error: { code: string; message: string } | null;
  isDone: boolean;
  // chatpage-rerequest-stale-state-fix Design §3.3
  streamId: string;
}

export interface UseAgentRunStreamOptions {
  // chatpage-rerequest-stale-state-fix Design §3.3 — 매 send 마다 신규 발급되는 stream lifecycle id
  streamId?: string;
  runId: string;
  agentId: string;
  query: string;
  sessionId?: string;
  // ws-agent-excel-attachment: 업로드된 엑셀 등 첨부 참조 (optional)
  attachments?: AgentAttachmentRef[];
  // agent-reasoning-effort §5.2: 메시지별 추론 강도 (null·생략 = 에이전트 기본)
  reasoningEffort?: ReasoningEffort | null;
  enabled?: boolean;
}

const INITIAL_STATE: Omit<AgentRunStreamState, 'streamId'> = {
  status: 'idle',
  steps: [],
  tokens: '',
  answer: null,
  charts: [],
  assistantMessageId: null,
  sources: [],
  toolTrace: null,
  excludedTools: [],
  missingSubAgents: [],
  limitReached: false,
  limitReason: null,
  error: null,
  isDone: false,
};

export function useAgentRunStream(
  opts: UseAgentRunStreamOptions,
): AgentRunStreamState {
  const {
    streamId = '', runId, agentId, query, sessionId, attachments, reasoningEffort, enabled = true,
  } = opts;
  const accessToken = useAuthStore((s) => s.accessToken);

  const [state, setState] = useState<AgentRunStreamState>({ ...INITIAL_STATE, streamId: '' });

  // chatpage-rerequest-stale-state-fix Design §3.3 — render 단계 동기 리셋
  if (enabled && streamId && streamId !== state.streamId) {
    setState({ ...INITIAL_STATE, streamId });
  }

  // Latest subscribe payload — refs so onOpen always uses current values.
  const subscribeRef = useRef({ agentId, query, sessionId, attachments, reasoningEffort });
  subscribeRef.current = { agentId, query, sessionId, attachments, reasoningEffort };

  const handleMessage = useCallback((raw: { type: string; data?: unknown }) => {
    const msg = raw as unknown as AgentRunMessage;
    switch (msg.type) {
      case 'agent_node_started':
        setState((s) => ({
          ...s,
          steps: [...s.steps, { kind: 'node', name: msg.data.node_name }],
        }));
        break;
      case 'agent_node_completed':
        setState((s) => ({
          ...s,
          steps: s.steps.map((st, i, arr) =>
            i === arr.length - 1 && st.kind === 'node' && st.name === msg.data.node_name
              ? { ...st, durationMs: msg.data.duration_ms }
              : st,
          ),
        }));
        break;
      case 'agent_step_reasoning':
        // agent-chat-reasoning-display Design §5.3
        setState((s) => ({
          ...s,
          steps: [
            ...s.steps,
            {
              kind: 'reasoning',
              name: msg.data.step_name,
              text: msg.data.reasoning,
              nextWorker: msg.data.next_worker,
            },
          ],
        }));
        break;
      case 'agent_tool_started':
        setState((s) => ({
          ...s,
          steps: [...s.steps, { kind: 'tool', name: msg.data.tool_name }],
        }));
        break;
      case 'agent_tool_completed':
        setState((s) => ({
          ...s,
          steps: s.steps.map((st, i, arr) =>
            i === arr.length - 1 && st.kind === 'tool' && st.name === msg.data.tool_name
              ? { ...st, durationMs: msg.data.duration_ms }
              : st,
          ),
        }));
        break;
      case 'agent_token': {
        // fix-chat-reasoning-object-render: chunk가 비정상(객체/배열)으로 와도
        // 문자열 결합으로 "[object Object]"가 새지 않도록 string 가드(2차 안전망).
        const chunk = typeof msg.data.chunk === 'string' ? msg.data.chunk : '';
        setState((s) => ({ ...s, tokens: s.tokens + chunk }));
        break;
      }
      case 'agent_answer_completed':
        setState((s) => ({
          ...s,
          answer: msg.data.answer,
          charts: msg.data.charts ?? [],
          // agent-run-feedback-wiring: 저장했을 때만 오는 additive 키
          assistantMessageId:
            typeof msg.data.assistant_message_id === 'number' ? msg.data.assistant_message_id : null,
          sources: msg.data.sources ?? [],
          toolTrace: msg.data.tool_trace ?? null,
          excludedTools: msg.data.excluded_tools ?? [],
          missingSubAgents: msg.data.missing_sub_agents ?? [],
          // agent-token-limit D11: additive 키 — 부재면 기본값
          limitReached: msg.data.limit_reached ?? false,
          limitReason: msg.data.limit_reason ?? null,
        }));
        break;
      case 'agent_run_completed':
        setState((s) => ({ ...s, isDone: true }));
        break;
      case 'agent_run_failed':
        setState((s) => ({ ...s, error: msg.data, isDone: true }));
        break;
      // agent_run_started, etc. — no UI state to set
      default:
        break;
    }
  }, []);

  const { connect, disconnect, send, status } = useWebSocket({
    reconnect: false,
    onMessage: handleMessage,
    onOpen: () => {
      const {
        agentId: a, query: q, sessionId: s, attachments: att, reasoningEffort: effort,
      } = subscribeRef.current;
      send({
        type: 'subscribe',
        agent_id: a,
        query: q,
        session_id: s,
        ...(att && att.length > 0 ? { attachments: att } : {}),
        // 에이전트 기본이면 키 자체를 보내지 않는다 (서버가 저장값 사용)
        ...(effort ? { reasoning_effort: effort } : {}),
      });
    },
  });

  useEffect(() => {
    setState((s) => (s.status === status ? s : { ...s, status }));
  }, [status]);

  useEffect(() => {
    // chatpage-rerequest-stale-state-fix Design §3.3 — streamId deps 로 매 send 재연결.
    // 상태 리셋은 render 단계에서 이미 처리되었으므로 여기서는 connect 만 담당.
    if (!enabled || !accessToken || !runId || !streamId) return;
    const url = wsUrl(WS_ENDPOINTS.WS_AGENT_RUN(runId), { token: accessToken });
    connect(url);
    return () => {
      disconnect();
    };
    // connect/disconnect identity changes on every useWebSocket render but we
    // only want to (re)open on the inputs below — intentionally exclude.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, accessToken, runId, streamId]);

  return state;
}
