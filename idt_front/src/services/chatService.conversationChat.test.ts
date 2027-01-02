/**
 * 멀티턴 대화 API 인증 — 서버가 토큰으로 사용자를 정하므로 토큰을 보내고 user_id 는 보내지 않는다.
 */
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '@/__tests__/mocks/server';
import { chatService } from '@/services/chatService';
import { API_ENDPOINTS } from '@/constants/api';
import { useAuthStore } from '@/store/authStore';

const initialAuth = useAuthStore.getState();

beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  useAuthStore.setState(initialAuth, true);
});
afterAll(() => server.close());

it('멀티턴 대화 요청에 토큰을 보내고 본문에는 세션과 메시지만 보낸다', async () => {
  useAuthStore.setState({ accessToken: 'test-token' });
  let authorization: string | null = null;
  let body: unknown;
  server.use(
    http.post(`*${API_ENDPOINTS.CONVERSATION_CHAT}`, async ({ request }) => {
      authorization = request.headers.get('authorization');
      body = await request.json();
      return HttpResponse.json({
        user_id: '1',
        session_id: 's1',
        answer: '답변',
        was_summarized: false,
        request_id: 'r1',
      });
    }),
  );

  const res = await chatService.conversationChat({ session_id: 's1', message: '질문' });

  expect(res.data.answer).toBe('답변');
  expect(authorization).toBe('Bearer test-token');
  expect(body).toEqual({ session_id: 's1', message: '질문' });
});
