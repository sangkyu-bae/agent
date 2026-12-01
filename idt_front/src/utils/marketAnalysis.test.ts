import { describe, expect, it } from 'vitest';
import { ApiError } from '@/services/api/ApiError';
import type { MarketAnalysisSettings } from '@/types/marketAnalysis';
import {
  formatRate,
  marketAnalysisErrorMessage,
  roundKindAt,
  settingFieldErrors,
  translateSkipReason,
  decisionGateNotes,
  withinPeriod,
  withoutSwitch,
  formatSignalValues,
  signalArrow,
  decisionMacroNote,
  formatPctPoint,
  hasDecisionEvidence,
} from './marketAnalysis';

describe('translateSkipReason', () => {
  it('ma-judgement-criteria — 앞의 미진입 코드 여러 개와 새 게이트 사유를 푼다', () => {
    expect(
      translateSkipReason(
        'MOMENTUM_LOW,TREND_GATE: 신호 부족 · GATE: MOMENTUM_BELOW_MIN(1<2, bear), TREND_GATE, SECTOR_LIMIT(전기·전자 3>=3)',
      ),
    ).toEqual([
      '모멘텀 신호 부족',
      '추세 게이트(60일선 아래 하락 추세)',
      '신호 부족',
      '모멘텀 신호가 체제별 최소보다 적음 (1<2, bear)',
      '같은 섹터 보유 한도 (전기·전자 3>=3)',
    ]);
  });

  it('모델 코드와 서버 게이트에 같은 코드가 있으면 한 번만 보인다 (React key 중복 방지)', () => {
    const lines = translateSkipReason(
      'SCORE_LOW,TREND_GATE: 사유 · GATE: DECISION_SKIP, SCORE_BELOW_MIN(4<8, strong_bear), TREND_GATE',
    );
    expect(lines).toEqual([
      '점수 낮음',
      '추세 게이트(60일선 아래 하락 추세)',
      '사유',
      '판단 에이전트가 보류',
      '점수가 체제별 최소 점수보다 낮음 (4<8, strong_bear)',
    ]);
    expect(new Set(lines).size).toBe(lines.length);
  });

  it('판단 사유는 그대로, 게이트 코드는 한글로 푼다', () => {
    expect(
      translateSkipReason('거래량 부족 · GATE: DECISION_SKIP, RR_BELOW_MIN(1.60<2.00), NO_SLOT'),
    ).toEqual([
      '거래량 부족',
      '판단 에이전트가 보류',
      '손익비 부족 (1.60<2.00)',
      '남은 슬롯 없음',
    ]);
  });

  it('점수 사유의 괄호 값(쉼표 포함)을 유지한다', () => {
    expect(translateSkipReason('GATE: SCORE_BELOW_MIN(6<7, bear)')).toEqual([
      '점수가 체제별 최소 점수보다 낮음 (6<7, bear)',
    ]);
  });

  it('단일 코드·콜론 꼬리·모르는 코드', () => {
    expect(translateSkipReason('PARSE_FAILED')).toEqual(['판단 결과를 읽지 못함']);
    expect(translateSkipReason('JUDGE_FAILED: RUN_FAILED: x')).toEqual([
      '판단 에이전트 실행 실패 (RUN_FAILED: x)',
    ]);
    expect(translateSkipReason('NEW_CODE')).toEqual(['NEW_CODE']);
    expect(translateSkipReason(null)).toEqual([]);
  });
});

describe('formatters', () => {
  it('수익률에 부호를 붙인다', () => {
    expect(formatRate(5.5)).toBe('+5.50%');
    expect(formatRate(-2)).toBe('-2.00%');
    expect(formatRate(null)).toBe('-');
  });

  it('기간 필터는 서울 날짜 기준', () => {
    const now = new Date('2026-11-26T06:00:00+00:00'); // 서울 15:00
    expect(withinPeriod('2026-11-25T16:00:00+00:00', 'today', now)).toBe(true); // 서울 26일 01:00
    expect(withinPeriod('2026-11-25T14:00:00+00:00', 'today', now)).toBe(false); // 서울 25일 23:00
    expect(withinPeriod('2026-11-20T06:00:00+00:00', '7d', now)).toBe(true);
    expect(withinPeriod('2026-10-20T06:00:00+00:00', '30d', now)).toBe(false);
  });
});

describe('errors', () => {
  it('코드별 문구와 필드 사유', () => {
    const err = new ApiError('설정 값을 확인하세요.', 422, 'MA_INVALID_SETTING', {
      code: 'MA_INVALID_SETTING',
      errors: { max_per_round: '1~200 사이여야 합니다' },
    });
    expect(marketAnalysisErrorMessage(err, 'x')).toBe('설정 값을 확인하세요.');
    expect(settingFieldErrors(err)).toEqual({ max_per_round: '1~200 사이여야 합니다' });
    expect(marketAnalysisErrorMessage(new Error('?'), '기본')).toBe('기본');
  });
});

describe('withoutSwitch', () => {
  it('설정 저장 본문에서 자동 분석 스위치를 뺀다 (스위치는 별도 API, G9)', () => {
    const body = withoutSwitch({ enabled: true, max_per_round: 3 } as unknown as MarketAnalysisSettings);
    expect(body).toEqual({ max_per_round: 3 });
    expect(body).not.toHaveProperty('enabled');
  });
});

describe('formatSignalValues', () => {
  it('키·값을 그대로, 숫자는 천 단위 구분', () => {
    expect(formatSignalValues({ ratio: 2.5, avg_volume: 120000 })).toBe('ratio 2.5, avg_volume 120,000');
    expect(formatSignalValues({ cross: 'golden' })).toBe('cross golden');
    expect(formatSignalValues(undefined)).toBe('');
    expect(signalArrow('down')).toBe('↓');
    expect(signalArrow(undefined)).toBe('');
  });
});

describe('roundKindAt — 서울 15:30 기준 (자동 회차와 같은 규칙)', () => {
  it.each([
    ['2026-11-27T02:38:00Z', 'intraday'], // 서울 11:38
    ['2026-11-27T06:29:00Z', 'intraday'], // 15:29
    ['2026-11-27T06:30:00Z', 'close'], // 15:30
    ['2026-11-27T09:15:00Z', 'close'], // 18:15
    ['2026-11-26T15:30:00Z', 'intraday'], // 다음 날 00:30
  ])('%s → %s', (iso, kind) => {
    expect(roundKindAt(new Date(iso))).toBe(kind);
  });
});


describe('decisionGateNotes (Check I-2)', () => {
  const base = { kind: 'buy' as const, gate: null };

  it('서버·모델 신호 수 불일치와 점수 상한을 알린다', () => {
    expect(
      decisionGateNotes({
        ...base,
        gate: {
          momentum: { code: 1, model: 3, mismatch: true, signals: ['SMART_MONEY'] },
          score: { model: 8, applied: 4, capped: true },
          fundamental_check: { F1: { result: 'pass', note: '' } },
        },
      }),
    ).toEqual([
      '신호 수 불일치 — 모델 3개 · 서버 판정 1개 (서버 값 적용)',
      '추세 게이트로 점수 상한 적용 (8 → 4점)',
    ]);
  });

  it('v2 필드가 없는 매수 판단은 기본 지침으로 바꾸기를 권한다', () => {
    const notes = decisionGateNotes({
      ...base,
      gate: { momentum: { code: 2, model: null, mismatch: false, signals: [] }, fundamental_check: null },
    });
    expect(notes).toEqual([
      '이 판단 에이전트는 이전 지침입니다. 설정 › 역할별 에이전트에서 기본 지침으로 바꾸기를 권장합니다.',
    ]);
  });

  it('이전 서버의 판단(momentum 키 없음)·매도 판단·문제없는 판단은 알릴 것이 없다', () => {
    expect(decisionGateNotes({ ...base, gate: { passed: true } })).toEqual([]);
    expect(decisionGateNotes({ kind: 'sell', gate: { momentum: { code: 0, model: null, mismatch: false, signals: [] } } })).toEqual([]);
    expect(
      decisionGateNotes({
        ...base,
        gate: {
          momentum: { code: 2, model: 2, mismatch: false, signals: [] },
          score: { model: 6, applied: 6, capped: false },
          fundamental_check: {},
        },
      }),
    ).toEqual([]);
  });
});

// ── macro-sector-brief §3.5 ─────────────────────────────────────────────────
describe('decisionMacroNote · formatPctPoint', () => {
  const macro = {
    mode: 'live',
    value: 1,
    codes: ['TOP_STRENGTH'],
    brief_id: 1,
    score: 6,
    effective_score: 7,
    min_score: 7,
    would_pass: true,
    actual_pass: true,
  };

  it('기록이 없으면 null, 시세가 없으면 통과 여부 대신 시세 없음', () => {
    expect(decisionMacroNote(null)).toBeNull();
    expect(decisionMacroNote({})).toBeNull();
    expect(decisionMacroNote({ macro: { ...macro, would_pass: null, actual_pass: null } })).toBe(
      '시장 브리프 보정 +1 (강도 상위) · 점수 6 → 7 (최소 7) · 적용 — 시세 없음',
    );
  });

  // macro-brief-high-scope §5.2 — 기존 규칙 결과가 다를 때만 덧붙인다
  it('이전 규칙 결과가 다르면 덧붙이고 같으면 생략한다', () => {
    const base = { ...macro, value: 0, codes: [], score: 7, effective_score: 7 };
    expect(decisionMacroNote({ macro: { ...base, legacy: { value: -1, codes: ['RISK_HIGH'] } } })).toBe(
      '시장 브리프 보정 0 · 점수 7 → 7 (최소 7) · 적용 — 적용했다면 통과 · 실제 통과 (이전 규칙이면 -1)',
    );
    expect(decisionMacroNote({ macro: { ...base, legacy: { value: 0, codes: [] } } })).not.toMatch(/이전 규칙/);
  });

  it('보정 기록이 있으면 판단 근거를 보여 준다', () => {
    expect(hasDecisionEvidence({ rationale: null, gate: { macro } })).toBe(true);
  });

  it('부호 있는 %p', () => {
    expect(formatPctPoint(15.3)).toBe('+15.30%p');
    expect(formatPctPoint(-2)).toBe('-2.00%p');
    expect(formatPctPoint(null)).toBe('-');
  });
});
