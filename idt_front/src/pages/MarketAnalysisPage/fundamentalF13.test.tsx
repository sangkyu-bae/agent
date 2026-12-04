// ma-server-f1-f3 module-4 — 설정 탭 F1·F3 서버 판정 모드 · 판단 근거의 서버 F1·F3 줄 · 판단 장치 행 (Design §5).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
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

describe('설정 — 수익성·성장성(F1·F3) 서버 판정', () => {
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
    const mode = await screen.findByLabelText('수익성·성장성 서버 판정 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.fundamental_server_mode).toBe('live');
  });
});

describe('판단 근거 — 서버 F1·F3', () => {
  const renderWith = (gate: Record<string, unknown>) => {
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
  };

  it('E1 F1·F3 결과·근거·모드·LLM 불일치를 한 줄로 보인다', async () => {
    const user = userEvent.setup();
    renderWith({
      fundamental_f13: {
        mode: 'shadow',
        financial: false,
        f1: {
          result: 'fail',
          reason: '2026 3분기보고서 (1~9월 누적) 영업이익 -748.0억 원 — 적자',
          llm: 'pass',
          mismatch: true,
        },
        f3: {
          result: 'pass',
          reason: '매출 감소(-10.00%) · 2025 사업보고서 (연간) ROE 6% ≥ 5%',
          basis: 'roe',
          roe: '6.00',
          threshold: '5',
          llm: 'pass',
          mismatch: false,
        },
        error: null,
      },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '서버 F1 미달 — 2026 3분기보고서 (1~9월 누적) 영업이익 -748.0억 원 — 적자 · ' +
          'F3 통과(ROE) — 매출 감소(-10.00%) · 2025 사업보고서 (연간) ROE 6% ≥ 5% · ' +
          '기록만 · LLM 과 다름: F1',
      ),
    ).toBeInTheDocument();
  });

  it('E2 손익 사실이 없거나 판정 오류면 그렇게 적는다', async () => {
    const user = userEvent.setup();
    renderWith({ fundamental_f13: { mode: 'live', f1: null, f3: null, reason: '손익 사실 없음' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText('서버 F1·F3 — 손익 사실 없음 · 적용')).toBeInTheDocument();
  });

  it('E3 판정 오류', async () => {
    const user = userEvent.setup();
    renderWith({ fundamental_f13: { mode: 'shadow', error: 'RuntimeError' } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('서버 F1·F3 — 판정 오류(RuntimeError) · 기록만'),
    ).toBeInTheDocument();
  });
});

describe('판단 장치 표 — F1·F3 서버 판정', () => {
  it('T1 라벨·LLM 과 다름·서버 fail 수를 보인다', async () => {
    const device: ShadowDevice = {
      id: 'fundamental_f13',
      side: 'buy',
      kind: 'f13',
      mode: 'shadow',
      records: 20,
      hits: 5,
      extra: 2,
      errors: 1,
      sample_short: false,
      detail: { f1_fail: 1, f3_fail: 3 },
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
        .find((r) => r.textContent?.includes('F1·F3 서버 판정'))!,
    );
    expect(row.getByText('LLM 과 다름 5 (25%) · 서버 fail F1 1·F3 3')).toBeInTheDocument();
  });
});
