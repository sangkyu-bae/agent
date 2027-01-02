/**
 * chatService adapter unit tests — Design §8.2.1
 *
 * C1: toChatSession — session_id → id, last_message_at → updatedAt/createdAt
 * C2: toChatSession — last_message 비었을 때 title = "새 대화"
 * C3: toChatSession — last_message 30자 초과 시 truncate
 * C4: toMessage — server role/content/created_at → client Message
 * C5: 서버 응답 배열 순서 유지 (reverse 금지)
 */
import { beforeAll, afterEach, afterAll, describe, it, expect } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { chatService } from '@/services/chatService';
import { API_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe('toChatSession adapter (via getConversationSessions)', () => {
  it('C1: session_id → id, last_message_at → updatedAt 매핑', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.CONVERSATION_SESSIONS}`, () =>
        HttpResponse.json({
          user_id: 'user-001',
          sessions: [
            {
              session_id: 'session-xyz',
              message_count: 2,
              last_message: '안녕하세요',
              last_message_at: '2026-04-17T10:00:00Z',
            },
          ],
        }),
      ),
    );

    const result = await chatService.getConversationSessions();

    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('session-xyz');
    expect(result[0].updatedAt).toBe('2026-04-17T10:00:00Z');
    expect(result[0].createdAt).toBe('2026-04-17T10:00:00Z');
  });

  it('C2: last_message 비었을 때 title = "새 대화"', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.CONVERSATION_SESSIONS}`, () =>
        HttpResponse.json({
          user_id: 'user-001',
          sessions: [
            {
              session_id: 'session-empty',
              message_count: 0,
              last_message: '',
              last_message_at: '2026-04-17T10:00:00Z',
            },
          ],
        }),
      ),
    );

    const result = await chatService.getConversationSessions();

    expect(result[0].title).toBe('새 대화');
  });

  it('C3: last_message 30자 초과 시 30자로 truncate', async () => {
    const longMessage = '이것은 서른 글자를 훨씬 넘어가는 아주 긴 메시지입니다 여기에 더 긴 내용도 있습니다';

    server.use(
      http.get(`*${API_ENDPOINTS.CONVERSATION_SESSIONS}`, () =>
        HttpResponse.json({
          user_id: 'user-001',
          sessions: [
            {
              session_id: 'session-long',
              message_count: 1,
              last_message: longMessage,
              last_message_at: '2026-04-17T10:00:00Z',
            },
          ],
        }),
      ),
    );

    const result = await chatService.getConversationSessions();

    expect(result[0].title.length).toBeLessThanOrEqual(30);
    expect(result[0].title).toBe(longMessage.slice(0, 30));
  });
});

describe('toMessage adapter (via getSessionMessages)', () => {
  it('C4: server role/content/created_at → client Message 변환 (id: number → string)', async () => {
    server.use(
      http.get('*/api/v1/conversations/sessions/:sessionId/messages', ({ params }) => {
        return HttpResponse.json({
          user_id: 'user-001',
          session_id: params.sessionId,
          messages: [
            {
              id: 1001,
              role: 'user',
              content: '테스트 질문',
              turn_index: 1,
              created_at: '2026-04-17T10:00:00Z',
            },
          ],
        });
      }),
    );

    const result = await chatService.getSessionMessages('session-xyz');

    expect(result).toHaveLength(1);
    expect(result[0].id).toBe('1001');
    expect(typeof result[0].id).toBe('string');
    expect(result[0].role).toBe('user');
    expect(result[0].content).toBe('테스트 질문');
    expect(result[0].createdAt).toBe('2026-04-17T10:00:00Z');
  });

  it('C6: charts 필드 매핑 — 이력 복원 시 Message.charts로 전달 (chat-chart-persistence)', async () => {
    const charts = [
      { type: 'bar', data: { labels: ['a'], datasets: [] } },
      { type: 'line', data: { labels: ['b'], datasets: [] } },
    ];
    server.use(
      http.get('*/api/v1/conversations/sessions/:sessionId/messages', ({ params }) => {
        return HttpResponse.json({
          user_id: 'user-001',
          session_id: params.sessionId,
          messages: [
            { id: 1, role: 'user', content: '차트 그려줘', turn_index: 1, created_at: '2026-06-10T10:00:00Z', charts: null },
            { id: 2, role: 'assistant', content: '차트 답변', turn_index: 2, created_at: '2026-06-10T10:00:05Z', charts },
          ],
        });
      }),
    );

    const result = await chatService.getSessionMessages('session-xyz');

    expect(result[0].charts).toBeUndefined();
    expect(result[1].charts).toEqual(charts);
  });

  it('C7: charts 필드 부재(구버전 응답) 시에도 정상 매핑 (하위호환)', async () => {
    server.use(
      http.get('*/api/v1/conversations/sessions/:sessionId/messages', ({ params }) => {
        return HttpResponse.json({
          user_id: 'user-001',
          session_id: params.sessionId,
          messages: [
            { id: 1, role: 'assistant', content: '답변', turn_index: 1, created_at: '2026-06-10T10:00:00Z' },
          ],
        });
      }),
    );

    const result = await chatService.getSessionMessages('session-xyz');

    expect(result[0].charts).toBeUndefined();
    expect(result[0].content).toBe('답변');
  });

  it('C5: 서버 응답 배열 순서 유지 (reverse 금지)', async () => {
    server.use(
      http.get('*/api/v1/conversations/sessions/:sessionId/messages', ({ params }) => {
        return HttpResponse.json({
          user_id: 'user-001',
          session_id: params.sessionId,
          messages: [
            { id: 1, role: 'user', content: '첫 번째', turn_index: 1, created_at: '2026-04-17T10:00:00Z' },
            { id: 2, role: 'assistant', content: '두 번째', turn_index: 1, created_at: '2026-04-17T10:00:03Z' },
            { id: 3, role: 'user', content: '세 번째', turn_index: 2, created_at: '2026-04-17T10:01:00Z' },
          ],
        });
      }),
    );

    const result = await chatService.getSessionMessages('session-xyz');

    expect(result).toHaveLength(3);
    expect(result[0].id).toBe('1');
    expect(result[1].id).toBe('2');
    expect(result[2].id).toBe('3');
    expect(result[0].content).toBe('첫 번째');
    expect(result[2].content).toBe('세 번째');
  });
});

describe('대화 기록 조회 인증', () => {
  const initialAuth = useAuthStore.getState();
  afterEach(() => useAuthStore.setState(initialAuth, true));

  // 서버가 토큰으로 본인을 확인하므로 토큰은 보내고 user_id 는 보내지 않는다
  it.each([
    ['세션 목록', () => chatService.getConversationSessions()],
    ['세션 메시지', () => chatService.getSessionMessages('s1')],
    ['에이전트 세션 목록', () => chatService.getAgentSessions('super')],
    ['에이전트 세션 메시지', () => chatService.getAgentSessionMessages('super', 's1')],
  ])('%s 요청에 토큰을 보내고 user_id 쿼리는 보내지 않는다', async (_name, call) => {
    useAuthStore.setState({ accessToken: 'test-token' });
    const requests: Request[] = [];
    server.use(
      http.get('*/api/v1/conversations/*', ({ request }) => {
        requests.push(request);
        return HttpResponse.json({ user_id: '1', sessions: [], messages: [] });
      }),
    );

    await call();

    expect(requests).toHaveLength(1);
    expect(requests[0].headers.get('authorization')).toBe('Bearer test-token');
    expect(new URL(requests[0].url).searchParams.has('user_id')).toBe(false);
  });
});
