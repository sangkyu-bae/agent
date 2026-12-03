// ma-journal-recall module-4 — 설정 탭 과거 거래 주입 모드 · 판단 근거의 gate.journal_recall 줄 (Design §5).
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import { RECALL_MODES } from '@/types/marketAnalysis';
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

describe('설정 — 비슷한 과거 거래(매매일지)', () => {
  it('S1 on/shadow/off 를 고르고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('과거 거래 주입 모드');
    expect(mode).toHaveValue('shadow');
    expect(RECALL_MODES).toEqual(['off', 'shadow', 'on']);
    await user.selectOptions(mode, 'on');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.journal_recall_mode).toBe('on');
  });
});

describe('판단 근거 — 비슷한 과거 거래', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };

  it('E1 고른 사례 수와 매칭 이유를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({
      journal_recall: {
        mode: 'shadow',
        candidates: 2,
        picked: [
          { journal_id: 1, symbol: '005930', score: 3, match: ['same_symbol'] },
          { journal_id: 2, symbol: '060560', score: 1, match: ['same_regime'] },
        ],
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('과거 거래 — 2건 (같은 종목 1·같은 체제 1) · 기록만'),
    ).toBeInTheDocument();
  });

  it('E1 고른 사례가 없으면 후보 수를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ journal_recall: { mode: 'on', candidates: 2, picked: [] } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('과거 거래 — 비슷한 사례 없음 (후보 2) · 적용'),
    ).toBeInTheDocument();
  });

  it('E2 조회 실패를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ journal_recall: { mode: 'on', error: '저널 조회 실패' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('과거 거래 — 저널 조회 실패 · 적용')).toBeInTheDocument();
  });
});
