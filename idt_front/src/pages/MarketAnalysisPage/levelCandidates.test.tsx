// ma-missing-price-levels module-3 — 설정 카드 · 미진입 사유 카드 줄 · 판단 근거 · 판단표 행 (Design §5.4).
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

const STATS = {
  recorded: 18,
  fillable: 4,
  applied: 0,
  price_ok: 1,
  would_pass: 0,
  no_resistance: 2,
  no_support: 0,
  errors: 0,
};

const mockStats = (extra: Record<string, unknown>) =>
  mockApi(
    http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
      HttpResponse.json({ ...MA_GATE_STATS, ...extra }),
    ),
  );

describe('설정 — 가격 후보', () => {
  it('U1 모드를 보이고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('가격 후보 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.level_candidates_mode).toBe('live');
  });
});

describe('미진입 사유 카드 — 서버 후보', () => {
  it('U2 건수를 한 줄로 보인다', async () => {
    mockStats({ level_candidates: STATS });
    renderPage('/market-analysis?tab=watchlist');
    expect(
      await screen.findByText(
        '서버 후보: 채울 수 있음 4 · 가격 조건 통과 1 · 위 저항 없음 2 · 아래 지지 없음 0',
        {},
        { timeout: 3000 },
      ),
    ).toBeInTheDocument();
  });

  it('U2 실제 채움이 있으면 덧붙인다', async () => {
    mockStats({ level_candidates: { ...STATS, applied: 3 } });
    renderPage('/market-analysis?tab=watchlist');
    expect(await screen.findByText(/아래 지지 없음 0 · 실제 채움 3/, {}, { timeout: 3000 })).toBeInTheDocument();
  });

  it('U2 기록이 없으면 줄을 숨긴다', async () => {
    mockStats({ level_candidates: { ...STATS, recorded: 0 } });
    renderPage('/market-analysis?tab=watchlist');
    await screen.findByText(/가격 조건 진단이 있는 기록/, {}, { timeout: 3000 });
    expect(screen.queryByText(/서버 후보:/)).not.toBeInTheDocument();
  });
});

describe('판단 근거 — 서버 가격 후보', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };
  const RECORD = {
    mode: 'shadow',
    resistances: [
      { price: '17340', date: '2026-06-16', pct: '6.38' },
      { price: '18500', date: '2026-05-26', pct: '13.50' },
    ],
    supports: [{ price: '15170', date: '2026-06-08', pct: '-6.93' }],
    missing: 'target_only',
    fill: { target: '17340', stop: null },
    no_candidate: [],
    rr: '0.51',
    stop_pct: '12.52',
    reasons: ['STOP_TOO_WIDE', 'RR_BELOW_MIN'],
    price_ok: false,
    would_pass: false,
    applied: false,
  };

  it('U3 후보 목록과 채웠을 때 결과를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ level_candidates: RECORD });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '서버 가격 후보 (기록만) — 저항 17,340원(06-16, +6.4%) · 18,500원(05-26, +13.5%) / 지지 15,170원(06-08, -6.9%)',
      ),
    ).toBeInTheDocument();
    const reasons = `${SKIP_REASON_LABELS.STOP_TOO_WIDE}·${SKIP_REASON_LABELS.RR_BELOW_MIN}`;
    expect(
      screen.getByText(`목표가를 17,340원으로 채우면 손익비 0.51 · 손절폭 12.5% → ${reasons}`),
    ).toBeInTheDocument();
  });

  it('U3 live 에서 채워 판정했고 가격 조건을 통과한 경우', async () => {
    const user = userEvent.setup();
    renderWith({
      level_candidates: { ...RECORD, mode: 'live', applied: true, rr: '2.10', stop_pct: '3.60', reasons: [] },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('목표가를 17,340원으로 채워 판정함 손익비 2.10 · 손절폭 3.6% → 가격 조건 통과'),
    ).toBeInTheDocument();
  });

  it('U3 채운 값이 현재가 반대편이면 그 사유를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({
      level_candidates: { ...RECORD, rr: null, stop_pct: null, reasons: ['LEVELS_INVALID'] },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(`목표가를 17,340원으로 채우면 → ${SKIP_REASON_LABELS.LEVELS_INVALID}`),
    ).toBeInTheDocument();
  });

  it('U3 한쪽만 채워져 다른 쪽이 비면 손익비 없음을 적는다', async () => {
    const user = userEvent.setup();
    renderWith({
      level_candidates: {
        ...RECORD,
        missing: 'both',
        rr: null,
        stop_pct: null,
        reasons: [],
        no_candidate: ['NO_SUPPORT_BELOW'],
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('목표가를 17,340원으로 채우면 — 다른 쪽 가격이 없어 손익비를 계산하지 못함'),
    ).toBeInTheDocument();
    expect(screen.getByText('현재가 아래 일봉 저점 없음')).toBeInTheDocument();
  });

  it('U3 후보가 없으면 그 사실을 적는다', async () => {
    const user = userEvent.setup();
    renderWith({
      level_candidates: {
        mode: 'shadow',
        resistances: [],
        supports: [],
        missing: 'target_only',
        fill: null,
        no_candidate: ['NO_RESISTANCE_ABOVE'],
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('서버 가격 후보 (기록만) — 저항 없음 / 지지 없음')).toBeInTheDocument();
    expect(screen.getByText('현재가 위 일봉 고점 없음')).toBeInTheDocument();
  });

  it('U3 계산 오류', async () => {
    const user = userEvent.setup();
    renderWith({ level_candidates: { mode: 'live', error: '판정 실패' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('서버 가격 후보 (적용) — 후보 계산 실패')).toBeInTheDocument();
  });
});

describe('판단 장치 표', () => {
  it('가격 후보 행에 채울 수 있음·가격 조건 통과 수가 보인다', async () => {
    const device: ShadowDevice = {
      id: 'level_candidates',
      side: 'buy',
      kind: 'levels',
      mode: 'shadow',
      records: 20,
      hits: 4,
      extra: null,
      errors: 0,
      sample_short: false,
      detail: { price_ok: 1, would_pass: 0, no_resistance: 0, no_support: 0 },
    };
    mockStats({ devices: [device] });
    renderPage('/market-analysis?tab=watchlist');
    const table = await screen.findByRole('table', { name: '판단 장치' }, { timeout: 3000 });
    const row = within(
      within(table)
        .getAllByRole('row')
        .find((r) => r.textContent?.includes('가격 후보'))!,
    );
    expect(row.getByText('채울 수 있음 4 (20%) · 가격 조건 통과 1')).toBeInTheDocument();
  });
});
