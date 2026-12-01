// ma-industry-f2 module-4 — 설정 탭 F2 서버 판정 모드 · 판단 근거의 서버 F2 줄 (Design §5, S1·E1).
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import {
  MA_ACCESS_MANAGER,
  MA_SETTINGS,
  MA_WATCHLIST,
  marketAnalysisHandlers,
} from '@/__tests__/mocks/marketAnalysisMocks';
import MarketAnalysisPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const renderPage = (entry: string) =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <MarketAnalysisPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );

const mockApi = (...overrides: Parameters<typeof server.use>) =>
  server.use(...overrides, ...marketAnalysisHandlers(MA_ACCESS_MANAGER));

describe('설정 — 재무 건전성(F2) 서버 판정', () => {
  it('S1 모드를 보이고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('재무 건전성 서버 판정 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.industry_f2_mode).toBe('live');
  });
});

describe('판단 근거 — 서버 F2', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };

  it('E1 서버 판정·근거·모드·LLM 불일치를 한 줄로 보인다', async () => {
    const user = userEvent.setup();
    renderWith({
      fundamental_server: {
        mode: 'shadow',
        financial: false,
        basis: 'KSIC 303',
        debt_ratio: '208.58',
        threshold: '200',
        period: '2025 연간, 연결',
        f2: 'fail',
        reason: '부채비율 208.58% ≥ 200% (2025 연간, 연결)',
        llm_f2: 'no_data',
        mismatch: true,
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '서버 F2 미달 — 부채비율 208.58% ≥ 200% (2025 연간, 연결) · KSIC 303 · 기록만 · LLM 자료 없음 (불일치)',
      ),
    ).toBeInTheDocument();
  });

  it('E1 판단 사실이 없으면 그렇게 적는다', async () => {
    const user = userEvent.setup();
    renderWith({ fundamental_server: { mode: 'live', f2: null, reason: '판단 사실 없음' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('서버 F2 — 판단 사실 없음 · 적용')).toBeInTheDocument();
  });
});
