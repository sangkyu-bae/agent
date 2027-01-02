import { renderHook, act } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

// Hoist-safe holders for the mock to read.
const mockState: {
  options: any;
  status: string;
  sendCalls: unknown[];
} = { options: null, status: 'idle', sendCalls: [] };

vi.mock('@/hooks/useWebSocket', () => ({
  useWebSocket: (opts: any) => {
    mockState.options = opts;
    return {
      status: mockState.status,
      isConnected: mockState.status === 'connected',
      connect: vi.fn(),
      disconnect: vi.fn(),
      send: vi.fn((msg: unknown) => {
        mockState.sendCalls.push(msg);
      }),
    };
  },
}));

vi.mock('@/store/authStore', () => ({
  useAuthStore: (selector: any) =>
    selector({ accessToken: 'test-token', user: null, refreshToken: null, isAuthenticated: true }),
}));

import { useAgentRunStream } from './useAgentRunStream';

beforeEach(() => {
  mockState.options = null;
  mockState.status = 'idle';
  mockState.sendCalls = [];
});

function emit(type: string, data: any) {
  // simulate inbound WS message
  mockState.options.onMessage({ type, data });
}

describe('useAgentRunStream', () => {
  it('initial state is idle and empty', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    expect(result.current.steps).toEqual([]);
    expect(result.current.tokens).toBe('');
    expect(result.current.answer).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.isDone).toBe(false);
  });

  it('onOpen sends a subscribe payload', () => {
    renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'agent-x', query: 'hi', sessionId: 's1' }),
    );
    act(() => mockState.options.onOpen());
    expect(mockState.sendCalls).toEqual([
      { type: 'subscribe', agent_id: 'agent-x', query: 'hi', session_id: 's1' },
    ]);
  });

  // ws-agent-excel-attachment
  it('onOpen includes attachments when provided', () => {
    renderHook(() =>
      useAgentRunStream({
        runId: 'r1',
        agentId: 'a',
        query: 'analyze',
        attachments: [{ type: 'excel', file_id: 'f123' }],
      }),
    );
    act(() => mockState.options.onOpen());
    expect(mockState.sendCalls[0]).toEqual({
      type: 'subscribe',
      agent_id: 'a',
      query: 'analyze',
      session_id: undefined,
      attachments: [{ type: 'excel', file_id: 'f123' }],
    });
  });

  it('onOpen omits attachments key when empty (regression)', () => {
    renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q', attachments: [] }),
    );
    act(() => mockState.options.onOpen());
    expect(mockState.sendCalls[0]).not.toHaveProperty('attachments');
  });

  it('appends node step on agent_node_started and fills durationMs on completed', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_node_started', { node_name: 'supervisor', node_type: 'SUPERVISOR' }));
    expect(result.current.steps).toEqual([{ kind: 'node', name: 'supervisor' }]);

    act(() => emit('agent_node_completed', { node_name: 'supervisor', duration_ms: 123 }));
    expect(result.current.steps).toEqual([
      { kind: 'node', name: 'supervisor', durationMs: 123 },
    ]);
  });

  it('appends tool step on agent_tool_started', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_tool_started', {
        tool_name: 'rag',
        tool_call_id: 'tc1',
        input_preview: '',
      }),
    );
    expect(result.current.steps).toEqual([{ kind: 'tool', name: 'rag' }]);
  });

  it('accumulates tokens on agent_token', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_token', { chunk: '안', node_name: 'final_answer' }));
    act(() => emit('agent_token', { chunk: '녕', node_name: 'final_answer' }));
    expect(result.current.tokens).toBe('안녕');
  });

  // agent-run-feedback-wiring Design §8.3 #1~#3
  describe('assistantMessageId (agent-run-feedback-wiring)', () => {
    it('stores assistant_message_id from agent_answer_completed', () => {
      const { result } = renderHook(() =>
        useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
      );
      expect(result.current.assistantMessageId).toBeNull();
      act(() =>
        emit('agent_answer_completed', { answer: '답', tools_used: [], assistant_message_id: 4821 }),
      );
      expect(result.current.answer).toBe('답');
      expect(result.current.assistantMessageId).toBe(4821);
    });

    it('stays null when the event has no assistant_message_id (old server / persist=false)', () => {
      const { result } = renderHook(() =>
        useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
      );
      act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
      expect(result.current.assistantMessageId).toBeNull();
    });

    it('resets to null when a new streamId starts', () => {
      const { result, rerender } = renderHook(
        (props: { streamId: string }) =>
          useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q', streamId: props.streamId }),
        { initialProps: { streamId: 's1' } },
      );
      act(() =>
        emit('agent_answer_completed', { answer: '답', tools_used: [], assistant_message_id: 1 }),
      );
      expect(result.current.assistantMessageId).toBe(1);
      rerender({ streamId: 's2' });
      expect(result.current.assistantMessageId).toBeNull();
    });
  });

  // fix-chat-reasoning-object-render — chunk가 비정상(객체/배열)이어도 [object Object]가 새지 않음
  it('non-string chunk does not leak [object Object] into tokens', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_token', { chunk: '안', node_name: 'final_answer' }));
    act(() => emit('agent_token', { chunk: [{ type: 'text', text: '녕' }], node_name: 'final_answer' }));
    act(() => emit('agent_token', { chunk: { foo: 'bar' }, node_name: 'final_answer' }));
    act(() => emit('agent_token', { chunk: '하세요', node_name: 'final_answer' }));
    expect(result.current.tokens).toBe('안하세요');
    expect(result.current.tokens).not.toContain('[object Object]');
  });

  it('captures answer on agent_answer_completed', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_answer_completed', { answer: '안녕하세요', tools_used: [] }),
    );
    expect(result.current.answer).toBe('안녕하세요');
  });

  it('captures charts on agent_answer_completed (supervisor-chart-builder-node)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    const chart = {
      type: 'bar',
      data: { labels: ['x'], datasets: [{ label: 's', data: [1] }] },
    };
    act(() =>
      emit('agent_answer_completed', {
        answer: '차트입니다',
        tools_used: [],
        charts: [chart],
      }),
    );
    expect(result.current.charts).toEqual([chart]);
  });

  it('captures limit_reached/limit_reason on agent_answer_completed (agent-token-limit D11)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_answer_completed', {
        answer: '답', tools_used: [], limit_reached: true, limit_reason: 'token',
      }),
    );
    expect(result.current.limitReached).toBe(true);
    expect(result.current.limitReason).toBe('token');
  });

  it('limit fields default to false/null when absent (구 서버 호환)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
    expect(result.current.limitReached).toBe(false);
    expect(result.current.limitReason).toBeNull();
  });

  it('captures sources on agent_answer_completed (agent-run-source-citations)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    const source = { kind: 'document', source: 'a.pdf', content: '발췌', chunk_id: 'd1' };
    act(() =>
      emit('agent_answer_completed', { answer: '답', tools_used: [], sources: [source] }),
    );
    expect(result.current.sources).toEqual([source]);
  });

  it('captures tool_trace on agent_answer_completed (agent-run-tool-trace)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    const trace = {
      omitted_count: 0,
      items: [{ seq: 1, kind: 'tool', label: 'list_inquiries', status: 'success' }],
    };
    act(() =>
      emit('agent_answer_completed', { answer: '답', tools_used: [], tool_trace: trace }),
    );
    expect(result.current.toolTrace).toEqual(trace);
  });

  it('defaults tool_trace to null when absent', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    expect(result.current.toolTrace).toBeNull();
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
    expect(result.current.toolTrace).toBeNull();
  });

  it('defaults sources to empty array when absent', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    expect(result.current.sources).toEqual([]);
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
    expect(result.current.sources).toEqual([]);
  });

  it('captures excluded_tools on agent_answer_completed (tool-access-control FR-11)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    expect(result.current.excludedTools).toEqual([]);
    const ex = { tool_id: 'internal:python_code_executor', name: 'Python 코드 실행', reason: 'no_permission' };
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [], excluded_tools: [ex] }));
    expect(result.current.excludedTools).toEqual([ex]);
  });

  it('defaults excluded_tools to empty array when absent', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
    expect(result.current.excludedTools).toEqual([]);
  });

  it('captures missing_sub_agents on agent_answer_completed (sub-agent-reference-integrity FR-05)', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    expect(result.current.missingSubAgents).toEqual([]);
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [], missing_sub_agents: ['B'] }));
    expect(result.current.missingSubAgents).toEqual(['B']);
  });

  it('defaults missing_sub_agents to empty array when absent', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() => emit('agent_answer_completed', { answer: '답', tools_used: [] }));
    expect(result.current.missingSubAgents).toEqual([]);
  });

  it('defaults charts to empty array when absent', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_answer_completed', { answer: 'no chart', tools_used: [] }),
    );
    expect(result.current.charts).toEqual([]);
  });

  it('marks isDone on agent_run_completed', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_run_completed', { run_id: 'r1', langsmith_run_url: null }),
    );
    expect(result.current.isDone).toBe(true);
  });

  // agent-chat-reasoning-display Design §5.3
  it('appends reasoning step on agent_step_reasoning', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_step_reasoning', {
        step_name: 'supervisor',
        reasoning: 'X 정보가 필요해서 search_agent를 호출합니다.',
        next_worker: 'search_agent',
      }),
    );
    expect(result.current.steps).toEqual([
      {
        kind: 'reasoning',
        name: 'supervisor',
        text: 'X 정보가 필요해서 search_agent를 호출합니다.',
        nextWorker: 'search_agent',
      },
    ]);
  });

  it('captures error and isDone on agent_run_failed', () => {
    const { result } = renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q' }),
    );
    act(() =>
      emit('agent_run_failed', { code: 'GRAPH_EXEC_FAILED', message: 'boom' }),
    );
    expect(result.current.error).toEqual({ code: 'GRAPH_EXEC_FAILED', message: 'boom' });
    expect(result.current.isDone).toBe(true);
  });

  // chatpage-rerequest-stale-state-fix Design §4.2
  describe('streamId render-time reset', () => {
    it('streamId 가 바뀌면 같은 hook 인스턴스의 state 가 INITIAL 로 리셋된다', () => {
      const { result, rerender } = renderHook(
        ({ streamId, query, runId }) =>
          useAgentRunStream({ streamId, runId, agentId: 'a', query }),
        { initialProps: { streamId: 'stream-1', runId: 'r1', query: 'Q1' } },
      );

      act(() => emit('agent_token', { chunk: '안녕', node_name: 'answer' }));
      act(() =>
        emit('agent_answer_completed', { answer: 'A1', tools_used: [] }),
      );
      act(() =>
        emit('agent_run_completed', { run_id: 'r1', langsmith_run_url: null }),
      );
      expect(result.current.isDone).toBe(true);
      expect(result.current.answer).toBe('A1');
      expect(result.current.streamId).toBe('stream-1');

      rerender({ streamId: 'stream-2', runId: 'r2', query: 'Q2' });
      expect(result.current.isDone).toBe(false);
      expect(result.current.answer).toBeNull();
      expect(result.current.tokens).toBe('');
      expect(result.current.steps).toEqual([]);
      expect(result.current.streamId).toBe('stream-2');
    });

    it('동일 streamId 재호출은 state 를 보존한다', () => {
      const { result, rerender } = renderHook(
        (props) => useAgentRunStream(props),
        {
          initialProps: {
            streamId: 'sid-keep',
            runId: 'r1',
            agentId: 'a',
            query: 'q',
          },
        },
      );
      act(() => emit('agent_token', { chunk: 'x', node_name: 'n' }));
      rerender({ streamId: 'sid-keep', runId: 'r1', agentId: 'a', query: 'q' });
      expect(result.current.tokens).toBe('x');
      expect(result.current.streamId).toBe('sid-keep');
    });
  });
});

// agent-reasoning-effort §5.2: 메시지별 추론 강도
describe('useAgentRunStream — reasoning_effort', () => {
  beforeEach(() => {
    mockState.sendCalls.length = 0;
  });

  it('값이 있으면 subscribe 에 reasoning_effort 를 싣는다', () => {
    renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q', reasoningEffort: 'low' }),
    );
    act(() => mockState.options.onOpen());
    expect(mockState.sendCalls[0]).toMatchObject({ reasoning_effort: 'low' });
  });

  it('null·미지정(에이전트 기본)이면 키를 보내지 않는다', () => {
    renderHook(() =>
      useAgentRunStream({ runId: 'r1', agentId: 'a', query: 'q', reasoningEffort: null }),
    );
    act(() => mockState.options.onOpen());
    expect(mockState.sendCalls[0]).not.toHaveProperty('reasoning_effort');
  });
});
