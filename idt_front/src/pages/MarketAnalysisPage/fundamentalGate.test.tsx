// ma-fundamental-gate module-4 — 설정 탭 약세장 재무 게이트 모드 · 판단 근거의 gate.fundamental_gate 줄 (Design §5).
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
  decisionFundamentalGateNote,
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

describe('설정 — 약세장 재무 미달 게이트', () => {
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
    const mode = await screen.findByLabelText('약세장 재무 게이트 모드');
    expect(mode).toHaveValue('shadow');
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.fundamental_gate_mode).toBe('live');
  });
});

describe('판단 근거 — 약세장 재무 게이트', () => {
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
    regime: 'strong_bear',
    applies: true,
    fails: ['F2'],
    max_fails: 0,
    would_block: true,
  };

  it('E1 막힘 대상이면 미달 항목·허용 수·체제·모드를 보인다', async () => {
    const user = userEvent.setup();
    renderWith({ fundamental_gate: record });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '약세장 재무 게이트 — 미달 F2 (허용 0) · 강한 하락 · 기록만 · 막힘 대상',
      ),
    ).toBeInTheDocument();
  });

  it('E1 미달이 없으면 그렇게 적는다', async () => {
    const user = userEvent.setup();
    renderWith({
      fundamental_gate: { ...record, mode: 'live', regime: 'bear', fails: [], would_block: false },
    });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('약세장 재무 게이트 — 미달 없음 (허용 0) · 하락 · 적용'),
    ).toBeInTheDocument();
  });

  it('E2 재무 확인이 없으면 판정하지 않았다고 적는다', async () => {
    const user = userEvent.setup();
    renderWith({ fundamental_gate: { ...record, fails: null, would_block: false } });
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText('약세장 재무 게이트 — 재무 확인 없음 · 기록만'),
    ).toBeInTheDocument();
  });

  it('E3 대상 체제가 아니면 줄이 없고 판단 근거로도 세지 않는다', () => {
    const gate = {
      fundamental_gate: {
        ...record,
        regime: 'neutral',
        applies: false,
        fails: null,
        max_fails: null,
        would_block: false,
      },
    } as MarketDecision['gate'];
    expect(decisionFundamentalGateNote(gate)).toBeNull();
    expect(hasDecisionEvidence({ rationale: null, gate })).toBe(false);
  });

  it('미진입 사유 라벨', () => {
    expect(SKIP_REASON_LABELS.FUNDAMENTAL_GATE).toBe('약세장 재무 미달');
    // Analysis G-4 — 보류 사유 문자열의 게이트 사유가 한 줄로 풀린다
    expect(
      translateSkipReason('GATE: SECTOR_LIMIT(전기·전자 3>=3), FUNDAMENTAL_GATE(F2·F3, strong_bear)'),
    ).toEqual(['같은 섹터 보유 한도 (전기·전자 3>=3)', '약세장 재무 미달 (F2·F3, strong_bear)']);
  });
});
