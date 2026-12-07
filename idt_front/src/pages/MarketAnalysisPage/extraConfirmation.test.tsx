// ma-extra-confirmation module-4 — 설정 카드 · 판단 근거 줄 · 판단표 행 · 미진입 사유 라벨 (Design §5).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { SKIP_REASON_LABELS, type ShadowDevice } from '@/types/marketAnalysis';
import {
  MA_ACCESS_MANAGER,
  MA_GATE_STATS,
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

describe('설정 — 약세 체제 추가 확인', () => {
  it('S1 모드와 체제별 필요 개수를 보이고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('약세 추가 확인 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    const bear = screen.getByLabelText('하락 추가 확인 필요 개수');
    expect(bear).toHaveValue(1);
    await user.clear(bear);
    await user.type(bear, '2');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.extra_confirmation_mode).toBe('live');
    expect((body!.extra_confirmation_by_regime as Record<string, number>).bear).toBe(2);
  });
});

describe('판단 근거 — 약세 추가 확인', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };

  it('E1 필요·충족·모름·막힘 대상을 한 줄로 보인다', async () => {
    const user = userEvent.setup();
    renderWith({
      extra_confirmation: {
        mode: 'shadow',
        regime: 'strong_bear',
        required: 1,
        met: [],
        missed: ['flow'],
        unknown: ['leader'],
        smart_net_5d: -10,
        macro_codes: ['NO_BRIEF'],
        would_block: true,
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '약세 추가 확인 — 강한 하락 1개 필요 · 충족 없음 · 미충족 수급 · 모름 주도 업종 · 기록만 · 막힘 대상',
      ),
    ).toBeInTheDocument();
  });

  it('E2 판정 오류', async () => {
    const user = userEvent.setup();
    renderWith({ extra_confirmation: { mode: 'live', regime: 'bear', error: '판정 실패' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('약세 추가 확인 — 판정 실패 · 적용')).toBeInTheDocument();
  });
});

describe('판단 장치 표 · 사유 라벨', () => {
  it('T1 판단표에 약세 추가 확인 행이 보인다', async () => {
    const device: ShadowDevice = {
      id: 'extra_confirmation',
      side: 'buy',
      kind: 'gate',
      mode: 'shadow',
      records: 20,
      hits: 4,
      extra: 1,
      errors: 0,
      sample_short: false,
      detail: {},
    };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
        HttpResponse.json({ ...MA_GATE_STATS, devices: [device] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    const table = await screen.findByRole('table', { name: '판단 장치' }, { timeout: 3000 });
    const row = within(
      within(table)
        .getAllByRole('row')
        .find((r) => r.textContent?.includes('약세 추가 확인'))!,
    );
    expect(row.getByText('막힘 대상 4 (20%)')).toBeInTheDocument();
  });

  it('T2 미진입 사유 라벨', () => {
    expect(SKIP_REASON_LABELS.EXTRA_CONFIRMATION).toBe('약세 추가 확인 부족');
  });
});
