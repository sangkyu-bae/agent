// stock-analysis-agents §9 — 시장 분석 화면 표시용 순수 함수.
import { ApiError } from '@/services/api/ApiError';
import {
  EXTRA_CONFIRMATION_FACTOR_LABELS,
  F3_BASIS_LABELS,
  HIGH_POSITION_BARS_SHORT,
  FUNDAMENTAL_RESULT_LABELS,
  MACRO_CODE_LABELS,
  MACRO_MODE_LABELS,
  MOMENTUM_SIGNAL_LABELS,
  RECALL_MATCH_LABELS,
  RECALL_MODE_LABELS,
  REGIME_LABELS,
  SKIP_REASON_LABELS,
  type LevelCandidate,
  type LevelCandidatesRecord,
  type MarketAnalysisSettings,
  type MarketDecision,
  type MarketAnalysisSettingsUpdate,
  type OutcomeGroup,
  type ServerCheckItem,
} from '@/types/marketAnalysis';

const CODE = /^([A-Z][A-Z_]+)(?:\((.*)\))?(?::\s*(.*))?$/;
// ma-judgement-criteria §5.3 — 판단 사유 앞의 미진입 코드 여러 개: `CODE_A,CODE_B: 사유`
const CODE_LIST = /^([A-Z][A-Z_]+(?:,[A-Z][A-Z_]+)+)(?::\s*(.*))?$/;

const translateCode = (raw: string): string => {
  const m = CODE.exec(raw.trim());
  if (!m) return raw.trim();
  const label = SKIP_REASON_LABELS[m[1]];
  if (!label) return raw.trim();
  const extra = m[2] ?? m[3];
  return extra ? `${label} (${extra})` : label;
};

/**
 * 보류·게이트 사유를 한글로 — 서버 형식은 `판단 사유 · GATE: 코드(값), 코드` 또는 코드 하나
 * (Design §7.3). 판단 에이전트가 쓴 사유 문장은 그대로 둔다.
 */
export const translateSkipReason = (reason: string | null | undefined): string[] => {
  if (!reason) return [];
  const out: string[] = [];
  for (const part of reason.split(' · ')) {
    const text = part.trim();
    if (!text) continue;
    if (text.startsWith('GATE:')) {
      text
        .slice(5)
        .split(/,\s*(?=[A-Z])/)
        .forEach((code) => code.trim() && out.push(translateCode(code)));
    } else {
      const list = CODE_LIST.exec(text);
      if (list) {
        list[1].split(',').forEach((code) => out.push(translateCode(code)));
        if (list[2]) out.push(list[2]);
      } else {
        out.push(translateCode(text));
      }
    }
  }
  // 모델 코드 목록과 서버 GATE 에 같은 코드(TREND_GATE 등)가 함께 오면 같은 줄이 두 번 생긴다.
  // 화면에 한 번만 보이고 목록 key 도 겹치지 않도록 처음 나온 줄만 남긴다.
  return [...new Set(out)];
};

const KRW = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 });

export const formatPrice = (value: number | null | undefined): string =>
  value === null || value === undefined ? '-' : KRW.format(value);

/** 수익률은 부호와 % 를 붙인다 — 색만으로 의미를 전하지 않는다 */
export const formatRate = (value: number | null | undefined, digits = 2): string => {
  if (value === null || value === undefined) return '-';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}%`;
};

export const rateTone = (value: number | null | undefined): string => {
  if (value === null || value === undefined || value === 0) return 'text-fg-secondary';
  return value > 0 ? 'text-danger' : 'text-info';
};

export const formatUsd = (value: number | null | undefined): string =>
  value === null || value === undefined ? '-' : `$${value.toFixed(value < 1 ? 4 : 2)}`;

/** 서버 시각(UTC +00:00)을 서울 시각 문자열로 */
export const formatKst = (iso: string | null | undefined): string => {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '-';
  return d.toLocaleString('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
};

export const formatKstTime = (iso: string | null | undefined): string => {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '-';
  return d.toLocaleTimeString('ko-KR', {
    timeZone: 'Asia/Seoul',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
};

/** 지금 수동 실행하면 서버가 정할 회차 종류 — 서울 15:30 이후 장 마감, 그 전 장중
 * (백엔드 RoundSchedulePolicy.kind_for 와 같은 규칙). 확인창 문구에만 쓴다. */
export const roundKindAt = (now: Date): 'intraday' | 'close' => {
  const hhmm = now.toLocaleTimeString('en-GB', {
    timeZone: 'Asia/Seoul',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  return hhmm >= '15:30' ? 'close' : 'intraday';
};

const ERROR_MESSAGES: Record<string, string> = {
  MA_FORBIDDEN: '시장 분석 권한이 없습니다.',
  MA_NOT_FOUND: '대상을 찾을 수 없습니다.',
  MA_ROUND_RUNNING: '실행 중인 회차가 있습니다. 끝난 뒤 다시 시도하세요.',
  MA_OUTCOME_RUNNING: '성과 갱신이 이미 실행 중입니다.',
  MA_INVALID_SETTING: '설정 값을 확인하세요.',
  MA_ROLE_AGENT_INVALID: '에이전트가 없거나 삭제되었습니다.',
  MA_UNAVAILABLE: '시장 분석 실행기를 준비하지 못했습니다. 서버 로그를 확인하세요.',
};

export const marketAnalysisErrorMessage = (err: unknown, fallback: string): string => {
  if (err instanceof ApiError) {
    return (err.code && ERROR_MESSAGES[err.code]) || err.message || fallback;
  }
  return fallback;
};

/** 422 MA_INVALID_SETTING 의 필드별 사유 */
export const settingFieldErrors = (err: unknown): Record<string, string> => {
  if (err instanceof ApiError && err.detail && typeof err.detail === 'object') {
    const errors = (err.detail as { errors?: unknown }).errors;
    if (errors && typeof errors === 'object') return errors as Record<string, string>;
  }
  return {};
};

/** 관심종목 기간 필터 — created_at(UTC) 이 서울 기준 기간 안인지 */
export const withinPeriod = (
  iso: string | null,
  period: 'today' | '7d' | '30d',
  now: Date = new Date(),
): boolean => {
  if (!iso) return false;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return false;
  if (period === 'today') {
    const day = (d: Date) => d.toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' });
    return day(at) === day(now);
  }
  const days = period === '7d' ? 7 : 30;
  return now.getTime() - at.getTime() <= days * 24 * 60 * 60 * 1000;
};

/** 표의 행 전체를 버튼처럼 — 키보드로도 열 수 있게 */
export const rowProps = (onOpen: () => void, label: string) => ({
  role: 'button' as const,
  tabIndex: 0,
  'aria-label': label,
  onClick: onOpen,
  onKeyDown: (e: { key: string; preventDefault: () => void }) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onOpen();
    }
  },
  className: 'cursor-pointer hover:bg-surface-muted',
});

/** 설정 저장 본문 — 스위치(enabled)는 빼고 보낸다. 스위치는 PUT /settings/enabled 만 (G9). */
export const withoutSwitch = (settings: MarketAnalysisSettings): MarketAnalysisSettingsUpdate => {
  const body: Partial<MarketAnalysisSettings> = { ...settings };
  delete body.enabled;
  return body as MarketAnalysisSettingsUpdate;
};

const DIRECTION_ARROWS: Record<string, string> = { up: '↑', down: '↓' };

/** 신호 한 건의 값 — scan_signals 가 준 값을 그대로("키 값"), 숫자는 천 단위 구분 (G3). */
export const formatSignalValues = (values: Record<string, unknown> | undefined): string =>
  Object.entries(values ?? {})
    .map(([key, value]) => `${key} ${typeof value === 'number' ? value.toLocaleString('ko-KR') : String(value)}`)
    .join(', ');

export const signalArrow = (direction: string | undefined): string =>
  (direction && DIRECTION_ARROWS[direction]) || '';

/**
 * ma-judgement-criteria Check I-2 — 판단의 서버 재검증 기록을 사람이 읽을 문장으로.
 * 신호 수 불일치 · 추세 게이트 점수 상한 · 이전 지침 에이전트(v2 필드 없음) 권고.
 */
export const decisionGateNotes = (d: Pick<MarketDecision, 'kind' | 'gate'>): string[] => {
  const gate = d.gate;
  if (!gate) return [];
  const notes: string[] = [];
  const m = gate.momentum;
  if (m?.mismatch) {
    notes.push(`신호 수 불일치 — 모델 ${m.model ?? '-'}개 · 서버 판정 ${m.code ?? '-'}개 (서버 값 적용)`);
  }
  if (gate.score?.capped) {
    notes.push(`추세 게이트로 점수 상한 적용 (${gate.score.model} → ${gate.score.applied}점)`);
  }
  if (d.kind === 'buy' && m && m.model === null && !gate.fundamental_check) {
    notes.push('이 판단 에이전트는 이전 지침입니다. 설정 › 역할별 에이전트에서 기본 지침으로 바꾸기를 권장합니다.');
  }
  return notes;
};

/** 매수 판단의 재무 확인 항목 — F1~F4 순서로 */
export const decisionChecks = (gate: MarketDecision['gate']) =>
  Object.entries(gate?.fundamental_check ?? {}).sort(([a], [b]) => a.localeCompare(b));

/** 서버가 다시 계산한 수치 — 판정 신호 · 손절폭 · 손익비 */
export const decisionServerFacts = (gate: MarketDecision['gate']): string[] => {
  if (!gate) return [];
  const out: string[] = [];
  const signals = gate.momentum?.signals;
  if (signals) {
    const names = signals.map((s) => MOMENTUM_SIGNAL_LABELS[s] ?? s);
    out.push(`서버 판정 신호: ${names.length ? names.join(', ') : '없음'}`);
  }
  if (gate.stop_pct) out.push(`손절폭 ${gate.stop_pct}%`);
  if (gate.rr) out.push(`손익비 ${gate.rr}`);
  return out;
};

const signed = (v: number) => (v > 0 ? `+${v}` : String(v));

/** macro-sector-brief §3.5 — 시장 브리프 보정 한 줄. 기록이 없으면 null */
export const decisionMacroNote = (gate: MarketDecision['gate']): string | null => {
  const m = gate?.macro;
  if (!m) return null;
  const value = signed(m.value);
  const codes = m.codes.map((c) => MACRO_CODE_LABELS[c] ?? c).join(', ');
  const head = `시장 브리프 보정 ${value}${codes ? ` (${codes})` : ''}`;
  const score = `점수 ${m.score} → ${m.effective_score} (최소 ${m.min_score})`;
  const mode = MACRO_MODE_LABELS[m.mode] ?? m.mode;
  const pass = (p: boolean) => (p ? '통과' : '보류');
  const result =
    m.would_pass === null || m.actual_pass === null
      ? '시세 없음'
      : `적용했다면 ${pass(m.would_pass)} · 실제 ${pass(m.actual_pass)}`;
  // macro-brief-high-scope §5.2 — 기존 규칙 결과가 다를 때만
  const legacy =
    m.legacy && m.legacy.value !== m.value ? ` (이전 규칙이면 ${signed(m.legacy.value)})` : '';
  return `${head} · ${score} · ${mode} — ${result}${legacy}`;
};

/** ma-industry-f2 §5 — 재무 건전성(F2) 서버 판정 한 줄 (기록 없으면 null) */
export const decisionF2Note = (gate: MarketDecision['gate']): string | null => {
  const s = gate?.fundamental_server;
  if (!s) return null;
  const mode = MACRO_MODE_LABELS[s.mode] ?? s.mode;
  if (s.f2 === null) return `서버 F2 — ${s.reason} · ${mode}`;
  const result = FUNDAMENTAL_RESULT_LABELS[s.f2] ?? s.f2;
  const basis = s.financial || !s.basis ? '' : ` · ${s.basis}`;
  const llm = s.llm_f2
    ? ` · LLM ${FUNDAMENTAL_RESULT_LABELS[s.llm_f2] ?? s.llm_f2}${s.mismatch ? ' (불일치)' : ''}`
    : '';
  return `서버 F2 ${result} — ${s.reason}${basis} · ${mode}${llm}`;
};

/** ma-server-f1-f3 §5 — F1·F3 서버 판정 한 줄 (기록 없으면 null) */
export const decisionF13Note = (gate: MarketDecision['gate']): string | null => {
  const r = gate?.fundamental_f13;
  if (!r) return null;
  const mode = MACRO_MODE_LABELS[r.mode] ?? r.mode;
  if (r.error) return `서버 F1·F3 — 판정 오류(${r.error}) · ${mode}`;
  if (!r.f1 || !r.f3) return `서버 F1·F3 — ${r.reason ?? '판정 없음'} · ${mode}`;
  const part = (key: string, c: ServerCheckItem) => {
    const label = FUNDAMENTAL_RESULT_LABELS[c.result] ?? c.result;
    const basis = c.basis ? `(${F3_BASIS_LABELS[c.basis] ?? c.basis})` : '';
    return `${key} ${label}${basis} — ${c.reason}`;
  };
  const differ = [r.f1.mismatch && 'F1', r.f3.mismatch && 'F3'].filter(Boolean);
  const llm = differ.length ? ` · LLM 과 다름: ${differ.join('·')}` : '';
  return `서버 ${part('F1', r.f1)} · ${part('F3', r.f3)} · ${mode}${llm}`;
};

/** ma-journal-recall §5 — 비슷한 과거 거래 한 줄 (기록 없으면 null). 사례마다 첫 매칭으로 센다 */
export const decisionJournalRecallNote = (gate: MarketDecision['gate']): string | null => {
  const r = gate?.journal_recall;
  if (!r) return null;
  const mode = RECALL_MODE_LABELS[r.mode] ?? r.mode;
  if (r.error) return `과거 거래 — ${r.error} · ${mode}`;
  const picked = r.picked ?? [];
  if (!picked.length) return `과거 거래 — 비슷한 사례 없음 (후보 ${r.candidates ?? 0}) · ${mode}`;
  const counts = new Map<string, number>();
  for (const p of picked) {
    const key = p.match[0] ?? '';
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const reasons = [...counts].map(([k, n]) => `${RECALL_MATCH_LABELS[k] ?? k} ${n}`).join('·');
  return `과거 거래 — ${picked.length}건 (${reasons}) · ${mode}`;
};

/** ma-fundamental-gate §5 — 약세장 재무 게이트 한 줄 (기록 없음·대상 체제 아님이면 null) */
export const decisionFundamentalGateNote = (gate: MarketDecision['gate']): string | null => {
  const g = gate?.fundamental_gate;
  if (!g || !g.applies) return null;
  const mode = MACRO_MODE_LABELS[g.mode] ?? g.mode;
  if (g.fails === null) return `약세장 재무 게이트 — 재무 확인 없음 · ${mode}`;
  const fails = g.fails.length ? `미달 ${g.fails.join('·')}` : '미달 없음';
  const regime = REGIME_LABELS[g.regime] ?? g.regime;
  const verdict = g.would_block ? ' · 막힘 대상' : '';
  return `약세장 재무 게이트 — ${fails} (허용 ${g.max_fails}) · ${regime} · ${mode}${verdict}`;
};

/** ma-correlation-guard §5 — 가격 동반 등락 한 줄 (기록 없음·보유 없음이면 null) */
export const decisionCorrelationNote = (gate: MarketDecision['gate']): string | null => {
  const c = gate?.correlation;
  if (!c) return null;
  const mode = MACRO_MODE_LABELS[c.mode] ?? c.mode;
  if (c.error) return `가격 동반 — ${c.error} · ${mode}`;
  const pairs = c.pairs ?? [];
  if (!pairs.length) return null;
  const corrOf = (s: string) => pairs.find((p) => p.symbol === s)?.corr?.toFixed(2) ?? '-';
  const correlated = c.correlated ?? [];
  if (correlated.length) {
    const names = correlated.map((s) => `${s} ${corrOf(s)}`).join(', ');
    const verdict = c.would_block ? ' · 막힘 대상' : '';
    return `가격 동반 — ${names} (문턱 ${c.threshold}, 한도 ${c.max_held}) · ${mode}${verdict}`;
  }
  const top = pairs.find((p) => p.corr !== null);
  const head = top ? `최고 ${top.corr!.toFixed(2)} ${top.symbol}` : `판정 불가 ${pairs.length}종목`;
  return `가격 동반 — ${head} (문턱 ${c.threshold}) · ${mode}`;
};

/** ma-distribution-days §5 — 시장 분산일 한 줄 (기록 없으면 null) */
export const decisionDistributionNote = (gate: MarketDecision['gate']): string | null => {
  const d = gate?.distribution;
  if (!d) return null;
  const mode = MACRO_MODE_LABELS[d.mode] ?? d.mode;
  if (d.error) return `분산일 — ${d.index} ${d.error} · ${mode}`;
  const verdict = d.would_block ? ' · 막힘 대상' : '';
  return `분산일 — ${d.index} ${d.count}/${d.window} (기준 ${d.threshold}) · ${mode}${verdict}`;
};

/** ma-extra-confirmation §5 — 약세 추가 확인 한 줄 (기록 없으면 null) */
export const decisionExtraConfirmationNote = (gate: MarketDecision['gate']): string | null => {
  const x = gate?.extra_confirmation;
  if (!x) return null;
  const mode = MACRO_MODE_LABELS[x.mode] ?? x.mode;
  if (x.error) return `약세 추가 확인 — ${x.error} · ${mode}`;
  const names = (list: string[] | undefined) =>
    list?.length ? list.map((f) => EXTRA_CONFIRMATION_FACTOR_LABELS[f] ?? f).join('·') : '없음';
  const regime = REGIME_LABELS[x.regime] ?? x.regime;
  const parts = [`충족 ${names(x.met)}`];
  if (x.missed?.length) parts.push(`미충족 ${names(x.missed)}`);
  if (x.unknown?.length) parts.push(`모름 ${names(x.unknown)}`);
  const verdict = x.would_block ? ' · 막힘 대상' : '';
  return `약세 추가 확인 — ${regime} ${x.required}개 필요 · ${parts.join(' · ')} · ${mode}${verdict}`;
};

const wonText = (value: string): string => `${Number(value).toLocaleString('ko-KR')}원`;
const signedPct = (value: string): string => {
  const n = Number(value);
  return `${n > 0 ? '+' : ''}${n.toFixed(1)}%`;
};

const candidateList = (items: LevelCandidate[] | undefined): string =>
  items?.length
    ? items
        .map((c) => `${wonText(c.price)}(${c.date.slice(5)}, ${signedPct(c.pct)})`)
        .join(' · ')
    : '없음';

const fillSentence = (x: LevelCandidatesRecord): string | null => {
  if (!x.fill) return null;
  const sides = [
    x.fill.target ? `목표가를 ${wonText(x.fill.target)}` : null,
    x.fill.stop ? `손절가를 ${wonText(x.fill.stop)}` : null,
  ].filter(Boolean);
  const head = `${sides.join(', ')}${x.applied ? '으로 채워 판정함' : '으로 채우면'}`;
  const reasons = x.reasons?.length
    ? x.reasons.map((c) => SKIP_REASON_LABELS[c] ?? c).join('·')
    : null;
  // 손익비가 없을 때: 사유가 있으면 그 사유(예: 가격 위치 오류), 없으면 한쪽이 아직 빈 것
  if (x.rr === null || x.rr === undefined)
    return reasons ? `${head} → ${reasons}` : `${head} — 다른 쪽 가격이 없어 손익비를 계산하지 못함`;
  const verdict = reasons ?? '가격 조건 통과';
  return `${head} 손익비 ${Number(x.rr).toFixed(2)} · 손절폭 ${Number(x.stop_pct).toFixed(1)}% → ${verdict}`;
};

/** ma-high-position §5.4 — 고점 대비 위치 한 줄 (기록 없으면 null) */
export const decisionHighPositionNote = (gate: MarketDecision['gate']): string | null => {
  const h = gate?.high_position;
  if (!h) return null;
  const mode = MACRO_MODE_LABELS[h.mode] ?? h.mode;
  // 봉 수는 '봉 부족'일 때만 뜻이 있다 — 다른 오류에 붙이면 원인으로 읽힌다
  if (h.error) {
    const bars = h.error === HIGH_POSITION_BARS_SHORT && h.bars ? `(${h.bars}봉)` : '';
    return `고점 대비 위치 — ${h.error}${bars} · ${mode}`;
  }
  const regime = REGIME_LABELS[h.regime] ?? h.regime;
  const basis = `기준 ${h.threshold}%, ${h.bars}봉 고점 ${wonText(h.high ?? '')}`;
  const verdict = h.would_block ? ' · 막힘 대상' : '';
  return `고점 대비 위치 — ${regime} ${h.pct?.toFixed(2)}% (${basis}) · ${mode}${verdict}`;
};

/** ma-missing-price-levels §5.4 — 서버 가격 후보 (기록이 없으면 빈 배열) */
export const decisionLevelCandidatesNotes = (gate: MarketDecision['gate']): string[] => {
  const x = gate?.level_candidates;
  if (!x) return [];
  const mode = MACRO_MODE_LABELS[x.mode] ?? x.mode;
  if (x.error) return [`서버 가격 후보 (${mode}) — 후보 계산 실패`];
  const lines = [
    `서버 가격 후보 (${mode}) — 저항 ${candidateList(x.resistances)} / 지지 ${candidateList(x.supports)}`,
  ];
  const fill = fillSentence(x);
  if (fill) lines.push(fill);
  for (const code of x.no_candidate ?? []) lines.push(`${SKIP_REASON_LABELS[code] ?? code}`);
  return lines;
};

/** ma-reentry-guard §5 — 판단 임계값의 냉각 일수 (없으면 기본 14) */
export const reentryDays = (params: Record<string, unknown> | null | undefined): number => {
  const days = Number(params?.reentry_cooldown_days);
  return Number.isFinite(days) && days > 0 ? days : 14;
};

/** 서버의 naive UTC ISO(오프셋 없음)도 UTC 로 읽어 서울 날짜 YYYY-MM-DD 로 (Analysis G-1) */
export const kstDay = (iso: string): string => {
  const utc = /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`;
  const d = new Date(utc);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' });
};

/** ma-reentry-guard §5 — 재진입 냉각 한 줄 (기록 없으면 null) */
export const decisionReentryNote = (gate: MarketDecision['gate']): string | null => {
  const r = gate?.reentry;
  if (!r) return null;
  const mode = MACRO_MODE_LABELS[r.mode] ?? r.mode;
  if (r.error) return `재진입 냉각 — ${r.error} · ${mode}`;
  if (!r.losses) return `재진입 냉각 — 기간 안 손실 청산 없음 · ${mode}`;
  const last = r.last_loss_at ? ` (마지막 ${kstDay(r.last_loss_at)})` : '';
  const left = r.would_block ? ` · ${r.days_left}일 남음` : '';
  const verdict = r.would_block ? '막힘 대상' : '기준 미만';
  return `재진입 냉각 — 손실 청산 ${r.losses}회${last}${left} · ${mode} · ${verdict}`;
};

/** 브리프 상대 강도 %p — 부호 포함 (예: +15.30%p) */
export const formatPctPoint = (value: number | null | undefined): string =>
  value === null || value === undefined ? '-' : `${value > 0 ? '+' : ''}${value.toFixed(2)}%p`;

/** 판단 후 성과 그룹 한 줄 — "전체 85건 · 중앙값 … · 평균 … · 상승 … · 지수 대비 …" */
export const outcomeGroupLine = (label: string, g: OutcomeGroup): string => {
  const up = g.up_rate === null ? '-' : `${g.up_rate.toFixed(1)}%`;
  return `${label} ${g.n}건 · 중앙값 ${formatRate(g.median)} · 평균 ${formatRate(g.avg)} · 상승 ${up} · 지수 대비 ${formatPctPoint(g.excess_median)}`;
};

/** 보여 줄 판단 근거가 하나라도 있는가 — 관심종목이 '판단 근거 보기'를 그릴지 정한다 */
export const hasDecisionEvidence = (
  d: Pick<MarketDecision, 'rationale' | 'gate'>,
  showRationale = true,
): boolean =>
  (showRationale && !!d.rationale?.trim()) ||
  decisionChecks(d.gate).length > 0 ||
  decisionServerFacts(d.gate).length > 0 ||
  decisionMacroNote(d.gate) !== null ||
  decisionF2Note(d.gate) !== null ||
  decisionF13Note(d.gate) !== null ||
  decisionReentryNote(d.gate) !== null ||
  decisionFundamentalGateNote(d.gate) !== null ||
  decisionJournalRecallNote(d.gate) !== null ||
  decisionCorrelationNote(d.gate) !== null ||
  decisionDistributionNote(d.gate) !== null ||
  decisionExtraConfirmationNote(d.gate) !== null ||
  decisionHighPositionNote(d.gate) !== null ||
  decisionLevelCandidatesNotes(d.gate).length > 0;

// ── ma-outcome-tracking §5.4 — 관심종목 표의 손익비 · 판단 후 ────────────────

/** 게이트가 남긴 손익비(문자열) — 소수 2자리, 없으면 '-' */
export const formatRr = (rr: string | number | null | undefined): string => {
  const n = rr === null || rr === undefined || rr === '' ? NaN : Number(rr);
  return Number.isFinite(n) ? n.toFixed(2) : '-';
};

/** 판단 후 결과 한 칸 — `-3.2% (10거래일)` / 대기 / 거래정지 / '-'(판단가 없음·제외) */
export const formatDecisionOutcome = (
  d: Pick<MarketDecision, 'price_at_decision' | 'outcome'>,
): string => {
  if (d.price_at_decision === null || d.price_at_decision === undefined) return '-';
  const o = d.outcome;
  if (!o) return '대기';
  if (o.status === 'excluded') return '-';
  if (o.horizon !== null) return `${formatRate(o.return_pct, 1)} (${o.horizon}거래일)`;
  return o.halted ? '거래정지' : '대기';
};
