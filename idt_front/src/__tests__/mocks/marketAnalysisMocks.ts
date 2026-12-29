// stock-analysis-agents module-9 — 시장 분석 화면 테스트용 응답 (백엔드 module-8 형태 그대로).
import { http, HttpResponse } from 'msw';
import { API_ENDPOINTS } from '@/constants/api';
import type {
  GateStats,
  IndexChartResponse,
  MarketAnalysisAccessResponse,
  MarketAnalysisDashboardResponse,
  MarketAnalysisPage,
  MarketAnalysisSettings,
  MarketBriefView,
  MarketDecision,
  MarketInsightsResponse,
  MarketPosition,
  MarketPositionDetail,
  MarketReport,
  MarketReportDetail,
  MarketRound,
  MarketRoundDetail,
  OutcomeGroup,
  OutcomeStats,
  RoleAgentsResponse,
} from '@/types/marketAnalysis';

export const MA_ACCESS_MANAGER: MarketAnalysisAccessResponse = {
  enabled: true,
  can_view: true,
  can_manage: true,
};
export const MA_ACCESS_VIEWER: MarketAnalysisAccessResponse = {
  enabled: true,
  can_view: true,
  can_manage: false,
};
export const MA_ACCESS_NONE: MarketAnalysisAccessResponse = {
  enabled: true,
  can_view: false,
  can_manage: false,
};

export const MA_ROUND: MarketRound = {
  id: 41,
  trade_date: '2026-11-26',
  slot: '18:10',
  kind: 'close',
  trigger: 'auto',
  status: 'done',
  skip_reason: null,
  candidates: 30,
  signaled: 15,
  analyzed: 14,
  over_cap: 0,
  failed: 1,
  tokens: 120000,
  cost_usd: 3.12,
  error: null,
  started_at: '2026-11-26T09:10:00+00:00',
  finished_at: '2026-11-26T09:40:00+00:00',
};

export const MA_DASHBOARD: MarketAnalysisDashboardResponse = {
  as_of: '2026-11-26',
  switch: { enabled: true, next_round: '2026-11-27T01:00:00+00:00' },
  kpi: {
    open_positions: 3,
    used_slots: 3,
    slot_count: 10,
    closed_trades: 12,
    win_rate: 41.67,
    avg_profit_rate: 1.8,
    avg_holding_days: 4.2,
    realized_cum_rate: 6.4,
  },
  equity: [
    { date: '2026-11-25', portfolio: 5.9, kospi: 1.1, kosdaq: -0.4 },
    { date: '2026-11-26', portfolio: 6.4, kospi: 1.3, kosdaq: -0.2 },
  ],
  regime: { date: '2026-11-26', value: 'bear' },
  last_round: MA_ROUND,
  sector_distribution: [
    { sector: '전기·전자', count: 2, ratio: 0.6667 },
    { sector: '미확인', count: 1, ratio: 0.3333 },
  ],
};

export const MA_DASHBOARD_OFF: MarketAnalysisDashboardResponse = {
  ...MA_DASHBOARD,
  switch: { enabled: false, next_round: null },
};

const position = (over: Partial<MarketPosition>): MarketPosition => ({
  id: 1,
  symbol: '000660',
  name: 'SK하이닉스',
  sector: '반도체',
  status: 'open',
  slot_weight: 1,
  entry_price: 10000,
  entry_at: '2026-11-20T01:00:00+00:00',
  target_price: 12000,
  stop_loss: 9500,
  exit_price: null,
  exit_at: null,
  exit_reason: null,
  profit_rate: null,
  holding_days: null,
  buy_decision_id: 5,
  ...over,
});

export const MA_OPEN_POSITIONS: MarketAnalysisPage<MarketPosition> = {
  items: [
    position({ current_price: 10550, unrealized_rate: 5.5 }),
    position({ id: 2, symbol: '005930', name: '삼성전자', current_price: null, unrealized_rate: null }),
  ],
  total: 2,
  page: 1,
  size: 20,
};

export const MA_CLOSED_POSITIONS: MarketAnalysisPage<MarketPosition> = {
  items: [
    position({
      id: 3,
      status: 'closed',
      exit_price: 9400,
      exit_at: '2026-11-26T06:40:00+00:00',
      exit_reason: 'stop',
      profit_rate: -6,
      holding_days: 6,
    }),
  ],
  total: 1,
  page: 1,
  size: 20,
};

const decision = (over: Partial<MarketDecision>): MarketDecision => ({
  id: 5,
  kind: 'buy',
  symbol: '000660',
  name: 'SK하이닉스',
  decision: 'enter',
  score: 8,
  confidence: null,
  target_price: 12000,
  stop_loss: 9500,
  investment_period: '단기',
  sector: '반도체',
  rationale: '수급 개선',
  skip_reason: null,
  gate: { passed: true, reasons: [], price: '10000', rr: '4.00', stop_pct: '5.00' },
  principles_used: [],
  price_at_decision: 10000,
  regime: 'bull',
  provisional: false,
  report_id: 11,
  position_id: 1,
  run_id: 'run-1',
  created_at: '2026-11-20T01:00:00+00:00',
  ...over,
});

export const MA_POSITION_DETAIL: MarketPositionDetail = {
  ...MA_CLOSED_POSITIONS.items[0],
  buy_decision: decision({}),
  sell_decisions: [
    decision({
      id: 9,
      kind: 'sell',
      decision: 'hold',
      score: null,
      confidence: 6,
      rationale: '추세 유지',
      created_at: '2026-11-24T06:40:00+00:00',
    }),
  ],
  journal: {
    id: 1,
    position_id: 3,
    one_line: '갭 상승 추격 진입 후 손절',
    situation: '상황',
    evaluation: '평가',
    lessons: ['갭 추격 금지'],
    tags: ['gap'],
    raw_answer: null,
    created_at: '2026-11-26T06:41:00+00:00',
  },
  report_id: 11,
};

export const MA_WATCHLIST: MarketAnalysisPage<MarketDecision> = {
  items: [
    decision({
      id: 21,
      symbol: '005930',
      name: '삼성전자',
      decision: 'skip',
      score: 6,
      regime: 'bear',
      provisional: true,
      skip_reason: '거래량 부족 · GATE: DECISION_SKIP, SCORE_BELOW_MIN(6<7, bear)',
      created_at: new Date().toISOString(),
    }),
  ],
  total: 1,
  page: 1,
  size: 20,
};

export const MA_REPORTS: MarketAnalysisPage<MarketReport> = {
  items: [
    {
      id: 11,
      symbol: '000660',
      name: 'SK하이닉스',
      trade_date: '2026-11-26',
      round_id: 41,
      provisional: true,
      signals: [
        { rule: 'gap', direction: 'up', provisional: false, values: { change_pct: 3.1 } },
        { rule: 'volume_spike', direction: 'up', provisional: true, values: { ratio: 2.5, avg_volume: 120000 } },
      ],
      regime: 'bull',
      status: 'partial',
      summary: '요약',
      tokens: 800,
      cost_usd: 0.3,
      created_at: '2026-11-26T01:10:00+00:00',
    },
  ],
  total: 1,
  page: 1,
  size: 20,
};

export const MA_REPORT_DETAIL: MarketReportDetail = {
  ...MA_REPORTS.items[0],
  header_facts: { price: '10000', change: '200', change_rate: '2.04', volume: 1234, as_of: 't' },
  strategy: '투자 시나리오 본문',
  sections: [
    { role: 'section_technical', status: 'done', content: '기술적 분석 본문', run_id: 'r1', tokens: 100, cost_usd: 0.01 },
    { role: 'section_news', status: 'failed', content: '', run_id: null, tokens: 0, cost_usd: 0 },
  ],
  evidence: [
    { source: 'kis', tool: 'get_quote', args: { symbol: '000660' }, payload: '{"price":"10000"}', is_error: false, fetched_at: '2026-11-26T01:05:00+00:00' },
    { source: 'dart', tool: 'get_financials', args: {}, payload: 'DART_UNAVAILABLE: x', is_error: true, fetched_at: '2026-11-26T01:05:00+00:00' },
  ],
  decisions: [decision({})],
};

export const MA_INSIGHTS: MarketInsightsResponse = {
  principles: [
    {
      id: 1,
      condition: '갭 상승 다음 날',
      action: '진입하지 않는다',
      reason: '손절 2건',
      scope: 'buy',
      priority: 'high',
      confidence: 6,
      supporting_count: 2,
      is_active: false,
      source_journal_id: 1,
      updated_by: null,
      updated_at: null,
    },
  ],
  journals: [MA_POSITION_DETAIL.journal!],
  rule_performance: [{ rule: 'gap', trades: 2, win_rate: 50, avg_profit_rate: 1.5 }],
};

export const MA_ROUNDS: MarketAnalysisPage<MarketRound> = {
  items: [
    MA_ROUND,
    { ...MA_ROUND, id: 40, slot: '14:00', kind: 'intraday', status: 'skipped', skip_reason: 'HOLIDAY', analyzed: 0 },
  ],
  total: 2,
  page: 1,
  size: 20,
};

export const MA_ROUND_DETAIL: MarketRoundDetail = {
  ...MA_ROUND,
  items: [
    { id: 1, symbol: '000660', name: 'SK하이닉스', signals: [{ rule: 'gap' }], status: 'done', error: null, report_id: 11, tokens: 800, cost_usd: 0.3 },
    { id: 2, symbol: '005930', name: '삼성전자', signals: [], status: 'failed', error: 'REPORT_FAILED', report_id: null, tokens: 0, cost_usd: 0 },
  ],
};

export const MA_SETTINGS: MarketAnalysisSettings = {
  enabled: true,
  round_times: ['10:00', '14:00', '18:10'],
  max_per_round: 20,
  max_per_day: 50,
  max_concurrent_stocks: 2,
  max_concurrent_runs: 4,
  signal_rules: ['ma_cross', 'gap'],
  rule_params: null,
  ranking_kinds: ['volume'],
  ranking_limit: 30,
  condition_seqs: [],
  intraday_entry_allowed: true,
  slot_count: 10,
  min_score_by_regime: { strong_bull: 5, bull: 6, neutral: 6, bear: 7, strong_bear: 8 },
  min_rr: 2,
  max_stop_pct: 7,
  min_stop_pct: 2,
  max_principles: 10,
  principle_auto_activate: false,
  run_as_user_id: '7',
  kis_server_id: 'kis-1',
  dart_server_id: null,
  perplexity_server_id: null,
  max_same_sector: 3,
  max_sector_ratio: 0.3,
  sector_ratio_min_positions: 4,
  min_momentum_by_regime: { strong_bull: 1, bull: 1, neutral: 1, bear: 2, strong_bear: 2 },
  min_rr_by_regime: {},
  max_stop_pct_by_regime: {},
  judgement_params: null,
  trail_activation_pct: 5,
  trail_pct_bull: 8,
  trail_pct_other: 5,
  trend_exit_down_days: 3,
  late_exit_time: '14:00',
  macro_mode: 'shadow',
  macro_bars: 20,
  macro_top_n: 3,
  macro_bottom_n: 3,
  macro_basis: 'median',
  industry_f2_mode: 'shadow',
  reentry_mode: 'shadow',
  fundamental_gate_mode: 'shadow',
  journal_recall_mode: 'shadow',
  correlation_mode: 'shadow',
  distribution_mode: 'shadow',
  extra_confirmation_mode: 'shadow',
  extra_confirmation_by_regime: { strong_bull: 0, bull: 0, neutral: 0, bear: 1, strong_bear: 1 },
  level_candidates_mode: 'shadow',
  high_position_mode: 'shadow',
  high_position_by_regime: { neutral: 70, bear: 70, strong_bear: 70 },
  fundamental_server_mode: 'shadow',
  position_sizing_mode: 'shadow',
  reduced_slot_weight: 0.5,
  sizing_score_margin: 0,
};

export const MA_ROLE_AGENTS: RoleAgentsResponse = {
  roles: [
    { role: 'buy_judge', name: '매수 판단', agent_id: 'a1' },
    { role: 'sell_judge', name: '매도 판단', agent_id: null },
  ],
};

// market-index-ytd-chart §4.2 — 올해 시장 차트
export const MA_INDEX_CHART: IndexChartResponse = {
  year: 2026,
  series: {
    KOSPI: {
      base_date: '2026-01-02',
      base_close: 2500,
      points: [
        { date: '2026-01-02', close: 2500, rate: 0, provisional: false },
        { date: '2026-11-26', close: 2590, rate: 3.6, provisional: false },
        { date: '2026-11-27', close: 2601.1, rate: 4.04, provisional: true },
      ],
    },
    KOSDAQ: {
      base_date: '2026-01-02',
      base_close: 700,
      points: [
        { date: '2026-01-02', close: 700, rate: 0, provisional: false },
        { date: '2026-11-26', close: 690, rate: -1.43, provisional: false },
        { date: '2026-11-27', close: 691.6, rate: -1.2, provisional: true },
      ],
    },
  },
  regimes: [{ date: '2026-11-26', value: 'strong_bear' }],
  source_status: 'ok',
  source_error: null,
  as_of: '2026-11-27T02:00:00Z',
};

// ma-entry-gate-diagnostics §4.2 — 2026-12-01 로컬 62건 집계와 같은 모양
export const MA_GATE_STATS: GateStats = {
  period: '7d',
  since: '2026-11-24T03:00:00+00:00',
  filters: { regime: null, include_provisional: true },
  total: 62,
  entered: 1,
  with_gate: 58,
  with_levels: 0,
  by_regime: { neutral: 17, strong_bear: 45 },
  no_gate: { JUDGE_FAILED: 0, PARSE_FAILED: 4, QUOTE_UNAVAILABLE: 0, OTHER: 0 },
  reasons: [
    { code: 'DECISION_SKIP', count: 55 },
    { code: 'SCORE_BELOW_MIN', count: 52 },
    { code: 'RR_BELOW_MIN', count: 30 },
    { code: 'PRICE_LEVELS_MISSING', count: 23 },
  ],
  score_passed: 6,
  after_score: [
    { codes: ['RR_BELOW_MIN', 'STOP_TOO_WIDE'], count: 2 },
    { codes: [], count: 1 },
    { codes: ['LEVELS_INVALID'], count: 1 },
    { codes: ['PRICE_LEVELS_MISSING'], count: 1 },
    { codes: ['RR_BELOW_MIN'], count: 1 },
  ],
  missing: { none: 35, both: 21, target_only: 1, stop_only: 1 },
  missing_both_cause: { material_absent: 0, material_present: 0, unknown: 21 },
  rr: { n: 34, p25: 0.2, median: 0.64, p75: 1.27, at_or_above_min: 4 },
  thresholds: { min_rr: 2, max_stop_pct: 7, regime_overrides: { min_rr: {}, max_stop_pct: {} } },
  whatif: { min_rr: 2, max_stop_pct: 7, price_cleared: 0, would_enter: 0, approximate: true },
};

/** 페이지 전체를 그릴 때 쓰는 기본 핸들러 묶음 — 테스트가 필요한 것만 server.use 로 덮어쓴다 */
// ── ma-outcome-tracking §4.2 ──────────────────────────────────────────────

export const outcomeGroup = (key: string, over: Partial<OutcomeGroup> = {}): OutcomeGroup => ({
  key,
  n: 30,
  raw_n: 33,
  avg: 1.2,
  median: -0.8,
  up_rate: 44.7,
  excess_n: 28,
  excess_avg: 0.4,
  excess_median: -0.5,
  sample_short: false,
  ...over,
});

export const MA_OUTCOME_STATS: OutcomeStats = {
  period: '90d',
  since: '2026-09-18T10:00:00+00:00',
  horizon: 5,
  filters: { regime: null, include_provisional: true },
  sample_min: 20,
  coverage: {
    decisions: 113,
    no_price: 4,
    deduped: 100,
    measured: 85,
    waiting: 14,
    halted: 1,
    excluded: 0,
  },
  overall: outcomeGroup('all', { n: 85, raw_n: 91 }),
  by_decision: [
    outcomeGroup('skip', { n: 82, median: -1.1 }),
    outcomeGroup('enter', { n: 3, median: 2.5, sample_short: true }),
  ],
  by_reason: [
    outcomeGroup('SCORE_BELOW_MIN', { n: 70, median: -1.4, only_n: 41 }),
    outcomeGroup('RR_BELOW_MIN', { n: 12, median: 3.1, only_n: 3, sample_short: true }),
  ],
  by_signal: [outcomeGroup('gap', { n: 44, median: 0.6 })],
  by_rr: [outcomeGroup('none', { n: 40 }), outcomeGroup('gte_3', { n: 6, sample_short: true })],
  by_score: [outcomeGroup('none', { n: 2, sample_short: true }), outcomeGroup('5', { n: 50 })],
  by_regime: [outcomeGroup('bear', { n: 60 }), outcomeGroup('strong_bear', { n: 25 })],
  devices: [
    {
      id: 'distribution',
      mode: 'shadow',
      blocked: outcomeGroup('blocked', { n: 22, median: -2.6 }),
      clear: outcomeGroup('clear', { n: 51, median: 0.3 }),
    },
  ],
  reach: { target: 5, stop: 9, both: 0, none: 0, waiting: 40, no_levels: 31 },
  level_fill: {
    n: 14,
    backfilled: 12,
    reach: { target: 6, stop: 3, both: 0, none: 1, waiting: 4, invalid: 0 },
    reach_price_ok: { target: 1, stop: 0, both: 0, none: 0, waiting: 0, invalid: 0 },
    price_ok: outcomeGroup('price_ok', { n: 1, median: 9.2, avg: 9.2, sample_short: true }),
    price_fail: outcomeGroup('price_fail', { n: 11, median: -3.4, sample_short: true }),
  },
  missed: [
    {
      decision_id: 1,
      symbol: '000660',
      name: 'SK하이닉스',
      base_date: '2026-11-26',
      horizon: 10,
      return_pct: 18.4,
      excess_pct: 15.1,
      reasons: ['SCORE_BELOW_MIN'],
    },
  ],
  avoided: [
    {
      decision_id: 2,
      symbol: '035720',
      name: null,
      base_date: '2026-11-27',
      horizon: 5,
      return_pct: -12.3,
      excess_pct: null,
      reasons: ['RR_BELOW_MIN', 'DECISION_SKIP'],
    },
  ],
  run: {
    running: false,
    last: {
      status: 'done',
      trigger: 'auto',
      last_day: '2026-12-16',
      targets: 109,
      saved: 109,
      failed: 0,
      error: null,
      finished_at: '2026-12-16T10:03:00+00:00',
    },
    as_of: '2026-12-16',
  },
};

export const marketAnalysisHandlers = (access: MarketAnalysisAccessResponse = MA_ACCESS_MANAGER) => [
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_ACCESS}`, () => HttpResponse.json(access)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DASHBOARD}`, () => HttpResponse.json(MA_DASHBOARD)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_INDEX_CHART}`, () => HttpResponse.json(MA_INDEX_CHART)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_POSITIONS}`, ({ request }) =>
    HttpResponse.json(
      new URL(request.url).searchParams.get('status') === 'closed'
        ? MA_CLOSED_POSITIONS
        : MA_OPEN_POSITIONS,
    ),
  ),
  http.get(`*/api/v1/market-analysis/positions/:id`, () => HttpResponse.json(MA_POSITION_DETAIL)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_DECISIONS}`, () => HttpResponse.json(MA_WATCHLIST)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_GATE_STATS}`, () => HttpResponse.json(MA_GATE_STATS)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_OUTCOME_STATS}`, () =>
    HttpResponse.json(MA_OUTCOME_STATS),
  ),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_REPORTS}`, () => HttpResponse.json(MA_REPORTS)),
  http.get(`*/api/v1/market-analysis/reports/:id`, () => HttpResponse.json(MA_REPORT_DETAIL)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_INSIGHTS}`, () => HttpResponse.json(MA_INSIGHTS)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_ROUNDS}`, () => HttpResponse.json(MA_ROUNDS)),
  http.get(`*/api/v1/market-analysis/rounds/:id`, () => HttpResponse.json(MA_ROUND_DETAIL)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_SETTINGS}`, () => HttpResponse.json(MA_SETTINGS)),
  http.get(`*${API_ENDPOINTS.MARKET_ANALYSIS_ROLE_AGENTS}`, () => HttpResponse.json(MA_ROLE_AGENTS)),
];


// ── ma-judgement-criteria §3.5 · §4.2 ─────────────────────────────────────

export const MA_OPEN_POSITIONS_V2: MarketAnalysisPage<MarketPosition> = {
  items: [
    position({
      sector: '전기·전자',
      sector_code: '0013',
      sector_source: 'kis',
      peak_price: 12500,
      target_hit_at: '2026-11-25T05:00:00+00:00',
      current_price: 12300,
      unrealized_rate: 23,
    }),
  ],
  total: 1,
  page: 1,
  size: 20,
};

export const MA_CLOSED_POSITIONS_V2: MarketAnalysisPage<MarketPosition> = {
  items: [
    position({ id: 7, status: 'closed', exit_reason: 'trail', exit_price: 11500, profit_rate: 15, holding_days: 9 }),
    position({ id: 8, status: 'closed', exit_reason: 'trend', exit_price: 9700, profit_rate: -3, holding_days: 4 }),
  ],
  total: 2,
  page: 1,
  size: 20,
};

export const MA_REPORT_DETAIL_V2: MarketReportDetail = {
  ...MA_REPORT_DETAIL,
  header_facts: {
    ...MA_REPORT_DETAIL.header_facts,
    sector: { name: '전기·전자', code: '0013', source: 'kis', level: 'mid', board: 'kospi' },
    judgement_facts: {
      close: '71200',
      ma: { '5': '70300', '20': '68900', '60': '65900', '120': '63200' },
      ma20_slope_pct: '0.80',
      volume_ratio: '1.40',
      smart_streak: 4,
      near_high_pct: '93.07',
      high_n_bars: 250,
      sector_change_20d: '6.20',
      board_change_20d: '2.10',
    },
    evidence_status: { daily: 'OK', sector_index: 'SOURCE_UNAVAILABLE' },
    signals_code: ['SMART_MONEY', 'SECTOR_UP'],
    trend_gate: false,
    overheated: false,
  },
};

// ── macro-sector-brief §4.2 — 시장 브리프 ───────────────────────────────────

const pick = (sector: string, rank: number, rel: number) => ({
  sector,
  rank,
  change_pct: rel - 1,
  rel_pct: rel + 10,
  rel_median_pct: rel,
});

export const MA_BRIEF: MarketBriefView = {
  id: 42,
  round_id: 41,
  trade_date: '2026-11-26',
  provisional: true,
  bars: 20,
  basis: 'median',
  mode: 'shadow',
  board_change: { kospi: -11.94, kosdaq: -0.16 },
  top: { kospi: [pick('오락·문화', 1, 15.3)], kosdaq: [pick('운송장비·부품', 1, 8.8)] },
  bottom: { kospi: [pick('전기·전자', 23, -10.2)], kosdaq: [] },
  ranked: { kospi: 23, kosdaq: 21 },
  risk_events: [
    {
      title: '기준금리 인상',
      severity: 'high',
      affected_sectors: ['건설'],
      source_date: '2026-11-26',
      source: '한국은행',
    },
  ],
  themes: [{ name: '수출 호조', sectors: ['전기·전자'], source_date: '2026-11-25' }],
  summary: '반도체 약세 속 오락·문화 강세.',
  llm_status: 'OK',
  research_status: 'OK',
  dropped: { sector: 1, severity: 0, date: 0 },
  strengths: [
    { board: 'kospi', sector: '오락·문화', code: '0030', change_pct: 12.38, rel_pct: 24.32, rel_median_pct: 15.3, rank: 1, status: 'PROVISIONAL' },
    { board: 'kospi', sector: '제조', code: '0027', change_pct: -14.43, rel_pct: -2.49, rel_median_pct: null, rank: null, status: 'PROVISIONAL' },
  ],
};
