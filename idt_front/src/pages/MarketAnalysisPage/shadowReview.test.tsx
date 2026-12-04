// ma-shadow-review module-3 — 미진입 사유 카드의 '판단 장치' 표 (Design §5, T1~T3).
import { render, screen, within } from '@testing-library/react';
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
  marketAnalysisHandlers,
} from '@/__tests__/mocks/marketAnalysisMocks';
import MarketAnalysisPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const base = {
  side: 'buy',
  extra: 0,
  errors: 0,
  sample_short: false,
  detail: {},
} as const;

const DEVICES: ShadowDevice[] = [
  { ...base, id: 'reentry', kind: 'gate', mode: 'shadow', records: 40, hits: 10, extra: 4 },
  { ...base, id: 'correlation', kind: 'gate', mode: 'live', records: 3, hits: 0, sample_short: true },
  {
    ...base,
    id: 'industry_f2',
    kind: 'f2',
    mode: 'shadow',
    records: 30,
    hits: 3,
    extra: 1,
    detail: { server_fail: 2 },
  },
  {
    ...base,
    id: 'macro',
    kind: 'macro',
    mode: 'off',
    records: 0,
    hits: 0,
    sample_short: true,
    detail: { to_pass: 0, to_block: 0 },
  },
  {
    ...base,
    id: 'sell_disclosures',
    side: 'sell',
    kind: 'disclosure',
    mode: 'always',
    records: 25,
    hits: 5,
    extra: null,
    errors: 1,
  },
];

const renderWith = (devices: ShadowDevice[]) => {
  server.use(
    http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
      HttpResponse.json({ ...MA_GATE_STATS, devices }),
    ),
    ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
  );
  render(
    <MemoryRouter initialEntries={['/market-analysis?tab=watchlist']}>
      <MarketAnalysisPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );
};

const deviceTable = async () =>
  screen.findByRole('table', { name: '판단 장치' }, { timeout: 3000 });

const rowOf = (table: HTMLElement, name: string) =>
  within(table)
    .getAllByRole('row')
    .find((r) => r.textContent?.includes(name))!;

describe('미진입 사유 카드 — 판단 장치 표', () => {
  it('T1 장치 이름·모드·기록·해당(비율)·추가 차단·오류를 보인다', async () => {
    renderWith(DEVICES);
    const table = await deviceTable();
    const row = within(rowOf(table, '재진입 냉각'));
    expect(row.getByText('기록만')).toBeInTheDocument();
    expect(row.getByText('40')).toBeInTheDocument();
    expect(row.getByText('막힘 대상 10 (25%)')).toBeInTheDocument();
    expect(row.getByText('4')).toBeInTheDocument();
    expect(
      screen.getByText(/추가 차단 = 막힘 대상이면서 실제 게이트는 통과한 판단/),
    ).toBeInTheDocument();
  });

  it('T2 표본 부족·기록 0·추가 차단 없음을 표시한다', async () => {
    renderWith(DEVICES);
    const table = await deviceTable();
    expect(within(rowOf(table, '보유 동반 등락')).getByText('표본 부족')).toBeInTheDocument();
    const macro = within(rowOf(table, '시장 브리프 보정'));
    expect(macro.getByText('-')).toBeInTheDocument();
    const sell = within(rowOf(table, '보유 중 공시(매도)'));
    expect(sell.getByText('중대 공시 5 (20%)')).toBeInTheDocument();
    expect(sell.queryByText('표본 부족')).toBeNull();
  });

  it('T3 모드 라벨 — 적용·끔·항상', async () => {
    renderWith(DEVICES);
    const table = await deviceTable();
    expect(within(rowOf(table, '보유 동반 등락')).getByText('적용')).toBeInTheDocument();
    expect(within(rowOf(table, '시장 브리프 보정')).getByText('끔')).toBeInTheDocument();
    expect(within(rowOf(table, '보유 중 공시(매도)')).getByText('항상')).toBeInTheDocument();
  });

  it('장치 기록이 없는 이전 응답이면 표를 그리지 않는다', async () => {
    renderWith([]);
    await screen.findByRole('table', { name: '미진입 사유 분포' }, { timeout: 3000 });
    expect(screen.queryByRole('table', { name: '판단 장치' })).toBeNull();
  });
});

describe('판단 장치 표 — Analysis G-1·G-3·G-7', () => {
  it('표 제목, F2 서버 fail 수, 종류별 추가 차단 뜻을 보인다', async () => {
    renderWith(DEVICES);
    const table = await deviceTable();
    expect(screen.getByText('판단 장치 (기록으로 본 전환 영향)')).toBeInTheDocument();
    expect(within(rowOf(table, 'F2 서버 판정')).getByText('LLM 과 다름 3 (10%) · 서버 fail 2')).toBeInTheDocument();
    expect(screen.getByText(/F2 는 켜면 새로 fail/)).toBeInTheDocument();
    expect(screen.getByText(/브리프 보정은 켜면 새로 막힘/)).toBeInTheDocument();
  });
});
