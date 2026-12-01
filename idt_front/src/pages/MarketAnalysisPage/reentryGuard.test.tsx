// ma-reentry-guard module-4 — 설정 탭 재진입 냉각 모드 · 판단 근거의 gate.reentry 줄 (Design §5, S1·E1·E2).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { SKIP_REASON_LABELS } from '@/types/marketAnalysis';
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

describe('설정 — 손실 청산 후 재진입 냉각', () => {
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
    const mode = await screen.findByLabelText('재진입 냉각 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.reentry_mode).toBe('live');
  });

  it('S2 설명에 설정된 냉각 일수를 보인다 (Analysis G-3)', async () => {
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json({ ...MA_SETTINGS, judgement_params: { reentry_cooldown_days: 21 } }),
      ),
    );
    renderPage('/market-analysis?tab=settings');
    expect(await screen.findByText(/냉각 기간\(21일\) 안에/)).toBeInTheDocument();
  });

  it('S2 값이 없으면 기본 14일', async () => {
    mockApi();
    renderPage('/market-analysis?tab=settings');
    expect(await screen.findByText(/냉각 기간\(14일\) 안에/)).toBeInTheDocument();
  });
});

describe('판단 근거 — 재진입 냉각', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };

  const record = {
    mode: 'shadow',
    losses: 1,
    last_loss_at: '2026-11-26T11:15:43',
    days_left: 11,
    cooldown_days: 14,
    max_losses: 1,
    would_block: true,
    exits: [{ exit_at: '2026-11-26T11:15:43', reason: 'stop', profit_rate: '-9.42' }],
  };

  it('E1 막힘 대상이면 횟수·마지막 날짜·남은 일수·모드를 한 줄로 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ reentry: record });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '재진입 냉각 — 손실 청산 1회 (마지막 2026-11-26) · 11일 남음 · 기록만 · 막힘 대상',
      ),
    ).toBeInTheDocument();
  });

  it('E1 기간 안 손실 청산이 없으면 그렇게 적는다', async () => {
    const user = userEvent.setup();
    renderWith({
      reentry: { ...record, mode: 'live', losses: 0, last_loss_at: null, days_left: null, would_block: false, exits: [] },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('재진입 냉각 — 기간 안 손실 청산 없음 · 적용'),
    ).toBeInTheDocument();
  });

  it('E2 조회 실패를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ reentry: { mode: 'live', error: '청산 이력 조회 실패' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('재진입 냉각 — 청산 이력 조회 실패 · 적용'),
    ).toBeInTheDocument();
  });

  it('E1 기준 미만 손실은 막힘 대상이 아니라고 적는다 (Analysis G-5b)', async () => {
    const user = userEvent.setup();
    renderWith({ reentry: { ...record, max_losses: 2, days_left: null, would_block: false } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('재진입 냉각 — 손실 청산 1회 (마지막 2026-11-26) · 기록만 · 기준 미만'),
    ).toBeInTheDocument();
  });

  it('E1 마지막 날짜는 한국 날짜다 (Analysis G-1)', async () => {
    const user = userEvent.setup();
    renderWith({ reentry: { ...record, last_loss_at: '2026-11-26T16:00:00' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText(/\(마지막 2026-11-27\)/)).toBeInTheDocument();
  });

  it('미진입 사유 라벨', () => {
    expect(SKIP_REASON_LABELS.RECENT_LOSS_EXIT).toBe('최근 손실 청산 종목');
  });

  it('미진입 사유 카드가 새 사유를 한글로 보인다 (Analysis G-5c)', async () => {
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
        HttpResponse.json({
          ...MA_GATE_STATS,
          reasons: [...MA_GATE_STATS.reasons, { code: 'RECENT_LOSS_EXIT', count: 3 }],
        }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    const region = within(await screen.findByRole('region', { name: '미진입 사유' }, { timeout: 3000 }));
    await region.findByRole('table', { name: '미진입 사유 분포' }, { timeout: 3000 });
    expect(region.getByText('최근 손실 청산 종목')).toBeInTheDocument();
  });
});
