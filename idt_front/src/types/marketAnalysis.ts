// stock-analysis-agents Design §5 · §7.5 — 시장 분석 API 계약.
// 백엔드 idt/src/api/routes/market_analysis_router.py ·
// application/market_analysis/queries.py · infrastructure/market_analysis/query_repository.py 와 1:1.
// 시각은 UTC ISO(+00:00), 거래일은 YYYY-MM-DD, 금액·비율은 number.

// ── 공통 ──────────────────────────────────────────────────────────────────

export interface MarketAnalysisAccessResponse {
  enabled: boolean;
  can_view: boolean;
  can_manage: boolean;
}

export interface MarketAnalysisPage<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface MarketAnalysisErrorDetail {
  code: string;
  message: string;
  errors?: Record<string, string>;
  roles?: string[];
}

export const REGIMES = ['strong_bull', 'bull', 'neutral', 'bear', 'strong_bear'] as const;
export type Regime = (typeof REGIMES)[number];

export const REGIME_LABELS: Record<string, string> = {
  strong_bull: '강한 상승',
  bull: '상승',
  neutral: '중립',
  bear: '하락',
  strong_bear: '강한 하락',
};

// ── 대시보드 ──────────────────────────────────────────────────────────────

export interface MarketAnalysisKpi {
  open_positions: number;
  used_slots: number;
  slot_count: number;
  closed_trades: number;
  win_rate: number;
  avg_profit_rate: number;
  avg_holding_days: number;
  realized_cum_rate: number;
}

export interface EquityPoint {
  date: string;
  portfolio: number | null;
  kospi: number | null;
  kosdaq: number | null;
  open_positions?: number;
}

export interface RegimeSnapshot {
  date: string;
  value: string;
  kospi_close?: number | null;
  kosdaq_close?: number | null;
  basis?: Record<string, unknown> | null;
}

export interface MarketRound {
  id: number;
  trade_date: string;
  slot: string;
  kind: 'intraday' | 'close';
  trigger: 'auto' | 'manual';
  status: string;
  skip_reason: string | null;
  candidates: number;
  signaled: number;
  analyzed: number;
  over_cap: number;
  failed: number;
  tokens: number;
  cost_usd: number | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface MarketAnalysisDashboardResponse {
  as_of: string;
  switch: { enabled: boolean; next_round: string | null };
  kpi: MarketAnalysisKpi;
  equity: EquityPoint[];
  regime: RegimeSnapshot | null;
  last_round: MarketRound | null;
  /** ma-judgement-criteria §4.2 — 보유 포지션 섹터 분포 (표준 업종명 밖은 '미확인') */
  sector_distribution?: SectorDistributionRow[];
  /** macro-sector-brief §4.2 — 최신 시장 브리프 (강도표 전체 없음) */
  brief?: MarketBriefView | null;
}

export interface SectorDistributionRow {
  sector: string;
  count: number;
  ratio: number;
}

// ── 올해 시장 (market-index-ytd-chart §4.2) ─────────────────────────────────
// 백엔드 application/market_analysis/index_chart.py 와 1:1. 등락률은 연초 첫 봉 종가 대비 %.

export const MARKET_INDEXES = ['KOSPI', 'KOSDAQ'] as const;
export type MarketIndex = (typeof MARKET_INDEXES)[number];

export const INDEX_SOURCE_STATUSES = ['ok', 'stale', 'unavailable'] as const;
export type IndexSourceStatus = (typeof INDEX_SOURCE_STATUSES)[number];

export interface IndexChartPoint {
  date: string;
  close: number;
  rate: number;
  provisional: boolean;
}

export interface IndexChartSeries {
  base_date: string | null;
  base_close: number | null;
  points: IndexChartPoint[];
}

export interface IndexChartResponse {
  year: number;
  series: Record<MarketIndex, IndexChartSeries>;
  regimes: { date: string; value: string }[];
  source_status: IndexSourceStatus;
  source_error: string | null;
  as_of: string;
}

/** 차트 한 행 — 두 지수를 날짜로 합친 것 (utils/marketIndexChart.ts) */
export interface IndexChartRow {
  date: string;
  kospi: number | null;
  kosdaq: number | null;
  kospi_close: number | null;
  kosdaq_close: number | null;
  provisional: boolean;
  regime: string | null;
}

export const INDEX_CHART_STALE_MS = 5 * 60_000;

// ── 포지션 · 판단 · 저널 ───────────────────────────────────────────────────

export interface MarketPosition {
  id: number;
  symbol: string;
  name: string | null;
  sector: string | null;
  status: 'open' | 'closed';
  slot_weight: number | null;
  entry_price: number | null;
  entry_at: string | null;
  target_price: number | null;
  stop_loss: number | null;
  exit_price: number | null;
  exit_at: string | null;
  exit_reason: string | null;
  profit_rate: number | null;
  holding_days: number | null;
  buy_decision_id: number | null;
  /** ma-judgement-criteria §3.3 (V106) — 이전 포지션은 null */
  sector_code?: string | null;
  sector_source?: string | null;
  peak_price?: number | null;
  /** 목표가 첫 도달 시각 — 마일스톤이지 청산이 아니다 */
  target_hit_at?: string | null;
  /** 보유 목록에만 — 시세가 없으면 null (0 이 아니다) */
  current_price?: number | null;
  unrealized_rate?: number | null;
}

export interface MarketDecision {
  id: number;
  kind: 'buy' | 'sell';
  symbol: string;
  name: string | null;
  decision: string;
  score: number | null;
  confidence: number | null;
  target_price: number | null;
  stop_loss: number | null;
  investment_period: string | null;
  sector: string | null;
  rationale: string | null;
  skip_reason: string | null;
  gate: {
    passed?: boolean;
    reasons?: string[];
    price?: string;
    rr?: string | null;
    stop_pct?: string | null;
    exit?: string;
    // ma-judgement-criteria §3.5 — 서버 재검증 기록 (이전 판단에는 없다)
    momentum?: { code: number | null; model: number | null; mismatch: boolean; signals: string[] };
    score?: { model: number; applied: number; capped: boolean };
    fundamental_check?: Record<string, { result: string; note: string }> | null;
    rejection_codes?: string[];
    unknown_codes?: string[];
    rejection_code_missing?: boolean;
    trend_gate?: boolean | null;
    // macro-sector-brief §3.5 — 시장 브리프 보정 (모드 off 면 없다)
    macro?: MacroGateRecord;
    // ma-industry-f2 §3.4 — 재무 건전성(F2) 서버 판정 (모드 off 면 없다)
    fundamental_server?: FundamentalServerRecord;
    // ma-server-f1-f3 §3.5 — F1·F3 서버 판정 (모드 off 면 없다)
    fundamental_f13?: FundamentalF13Record;
    // ma-reentry-guard §3.4 — 손실 청산 후 재진입 냉각 (모드 off 면 없다)
    reentry?: ReentryRecord;
    // ma-fundamental-gate §3.4 — 약세장 재무 미달 게이트 (모드 off 면 없다)
    fundamental_gate?: FundamentalGateRecord;
    // ma-journal-recall §3.4 — 비슷한 과거 거래 (모드 off·저장소 없음이면 없다)
    journal_recall?: JournalRecallRecord;
    // ma-correlation-guard §3.4 — 보유 종목 동반 등락 (모드 off 면 없다)
    correlation?: CorrelationRecord;
    // ma-distribution-days §3.4 — 시장 분산일 (모드 off 면 없다)
    distribution?: DistributionRecord;
    // ma-extra-confirmation §3.4 — 약세 체제 추가 확인 (필요 0·모드 off 면 없다)
    extra_confirmation?: ExtraConfirmationRecord;
    // ma-high-position §3.4 — 고점 대비 위치 (기준 없는 체제·모드 off 면 없다)
    high_position?: HighPositionRecord;
    // ma-missing-price-levels §3.3 — 서버 가격 후보 (모드 off·시세 없음이면 없다)
    level_candidates?: LevelCandidatesRecord;
    // ma-sell-disclosures §3.3 — 보유 중 공시 (매도 판단만, 이전 판단에는 없다)
    disclosures?: DisclosureGateRecord;
    // ma-entry-gate-diagnostics §3.2 — 매수 가격 조건 진단 (이전 판단에는 없다)
    levels?: LevelsGateRecord | null;
  } | null;
  principles_used: number[];
  price_at_decision: number | null;
  regime: string | null;
  provisional: boolean;
  report_id: number | null;
  position_id: number | null;
  run_id: string | null;
  created_at: string | null;
  // ma-outcome-tracking §4.4 — 매수 판단의 사후 결과 (결과 행이 없거나 매도면 null)
  outcome?: DecisionOutcome | null;
}

export interface MarketJournal {
  id: number;
  position_id: number;
  one_line: string | null;
  situation: string | null;
  evaluation: string | null;
  lessons: string[];
  tags: string[];
  raw_answer: string | null;
  created_at: string | null;
  symbol?: string;
  name?: string | null;
  profit_rate?: number | null;
  exit_reason?: string | null;
}

export interface MarketPositionDetail extends MarketPosition {
  buy_decision: MarketDecision | null;
  sell_decisions: MarketDecision[];
  journal: MarketJournal | null;
  report_id: number | null;
}

// ── 리포트 ────────────────────────────────────────────────────────────────

export interface MarketSignal {
  rule?: string;
  direction?: string;
  provisional?: boolean;
  values?: Record<string, unknown>;
}

export interface MarketReport {
  id: number;
  symbol: string;
  name: string | null;
  trade_date: string;
  round_id: number | null;
  provisional: boolean;
  signals: MarketSignal[];
  regime: string | null;
  status: 'running' | 'done' | 'partial' | 'failed';
  summary: string | null;
  tokens: number;
  cost_usd: number | null;
  created_at: string | null;
}

export interface MarketReportSection {
  role: string;
  status: string;
  content: string | null;
  run_id: string | null;
  tokens: number;
  cost_usd: number | null;
}

export interface MarketEvidence {
  source: string;
  tool: string;
  args: Record<string, unknown> | null;
  payload: string | null;
  is_error: boolean;
  fetched_at: string | null;
}

export interface MarketReportDetail extends MarketReport {
  header_facts: {
    price?: string;
    change?: string;
    change_rate?: string;
    volume?: number | null;
    as_of?: string;
    signals?: MarketSignal[];
    // ma-judgement-criteria §3.5 — 서버 판단 사실 (이전 리포트에는 없다)
    sector?: ReportSector | null;
    judgement_facts?: JudgementFacts;
    evidence_status?: Record<string, string>;
    signals_code?: string[];
    trend_gate?: boolean | null;
    overheated?: boolean | null;
  } | null;
  strategy: string | null;
  sections: MarketReportSection[];
  evidence: MarketEvidence[];
  decisions: MarketDecision[];
}

// ── 회차 ──────────────────────────────────────────────────────────────────

export interface MarketRoundItem {
  id: number;
  symbol: string;
  name: string | null;
  signals: MarketSignal[];
  status: string;
  error: string | null;
  report_id: number | null;
  tokens: number;
  cost_usd: number | null;
}

export interface MarketRoundDetail extends MarketRound {
  items: MarketRoundItem[];
  /** macro-sector-brief §4.2 — 그 회차의 시장 브리프 (강도표 포함) */
  brief?: MarketBriefView | null;
}

// ── 인사이트 ──────────────────────────────────────────────────────────────

export interface MarketPrinciple {
  id: number;
  condition: string;
  action: string;
  reason: string | null;
  scope: 'buy' | 'sell' | 'all';
  priority: 'high' | 'medium' | 'low';
  confidence: number;
  supporting_count: number;
  is_active: boolean;
  source_journal_id: number | null;
  updated_by: string | null;
  updated_at: string | null;
}

export interface RulePerformance {
  rule: string;
  trades: number;
  win_rate: number;
  avg_profit_rate: number;
}

export interface MarketInsightsResponse {
  principles: MarketPrinciple[];
  journals: MarketJournal[];
  rule_performance: RulePerformance[];
}

export interface PrinciplePatchRequest {
  is_active: boolean;
  priority?: string | null;
}

// ── 설정 · 역할 · 운영 ─────────────────────────────────────────────────────

export interface MarketAnalysisSettings {
  enabled: boolean;
  round_times: string[];
  max_per_round: number;
  max_per_day: number;
  max_concurrent_stocks: number;
  max_concurrent_runs: number;
  signal_rules: string[];
  rule_params: Record<string, unknown> | null;
  ranking_kinds: string[];
  ranking_limit: number;
  condition_seqs: string[];
  intraday_entry_allowed: boolean;
  slot_count: number;
  min_score_by_regime: Record<string, number>;
  min_rr: number;
  max_stop_pct: number;
  min_stop_pct: number;
  max_principles: number;
  principle_auto_activate: boolean;
  run_as_user_id: string | null;
  kis_server_id: string | null;
  dart_server_id: string | null;
  perplexity_server_id: string | null;
  // ma-judgement-criteria §3.2
  max_same_sector: number;
  max_sector_ratio: number;
  sector_ratio_min_positions: number;
  min_momentum_by_regime: Record<string, number>;
  // ma-regime-price-limits §4.1 — 체제별 덮어쓰기(없는 체제는 min_rr·max_stop_pct)
  min_rr_by_regime?: Record<string, number>;
  max_stop_pct_by_regime?: Record<string, number>;
  judgement_params: Record<string, unknown> | null;
  trail_activation_pct: number;
  trail_pct_bull: number;
  trail_pct_other: number;
  trend_exit_down_days: number;
  late_exit_time: string;
  // macro-sector-brief §4.2
  macro_mode: string;
  macro_bars: number;
  macro_top_n: number;
  macro_bottom_n: number;
  macro_basis: string;
  // ma-industry-f2 §3.5 — 재무 건전성(F2) 서버 판정 off|shadow|live
  industry_f2_mode: string;
  // ma-reentry-guard §3.3 — 손실 청산 후 재진입 냉각 off|shadow|live
  reentry_mode: string;
  // ma-fundamental-gate §3.3 — 약세장 재무 미달 게이트 off|shadow|live
  fundamental_gate_mode: string;
  // ma-journal-recall §3.3 — 비슷한 과거 거래 주입 off|shadow|on
  journal_recall_mode: string;
  // ma-correlation-guard §3.3 — 보유 종목 동반 등락 게이트 off|shadow|live
  correlation_mode: string;
  // ma-distribution-days §3.3 — 시장 분산일 게이트 off|shadow|live
  distribution_mode: string;
  // ma-server-f1-f3 §3.3 — 재무 확인 F1·F3 서버 판정 off|shadow|live
  fundamental_server_mode: string;
  // ma-position-sizing §3.2 — 진입 비중 축소 off|shadow|live · 축소 비중(슬롯) · 경계 점수 여유
  position_sizing_mode: string;
  reduced_slot_weight: number;
  sizing_score_margin: number;
  // ma-extra-confirmation §3.2 — 약세 체제 추가 확인 off|shadow|live · 체제별 필요 개수 0~2
  extra_confirmation_mode: string;
  extra_confirmation_by_regime: Record<string, number>;
  // ma-missing-price-levels §4.2 — 서버 가격 후보 off|shadow|live
  level_candidates_mode: string;
  // ma-high-position §3.2 — 고점 대비 위치 off|shadow|live · 체제별 기준(%), 없는 체제는 판정 안 함
  high_position_mode: string;
  high_position_by_regime: Record<string, number>;
}

/** PUT /settings 본문 — 자동 분석 스위치는 PUT /settings/enabled 만 바꾼다 (G9). */
export type MarketAnalysisSettingsUpdate = Omit<MarketAnalysisSettings, 'enabled'>;

export interface RoleAgentRow {
  role: string;
  name: string;
  agent_id: string | null;
}

export interface RoleAgentsResponse {
  roles: RoleAgentRow[];
}

export interface RoleAgentsUpdateResponse {
  mapping: Record<string, string>;
}

export interface BootstrapItem {
  role: string;
  status: 'created' | 'kept' | 'failed';
  agent_id: string | null;
  error: string | null;
}

export interface BootstrapResponse {
  items: BootstrapItem[];
}

export interface RunNowResponse {
  round_id: number;
}

// ── 화면 상수 ─────────────────────────────────────────────────────────────

export const MARKET_ANALYSIS_TABS = [
  'dashboard',
  'positions',
  'history',
  'watchlist',
  'reports',
  'insights',
  'rounds',
  'settings',
] as const;
export type MarketAnalysisTab = (typeof MARKET_ANALYSIS_TABS)[number];

export const MARKET_ANALYSIS_TAB_LABELS: Record<MarketAnalysisTab, string> = {
  dashboard: '대시보드',
  positions: '보유',
  history: '거래 내역',
  watchlist: '관심종목',
  reports: '리포트',
  insights: '인사이트',
  rounds: '실행 현황',
  settings: '설정',
};

export const MARKET_ANALYSIS_DISCLAIMER = '가상 계좌 시뮬레이션이며 투자 권유가 아닙니다.';

/** mcp-kis-server scan_signals 규칙 7종 (백엔드 DEFAULT_SIGNAL_RULES 와 같다) */
export const SIGNAL_RULES = [
  'ma_cross',
  'rsi_threshold',
  'bollinger_break',
  'macd_cross',
  'volume_spike',
  'gap',
  'closing_strength',
] as const;

export const SIGNAL_RULE_LABELS: Record<string, string> = {
  ma_cross: '이동평균 교차',
  rsi_threshold: 'RSI 임계',
  bollinger_break: '볼린저 이탈',
  macd_cross: 'MACD 교차',
  volume_spike: '거래량 급증',
  gap: '갭',
  closing_strength: '종가 강도',
};

export const RANKING_KINDS = ['volume', 'fluctuation', 'volume_power'] as const;
export const RANKING_KIND_LABELS: Record<string, string> = {
  volume: '거래량',
  fluctuation: '등락률',
  volume_power: '체결강도',
};

export const EXIT_REASON_LABELS: Record<string, string> = {
  target: '목표가 도달',
  stop: '손절가 도달',
  judge: '매도 판단',
  trail: '트레일링 스톱',
  trend: '추세 약화',
};

export const REPORT_STATUS_LABELS: Record<string, string> = {
  running: '작성 중',
  done: '완료',
  partial: '일부',
  failed: '실패',
};

export const DECISION_LABELS: Record<string, string> = {
  enter: '진입',
  skip: '보류',
  hold: '보유',
  sell: '매도',
  adjust: '가격 조정',
};

export const ROUND_STATUS_LABELS: Record<string, string> = {
  running: '실행 중',
  done: '완료',
  skipped: '건너뜀',
  failed: '실패',
  abandoned: '중단됨',
};

// 키는 서버 SkipReason 값 그대로(대문자) — domain/market_analysis/round.py
export const ROUND_SKIP_LABELS: Record<string, string> = {
  DISABLED: '자동 분석 꺼짐',
  WEEKEND: '주말',
  HOLIDAY: '휴장',
  BUSY: '앞 회차 실행 중',
};

export const ROUND_KIND_LABELS: Record<string, string> = {
  intraday: '장중',
  close: '장 마감',
};

export const ITEM_STATUS_LABELS: Record<string, string> = {
  queued: '대기',
  analyzing: '분석 중',
  done: '완료',
  failed: '실패',
  over_cap: '상한 초과',
  duplicate: '오늘 분석함',
  held: '보유 중',
};

export const PRIORITY_LABELS: Record<string, string> = {
  high: '높음',
  medium: '보통',
  low: '낮음',
};

export const SCOPE_LABELS: Record<string, string> = {
  buy: '매수',
  sell: '매도',
  all: '전체',
};

/** 결정론 게이트·보류 사유 코드 → 한글 (Design §6 EntryGatePolicy, §7.3) */
export const SKIP_REASON_LABELS: Record<string, string> = {
  DECISION_SKIP: '판단 에이전트가 보류',
  SCORE_BELOW_MIN: '점수가 체제별 최소 점수보다 낮음',
  PRICE_LEVELS_MISSING: '목표가·손절가 없음',
  LEVELS_INVALID: '손절가 < 현재가 < 목표가가 아님',
  STOP_TOO_WIDE: '손절폭이 너무 큼',
  STOP_TOO_TIGHT: '손절폭이 너무 작음',
  RR_BELOW_MIN: '손익비 부족',
  NO_SLOT: '남은 슬롯 없음',
  ALREADY_HELD: '이미 보유 중',
  INTRADAY_ENTRY_OFF: '장중 진입 꺼짐',
  REPORT_INCOMPLETE: '리포트 미완성(전략·요약 없음)',
  ROLE_UNMAPPED: '판단 에이전트 미지정',
  JUDGE_FAILED: '판단 에이전트 실행 실패',
  PARSE_FAILED: '판단 결과를 읽지 못함',
  QUOTE_UNAVAILABLE: '현재가 조회 실패',
  ENTRY_FAILED: '포지션 생성 실패',
  ADJUST_REJECTED: '손절가 조정 거부(올리기만, 현재가 미만)',
  // ma-judgement-criteria §5.3 — 서버 진입 규칙
  MOMENTUM_BELOW_MIN: '모멘텀 신호가 체제별 최소보다 적음',
  TREND_GATE: '추세 게이트(60일선 아래 하락 추세)',
  SECTOR_LIMIT: '같은 섹터 보유 한도',
  SECTOR_RATIO: '한 섹터 보유 비율 한도',
  // ma-reentry-guard §3.1 — live 모드 재진입 냉각
  RECENT_LOSS_EXIT: '최근 손실 청산 종목',
  // ma-fundamental-gate §3.1 — live 모드 약세장 재무 게이트
  FUNDAMENTAL_GATE: '약세장 재무 미달',
  // ma-correlation-guard §3.1 — live 모드 보유 종목 동반 등락
  CORRELATION_LIMIT: '보유 종목과 동반 등락',
  // ma-distribution-days §3.1 — live 모드 시장 분산일
  DISTRIBUTION_DAYS: '시장 분산일 과다',
  // ma-extra-confirmation §5 — live 모드 약세 체제 추가 확인
  EXTRA_CONFIRMATION: '약세 추가 확인 부족',
  // ma-high-position §5.4 — live 모드 고점 대비 위치
  HIGH_POSITION: '고점 대비 위치 미달',
  // ma-missing-price-levels §6 — live 모드에서 비운 가격을 채울 후보가 없음
  NO_RESISTANCE_ABOVE: '현재가 위 일봉 고점 없음',
  NO_SUPPORT_BELOW: '현재가 아래 일봉 저점 없음',
  // §5.2 — 매수 판단의 미진입 코드
  SCORE_LOW: '점수 낮음',
  FUNDAMENTAL_FAIL: '재무 확인 미달',
  MOMENTUM_LOW: '모멘텀 신호 부족',
  OVERHEATED: '과열',
  NEGATIVE_EVENT: '중대 악재',
  NO_PRICE_LEVEL: '근거 가격 없음',
  DATA_INSUFFICIENT: '판단 자료 부족',
};

// ── ma-entry-gate-diagnostics §3.2 · §4.2 — 가격 조건 진단 · 미진입 사유 집계 ──

export type LevelsMissingKind = 'none' | 'both' | 'target_only' | 'stop_only';

export interface LevelsGateRecord {
  missing: LevelsMissingKind;
  material: { present: boolean; supports: number | null; resistances: number | null };
  required_target: string | null;
  required_target_pct: string | null;
  target_gap_pct: string | null;
  high_n: string | null;
  high_n_bars: number | null;
  breakout_needed: boolean | null;
  near_high: boolean | null;
  min_rr: string;
}

export interface GateStatsParams {
  period: WatchlistPeriod;
  regime?: string;
  include_provisional?: boolean;
  min_rr?: number;
  max_stop_pct?: number;
}

/** ma-shadow-review §3.3 — shadow 판단 장치 한 줄 (extra null = 추가 차단 개념 없음) */
export interface ShadowDevice {
  id: string;
  side: 'buy' | 'sell';
  kind: 'gate' | 'f2' | 'f13' | 'macro' | 'recall' | 'disclosure' | 'sizing' | 'levels';
  mode: string;
  records: number;
  hits: number;
  extra: number | null;
  errors: number;
  sample_short: boolean;
  detail: Record<string, number>;
}

export interface GateStats {
  period: WatchlistPeriod;
  since: string;
  filters: { regime: string | null; include_provisional: boolean };
  total: number;
  entered: number;
  with_gate: number;
  with_levels: number;
  by_regime: Record<string, number>;
  no_gate: Record<string, number>;
  reasons: { code: string; count: number }[];
  score_passed: number;
  after_score: { codes: string[]; count: number }[];
  missing: Record<LevelsMissingKind, number>;
  missing_both_cause: { material_absent: number; material_present: number; unknown: number };
  // ma-missing-price-levels §4.2 — 이전 서버 응답에는 없다
  level_candidates?: LevelCandidatesStats;
  rr: { n: number; p25: number | null; median: number | null; p75: number | null; at_or_above_min: number };
  thresholds: {
    min_rr: number;
    max_stop_pct: number;
    // ma-regime-price-limits §4.2
    regime_overrides?: { min_rr: Record<string, number>; max_stop_pct: Record<string, number> };
  };
  whatif: {
    min_rr: number;
    max_stop_pct: number;
    price_cleared: number;
    would_enter: number;
    approximate: boolean;
  };
  // ma-shadow-review §3.3 — 이전 서버 응답에는 없다
  devices?: ShadowDevice[];
}

export const LEVELS_MISSING_LABELS: Record<LevelsMissingKind, string> = {
  none: '둘 다 있음',
  both: '둘 다 비움',
  target_only: '목표가만 비움',
  stop_only: '손절가만 비움',
};

// ma-shadow-review §5 — 판단 장치 이름과 '해당' 열의 뜻 (장치 종류별)
export const SHADOW_DEVICE_LABELS: Record<string, string> = {
  reentry: '재진입 냉각',
  fundamental_gate: '약세장 재무 게이트',
  correlation: '보유 동반 등락',
  distribution: '시장 분산일',
  extra_confirmation: '약세 추가 확인',
  high_position: '고점 대비 위치',
  industry_f2: 'F2 서버 판정',
  fundamental_f13: 'F1·F3 서버 판정',
  macro: '시장 브리프 보정',
  journal_recall_buy: '과거 거래(매수)',
  journal_recall_sell: '과거 거래(매도)',
  sell_disclosures: '보유 중 공시(매도)',
  position_sizing: '진입 비중 축소',
  level_candidates: '가격 후보',
};
export const SHADOW_HIT_LABELS: Record<string, string> = {
  gate: '막힘 대상',
  f2: 'LLM 과 다름',
  f13: 'LLM 과 다름',
  macro: '통과 여부 바뀜',
  recall: '사례 고름',
  disclosure: '중대 공시',
  sizing: '축소',
  levels: '채울 수 있음',
};

export const WATCHLIST_PERIODS = ['today', '7d', '30d'] as const;
export type WatchlistPeriod = (typeof WATCHLIST_PERIODS)[number];
export const WATCHLIST_PERIOD_LABELS: Record<WatchlistPeriod, string> = {
  today: '오늘',
  '7d': '7일',
  '30d': '30일',
};

export const MARKET_ANALYSIS_PAGE_SIZE = 20;
export const MARKET_ANALYSIS_ROUNDS_REFETCH_MS = 15_000;

/** 리포트 섹션 역할 → 제목 (백엔드 SECTION_TITLES 와 같다) */
export const SECTION_ROLE_LABELS: Record<string, string> = {
  section_technical: '기술적 분석',
  section_flow: '수급',
  section_financial: '재무',
  section_company: '기업·산업',
  section_news: '뉴스·촉매',
  section_market: '시장·섹터',
};

export const EVIDENCE_SOURCE_LABELS: Record<string, string> = {
  kis: 'KIS',
  dart: 'DART',
  perplexity: 'Perplexity',
  tavily: '뉴스 검색',
};

// ── ma-judgement-criteria §3.5 · §4.2 ─────────────────────────────────────

export interface ReportSector {
  name: string | null;
  code: string | null;
  source: string;
  level: string | null;
  board?: string | null;
  /** ma-finance-sector-split — 재분류 전 업종('금융'). 재분류하지 않았으면 null */
  refined_from?: string | null;
  /** 재분류 규칙 (spac_name·ksic_securities·ksic_insurance·finance_name·holding·other) */
  rule?: string | null;
}

/** 서버가 계산한 판단 사실 — 백엔드 JudgementFacts.to_dict (숫자는 문자열) */
export interface JudgementFacts {
  close?: string | null;
  ma?: Record<string, string | null>;
  ma20_slope_pct?: string | null;
  gap_ma20_pct?: string | null;
  volume_ratio?: string | null;
  rsi14?: string | null;
  smart_streak?: number | null;
  smart_net_5d?: number | null;
  high_n_bars?: number;
  near_high_pct?: string | null;
  sector_change_20d?: string | null;
  board_change_20d?: string | null;
  provisional?: boolean;
}

export interface ResetPromptResponse {
  role: string;
  agent_id: string;
  prompt_chars: number;
}

export const MOMENTUM_SIGNAL_LABELS: Record<string, string> = {
  VOLUME_SURGE: '거래량 급증',
  SMART_MONEY: '외국인·기관 연속 순매수',
  NEAR_HIGH: '고점 근접',
  SECTOR_UP: '업종 강세',
  BREAKOUT: '박스 돌파',
};

// 매수 판단의 재무 확인 4항목 (default_prompts BUY_JUDGE 의 F1~F4)
export const FUNDAMENTAL_CHECK_LABELS: Record<string, string> = {
  F1: '수익성',
  F2: '재무 건전성',
  F3: '성장성',
  F4: '사업 명확성',
};

export const FUNDAMENTAL_RESULT_LABELS: Record<string, string> = {
  pass: '통과',
  fail: '미달',
  no_data: '자료 없음',
};

export const SECTOR_SOURCE_LABELS: Record<string, string> = {
  kis: 'KIS 업종',
  dart: 'DART 업종 보충',
  // ma-finance-sector-split — KIS '금융' 대분류를 DART 회사명·KSIC 로 다시 나눔
  'kis+dart': 'KIS 금융 → DART 재분류',
};

export const EVIDENCE_STATUS_KEY_LABELS: Record<string, string> = {
  daily: '일봉',
  indicators: '지표',
  investor: '수급',
  sector_index: '업종지수',
  board_index: '시장지수',
};

// ── macro-sector-brief §3.5 · §4.2 · §5 ───────────────────────────────────

/** ma-industry-f2 §3.4 — health 가 없으면 mode·f2(null)·reason 만 온다 */
export interface FundamentalServerRecord {
  mode: string;
  f2: 'pass' | 'fail' | 'no_data' | null;
  reason: string;
  financial?: boolean;
  basis?: string;
  debt_ratio?: string | null;
  threshold?: string;
  period?: string | null;
  llm_f2?: string | null;
  mismatch?: boolean;
}

/** ma-server-f1-f3 §3.5 — 항목 하나의 서버 판정 */
export interface ServerCheckItem {
  result: 'pass' | 'fail' | 'no_data';
  reason: string;
  llm: string | null;
  mismatch: boolean;
  basis?: 'revenue' | 'roe' | null;
  roe?: string | null;
  threshold?: string;
}

/** ma-server-f1-f3 §3.5 — 손익 사실이 없으면 f1·f3 null + reason, 판정 오류면 mode·error 만 */
export interface FundamentalF13Record {
  mode: string;
  financial?: boolean;
  f1?: ServerCheckItem | null;
  f3?: ServerCheckItem | null;
  reason?: string;
  error?: string | null;
}

// ma-server-f1-f3 §5 — F3 판정 근거
export const F3_BASIS_LABELS: Record<string, string> = { revenue: '매출', roe: 'ROE' };

/** ma-journal-recall §3.4 — 조회 실패면 mode·error 만 온다 */
export interface JournalRecallRecord {
  mode: string;
  error?: string;
  candidates?: number;
  picked?: { journal_id: number; symbol: string; score: number; match: string[] }[];
}

/** ma-distribution-days §3.4 — 지수 봉이 모자라면 mode·index·error 만 온다 */
export interface DistributionRecord {
  mode: string;
  index: string;
  error?: string;
  count?: number;
  window?: number;
  threshold?: number;
  decline_pct?: number;
  days?: string[];
  would_block?: boolean;
}

/** ma-extra-confirmation §3.4 — 판정 예외면 mode·regime·error 만 온다 */
export interface ExtraConfirmationRecord {
  mode: string;
  regime: string;
  error?: string;
  required?: number;
  met?: string[];
  missed?: string[];
  unknown?: string[];
  smart_net_5d?: number | null;
  macro_codes?: string[] | null;
  would_block?: boolean;
}

/** ma-high-position §3.4 — 판정하지 못하면 mode·regime·error(알면 bars)만 온다 */
export interface HighPositionRecord {
  mode: string;
  regime: string;
  error?: string;
  pct?: number;
  high?: string;
  bars?: number;
  threshold?: number;
  would_block?: boolean;
}

/** ma-missing-price-levels §3.3 — 계산 예외면 mode·error 만 온다 */
export interface LevelCandidate {
  price: string;
  date: string;
  pct: string;
}
export interface LevelCandidatesRecord {
  mode: string;
  error?: string;
  resistances?: LevelCandidate[];
  supports?: LevelCandidate[];
  missing?: LevelsMissingKind;
  fill?: { target: string | null; stop: string | null } | null;
  no_candidate?: string[];
  rr?: string | null;
  stop_pct?: string | null;
  reasons?: string[];
  price_ok?: boolean | null;
  would_pass?: boolean | null;
  applied?: boolean;
}
export interface LevelCandidatesStats {
  recorded: number;
  fillable: number;
  applied: number;
  price_ok: number;
  would_pass: number;
  no_resistance: number;
  no_support: number;
  errors: number;
}

// ma-high-position §6 — 서버 오류 문구 (high_position_check.BARS_SHORT)
export const HIGH_POSITION_BARS_SHORT = '봉 부족';

// ma-extra-confirmation §5 — 확인 요소 이름
export const EXTRA_CONFIRMATION_FACTOR_LABELS: Record<string, string> = {
  flow: '수급',
  leader: '주도 업종',
};

/** ma-correlation-guard §3.4 — 대상 일봉이 없으면 mode·error 만 온다. corr null 은 판정 불가 */
export interface CorrelationRecord {
  mode: string;
  error?: string;
  window?: number;
  threshold?: number;
  max_held?: number;
  pairs?: { symbol: string; corr: number | null; overlap: number; note: string | null }[];
  correlated?: string[];
  would_block?: boolean;
}

/** ma-fundamental-gate §3.4 — 대상 체제가 아니면 applies false, 재무 확인이 없으면 fails null */
export interface FundamentalGateRecord {
  mode: string;
  regime: string;
  applies: boolean;
  fails: string[] | null;
  max_fails: number | null;
  would_block: boolean;
}

/** ma-reentry-guard §3.4 — 조회 실패면 mode·error 만 온다 */
export interface ReentryRecord {
  mode: string;
  error?: string;
  losses?: number;
  last_loss_at?: string | null;
  days_left?: number | null;
  cooldown_days?: number;
  max_losses?: number;
  would_block?: boolean;
  exits?: { exit_at: string; reason: string | null; profit_rate: string | null }[];
}

export interface MacroGateRecord {
  mode: string;
  value: number;
  codes: string[];
  brief_id: number | null;
  score: number;
  effective_score: number;
  min_score: number;
  would_pass: boolean | null;
  actual_pass: boolean | null;
  /** macro-brief-high-scope §4.2 — high 검증 이전 규칙 결과 (기록만, 판정에 쓰지 않음) */
  legacy?: { value: number; codes: string[] };
}

// ── ma-sell-disclosures §3.3 · §4 ─────────────────────────────────────────

export interface DisclosureGateFlag {
  date: string;
  category: string;
  title: string;
  rcept_no: string;
  corrected: boolean;
}

export interface DisclosureGateRecord {
  status: 'ok' | 'empty' | 'failed' | 'off';
  since: string | null;
  count: number;
  truncated: boolean;
  error: string | null;
  critical: DisclosureGateFlag[];
}

export interface BriefSectorPick {
  sector: string;
  rank: number | null;
  change_pct: number | null;
  rel_pct: number | null;
  rel_median_pct: number | null;
}

export interface SectorStrengthRow extends BriefSectorPick {
  board: string;
  code: string;
  status: string;
}

export interface BriefRiskEvent {
  title: string;
  severity: string;
  affected_sectors: string[];
  source_date: string;
  source: string | null;
  // macro-brief-high-scope §4.1 — 검증 이전 브리프에는 없다
  /** LLM 이 낸 원래 심각도 */
  raw_severity?: string | null;
  /** 강등 사유 코드 (MACRO_DOWNGRADE_LABELS) */
  downgrade?: string | null;
  /** 검색 원문 인용 */
  evidence?: string | null;
  /** high 감점 대상 업종 (인용에서 확인) */
  confirmed_sectors?: string[] | null;
}

export interface BriefTheme {
  name: string;
  sectors: string[];
  source_date: string | null;
}

export interface MarketBriefView {
  id: number | null;
  round_id: number;
  trade_date: string;
  provisional: boolean;
  bars: number;
  basis: string;
  mode: string;
  board_change: Record<string, number | null>;
  top: Record<string, BriefSectorPick[]>;
  bottom: Record<string, BriefSectorPick[]>;
  ranked: Record<string, number>;
  risk_events: BriefRiskEvent[];
  themes: BriefTheme[];
  summary: string | null;
  llm_status: string;
  research_status: string;
  dropped: Record<string, number>;
  /** macro-brief-high-scope — high 강등 사유별 건수 */
  downgraded?: Record<string, number>;
  /** 회차 상세에만 있다 */
  strengths?: SectorStrengthRow[];
}

export const MACRO_MODES = ['off', 'shadow', 'live'] as const;
export const MACRO_MODE_LABELS: Record<string, string> = {
  off: '끔',
  shadow: '기록만',
  live: '적용',
};
// ma-journal-recall §5 — 켜는 값이 live 가 아니라 on 이라 표를 따로 둔다
export const RECALL_MODES = ['off', 'shadow', 'on'] as const;
export const RECALL_MODE_LABELS: Record<string, string> = {
  off: '끔',
  shadow: '기록만',
  on: '적용',
};
export const RECALL_MATCH_LABELS: Record<string, string> = {
  same_symbol: '같은 종목',
  same_sector: '같은 섹터',
  same_regime: '같은 체제',
};
export const MACRO_BASES = ['median', 'market'] as const;
export const MACRO_BASIS_LABELS: Record<string, string> = {
  median: '업종 중앙값 대비',
  market: '시장 지수 대비',
};
export const MACRO_BOARD_LABELS: Record<string, string> = { kospi: '코스피', kosdaq: '코스닥' };
export const MACRO_SEVERITY_LABELS: Record<string, string> = {
  high: '높음',
  medium: '중간',
  low: '낮음',
};
/** macro-brief-high-scope §5.1 — high 강등 사유 (서버 DowngradeCode) */
export const MACRO_DOWNGRADE_LABELS: Record<string, string> = {
  TOO_MANY_SECTORS: '업종 범위가 넓음',
  EVIDENCE_MISSING: '근거 인용 없음',
  EVIDENCE_NOT_FOUND: '인용이 검색 원문에 없음',
  SECTOR_NOT_IN_EVIDENCE: '인용에 업종 언급 없음',
};
export const MACRO_CODE_LABELS: Record<string, string> = {
  TOP_STRENGTH: '강도 상위',
  BOTTOM_STRENGTH: '강도 하위',
  RISK_HIGH: '고위험 이벤트',
  PLUS_BLOCKED_TREND_GATE: '추세 게이트로 가점 없음',
  SECTOR_UNKNOWN: '섹터 미확인',
  SECTOR_NOT_RANKED: '업종 순위 없음',
  NO_BRIEF: '브리프 없음',
};
export const BRIEF_STATUS_LABELS: Record<string, string> = {
  OK: '정상',
  NOT_REQUESTED: '역할 미지정',
  SOURCE_UNAVAILABLE: '조회 실패',
  NOT_IN_INPUT: '데이터 부족',
  PROVISIONAL: '미확정',
};

// ── ma-outcome-tracking §4 — 매수 판단 사후 성과 ────────────────────────────

export const OUTCOME_PERIODS = ['30d', '90d', 'all'] as const;
export type OutcomePeriod = (typeof OUTCOME_PERIODS)[number];
// 탭의 기간 버튼(오늘·7일·30일)과 이름이 겹치지 않게 한다
export const OUTCOME_PERIOD_LABELS: Record<OutcomePeriod, string> = {
  '30d': '최근 30일',
  '90d': '최근 90일',
  all: '전체 기간',
};
export const OUTCOME_HORIZONS = [5, 10, 20] as const;
export type OutcomeHorizon = (typeof OUTCOME_HORIZONS)[number];
export const OUTCOME_AXES = ['reason', 'signal', 'rr', 'score', 'regime'] as const;
export type OutcomeAxis = (typeof OUTCOME_AXES)[number];
export const OUTCOME_AXIS_LABELS: Record<OutcomeAxis, string> = {
  reason: '보류 사유',
  signal: '신호',
  rr: '손익비',
  score: '점수',
  regime: '체제',
};
export const OUTCOME_RR_LABELS: Record<string, string> = {
  none: '값 없음',
  lt_1: '1 미만',
  '1_1.5': '1 이상 1.5 미만',
  '1.5_2': '1.5 이상 2 미만',
  '2_3': '2 이상 3 미만',
  gte_3: '3 이상',
};
export const OUTCOME_DECISION_LABELS: Record<string, string> = { enter: '진입', skip: '보류' };
export const OUTCOME_RUN_STATUS_LABELS: Record<string, string> = {
  done: '완료',
  partial: '일부 실패',
  failed: '실패',
  abandoned: '중단',
};
export const OUTCOME_RUN_ERROR_LABELS: Record<string, string> = {
  KIS_NOT_CONFIGURED: 'KIS 서버 또는 실행 사용자가 설정되지 않음',
  INDEX_UNAVAILABLE: '지수 일봉을 받지 못함',
  RUN_TIMEOUT: '시간 상한 초과',
  UNEXPECTED: '알 수 없는 오류',
};
export const OUTCOME_REFETCH_MS = 5_000;
export const OUTCOME_NOTE =
  '판단가 대비 종가 기준입니다. 지수 대비는 판단일 지수 종가로 계산한 근사치입니다. 측정 기간이 겹치는 판단이 많으니 중앙값과 건수를 함께 보십시오.';

// ma-level-fill-outcome §5 — 서버 가격 후보로 채웠을 때의 결과
export const OUTCOME_FILL_TITLE = '서버 후보로 채웠다면';
export const OUTCOME_FILL_GROUP_LABELS = {
  price_ok: '가격 조건 통과',
  price_fail: '가격 조건 미통과',
} as const;
export const OUTCOME_FILL_NOTE =
  '판단이 비운 목표가·손절가를 서버 후보로 채웠다고 볼 때의 결과입니다. 목표가가 판단가에 가까우면 쉽게 닿으니 가격 조건 통과 줄을 함께 보십시오. 나중에 계산한 건의 가격 조건은 계산 시점 설정 기준입니다.';

export interface OutcomeGroup {
  key: string;
  /** 같은 종목·같은 기준일을 1건으로 묶은 수 */
  n: number;
  raw_n: number;
  avg: number | null;
  median: number | null;
  up_rate: number | null;
  excess_n: number;
  excess_avg: number | null;
  excess_median: number | null;
  sample_short: boolean;
  /** 보류 사유 표에만 있다 — 그 사유 하나로 막힌 건수 */
  only_n?: number;
}

export interface OutcomeFillReach {
  target: number;
  stop: number;
  both: number;
  none: number;
  /** 채운 가격은 유효하고 아직 판정 전 */
  waiting: number;
  /** 채워도 한쪽이 비거나 목표가 > 판단가 > 손절가가 아님 */
  invalid: number;
}

export interface OutcomeLevelFill {
  /** 서버가 한쪽이라도 채웠을 판단 수 (제외 판단은 빼고 센다) */
  n: number;
  /** 그중 판단 당시 기록이 아니라 나중에 저장된 일봉으로 계산한 수 */
  backfilled: number;
  reach: OutcomeFillReach;
  reach_price_ok: OutcomeFillReach;
  price_ok: OutcomeGroup;
  price_fail: OutcomeGroup;
}

export interface OutcomeDevice {
  id: string;
  mode: string;
  blocked: OutcomeGroup;
  clear: OutcomeGroup;
}

export interface OutcomeExtreme {
  decision_id: number;
  symbol: string;
  name: string | null;
  base_date: string | null;
  horizon: number;
  return_pct: number | null;
  excess_pct: number | null;
  reasons: string[];
}

export interface OutcomeRun {
  running: boolean;
  last: {
    status: string;
    trigger: string;
    last_day: string | null;
    targets: number;
    saved: number;
    failed: number;
    error: string | null;
    finished_at: string | null;
  } | null;
  /** 저장된 결과가 반영한 가장 최근 거래일 — 마지막 실행의 성패와 무관하다 */
  as_of: string | null;
}

export interface OutcomeStats {
  period: OutcomePeriod;
  since: string | null;
  horizon: number;
  filters: { regime: string | null; include_provisional: boolean };
  sample_min: number;
  coverage: {
    decisions: number;
    no_price: number;
    deduped: number;
    measured: number;
    waiting: number;
    halted: number;
    excluded: number;
  };
  overall: OutcomeGroup;
  by_decision: OutcomeGroup[];
  by_reason: OutcomeGroup[];
  by_signal: OutcomeGroup[];
  by_rr: OutcomeGroup[];
  by_score: OutcomeGroup[];
  by_regime: OutcomeGroup[];
  devices: OutcomeDevice[];
  reach: {
    target: number;
    stop: number;
    both: number;
    none: number;
    waiting: number;
    no_levels: number;
  };
  level_fill: OutcomeLevelFill;
  missed: OutcomeExtreme[];
  avoided: OutcomeExtreme[];
  run: OutcomeRun;
}

export interface OutcomeStatsParams {
  period: OutcomePeriod;
  horizon: OutcomeHorizon;
  regime?: string;
}

export interface OutcomeRunNowResponse {
  run_id: number;
}

export interface DecisionOutcome {
  status: 'tracking' | 'done' | 'excluded';
  /** 값이 확정된 가장 긴 기간 (없으면 null) */
  horizon: number | null;
  return_pct: number | null;
  excess_pct: number | null;
  high_pct: number | null;
  low_pct: number | null;
  reach: 'target' | 'stop' | 'both' | 'none' | null;
  base_date: string;
  adjusted: boolean;
  halted: boolean;
}
