// ma-regime-price-limits module-4 — 설정 탭 체제별 손익비·최대 손절폭 · 미진입 사유 카드 표시 (Design §6).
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
  MA_GATE_STATS,
  MA_SETTINGS,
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

describe('설정 — 체제별 손익비·최대 손절폭', () => {
  it('F1 빈 칸은 기본값 자리표시, 입력은 그 체제 키로, 지우면 키 삭제', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json({ ...MA_SETTINGS, max_stop_pct_by_regime: { bull: 9 } }),
      ),
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const rr = await screen.findByLabelText('강한 하락 최소 손익비');
    expect(rr).toHaveValue(null);
    expect(rr).toHaveAttribute('placeholder', '2');
    await user.type(rr, '2.5');
    const bullStop = screen.getByLabelText('상승 최대 손절폭');
    expect(bullStop).toHaveValue(9);
    await user.clear(bullStop);
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.min_rr_by_regime).toEqual({ strong_bear: 2.5 });
    expect(body!.max_stop_pct_by_regime).toEqual({});
  });

  it('F1 서버 오류 문구를 보인다', async () => {
    const user = userEvent.setup();
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json(
          {
            detail: {
              code: 'MA_INVALID_SETTING',
              message: '설정 값을 확인하세요.',
              errors: { max_stop_pct_by_regime: '최소 손절폭보다 작은 체제가 있습니다' },
            },
          },
          { status: 422 },
        ),
      ),
    );
    renderPage('/market-analysis?tab=settings');
    await user.type(await screen.findByLabelText('상승 최대 손절폭'), '1');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    expect(await screen.findByText('최소 손절폭보다 작은 체제가 있습니다')).toBeInTheDocument();
  });
});

describe('미진입 사유 카드 — 체제별 기준', () => {
  it('덮어쓰기가 있으면 체제별 기준 적용을 표시한다', async () => {
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
        HttpResponse.json({
          ...MA_GATE_STATS,
          thresholds: {
            ...MA_GATE_STATS.thresholds,
            regime_overrides: { min_rr: { strong_bear: 2.5 }, max_stop_pct: {} },
          },
        }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    expect(await screen.findByText(/체제별 기준 이상/, {}, { timeout: 3000 })).toBeInTheDocument();
    // Analysis G-7 — 덮어쓰기가 있으면 기본 기준값을 보이지 않는다(숫자는 체제별 기준으로 셈)
    expect(screen.queryByText(/기준 2 이상/)).toBeNull();
  });

  it('덮어쓰기가 없으면 표시하지 않는다', async () => {
    mockApi();
    renderPage('/market-analysis?tab=watchlist');
    await screen.findByText(/손익비 중앙값/, {}, { timeout: 3000 });
    expect(screen.queryByText(/체제별 기준/)).toBeNull();
  });
});
