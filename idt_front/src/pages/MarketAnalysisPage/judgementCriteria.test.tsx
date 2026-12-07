// ma-judgement-criteria module-6 — 설정 새 항목 · 기본 지침으로 바꾸기 · 섹터 분포 ·
// 보유 섹터·최고가·목표가 도달 · 새 청산 사유 · 리포트 판단 사실 (Design §6.1·§6.2).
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
  MA_CLOSED_POSITIONS_V2,
  MA_DASHBOARD,
  MA_OPEN_POSITIONS_V2,
  MA_REPORT_DETAIL_V2,
  MA_SETTINGS,
  MA_WATCHLIST,
  marketAnalysisHandlers,
} from '@/__tests__/mocks/marketAnalysisMocks';
import MarketAnalysisPage from './index';

beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const renderPage = (entry = '/market-analysis') =>
  render(
    <MemoryRouter initialEntries={[entry]}>
      <MarketAnalysisPage />
    </MemoryRouter>,
    { wrapper: createWrapper() },
  );

// MSW 는 먼저 넣은 핸들러가 이긴다 — 덮어쓸 응답을 기본 묶음보다 앞에 둔다
const use = (access = MA_ACCESS_MANAGER, ...overrides: Parameters<typeof server.use>) =>
  server.use(...overrides, ...marketAnalysisHandlers(access));

const RESET = '*/api/v1/market-analysis/role-agents/:role/reset-prompt';

describe('설정 — 섹터 한도·모멘텀·청산 (§6.1)', () => {
  it('새 기준값을 보이고 저장할 때 함께 보낸다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    use(
      MA_ACCESS_MANAGER,
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const same = await screen.findByLabelText('같은 섹터 최대 종목 수');
    expect(same).toHaveValue(3);
    expect(screen.getByLabelText('하락 최소 모멘텀 신호')).toHaveValue(2);
    expect(screen.getByLabelText('트레일링 활성 수익률')).toHaveValue(5);
    expect(screen.getByLabelText('트레일링·추세 청산 시각')).toHaveValue('14:00');
    await user.clear(same);
    await user.type(same, '2');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.max_same_sector).toBe(2);
    expect(body!.max_sector_ratio).toBe(0.3);
    expect(body!.min_momentum_by_regime).toEqual(MA_SETTINGS.min_momentum_by_regime);
    expect(body!.late_exit_time).toBe('14:00');
    expect(body).not.toHaveProperty('enabled');
  });
});

describe('기본 지침으로 바꾸기 (§6.1 RoleAgentTable)', () => {
  it('확인을 거쳐 POST 하고 결과를 알린다, 취소하면 부르지 않는다', async () => {
    const user = userEvent.setup();
    const calls: string[] = [];
    use(
      MA_ACCESS_MANAGER,
      http.post(RESET, ({ params }) => {
        calls.push(String(params.role));
        return HttpResponse.json({ role: params.role, agent_id: 'a1', prompt_chars: 2033 });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const button = await screen.findByRole('button', { name: '매수 판단 기본 지침으로 바꾸기' });
    // 에이전트가 없는 역할에는 버튼이 없다
    expect(screen.queryByRole('button', { name: '매도 판단 기본 지침으로 바꾸기' })).toBeNull();

    await user.click(button);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/직접 고친 내용은 사라집니다/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(calls).toEqual([]);

    await user.click(button);
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '바꾸기' }));
    await waitFor(() => expect(calls).toEqual(['buy_judge']));
    expect(await screen.findByText('매수 판단 지침을 기본값으로 바꿨습니다.')).toBeInTheDocument();
  });

  it('404 는 기본 에이전트 만들기 안내로', async () => {
    const user = userEvent.setup();
    use(
      MA_ACCESS_MANAGER,
      http.post(RESET, () =>
        HttpResponse.json(
          {
            detail: {
              code: 'MA_ROLE_AGENT_NOT_FOUND',
              message: '이 역할에 연결된 에이전트가 없습니다. 기본 에이전트 만들기를 먼저 실행하세요.',
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderPage('/market-analysis?tab=settings');
    await user.click(await screen.findByRole('button', { name: '매수 판단 기본 지침으로 바꾸기' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '바꾸기' }));
    expect(await screen.findByText(/기본 에이전트 만들기를 먼저 실행하세요/)).toBeInTheDocument();
  });

  it('view 권한이면 버튼이 없다', async () => {
    use(MA_ACCESS_VIEWER);
    renderPage('/market-analysis?tab=settings');
    await screen.findByText('역할별 에이전트');
    expect(screen.queryByRole('button', { name: /기본 지침으로 바꾸기/ })).toBeNull();
  });
});

describe('대시보드 섹터 분포 (§6.1)', () => {
  it('섹터별 종목 수와 비율', async () => {
    use();
    renderPage();
    const card = (await screen.findByText('섹터별 보유 분포')).closest('section') as HTMLElement;
    expect(within(card).getByText('전기·전자')).toBeInTheDocument();
    expect(within(card).getByText('2종목 · 66.7%')).toBeInTheDocument();
    expect(within(card).getByText('미확인')).toBeInTheDocument();
  });

  it('보유가 없으면 빈 상태', async () => {
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () =>
        HttpResponse.json({ ...MA_DASHBOARD, sector_distribution: [] }),
      ),
    );
    renderPage();
    expect(await screen.findByText('보유 종목이 없어 섹터 분포가 없습니다.')).toBeInTheDocument();
  });
});

describe('보유·거래 내역 — 최고가·목표가 도달·새 청산 사유 (§6.1)', () => {
  it('보유: 섹터·최고가·목표가 도달 배지', async () => {
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_POSITIONS}`, () => HttpResponse.json(MA_OPEN_POSITIONS_V2)),
    );
    renderPage('/market-analysis?tab=positions');
    expect(await screen.findByText('전기·전자')).toBeInTheDocument();
    expect(screen.getByText('12,500')).toBeInTheDocument();
    expect(screen.getByText('목표가 도달')).toBeInTheDocument();
  });

  it('거래 내역: 트레일링·추세 약화 청산 사유', async () => {
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_POSITIONS}`, () => HttpResponse.json(MA_CLOSED_POSITIONS_V2)),
    );
    renderPage('/market-analysis?tab=history');
    expect(await screen.findByText('트레일링 스톱')).toBeInTheDocument();
    expect(screen.getByText('추세 약화')).toBeInTheDocument();
  });
});

describe('리포트 상세 — 판단 사실 (§6.1)', () => {
  it('섹터·서버 판정 신호·추세 게이트·근거 상태를 보인다', async () => {
    use(
      MA_ACCESS_MANAGER,
      http.get('*/api/v1/market-analysis/reports/:id', () => HttpResponse.json(MA_REPORT_DETAIL_V2)),
    );
    renderPage('/market-analysis?tab=reports&report=11');
    const card = (await screen.findByText('판단 사실 (서버 계산)')).closest('section') as HTMLElement;
    expect(within(card).getByText('전기·전자 (KIS 업종)')).toBeInTheDocument();
    // 서버 계산 값 행 + 서버 판정 신호 칩
    expect(within(card).getByText('연속 순매수 4일')).toBeInTheDocument();
    expect(within(card).getByText('최근 250봉 고점 대비 93.07%')).toBeInTheDocument();
    expect(within(card).getByText('외국인·기관 연속 순매수')).toBeInTheDocument();
    expect(within(card).getByText('업종 강세')).toBeInTheDocument();
    expect(within(card).getByText('추세 게이트 통과')).toBeInTheDocument();
    expect(within(card).getByText('업종지수 SOURCE_UNAVAILABLE')).toBeInTheDocument();
  });

  it("ma-finance-sector-split: '금융' 대분류를 DART 로 재분류한 섹터는 출처를 한국어로 보인다", async () => {
    const detail = {
      ...MA_REPORT_DETAIL_V2,
      header_facts: {
        ...MA_REPORT_DETAIL_V2.header_facts,
        sector: {
          name: '지주회사',
          code: null,
          source: 'kis+dart',
          level: 'ksic',
          board: 'kospi',
          refined_from: '금융',
          rule: 'holding',
        },
      },
    };
    use(
      MA_ACCESS_MANAGER,
      http.get('*/api/v1/market-analysis/reports/:id', () => HttpResponse.json(detail)),
    );
    renderPage('/market-analysis?tab=reports&report=11');
    const card = (await screen.findByText('판단 사실 (서버 계산)')).closest('section') as HTMLElement;
    expect(within(card).getByText('지주회사 (KIS 금융 → DART 재분류)')).toBeInTheDocument();
  });
});


describe('판단 재검증 표시 (Check I-2)', () => {
  it('관심종목에 신호 수 불일치·점수 상한을 보인다', async () => {
    const watch = {
      ...MA_WATCHLIST,
      items: [
        {
          ...MA_WATCHLIST.items[0],
          gate: {
            momentum: { code: 0, model: 2, mismatch: true, signals: [] },
            score: { model: 7, applied: 4, capped: true },
            fundamental_check: {},
          },
        },
      ],
    };
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () => HttpResponse.json(watch)),
    );
    renderPage('/market-analysis?tab=watchlist');
    expect(await screen.findByText('신호 수 불일치 — 모델 2개 · 서버 판정 0개 (서버 값 적용)')).toBeInTheDocument();
    expect(screen.getByText('추세 게이트로 점수 상한 적용 (7 → 4점)')).toBeInTheDocument();
  });

  it('리포트 판단이 이전 지침이면 기본 지침으로 바꾸기를 권한다', async () => {
    const report = {
      ...MA_REPORT_DETAIL_V2,
      decisions: [
        {
          ...MA_REPORT_DETAIL_V2.decisions[0],
          gate: { momentum: { code: 1, model: null, mismatch: false, signals: [] }, fundamental_check: null },
        },
      ],
    };
    use(MA_ACCESS_MANAGER, http.get('*/api/v1/market-analysis/reports/:id', () => HttpResponse.json(report)));
    renderPage('/market-analysis?tab=reports&report=11');
    expect(await screen.findByText(/이 판단 에이전트는 이전 지침입니다/)).toBeInTheDocument();
  });
});

// 판단 기록이 짧게 보이던 문제 — 재무 확인 F1~F4·서버 재검증 수치·항목별 rationale 을 보인다
const DETAILED = {
  rationale: '재무: F2 미달\n모멘텀: 업종 강세 1개\n점수: 5~6 구간',
  gate: {
    rr: '0.64',
    stop_pct: '13.64',
    momentum: { code: 1, model: 1, mismatch: false, signals: ['SECTOR_UP'] },
    fundamental_check: {
      F1: { result: 'pass', note: '영업이익 흑자' },
      F2: { result: 'fail', note: '부채비율 약 281%' },
      F3: { result: 'pass', note: '매출 +18.60%' },
      F4: { result: 'no_data', note: '사업 자료 없음' },
    },
  },
};

describe('판단 근거 상세 — 재무 확인·서버 재검증·항목별 근거', () => {
  it('관심종목: 판단 근거 보기를 열면 rationale 줄과 F1~F4·손절폭·손익비가 보인다', async () => {
    const user = userEvent.setup();
    const watch = { ...MA_WATCHLIST, items: [{ ...MA_WATCHLIST.items[0], ...DETAILED }] };
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () => HttpResponse.json(watch)),
    );
    renderPage('/market-analysis?tab=watchlist');
    await user.click(await screen.findByText('판단 근거 보기'));
    const box = screen.getByTestId('decision-evidence-21');
    expect(within(box).getByText(/모멘텀: 업종 강세 1개/)).toBeInTheDocument();
    expect(within(box).getByText('F2 재무 건전성')).toBeInTheDocument();
    expect(within(box).getByText('미달')).toBeInTheDocument();
    expect(within(box).getByText('부채비율 약 281%')).toBeInTheDocument();
    expect(within(box).getByText('자료 없음')).toBeInTheDocument();
    expect(within(box).getByText(/손절폭 13.64%/)).toBeInTheDocument();
    expect(within(box).getByText(/손익비 0.64/)).toBeInTheDocument();
    expect(within(box).getByText(/서버 판정 신호: 업종 강세/)).toBeInTheDocument();
  });

  it('리포트 판단: 재무 확인 항목을 보인다', async () => {
    const report = {
      ...MA_REPORT_DETAIL_V2,
      decisions: [{ ...MA_REPORT_DETAIL_V2.decisions[0], ...DETAILED }],
    };
    use(MA_ACCESS_MANAGER, http.get('*/api/v1/market-analysis/reports/:id', () => HttpResponse.json(report)));
    renderPage('/market-analysis?tab=reports&report=11');
    expect(await screen.findByText('F1 수익성')).toBeInTheDocument();
    expect(screen.getByText('부채비율 약 281%')).toBeInTheDocument();
    expect(screen.getByText(/손절폭 13.64%/)).toBeInTheDocument();
  });

  it('예전 판단도 rationale 이 있으면 보이고, 근거도 기록도 없으면 상세 블록을 그리지 않는다', async () => {
    const user = userEvent.setup();
    const watch = {
      ...MA_WATCHLIST,
      items: [
        { ...MA_WATCHLIST.items[0], id: 31, rationale: '예전 지침의 긴 판단 근거', gate: null },
        { ...MA_WATCHLIST.items[0], id: 32, symbol: '000660', rationale: null, gate: null },
      ],
      total: 2,
    };
    use(
      MA_ACCESS_MANAGER,
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () => HttpResponse.json(watch)),
    );
    renderPage('/market-analysis?tab=watchlist');
    const toggles = await screen.findAllByText('판단 근거 보기');
    expect(toggles).toHaveLength(1);
    await user.click(toggles[0]);
    expect(screen.getByText('예전 지침의 긴 판단 근거')).toBeInTheDocument();
    expect(screen.queryByTestId('decision-evidence-32')).not.toBeInTheDocument();
  });
});
