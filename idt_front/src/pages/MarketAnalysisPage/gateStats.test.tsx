// ma-entry-gate-diagnostics module-4 — 관심종목 탭 '미진입 사유' 카드 (Design §5, F1~F4).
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
  MA_GATE_STATS,
  marketAnalysisHandlers,
} from '@/__tests__/mocks/marketAnalysisMocks';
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

/** gate-stats 요청 쿼리를 기록하며 응답한다 */
const recordStats = (body = MA_GATE_STATS) => {
  const seen: URLSearchParams[] = [];
  server.use(
    http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json(body);
    }),
    ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
  );
  return seen;
};

const card = async () =>
  within(await screen.findByRole('region', { name: '미진입 사유' }, { timeout: 3000 }));

/** 집계가 그려질 때까지 기다린 카드 */
const loadedCard = async () => {
  const c = await card();
  await c.findByRole('table', { name: '미진입 사유 분포' }, { timeout: 3000 });
  return c;
};

describe('관심종목 미진입 사유 카드', () => {
  it('F1 합계·사유 한글 라벨·체제 건수·점수 통과 뒤 사유·가격 비움을 보인다', async () => {
    recordStats();
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByText(/매수 판단 62 · 진입 1/)).toBeInTheDocument();
    expect(c.getByText('점수가 체제별 최소 점수보다 낮음')).toBeInTheDocument();
    expect(c.getByText('52')).toBeInTheDocument();
    expect(c.getByText(/강한 하락 45/)).toBeInTheDocument();
    expect(c.getByText(/점수 통과 6건/)).toBeInTheDocument();
    expect(c.getByText(/손익비 부족 \+ 손절폭이 너무 큼 2/)).toBeInTheDocument();
    expect(c.getByText(/둘 다 비움 21/)).toBeInTheDocument();
    expect(c.getByText(/진단 전 21/)).toBeInTheDocument();
    expect(c.getByText(/손익비 중앙값 0\.64/)).toBeInTheDocument();
  });

  it('F2 기간 버튼이 카드 요청 기간을 바꾼다', async () => {
    const seen = recordStats();
    renderWatchlist();
    await loadedCard();
    expect(seen.at(-1)?.get('period')).toBe('7d');
    await userEvent.click(screen.getByRole('button', { name: '30일' }));
    await waitFor(() => expect(seen.at(-1)?.get('period')).toBe('30d'));
  });

  it('F3 what-if 를 적용하면 새 기준으로 다시 묻고 근사 안내를 보인다', async () => {
    const seen = recordStats();
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByText(/가격 조건만 바꾼 근사치/)).toBeInTheDocument();
    const rr = c.getByLabelText('what-if 손익비');
    const stop = c.getByLabelText('what-if 손절폭');
    await userEvent.clear(rr);
    await userEvent.type(rr, '1.5');
    await userEvent.clear(stop);
    await userEvent.type(stop, '10');
    await userEvent.click(c.getByRole('button', { name: '적용' }));
    await waitFor(() => {
      expect(seen.at(-1)?.get('min_rr')).toBe('1.5');
      expect(seen.at(-1)?.get('max_stop_pct')).toBe('10');
    });
  });

  it('F3 체제를 고르면 그 체제로 다시 묻는다', async () => {
    const seen = recordStats();
    renderWatchlist();
    const c = await loadedCard();
    await userEvent.selectOptions(c.getByLabelText('체제'), 'neutral');
    await waitFor(() => expect(seen.at(-1)?.get('regime')).toBe('neutral'));
  });

  it('F4 판단이 없으면 빈 안내, 실패해도 아래 목록은 보인다', async () => {
    recordStats({ ...MA_GATE_STATS, total: 0, entered: 0, reasons: [] });
    const { unmount } = renderWatchlist();
    expect(await (await card()).findByText('이 기간 매수 판단이 없습니다.')).toBeInTheDocument();
    unmount();

    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () => new HttpResponse(null, { status: 500 })),
      ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
    );
    renderWatchlist();
    expect(await (await card()).findByRole('alert', undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole('table', { name: '관심종목' })).toBeInTheDocument();
  });
});

describe('미진입 사유 카드 — 상태 처리 (analysis I-1·I-2·M-3·M-6)', () => {
  it('I-1 what-if 가 100 을 넘으면 요청하지 않고 범위를 알린다', async () => {
    const seen = recordStats();
    renderWatchlist();
    const c = await loadedCard();
    const before = seen.length;
    await userEvent.type(c.getByLabelText('what-if 손익비'), '150');
    await userEvent.click(c.getByRole('button', { name: '적용' }));
    expect(c.getByText('0보다 크고 100 이하인 값만 넣을 수 있습니다.')).toBeInTheDocument();
    expect(seen.slice(before).some((q) => q.get('min_rr') === '150')).toBe(false);
  });

  it('I-1 조회가 실패해도 체제 선택과 what-if 입력은 남는다', async () => {
    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () => new HttpResponse(null, { status: 500 })),
      ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
    );
    renderWatchlist();
    const c = await card();
    expect(await c.findByRole('alert', undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(c.getByLabelText('체제')).toBeInTheDocument();
    expect(c.getByLabelText('what-if 손익비')).toBeInTheDocument();
  });

  it('I-2 고른 체제가 0건이어도 선택이 남아 전체로 되돌릴 수 있다', async () => {
    const seen: URLSearchParams[] = [];
    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, ({ request }) => {
        const q = new URL(request.url).searchParams;
        seen.push(q);
        return HttpResponse.json(
          q.get('regime') ? { ...MA_GATE_STATS, total: 0, entered: 0, reasons: [] } : MA_GATE_STATS,
        );
      }),
      ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
    );
    renderWatchlist();
    const c = await loadedCard();
    await userEvent.selectOptions(c.getByLabelText('체제'), 'neutral');
    expect(await c.findByText('이 기간 매수 판단이 없습니다.')).toBeInTheDocument();
    const select = c.getByLabelText('체제') as HTMLSelectElement;
    expect(select.value).toBe('neutral');
    await userEvent.selectOptions(select, '');
    await waitFor(() => expect(seen.at(-1)?.get('regime')).toBeNull());
  });

  it('M-3·M-6 에이전트 보류와 남은 사유 없음을 구분하고, 진단 있는 기록 수를 보인다', async () => {
    recordStats({
      ...MA_GATE_STATS,
      with_levels: 3,
      after_score: [
        { codes: [], count: 1 },
        { codes: ['DECISION_SKIP'], count: 2 },
      ],
    });
    renderWatchlist();
    const c = await loadedCard();
    expect(c.getByText(/남은 사유 없음 1/)).toBeInTheDocument();
    expect(c.getByText(/판단 에이전트가 보류 2/)).toBeInTheDocument();
    expect(c.getByText('가격 조건 진단이 있는 기록 3 / 58건')).toBeInTheDocument();
  });
});
