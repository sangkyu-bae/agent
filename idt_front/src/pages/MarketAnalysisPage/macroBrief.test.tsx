// macro-sector-brief module-7 — 시장 브리프 카드 · 회차 상세 강도표 · 판단 근거 보정 행 · 설정 (Design §5.4).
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
  MA_BRIEF,
  MA_DASHBOARD,
  MA_ROUND_DETAIL,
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

const use = (...overrides: Parameters<typeof server.use>) =>
  server.use(...overrides, ...marketAnalysisHandlers(MA_ACCESS_MANAGER));

// 대시보드는 강도표 전체(strengths)를 받지 않는다
const COMPACT = { ...MA_BRIEF, strengths: undefined };

describe('대시보드 시장 브리프 카드', () => {
  it('강한·약한 업종, 리스크, 테마, 모드·미확정을 보인다', async () => {
    use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () =>
        HttpResponse.json({ ...MA_DASHBOARD, brief: COMPACT }),
      ),
    );
    renderPage();
    const card = await screen.findByRole('region', { name: '시장 브리프' }, { timeout: 3000 });
    const c = within(card);
    expect(c.getByText('기록만')).toBeInTheDocument();
    expect(c.getByText('장중 미확정')).toBeInTheDocument();
    expect(c.getByText(/코스피 -11\.94%/)).toBeInTheDocument();
    expect(c.getByText(/오락·문화 \+15\.30%p/)).toBeInTheDocument(); // 중앙값 기준 값
    expect(c.getByText(/전기·전자 -10\.20%p/)).toBeInTheDocument();
    expect(c.getByText('기준금리 인상')).toBeInTheDocument();
    expect(c.getByText('높음')).toBeInTheDocument();
    expect(c.getByText(/수출 호조/)).toBeInTheDocument();
    expect(c.getByText('반도체 약세 속 오락·문화 강세.')).toBeInTheDocument();
    expect(c.getByText(/업종 중앙값 대비/)).toBeInTheDocument();
    expect(c.queryByRole('table')).toBeNull(); // 대시보드는 강도표 전체를 그리지 않는다
  });

  it('브리프가 없으면 안내 문구', async () => {
    use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () =>
        HttpResponse.json({ ...MA_DASHBOARD, brief: null }),
      ),
    );
    renderPage();
    const card = await screen.findByRole('region', { name: '시장 브리프' }, { timeout: 3000 });
    expect(within(card).getByText('아직 시장 브리프가 없습니다.')).toBeInTheDocument();
  });

  it('검색 보강이 없으면 사유를 보인다', async () => {
    use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () =>
        HttpResponse.json({
          ...MA_DASHBOARD,
          brief: { ...COMPACT, llm_status: 'NOT_REQUESTED', risk_events: [], themes: [], summary: null },
        }),
      ),
    );
    renderPage();
    const card = await screen.findByRole('region', { name: '시장 브리프' }, { timeout: 3000 });
    expect(within(card).getByText(/검색 보강 없음 \(역할 미지정\)/)).toBeInTheDocument();
  });
});

describe('회차 상세 시장 브리프', () => {
  it('그 회차의 브리프와 전체 업종 강도표를 펼쳐 본다', async () => {
    const user = userEvent.setup();
    use(
      http.get(`*/api/v1/market-analysis/rounds/:id`, () =>
        // 서버 순서를 뒤집어 보내도 화면은 순위 순이어야 한다
        HttpResponse.json({
          ...MA_ROUND_DETAIL,
          brief: { ...MA_BRIEF, strengths: [...(MA_BRIEF.strengths ?? [])].reverse() },
        }),
      ),
    );
    renderPage('/market-analysis?tab=rounds');
    await user.click(await screen.findByRole('button', { name: /2026-11-26 18:10/ }));
    const card = await screen.findByRole('region', { name: '시장 브리프' }, { timeout: 3000 });
    await user.click(within(card).getByText('전체 업종 강도'));
    const table = within(card).getByRole('table', { name: '업종 강도' });
    expect(within(table).getByText('오락·문화')).toBeInTheDocument();
    expect(within(table).getByText('+24.32%p')).toBeInTheDocument();
    expect(within(table).getByText('순위 제외')).toBeInTheDocument(); // 제조
    // 시장별 순위 순 — 순위 없는 행(제조)은 뒤로
    const sectors = within(table)
      .getAllByRole('row')
      .slice(1)
      .map((r) => r.children[2]?.textContent);
    expect(sectors).toEqual(['오락·문화', '제조']);
  });

  it('이 회차에 브리프가 없으면 안내', async () => {
    const user = userEvent.setup();
    use(
      http.get(`*/api/v1/market-analysis/rounds/:id`, () =>
        HttpResponse.json({ ...MA_ROUND_DETAIL, brief: null }),
      ),
    );
    renderPage('/market-analysis?tab=rounds');
    await user.click(await screen.findByRole('button', { name: /2026-11-26 18:10/ }));
    expect(await screen.findByText('이 회차에는 시장 브리프가 없습니다.')).toBeInTheDocument();
  });
});

describe('판단 근거의 시장 브리프 보정', () => {
  it('보정값·근거·점수·적용 여부를 한 줄로 보인다', async () => {
    const user = userEvent.setup();
    const item = {
      ...MA_WATCHLIST.items[0],
      gate: {
        macro: {
          mode: 'shadow',
          value: -1,
          codes: ['BOTTOM_STRENGTH'],
          brief_id: 42,
          score: 7,
          effective_score: 6,
          min_score: 7,
          would_pass: false,
          actual_pass: true,
        },
      },
    };
    use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () =>
        HttpResponse.json({ ...MA_WATCHLIST, items: [item] }),
      ),
    );
    renderPage('/market-analysis?tab=watchlist');
    await user.click(await screen.findByText('판단 근거 보기'));
    expect(
      await screen.findByText(
        '시장 브리프 보정 -1 (강도 하위) · 점수 7 → 6 (최소 7) · 기록만 — 적용했다면 보류 · 실제 통과',
      ),
    ).toBeInTheDocument();
  });
});

describe('설정 — 시장 브리프', () => {
  it('모드·기준·봉 수·N 을 보이고 저장 본문에 싣는다', async () => {
    const user = userEvent.setup();
    let body: Record<string, unknown> | null = null;
    use(
      http.put(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...MA_SETTINGS, ...body });
      }),
    );
    renderPage('/market-analysis?tab=settings');
    const mode = await screen.findByLabelText('시장 브리프 모드');
    expect(mode).toHaveValue('shadow');
    expect(screen.getByLabelText('강도 기준')).toHaveValue('median');
    expect(screen.getByLabelText('강도 계산 봉 수')).toHaveValue(20);
    expect(screen.getByLabelText('강도 상위 업종 수')).toHaveValue(3);
    expect(screen.getByLabelText('강도 하위 업종 수')).toHaveValue(3);
    await user.selectOptions(mode, 'live');
    await user.click(screen.getByRole('button', { name: '설정 저장' }));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body!.macro_mode).toBe('live');
    expect(body!.macro_basis).toBe('median');
    expect(body!.macro_bars).toBe(20);
  });
});

// ── macro-brief-high-scope §5.1 — high 강등 표시 ──────────────────────────
describe('브리프 카드 — high 강등', () => {
  const VERIFIED = {
    ...COMPACT,
    risk_events: [
      {
        title: '기준금리 인상',
        severity: 'medium',
        affected_sectors: ['금융', '보험', '부동산', '건설', '유통'],
        source_date: '2026-11-26',
        source: '한국은행',
        raw_severity: 'high',
        downgrade: 'TOO_MANY_SECTORS',
        evidence: '한국은행은 기준금리를 3.25%로 인상했다',
        confirmed_sectors: [],
      },
      {
        title: '건설 규제',
        severity: 'high',
        affected_sectors: ['건설', '부동산'],
        source_date: '2026-11-26',
        source: null,
        raw_severity: 'high',
        downgrade: null,
        evidence: '건설사 PF 규제 강화',
        confirmed_sectors: ['건설'],
      },
    ],
    downgraded: { TOO_MANY_SECTORS: 1 },
  };

  const renderCard = async (brief: unknown) => {
    server.use(
      http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () =>
        HttpResponse.json({ ...MA_DASHBOARD, brief }),
      ),
      ...marketAnalysisHandlers(MA_ACCESS_MANAGER),
    );
    renderPage();
    return within(await screen.findByRole('region', { name: '시장 브리프' }, { timeout: 3000 }));
  };

  it('강등 이벤트는 최종 심각도 배지와 원래 심각도·사유를 보인다', async () => {
    const c = await renderCard(VERIFIED);
    expect(c.getByText('높음→중간 · 업종 범위가 넓음')).toBeInTheDocument();
    expect(c.getByText('감점 업종: 건설')).toBeInTheDocument();
    expect(c.getByText('high 강등 1건')).toBeInTheDocument();
  });

  it('옛 브리프(검증 필드 없음)는 추가 줄이 없다', async () => {
    const c = await renderCard(COMPACT);
    expect(c.queryByText(/→중간/)).toBeNull();
    expect(c.queryByText(/감점 업종/)).toBeNull();
    expect(c.queryByText(/강등 \d+건/)).toBeNull();
  });
});
