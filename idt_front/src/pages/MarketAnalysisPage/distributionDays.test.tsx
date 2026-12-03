// ma-distribution-days module-4 — 설정 탭 분산일 게이트 모드 · 판단 근거의 gate.distribution 줄 (Design §5).
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { SKIP_REASON_LABELS, type MarketDecision } from '@/types/marketAnalysis';
import {
  decisionDistributionNote,
  hasDecisionEvidence,
  translateSkipReason,
} from '@/utils/marketAnalysis';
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

describe('설정 — 시장 분산일', () => {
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
    const mode = await screen.findByLabelText('분산일 게이트 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.distribution_mode).toBe('live');
  });
});

describe('판단 근거 — 시장 분산일', () => {
  const record = {
    mode: 'shadow',
    index: 'KOSPI',
    count: 6,
    window: 25,
    threshold: 5,
    decline_pct: 0.2,
    days: ['2026-11-10'],
    would_block: true,
  };
  const note = (distribution: Record<string, unknown>) =>
    decisionDistributionNote({ distribution } as unknown as MarketDecision['gate']);

  it('E1 지수·분산일 수·기준·모드를 보인다', async () => {
    const user = userEvent.setup();
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate: { distribution: record } };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('분산일 — KOSPI 6/25 (기준 5) · 기록만 · 막힘 대상'),
    ).toBeInTheDocument();
  });

  it('E1 기준 미만이면 막힘 대상이 아니다', () => {
    expect(note({ ...record, mode: 'live', index: 'KOSDAQ', count: 2, would_block: false })).toBe(
      '분산일 — KOSDAQ 2/25 (기준 5) · 적용',
    );
  });

  it('E2 봉이 모자라면 오류를 보인다', () => {
    expect(note({ mode: 'shadow', index: 'KOSPI', error: '지수 봉 부족' })).toBe(
      '분산일 — KOSPI 지수 봉 부족 · 기록만',
    );
    // Analysis G-7 — 판정 실패도 '분산일' 이 한 번만
    expect(note({ mode: 'live', index: 'KOSDAQ', error: '판정 실패' })).toBe(
      '분산일 — KOSDAQ 판정 실패 · 적용',
    );
  });

  it('E3 기록이 없으면 줄이 없고 판단 근거로도 세지 않는다', () => {
    const gate = {} as MarketDecision['gate'];
    expect(decisionDistributionNote(gate)).toBeNull();
    expect(hasDecisionEvidence({ rationale: null, gate })).toBe(false);
  });

  it('미진입 사유 라벨', () => {
    expect(SKIP_REASON_LABELS.DISTRIBUTION_DAYS).toBe('시장 분산일 과다');
    expect(translateSkipReason('GATE: DISTRIBUTION_DAYS(KOSPI 6/25)')).toEqual([
      '시장 분산일 과다 (KOSPI 6/25)',
    ]);
  });
});
