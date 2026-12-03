// ma-correlation-guard module-4 — 설정 탭 동반 등락 게이트 모드 · 판단 근거의 gate.correlation 줄 (Design §5).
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
  decisionCorrelationNote,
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

describe('설정 — 보유 종목 동반 등락', () => {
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
    const mode = await screen.findByLabelText('동반 등락 게이트 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.correlation_mode).toBe('live');
  });
});

describe('판단 근거 — 가격 동반 등락', () => {
  const record = {
    mode: 'shadow',
    window: 60,
    threshold: 0.7,
    max_held: 1,
    pairs: [
      { symbol: '000660', corr: 0.82, overlap: 60, note: null },
      { symbol: '035720', corr: 0.41, overlap: 60, note: null },
    ],
    correlated: ['000660'],
    would_block: true,
  };
  const note = (correlation: Record<string, unknown>) =>
    decisionCorrelationNote({ correlation } as unknown as MarketDecision['gate']);

  it('E1 묶인 보유 종목·문턱·한도·모드를 보인다', async () => {
    const user = userEvent.setup();
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate: { correlation: record } };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('가격 동반 — 000660 0.82 (문턱 0.7, 한도 1) · 기록만 · 막힘 대상'),
    ).toBeInTheDocument();
  });

  it('E1 묶였어도 한도 미만이면 막힘 대상이 아니다', () => {
    expect(note({ ...record, mode: 'live', max_held: 2, would_block: false })).toBe(
      '가격 동반 — 000660 0.82 (문턱 0.7, 한도 2) · 적용',
    );
  });

  it('E2 묶인 종목이 없으면 가장 높은 상관을 보인다', () => {
    expect(note({ ...record, correlated: [], would_block: false })).toBe(
      '가격 동반 — 최고 0.82 000660 (문턱 0.7) · 기록만',
    );
  });

  it('E2 모두 판정 불가면 종목 수를 보인다', () => {
    const pairs = [{ symbol: '000660', corr: null, overlap: 12, note: 'insufficient' }];
    expect(note({ ...record, pairs, correlated: [], would_block: false })).toBe(
      '가격 동반 — 판정 불가 1종목 (문턱 0.7) · 기록만',
    );
  });

  it('E2 대상 일봉이 없으면 오류를 보인다', () => {
    expect(note({ mode: 'live', error: '대상 일봉 없음' })).toBe(
      '가격 동반 — 대상 일봉 없음 · 적용',
    );
  });

  it('E3 보유 종목이 없으면 줄이 없고 판단 근거로도 세지 않는다', () => {
    const gate = {
      correlation: { ...record, pairs: [], correlated: [], would_block: false },
    } as MarketDecision['gate'];
    expect(decisionCorrelationNote(gate)).toBeNull();
    expect(hasDecisionEvidence({ rationale: null, gate })).toBe(false);
  });

  it('미진입 사유 라벨', () => {
    expect(SKIP_REASON_LABELS.CORRELATION_LIMIT).toBe('보유 종목과 동반 등락');
    expect(translateSkipReason('GATE: CORRELATION_LIMIT(000660 0.82)')).toEqual([
      '보유 종목과 동반 등락 (000660 0.82)',
    ]);
    // Analysis G-9③ — 여러 종목 사유도 한 줄로
    expect(
      translateSkipReason('GATE: CORRELATION_LIMIT(000660 0.82, 035720 0.75)'),
    ).toEqual(['보유 종목과 동반 등락 (000660 0.82, 035720 0.75)']);
  });
});
