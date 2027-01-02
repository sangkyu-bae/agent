// ma-level-fill-outcome §5.4·§8.3 — '판단 후 성과' 카드의 "서버 후보로 채웠다면" 영역.
import { render, screen, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import {
  MA_ACCESS_MANAGER,
  MA_OUTCOME_STATS,
  marketAnalysisHandlers,
  outcomeGroup,
} from '@/__tests__/mocks/marketAnalysisMocks';
import type { OutcomeLevelFill, OutcomeStats } from '@/types/marketAnalysis';
import MarketAnalysisPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const renderWith = (fill: Partial<OutcomeLevelFill> = {}, over: Partial<OutcomeStats> = {}) => {
  const body: OutcomeStats = {
    ...MA_OUTCOME_STATS,
    level_fill: { ...MA_OUTCOME_STATS.level_fill, ...fill },
    ...over,
  };
  server.use(
    http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_STATS}`, () => HttpResponse.json(body)),
    ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
  );
  render(
    <MemoryRouter initialEntries={['/market-analysis?tab=watchlist']}>
      <MarketAnalysisPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );
};

/** 집계가 그려질 때까지 기다린 카드 */
const loadedCard = async () => {
  const card = within(await screen.findByRole('region', { name: '판단 후 성과' }, { timeout: 3000 }));
  await card.findByRole('table', { name: '보류 사유별 성과' }, { timeout: 3000 });
  return card;
};

const fillSection = (card: Awaited<ReturnType<typeof loadedCard>>) =>
  within(card.getByRole('region', { name: '서버 후보로 채웠다면' }));

describe('판단 후 성과 — 서버 후보로 채웠다면', () => {
  it('건수·소급 건수·도달 여섯 숫자·가격 조건 통과 도달을 보인다', async () => {
    renderWith();
    const s = fillSection(await loadedCard());
    expect(s.getByText('서버 후보로 채웠다면 14건 (그중 나중에 계산 12건)')).toBeInTheDocument();
    expect(
      s.getByText(
        '채운 가격 기준 도달: 목표 먼저 6 · 손절 먼저 3 · 같은 날 0 · 미도달 1 · 판정 전 4 · 판정 불가 0',
      ),
    ).toBeInTheDocument();
    expect(
      s.getByText(
        '그중 가격 조건 통과: 목표 먼저 1 · 손절 먼저 0 · 같은 날 0 · 미도달 0 · 판정 전 0 · 판정 불가 0',
      ),
    ).toBeInTheDocument();
    expect(s.getByText(/목표가가 판단가에 가까우면 쉽게 닿으니/)).toBeInTheDocument();
  });

  it('가격 조건 통과·미통과 그룹의 수익률과 표본 부족을 보인다', async () => {
    renderWith();
    const s = fillSection(await loadedCard());
    const ok = s.getByText(/^가격 조건 통과 1건 · 중앙값 \+9\.20% · 평균 \+9\.20%/);
    const fail = s.getByText(/^가격 조건 미통과 11건 · 중앙값 -3\.40%/);
    expect(within(ok).getByText('· 표본 부족')).toBeInTheDocument();
    expect(within(fail).getByText('· 표본 부족')).toBeInTheDocument();
  });

  it('표본이 충분하면 표본 부족을 붙이지 않는다', async () => {
    renderWith({ price_fail: outcomeGroup('price_fail', { n: 25, sample_short: false }) });
    const s = fillSection(await loadedCard());
    const fail = s.getByText(/^가격 조건 미통과 25건/);
    expect(within(fail).queryByText('· 표본 부족')).not.toBeInTheDocument();
  });

  it('소급 건이 없으면 괄호 문구를 빼고 보인다', async () => {
    renderWith({ n: 2, backfilled: 0 });
    const s = fillSection(await loadedCard());
    expect(s.getByText('서버 후보로 채웠다면 2건')).toBeInTheDocument();
    expect(s.queryByText(/그중 나중에 계산/)).not.toBeInTheDocument();
  });

  it('채움 판단이 0건이면 영역을 그리지 않는다', async () => {
    renderWith({ n: 0, backfilled: 0 });
    const card = await loadedCard();
    expect(card.queryByRole('region', { name: '서버 후보로 채웠다면' })).not.toBeInTheDocument();
    expect(card.getByText(/목표 먼저 5 · 손절 먼저 9/)).toBeInTheDocument(); // 기존 도달 줄은 그대로
  });

  it('응답에 level_fill 이 없어도(이전 버전 서버) 카드는 그려지고 영역만 빠진다', async () => {
    renderWith({}, { level_fill: undefined });
    const card = await loadedCard();
    expect(card.queryByRole('region', { name: '서버 후보로 채웠다면' })).not.toBeInTheDocument();
    expect(card.getByText(/목표 먼저 5 · 손절 먼저 9/)).toBeInTheDocument();
  });
});
