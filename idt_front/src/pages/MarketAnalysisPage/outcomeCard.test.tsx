// ma-outcome-tracking module-4 — 관심종목 탭 '판단 후 성과' 카드와 목록 열 (Design §5, F1~F7).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import {
  MA_ACCESS_MANAGER,
  MA_ACCESS_VIEWER,
  MA_OUTCOME_STATS,
  MA_WATCHLIST,
  marketAnalysisHandlers,
} from '@/__tests__/mocks/marketAnalysisMocks';
import type { DecisionOutcome, MarketDecision, OutcomeStats } from '@/types/marketAnalysis';
import { formatDecisionOutcome, formatRr } from '@/utils/marketAnalysis';
import MarketAnalysisPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const renderWatchlist = () =>
  render(
    <MemoryRouter initialEntries={['/market-analysis?tab=watchlist']}>
      <MarketAnalysisPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );

/** outcome-stats 요청 쿼리를 기록하며 응답한다 */
const recordStats = (body: OutcomeStats = MA_OUTCOME_STATS, access = MA_ACCESS_MANAGER) => {
  const seen: URLSearchParams[] = [];
  server.use(
    http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_STATS}`, ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json(body);
    }),
    ...marketAnalysisHandlers(access),
  );
  return seen;
};

const card = async () =>
  within(await screen.findByRole('region', { name: '판단 후 성과' }, { timeout: 3000 }));

/** 집계가 그려질 때까지 기다린 카드 */
const loadedCard = async () => {
  const c = await card();
  await c.findByRole('table', { name: '보류 사유별 성과' }, { timeout: 3000 });
  return c;
};

const outcome = (over: Partial<DecisionOutcome> = {}): DecisionOutcome => ({
  status: 'tracking',
  horizon: 10,
  return_pct: -3.2,
  excess_pct: -1.1,
  high_pct: 4,
  low_pct: -6.3,
  reach: 'stop',
  base_date: '2026-11-27',
  adjusted: false,
  halted: false,
  ...over,
});

describe('관심종목 판단 후 성과 카드', () => {
  it('F1 건수·마지막 반영일·전체 요약·도달 건수·안내 문장을 보인다', async () => {
    recordStats();
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByText('측정 85 · 대기 14 · 거래정지 1 · 판단가 없음 4 · 2026-12-16 종가 기준')).toBeInTheDocument();
    expect(
      c.getByText('전체 85건 · 중앙값 -0.80% · 평균 +1.20% · 상승 44.7% · 지수 대비 -0.50%p'),
    ).toBeInTheDocument();
    expect(c.getByText(/^보류 82건 · 중앙값 -1\.10%/)).toBeInTheDocument();
    expect(c.getByText(/목표 먼저 5 · 손절 먼저 9/)).toBeInTheDocument();
    expect(c.getByText(/판단가 대비 종가 기준입니다/)).toBeInTheDocument();
    const table = within(c.getByRole('table', { name: '보류 사유별 성과' }));
    const row = within(table.getByText('점수가 체제별 최소 점수보다 낮음').closest('tr') as HTMLElement);
    expect(row.getByText('70')).toBeInTheDocument();
    expect(row.getByText('41')).toBeInTheDocument();
    expect(row.getByText('-1.40%')).toBeInTheDocument();
  });

  it('F1 판단 장치 비교와 놓친 기회·회피한 손실을 보인다', async () => {
    recordStats();
    renderWatchlist();
    const c = await loadedCard();
    const devices = within(c.getByRole('table', { name: '판단 장치별 성과' }));
    const row = within(devices.getByText('시장 분산일').closest('tr') as HTMLElement);
    expect(row.getByText('22건 · -2.60%')).toBeInTheDocument();
    expect(row.getByText('51건 · +0.30%')).toBeInTheDocument();
    const missed = within(c.getByRole('region', { name: /놓친 기회/ }));
    expect(missed.getByText('SK하이닉스')).toBeInTheDocument();
    expect(missed.getByText(/10거래일 · \+18\.40%/)).toBeInTheDocument();
    const avoided = within(c.getByRole('region', { name: /회피한 손실/ }));
    expect(avoided.getByText(/5거래일 · -12\.30%/)).toBeInTheDocument();
    expect(avoided.getByText(/손익비 부족/)).toBeInTheDocument();
  });

  it('F2 기준을 바꿔도 다시 요청하지 않는다', async () => {
    const seen = recordStats();
    renderWatchlist();
    const c = await loadedCard();
    const before = seen.length;
    await userEvent.click(c.getByRole('button', { name: '신호' }));
    const signals = within(c.getByRole('table', { name: '신호별 성과' }));
    expect(signals.getByText('갭')).toBeInTheDocument();
    expect(signals.queryByText('이 사유만')).not.toBeInTheDocument();
    await userEvent.click(c.getByRole('button', { name: '손익비' }));
    expect(within(c.getByRole('table', { name: '손익비별 성과' })).getByText('3 이상')).toBeInTheDocument();
    await userEvent.click(c.getByRole('button', { name: '점수' }));
    expect(within(c.getByRole('table', { name: '점수별 성과' })).getByText('점수 없음')).toBeInTheDocument();
    expect(seen.length).toBe(before);
  });

  it('F3 20건 미만 행에 표본 부족을 붙인다', async () => {
    recordStats();
    renderWatchlist();
    const c = await loadedCard();
    const table = within(c.getByRole('table', { name: '보류 사유별 성과' }));
    const short = within(table.getByText('손익비 부족').closest('tr') as HTMLElement);
    expect(short.getByText('표본 부족')).toBeInTheDocument();
    const enough = within(table.getByText('점수가 체제별 최소 점수보다 낮음').closest('tr') as HTMLElement);
    expect(enough.queryByText('표본 부족')).not.toBeInTheDocument();
  });

  it('F4 측정 기간·기간·체제를 바꾸면 그 값으로 다시 묻는다', async () => {
    const seen = recordStats();
    renderWatchlist();
    const c = await loadedCard();
    expect(seen.at(-1)?.get('period')).toBe('90d');
    expect(seen.at(-1)?.get('horizon')).toBe('5');
    expect(seen.at(-1)?.has('regime')).toBe(false);
    await userEvent.click(c.getByRole('button', { name: '10거래일' }));
    await waitFor(() => expect(seen.at(-1)?.get('horizon')).toBe('10'));
    await userEvent.click(c.getByRole('button', { name: '최근 30일' }));
    await waitFor(() => expect(seen.at(-1)?.get('period')).toBe('30d'));
    await userEvent.selectOptions(c.getByLabelText('성과 체제'), 'bear');
    await waitFor(() => expect(seen.at(-1)?.get('regime')).toBe('bear'));
  });

  it('F5 보기 권한에는 갱신 버튼이 없다', async () => {
    recordStats(MA_OUTCOME_STATS, MA_ACCESS_VIEWER);
    renderWatchlist();
    const c = await loadedCard();
    expect(c.queryByRole('button', { name: '지금 갱신' })).not.toBeInTheDocument();
  });

  it('F5 지금 갱신을 누르면 실행을 요청하고, 이미 실행 중이면 사유를 보인다', async () => {
    let posts = 0;
    server.use(
      http.post(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_RUN_NOW}`, () => {
        posts += 1;
        if (posts === 1) return HttpResponse.json({ run_id: 12 }, { status: 202 });
        return HttpResponse.json(
          { detail: { code: 'MA_OUTCOME_RUNNING', message: '성과 갱신이 이미 실행 중입니다.' } },
          { status: 409 },
        );
      }),
    );
    recordStats();
    renderWatchlist();
    const c = await loadedCard();
    await userEvent.click(c.getByRole('button', { name: '지금 갱신' }));
    await waitFor(() => expect(posts).toBe(1));
    await userEvent.click(await c.findByRole('button', { name: '지금 갱신' }));
    expect(await c.findByRole('alert')).toHaveTextContent('성과 갱신이 이미 실행 중입니다.');
  });

  it('F1 마지막 갱신이 실패로 끝나도 반영 기준일은 그대로 보인다', async () => {
    recordStats({
      ...MA_OUTCOME_STATS,
      run: {
        ...MA_OUTCOME_STATS.run,
        last: { ...MA_OUTCOME_STATS.run.last!, status: 'failed', last_day: null, error: 'INDEX_UNAVAILABLE' },
      },
    });
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByText(/2026-12-16 종가 기준$/)).toBeInTheDocument();
  });

  it('F5 갱신이 도는 동안 버튼을 막고, 마지막 실패 사유를 보인다', async () => {
    recordStats({
      ...MA_OUTCOME_STATS,
      run: {
        ...MA_OUTCOME_STATS.run,
        running: true,
        last: { ...MA_OUTCOME_STATS.run.last!, status: 'partial', failed: 3, error: 'RUN_TIMEOUT' },
      },
    });
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByRole('button', { name: '갱신 중' })).toBeDisabled();
    expect(c.getByText('마지막 갱신: 일부 실패 · 실패 3종목 · 시간 상한 초과')).toBeInTheDocument();
  });

  it('F6 목록에 손익비와 판단 후 열을 보인다', async () => {
    const item = (id: number, over: Partial<MarketDecision>): MarketDecision => ({
      ...MA_WATCHLIST.items[0],
      id,
      ...over,
    });
    // 기본 응답 묶음 뒤에 덮어써야 이 목록이 먼저 잡힌다
    recordStats();
    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({
          ...MA_WATCHLIST,
          total: 2,
          items: [
            item(31, { name: '가나전자', outcome: outcome(), gate: { rr: '1.2' } }),
            item(32, { name: '다라화학', outcome: null, gate: null }),
          ],
        }),
      ),
    );
    renderWatchlist();
    const table = within(await screen.findByRole('table', { name: '관심종목' }, { timeout: 3000 }));
    expect(table.getByRole('columnheader', { name: '손익비' })).toBeInTheDocument();
    expect(table.getByRole('columnheader', { name: '판단 후' })).toBeInTheDocument();
    const first = within(table.getByText('가나전자').closest('tr') as HTMLElement);
    expect(first.getByText('1.20')).toBeInTheDocument();
    expect(first.getByText('-3.2% (10거래일)')).toBeInTheDocument();
    const second = within(table.getByText('다라화학').closest('tr') as HTMLElement);
    expect(second.getByText('대기')).toBeInTheDocument();
  });

  it('F6 판단 후 칸의 값·대기·거래정지·빈 칸 규칙', () => {
    const d = (over: Partial<DecisionOutcome> | null, price: number | null = 10000) => ({
      price_at_decision: price,
      outcome: over === null ? null : outcome(over),
    });
    expect(formatDecisionOutcome(d({ horizon: 5, return_pct: 2.04 }))).toBe('+2.0% (5거래일)');
    expect(formatDecisionOutcome(d({ horizon: null, return_pct: null }))).toBe('대기');
    expect(formatDecisionOutcome(d({ horizon: null, return_pct: null, halted: true }))).toBe('거래정지');
    expect(formatDecisionOutcome(d({ horizon: 5, halted: true }))).toBe('-3.2% (5거래일)');
    expect(formatDecisionOutcome(d({ status: 'excluded', horizon: null }))).toBe('-');
    expect(formatDecisionOutcome(d(null))).toBe('대기');
    expect(formatDecisionOutcome(d(null, null))).toBe('-');
    expect(formatDecisionOutcome({ price_at_decision: 100 })).toBe('대기');
    expect([formatRr('4.00'), formatRr(1.234), formatRr(null), formatRr(''), formatRr('x')]).toEqual([
      '4.00',
      '1.23',
      '-',
      '-',
      '-',
    ]);
  });

  it('F7 매수 판단이 없으면 빈 상태, 아직 측정 전이면 안내를 보인다', async () => {
    const empty = { ...MA_OUTCOME_STATS.coverage, decisions: 0, measured: 0, deduped: 0 };
    recordStats({ ...MA_OUTCOME_STATS, coverage: empty });
    const first = renderWatchlist();
    expect(await (await card()).findByText('이 기간 매수 판단이 없습니다.')).toBeInTheDocument();
    first.unmount();

    recordStats({
      ...MA_OUTCOME_STATS,
      horizon: 20,
      coverage: { ...MA_OUTCOME_STATS.coverage, measured: 0, waiting: 99 },
    });
    renderWatchlist();
    const c = await card();
    expect(await c.findByText(/20거래일이 지난 판단이 아직 없습니다/)).toBeInTheDocument();
    expect(c.queryByRole('table', { name: '보류 사유별 성과' })).not.toBeInTheDocument();
  });

  it('F7 조회가 실패해도 필터는 남고 오류를 보인다', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_STATS}`, () =>
        HttpResponse.json({ detail: { code: 'X', message: '' } }, { status: 500 }),
      ),
      ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
    );
    renderWatchlist();
    const c = await card();
    expect(await c.findByRole('alert')).toBeInTheDocument();
    expect(c.getByRole('button', { name: '20거래일' })).toBeInTheDocument();
    // 카드가 실패해도 관심종목 표는 그대로다
    expect(await screen.findByRole('table', { name: '관심종목' })).toBeInTheDocument();
  });
});
