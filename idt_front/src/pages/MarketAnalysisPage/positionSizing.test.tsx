// ma-position-sizing module-3 — 설정 탭 진입 비중 축소 · 판단 장치 행 · 보유 비중 배지 (Design §5, §8.3).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import type { ShadowDevice } from '@/types/marketAnalysis';
import {
  MA_ACCESS_MANAGER,
  MA_GATE_STATS,
  MA_OPEN_POSITIONS,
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

describe('설정 — 진입 비중 축소', () => {
  it('F-1 모드·축소 비중·여유를 보이고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('진입 비중 축소 모드');
    expect(mode).toHaveValue('shadow');
    const weight = screen.getByLabelText('축소 비중(슬롯)');
    expect(weight).toHaveValue(0.5);
    expect(screen.getByLabelText('경계 점수 여유')).toHaveValue(0);
    await user.selectOptions(mode, 'live');
    await user.clear(weight);
    await user.type(weight, '0.3');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.position_sizing_mode).toBe('live');
    expect(body!.reduced_slot_weight).toBe(0.3);
    expect(body!.sizing_score_margin).toBe(0);
  });

  it('F-2 서버 검증 오류를 보인다', async () => {
    const user = userEvent.setup();
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json(
          {
            detail: {
              code: 'MA_INVALID_SETTING',
              message: '설정 값을 확인하세요.',
              errors: { reduced_slot_weight: '0.10~1.00 사이여야 합니다' },
            },
          },
          { status: 422 },
        ),
      ),
    );
    renderPage('/market-analysis?tab=settings');
    await screen.findByLabelText('진입 비중 축소 모드');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    expect(await screen.findByText('0.10~1.00 사이여야 합니다')).toBeInTheDocument();
  });
});

describe('판단 장치 표 — 진입 비중 축소', () => {
  it('F-3 라벨·축소 수·사유별 수를 보인다', async () => {
    const device: ShadowDevice = {
      id: 'position_sizing',
      side: 'buy',
      kind: 'sizing',
      mode: 'shadow',
      records: 10,
      hits: 4,
      extra: null,
      errors: 0,
      sample_short: true,
      detail: { regime_weak: 3, score_boundary: 2 },
    };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
        HttpResponse.json({ ...MA_GATE_STATS, devices: [device] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    const table = await screen.findByRole('table', { name: '판단 장치' }, { timeout: 3000 });
    const row = within(table)
      .getAllByRole('row')
      .find((r) => within(r).queryByText('진입 비중 축소')) as HTMLElement;
    expect(within(row).getByText('축소 4 (40%) · 약세 3·경계 점수 2')).toBeInTheDocument();
  });
});

describe('보유 종목 — 비중 배지', () => {
  it('F-4 1슬롯 미만만 배지를 붙인다 (1.0·null 은 없음)', async () => {
    const [a, b] = MA_OPEN_POSITIONS.items;
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_POSITIONS}`, () =>
        HttpResponse.json({
          ...MA_OPEN_POSITIONS,
          items: [
            { ...a, slot_weight: 0.5 },
            { ...b, slot_weight: 1 },
            { ...b, id: 9, symbol: '035420', name: '네이버', slot_weight: null },
          ],
        }),
      ),
    );
    renderPage('/market-analysis?tab=positions');
    expect(await screen.findByText('0.5슬롯')).toBeInTheDocument();
    expect(screen.getByText('네이버')).toBeInTheDocument();
    expect(screen.getAllByText(/슬롯$/)).toHaveLength(1);
  });
});
