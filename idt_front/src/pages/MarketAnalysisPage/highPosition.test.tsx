// ma-high-position module-3 — 설정 카드 · 판단 근거 줄 · 판단 장치 표 행 · 미진입 사유 라벨 (Design §5.4).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { MemoryRouter } from 'react-router-dom';
import { server } from '@/__tests__/mocks/server';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import { API_ENDPOINTS } from '@/constants/api';
import type { ShadowDevice } from '@/types/marketAnalysis';
import { translateSkipReason } from '@/utils/marketAnalysis';
import {
  MA_ACCESS_MANAGER,
  MA_GATE_STATS,
  MA_OUTCOME_STATS,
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

const REGIME_NAMES = ['강한 상승', '상승', '중립', '하락', '강한 하락'];

describe('설정 — 고점 대비 위치', () => {
  const openWithSave = (settings: Record<string, unknown> = {}) => {
    const saved: { body: Record<string, unknown> | null } = { body: null };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json({ ...MA_SETTINGS, ...settings }),
      ),
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        saved.body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...saved.body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    return saved;
  };
  const save = (user: ReturnType<typeof userEvent.setup>) =>
    user.click(screen.getByRole('button', { name: '설정 저장' }));

  it('F1 모드와 체제별 기준을 보이고, 비운 체제는 키를 빼서 저장한다', async () => {
    const user = userEvent.setup();
    const saved = openWithSave();
    const mode = await screen.findByLabelText('고점 대비 위치 모드');
    expect(mode).toHaveValue('shadow');
    const values = REGIME_NAMES.map(
      (r) => (screen.getByLabelText(`${r} 고점 대비 기준`) as HTMLInputElement).value,
    );
    expect(values).toEqual(['', '', '70', '70', '70']);
    await user.selectOptions(mode, 'live');
    await user.clear(screen.getByLabelText('하락 고점 대비 기준'));
    await user.type(screen.getByLabelText('상승 고점 대비 기준'), '62.5');
    await save(user);
    await waitFor(() => expect(saved.body).not.toBeNull());
    expect(saved.body!.high_position_mode).toBe('live');
    expect(saved.body!.high_position_by_regime).toEqual({
      bull: 62.5,
      neutral: 70,
      strong_bear: 70,
    });
  });

  it('F1 모두 비우면 빈 객체를 보낸다 — 모든 체제에서 판정 안 함', async () => {
    const user = userEvent.setup();
    const saved = openWithSave();
    for (const r of ['중립', '하락', '강한 하락'])
      await user.clear(await screen.findByLabelText(`${r} 고점 대비 기준`));
    await save(user);
    await waitFor(() => expect(saved.body).not.toBeNull());
    expect(saved.body!.high_position_by_regime).toEqual({});
  });

  it.each([
    ['중립 고점 대비 기준', 'high_position_by_regime', { neutral: 70, bear: 70, strong_bear: 70 }],
    ['중립 최소 손익비', 'min_rr_by_regime', { neutral: 2.5 }],
    ['중립 최대 손절폭', 'max_stop_pct_by_regime', { neutral: 6 }],
  ])('F1 숫자로 읽을 수 없는 입력은 %s 값을 지우지 않는다', async (label, key, kept) => {
    const user = userEvent.setup();
    const saved = openWithSave({ [key]: kept });
    const input = (await screen.findByLabelText(label)) as HTMLInputElement;
    const before = input.value;
    // '70e' — 브라우저는 badInput 을 켜고 빈 문자열을 넘긴다. jsdom 은 badInput 을 만들지 못해 직접 켠다
    Object.defineProperty(input, 'validity', { value: { badInput: true } });
    fireEvent.change(input, { target: { value: '' } });
    expect(input.value).toBe(before);
    await save(user);
    await waitFor(() => expect(saved.body).not.toBeNull());
    expect(saved.body![key]).toEqual(kept);
  });

  it('F1 서버가 돌려준 필드별 오류를 보인다', async () => {
    const user = userEvent.setup();
    const errors = {
      high_position_mode: '모드 오류 문구',
      high_position_by_regime: '고점 대비 기준은 30~95 사이여야 합니다',
    };
    mockApi(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () =>
        HttpResponse.json(
          { detail: { code: 'MA_INVALID_SETTING', message: '설정 값을 확인하세요.', errors } },
          { status: 422 },
        ),
      ),
    );
    renderPage('/market-analysis?tab=settings');
    await screen.findByLabelText('고점 대비 위치 모드');
    await save(user);
    expect(await screen.findByText(errors.high_position_by_regime)).toBeInTheDocument();
    expect(screen.getByText(errors.high_position_mode)).toBeInTheDocument();
  });
});

describe('판단 근거 — 고점 대비 위치', () => {
  const RECORD = {
    mode: 'shadow',
    regime: 'neutral',
    pct: 62.41,
    high: '10610',
    bars: 250,
    threshold: 70,
    would_block: true,
  };

  it.each([
    [RECORD, '고점 대비 위치 — 중립 62.41% (기준 70%, 250봉 고점 10,610원) · 기록만 · 막힘 대상'],
    [
      { ...RECORD, mode: 'live', pct: 70, would_block: false },
      '고점 대비 위치 — 중립 70.00% (기준 70%, 250봉 고점 10,610원) · 적용',
    ],
    [
      { mode: 'shadow', regime: 'bear', bars: 120, error: '봉 부족' },
      '고점 대비 위치 — 봉 부족(120봉) · 기록만',
    ],
    [
      { mode: 'live', regime: 'bear', bars: 250, error: '시세 없음' },
      '고점 대비 위치 — 시세 없음 · 적용',
    ],
  ])('F2 기록을 한 줄로 보인다 %#', async (record, text) => {
    const user = userEvent.setup();
    const item = { ...MA_WATCHLIST.items[0], rationale: null, gate: { high_position: record } };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(await screen.findByText(text)).toBeInTheDocument();
  });
});

describe('판단 장치 표 · 사유 라벨', () => {
  it('F2 판단 장치 표에 고점 대비 위치 행이 보인다', async () => {
    const device: ShadowDevice = {
      id: 'high_position',
      side: 'buy',
      kind: 'gate',
      mode: 'shadow',
      records: 20,
      hits: 14,
      extra: 1,
      errors: 2,
      sample_short: false,
      detail: {},
    };
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () =>
        HttpResponse.json({ ...MA_GATE_STATS, devices: [device] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    const table = await screen.findByRole('table', { name: '판단 장치' }, { timeout: 3000 });
    const row = within(table)
      .getAllByRole('row')
      .find((r) => r.textContent?.includes('고점 대비 위치'));
    expect(within(row!).getByText('막힘 대상 14 (70%)')).toBeInTheDocument();
  });

  it('F2 사후 추적 카드의 장치 비교에도 같은 이름이 보인다', async () => {
    const [base] = MA_OUTCOME_STATS.devices;
    mockApi(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_STATS}`, () =>
        HttpResponse.json({ ...MA_OUTCOME_STATS, devices: [{ ...base, id: 'high_position' }] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    const table = await screen.findByRole('table', { name: '판단 장치별 성과' }, { timeout: 3000 });
    expect(within(table).getByText('고점 대비 위치')).toBeInTheDocument();
  });

  it('F2 서버 사유를 한글로 바꾼다', () => {
    expect(translateSkipReason('GATE: HIGH_POSITION(62.41<70)').join(' ')).toContain(
      '고점 대비 위치 미달 (62.41<70)',
    );
  });
});
