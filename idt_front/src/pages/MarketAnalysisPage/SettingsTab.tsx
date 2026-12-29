// stock-analysis-agents §9.4 설정 — manage 만 편집, view 는 읽기(입력 비활성, L2 #6).
// 자동 분석 스위치는 끌 때만 확인창(방화벽 선례, L2 #5). 켜려면 KIS 서버·실행 사용자가 필요(서버가 422).
import { useState, type ReactNode } from 'react';
import Button from '@/components/ui/Button';
import ConfirmDialog from '@/components/common/ConfirmDialog';
import { useMcpServers } from '@/hooks/useMcpServers';
import { useMarketSettings, useSaveSettings, useSetEnabled } from '@/hooks/useMarketAnalysis';
import {
  MACRO_BASES,
  MACRO_BASIS_LABELS,
  MACRO_MODES,
  MACRO_MODE_LABELS,
  RECALL_MODES,
  RECALL_MODE_LABELS,
  RANKING_KIND_LABELS,
  RANKING_KINDS,
  REGIME_LABELS,
  REGIMES,
  SIGNAL_RULE_LABELS,
  SIGNAL_RULES,
  type MarketAnalysisSettings,
} from '@/types/marketAnalysis';
import {
  marketAnalysisErrorMessage,
  reentryDays,
  settingFieldErrors,
  withoutSwitch,
} from '@/utils/marketAnalysis';
import RoleAgentTable from './RoleAgentTable';
import { Card, ErrorBox, Loading } from './parts';

interface SettingsTabProps {
  canManage: boolean;
}

const SERVER_FIELDS = [
  { key: 'kis_server_id', label: 'KIS 서버 (필수)' },
  { key: 'dart_server_id', label: 'DART 서버' },
  { key: 'perplexity_server_id', label: 'Perplexity 서버' },
] as const;

const Field = ({ label, error, children }: { label: string; error?: string; children: ReactNode }) => (
  <label className="block text-sm">
    <span className="mb-1 block text-xs text-fg-muted">{label}</span>
    {children}
    {error && <span className="mt-1 block text-xs text-danger">{error}</span>}
  </label>
);

const inputClass =
  'h-8 w-full rounded-md border border-border bg-surface px-2 text-sm text-fg disabled:bg-surface-muted';

const splitList = (text: string): string[] =>
  text
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);

const SwitchRow = ({ settings, canManage }: { settings: MarketAnalysisSettings; canManage: boolean }) => {
  const setEnabled = useSetEnabled();
  const [confirmOff, setConfirmOff] = useState(false);
  const toggle = () => {
    if (settings.enabled) setConfirmOff(true);
    else setEnabled.mutate(true);
  };
  return (
    <Card title="자동 분석">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-fg">{settings.enabled ? '켜짐' : '꺼짐'}</span>
        <Button
          size="sm"
          variant={settings.enabled ? 'secondary' : 'primary'}
          disabled={!canManage}
          isPending={setEnabled.isPending && !confirmOff}
          onClick={toggle}
        >
          {settings.enabled ? '자동 분석 끄기' : '자동 분석 켜기'}
        </Button>
        {setEnabled.isError && !confirmOff && (
          <p role="alert" className="text-sm text-danger">
            {Object.values(settingFieldErrors(setEnabled.error)).join(' ') ||
              marketAnalysisErrorMessage(setEnabled.error, '스위치를 바꾸지 못했습니다.')}
          </p>
        )}
      </div>
      <p className="mt-2 text-xs text-fg-subtle">
        꺼져 있으면 회차 시각이 와도 분석하지 않고 건너뜀으로만 기록합니다(에이전트 비용 0).
      </p>
      <ConfirmDialog
        isOpen={confirmOff}
        title="자동 분석 끄기"
        description="다음 회차부터 분석하지 않습니다. 실행 중인 회차는 끝까지 진행되고, 보유 종목의 목표가·손절가 청산도 멈춥니다."
        confirmLabel="끄기"
        variant="warning"
        isPending={setEnabled.isPending}
        error={
          setEnabled.isError
            ? marketAnalysisErrorMessage(setEnabled.error, '스위치를 바꾸지 못했습니다.')
            : null
        }
        onClose={() => setConfirmOff(false)}
        onConfirm={() => setEnabled.mutate(false, { onSuccess: () => setConfirmOff(false) })}
      />
    </Card>
  );
};

const SettingsForm = ({
  initial,
  canManage,
  save,
}: {
  initial: MarketAnalysisSettings;
  canManage: boolean;
  /** 부모가 들고 있는 mutation — 저장 뒤 다시 불러와 폼이 새로 그려져도 성공·오류 상태가 남는다 */
  save: ReturnType<typeof useSaveSettings>;
}) => {
  const [form, setForm] = useState<MarketAnalysisSettings>(initial);
  const [roundTimes, setRoundTimes] = useState(initial.round_times.join(', '));
  const [conditionSeqs, setConditionSeqs] = useState(initial.condition_seqs.join(', '));
  const servers = useMcpServers();
  const errors = settingFieldErrors(save.error);

  const set = <K extends keyof MarketAnalysisSettings>(key: K, value: MarketAnalysisSettings[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const toggleIn = (key: 'signal_rules' | 'ranking_kinds', value: string) =>
    setForm((f) => ({
      ...f,
      [key]: f[key].includes(value) ? f[key].filter((v) => v !== value) : [...f[key], value],
    }));
  const num = (key: keyof MarketAnalysisSettings) => ({
    type: 'number' as const,
    value: String(form[key] ?? ''),
    onChange: (e: { target: { value: string } }) =>
      set(key, Number(e.target.value) as never),
    className: inputClass,
  });

  // ma-regime-price-limits §6 — 빈 칸은 키 삭제(그 체제는 기본값, 고점 대비 기준은 판정 안 함)
  const setOverride = (
    key: 'min_rr_by_regime' | 'max_stop_pct_by_regime' | 'high_position_by_regime',
    regime: string,
    input: HTMLInputElement,
  ) => {
    // ma-high-position G-8 — '70e' 처럼 숫자가 아니면 브라우저가 빈 문자열을 준다. 지운 것으로 보지 않는다
    if (input.validity.badInput) return;
    const raw = input.value;
    setForm((f) => {
      const next = { ...(f[key] ?? {}) };
      if (raw === '') delete next[regime];
      else next[regime] = Number(raw);
      return { ...f, [key]: next };
    });
  };

  const submit = () =>
    save.mutate(
      withoutSwitch({
        ...form,
        round_times: splitList(roundTimes),
        condition_seqs: splitList(conditionSeqs),
      }),
    );

  const serverItems = servers.data?.items ?? [];

  return (
    <fieldset disabled={!canManage} className="space-y-5">
      <legend className="sr-only">분석 설정</legend>
      <Card title="회차와 상한">
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="회차 시각 (서울, 쉼표로 구분)" error={errors.round_times}>
            <input aria-label="회차 시각" value={roundTimes} onChange={(e) => setRoundTimes(e.target.value)} className={inputClass} />
          </Field>
          <Field label="회차당 분석 상한" error={errors.max_per_round}>
            <input aria-label="회차당 분석 상한" {...num('max_per_round')} />
          </Field>
          <Field label="하루 분석 상한" error={errors.max_per_day}>
            <input aria-label="하루 분석 상한" {...num('max_per_day')} />
          </Field>
          <Field label="동시 분석 종목" error={errors.max_concurrent_stocks}>
            <input aria-label="동시 분석 종목" {...num('max_concurrent_stocks')} />
          </Field>
          <Field label="동시 에이전트 실행" error={errors.max_concurrent_runs}>
            <input aria-label="동시 에이전트 실행" {...num('max_concurrent_runs')} />
          </Field>
        </div>
      </Card>

      <Card title="후보와 신호">
        <p className="mb-2 text-xs text-fg-muted">신호 규칙</p>
        <div className="mb-3 flex flex-wrap gap-3" role="group" aria-label="신호 규칙">
          {SIGNAL_RULES.map((r) => (
            <label key={r} className="inline-flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={form.signal_rules.includes(r)} onChange={() => toggleIn('signal_rules', r)} />
              {SIGNAL_RULE_LABELS[r]}
            </label>
          ))}
        </div>
        {errors.signal_rules && <p className="mb-2 text-xs text-danger">{errors.signal_rules}</p>}
        <p className="mb-2 text-xs text-fg-muted">순위 종류</p>
        <div className="mb-3 flex flex-wrap gap-3" role="group" aria-label="순위 종류">
          {RANKING_KINDS.map((k) => (
            <label key={k} className="inline-flex items-center gap-1.5 text-sm">
              <input type="checkbox" checked={form.ranking_kinds.includes(k)} onChange={() => toggleIn('ranking_kinds', k)} />
              {RANKING_KIND_LABELS[k]}
            </label>
          ))}
        </div>
        {errors.ranking_kinds && <p className="mb-2 text-xs text-danger">{errors.ranking_kinds}</p>}
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="순위 조회 개수" error={errors.ranking_limit}>
            <input aria-label="순위 조회 개수" {...num('ranking_limit')} />
          </Field>
          <Field label="조건검색 번호 (쉼표로 구분)">
            <input aria-label="조건검색 번호" value={conditionSeqs} onChange={(e) => setConditionSeqs(e.target.value)} className={inputClass} />
          </Field>
        </div>
      </Card>

      <Card title="진입 규칙 (서버가 다시 계산)">
        <p className="mb-2 text-xs text-fg-muted">체제별 최소 점수</p>
        <div className="mb-3 grid grid-cols-2 gap-3 md:grid-cols-5">
          {REGIMES.map((r) => (
            <Field key={r} label={REGIME_LABELS[r]}>
              <input
                aria-label={`${REGIME_LABELS[r]} 최소 점수`}
                type="number"
                value={String(form.min_score_by_regime[r] ?? '')}
                onChange={(e) =>
                  set('min_score_by_regime', { ...form.min_score_by_regime, [r]: Number(e.target.value) })
                }
                className={inputClass}
              />
            </Field>
          ))}
        </div>
        {errors.min_score_by_regime && <p className="mb-2 text-xs text-danger">{errors.min_score_by_regime}</p>}
        <div className="grid gap-3 md:grid-cols-4">
          <Field label="최소 손익비" error={errors.min_rr}>
            <input aria-label="최소 손익비" step="0.1" {...num('min_rr')} />
          </Field>
          <Field label="최소 손절폭 (%)" error={errors.min_stop_pct}>
            <input aria-label="최소 손절폭" step="0.1" {...num('min_stop_pct')} />
          </Field>
          <Field label="최대 손절폭 (%)" error={errors.max_stop_pct}>
            <input aria-label="최대 손절폭" step="0.1" {...num('max_stop_pct')} />
          </Field>
          <Field label="슬롯 수" error={errors.slot_count}>
            <input aria-label="슬롯 수" {...num('slot_count')} />
          </Field>
        </div>
        <p className="mb-2 mt-3 text-xs text-fg-muted">체제별 손익비 · 최대 손절폭 (비우면 위 값)</p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {REGIMES.map((r) => (
            <Field key={r} label={REGIME_LABELS[r]}>
              <div className="space-y-1">
                <input
                  aria-label={`${REGIME_LABELS[r]} 최소 손익비`}
                  type="number"
                  step="0.1"
                  placeholder={String(form.min_rr)}
                  value={String(form.min_rr_by_regime?.[r] ?? '')}
                  onChange={(e) => setOverride('min_rr_by_regime', r, e.target)}
                  className={inputClass}
                />
                <input
                  aria-label={`${REGIME_LABELS[r]} 최대 손절폭`}
                  type="number"
                  step="0.1"
                  placeholder={String(form.max_stop_pct)}
                  value={String(form.max_stop_pct_by_regime?.[r] ?? '')}
                  onChange={(e) => setOverride('max_stop_pct_by_regime', r, e.target)}
                  className={inputClass}
                />
              </div>
            </Field>
          ))}
        </div>
        {errors.min_rr_by_regime && <p className="mt-2 text-xs text-danger">{errors.min_rr_by_regime}</p>}
        {errors.max_stop_pct_by_regime && (
          <p className="mt-2 text-xs text-danger">{errors.max_stop_pct_by_regime}</p>
        )}
        <label className="mt-3 inline-flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.intraday_entry_allowed} onChange={(e) => set('intraday_entry_allowed', e.target.checked)} />
          장중(미확정 봉) 진입 허용
        </label>
      </Card>

      <Card title="섹터 한도 · 모멘텀 · 청산 (서버가 다시 계산)">
        <p className="mb-2 text-xs text-fg-muted">
          값은 매수 판단 에이전트에게 [판단 기준]으로 그대로 전달되고, 서버 진입·청산 규칙도 같은 값을 씁니다.
        </p>
        <div className="mb-3 grid gap-3 md:grid-cols-3">
          <Field label="같은 섹터 최대 종목 수" error={errors.max_same_sector}>
            <input aria-label="같은 섹터 최대 종목 수" {...num('max_same_sector')} />
          </Field>
          <Field label="한 섹터 최대 비율 (0~1)" error={errors.max_sector_ratio}>
            <input aria-label="한 섹터 최대 비율" step="0.05" {...num('max_sector_ratio')} />
          </Field>
          <Field label="비율 검사 시작 보유 종목 수" error={errors.sector_ratio_min_positions}>
            <input aria-label="비율 검사 시작 보유 종목 수" {...num('sector_ratio_min_positions')} />
          </Field>
        </div>
        <p className="mb-2 text-xs text-fg-muted">체제별 최소 모멘텀 신호 수 (서버 판정 신호 5종 중)</p>
        <div className="mb-3 grid grid-cols-2 gap-3 md:grid-cols-5">
          {REGIMES.map((r) => (
            <Field key={r} label={REGIME_LABELS[r]}>
              <input
                aria-label={`${REGIME_LABELS[r]} 최소 모멘텀 신호`}
                type="number"
                value={String(form.min_momentum_by_regime?.[r] ?? '')}
                onChange={(e) =>
                  set('min_momentum_by_regime', { ...form.min_momentum_by_regime, [r]: Number(e.target.value) })
                }
                className={inputClass}
              />
            </Field>
          ))}
        </div>
        {errors.min_momentum_by_regime && <p className="mb-2 text-xs text-danger">{errors.min_momentum_by_regime}</p>}
        <p className="mb-2 text-xs text-fg-muted">
          청산 — 목표가 도달은 청산하지 않고 기록만 합니다. 손절은 모든 회차, 트레일링·추세 약화는 지정 시각 이후 회차에서만.
        </p>
        <div className="grid gap-3 md:grid-cols-5">
          <Field label="트레일링 활성 수익률 (%)" error={errors.trail_activation_pct}>
            <input aria-label="트레일링 활성 수익률" step="0.5" {...num('trail_activation_pct')} />
          </Field>
          <Field label="허용 하락 · 상승 체제 (%)" error={errors.trail_pct_bull}>
            <input aria-label="상승 체제 허용 하락" step="0.5" {...num('trail_pct_bull')} />
          </Field>
          <Field label="허용 하락 · 그 외 (%)" error={errors.trail_pct_other}>
            <input aria-label="그 외 체제 허용 하락" step="0.5" {...num('trail_pct_other')} />
          </Field>
          <Field label="추세 약화 연속 하락 일수" error={errors.trend_exit_down_days}>
            <input aria-label="추세 약화 연속 하락 일수" {...num('trend_exit_down_days')} />
          </Field>
          <Field label="트레일링·추세 청산 시각 (서울)" error={errors.late_exit_time}>
            <input
              aria-label="트레일링·추세 청산 시각"
              value={form.late_exit_time ?? ''}
              onChange={(e) => set('late_exit_time', e.target.value)}
              className={inputClass}
            />
          </Field>
        </div>
      </Card>

      {/* macro-sector-brief §5.4 — 시장 브리프 보정 */}
      <Card title="시장 브리프 보정">
        <p className="mb-3 text-xs text-fg-subtle">
          회차마다 업종 강도를 계산해 매수 점수를 ±1 보정합니다. 기록만이면 진입에는 쓰지 않고 판단 근거에 남깁니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.macro_mode}>
            <select
              aria-label="시장 브리프 모드"
              value={form.macro_mode}
              onChange={(e) => set('macro_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
          <Field label="강도 기준" error={errors.macro_basis}>
            <select
              aria-label="강도 기준"
              value={form.macro_basis}
              onChange={(e) => set('macro_basis', e.target.value)}
              className={inputClass}
            >
              {MACRO_BASES.map((b) => (
                <option key={b} value={b}>
                  {MACRO_BASIS_LABELS[b]}
                </option>
              ))}
            </select>
          </Field>
          <Field label="강도 계산 봉 수 (5~60)" error={errors.macro_bars}>
            <input aria-label="강도 계산 봉 수" {...num('macro_bars')} />
          </Field>
          <Field label="상위 업종 수 · 시장별 (+1)" error={errors.macro_top_n}>
            <input aria-label="강도 상위 업종 수" {...num('macro_top_n')} />
          </Field>
          <Field label="하위 업종 수 · 시장별 (−1)" error={errors.macro_bottom_n}>
            <input aria-label="강도 하위 업종 수" {...num('macro_bottom_n')} />
          </Field>
        </div>
      </Card>

      {/* ma-industry-f2 §5 — 재무 건전성(F2) 서버 판정 */}
      <Card title="재무 건전성(F2) 서버 판정">
        <p className="mb-3 text-xs text-fg-subtle">
          DART 업종코드·재무상태표로 금융업을 가리고 부채비율로 F2 를 서버가 판정합니다. 기록만이면 판단 근거에만 남기고, 적용이면 매수 판단의 F2 를 서버 값으로 씁니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.industry_f2_mode}>
            <select
              aria-label="재무 건전성 서버 판정 모드"
              value={form.industry_f2_mode}
              onChange={(e) => set('industry_f2_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-server-f1-f3 §5 — 수익성·성장성(F1·F3) 서버 판정 */}
      <Card title="수익성·성장성(F1·F3) 서버 판정">
        <p className="mb-3 text-xs text-fg-subtle">
          DART 손익으로 F1(누적 영업이익 흑자)과 F3(매출 증가 또는 연간 ROE 문턱 이상, 금융업은 ROE 만)을 서버가 판정합니다. ROE 문턱은 판단 임계값 min_roe_pct(기본 5%)를 씁니다. 기록만이면 판단 근거에만 남기고, 적용이면 매수 판단의 F1·F3 를 서버 값으로 씁니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.fundamental_server_mode}>
            <select
              aria-label="수익성·성장성 서버 판정 모드"
              value={form.fundamental_server_mode}
              onChange={(e) => set('fundamental_server_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-position-sizing §5.1 — 진입 비중 축소 */}
      <Card title="진입 비중 축소">
        <p className="mb-3 text-xs text-fg-subtle">
          시장 체제가 약세·강한 약세이거나 점수가 체제별 최소 점수(+여유) 이하로 통과하면 1슬롯 대신 축소 비중으로 진입합니다. 기록만이면 판단 근거에만 남기고, 적용이면 그 비중으로 진입해 누적 수익률에 반영합니다. 보유 종목 수 한도는 종목 수로 셉니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.position_sizing_mode}>
            <select
              aria-label="진입 비중 축소 모드"
              value={form.position_sizing_mode}
              onChange={(e) => set('position_sizing_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
          <Field label="축소 비중 (0.1~1, 슬롯)" error={errors.reduced_slot_weight}>
            <input aria-label="축소 비중(슬롯)" step="0.05" {...num('reduced_slot_weight')} />
          </Field>
          <Field label="경계 점수 여유 (0~2)" error={errors.sizing_score_margin}>
            <input aria-label="경계 점수 여유" {...num('sizing_score_margin')} />
          </Field>
        </div>
      </Card>

      {/* ma-reentry-guard §5 — 손실 청산 후 재진입 냉각 */}
      <Card title="손실 청산 후 재진입 냉각">
        <p className="mb-3 text-xs text-fg-subtle">
          손실로 청산한 종목을 냉각 기간({reentryDays(form.judgement_params)}일) 안에 다시 사지 않습니다. 기록만이면 판단 근거에만 남기고, 적용이면 진입하지 않습니다. 기간·횟수는 판단 임계값(reentry_cooldown_days·reentry_max_losses)으로 바꿉니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.reentry_mode}>
            <select
              aria-label="재진입 냉각 모드"
              value={form.reentry_mode}
              onChange={(e) => set('reentry_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-journal-recall §5 — 비슷한 과거 거래(매매일지) */}
      <Card title="비슷한 과거 거래(매매일지)">
        <p className="mb-3 text-xs text-fg-subtle">
          청산 저널에서 같은 종목·섹터·체제의 과거 거래를 최대 3건 골라 매수·매도 판단에 사실로 보여 줍니다. 기록만이면 고른 결과만 판단 근거에 남깁니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.journal_recall_mode}>
            <select
              aria-label="과거 거래 주입 모드"
              value={form.journal_recall_mode}
              onChange={(e) => set('journal_recall_mode', e.target.value)}
              className={inputClass}
            >
              {RECALL_MODES.map((m) => (
                <option key={m} value={m}>
                  {RECALL_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-fundamental-gate §5 — 약세장 재무 미달 게이트 */}
      <Card title="약세장 재무 미달 게이트">
        <p className="mb-3 text-xs text-fg-subtle">
          하락·강한 하락 체제에서 재무 확인(F1~F4)에 미달(fail)이 있으면 진입하지 않습니다. 기록만이면 판단 근거에만 남깁니다. 허용 개수는 판단 임계값(fundamental_max_fails_bear·fundamental_max_fails_strong_bear, 기본 0)으로 바꿉니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.fundamental_gate_mode}>
            <select
              aria-label="약세장 재무 게이트 모드"
              value={form.fundamental_gate_mode}
              onChange={(e) => set('fundamental_gate_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-correlation-guard §5 — 보유 종목 가격 동반 등락 게이트 */}
      <Card title="보유 종목 동반 등락">
        <p className="mb-3 text-xs text-fg-subtle">
          최근 거래일 가격이 함께 움직인 보유 종목이 한도 이상이면 매수하지 않습니다(기본: 60거래일·상관 0.7 이상·1종목). 기록만이면 판정 결과만 판단 근거에 남깁니다. 기간·문턱·한도는 판단 임계값(correlation_window·correlation_threshold·correlation_max_held)으로 바꿉니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.correlation_mode}>
            <select
              aria-label="동반 등락 게이트 모드"
              value={form.correlation_mode}
              onChange={(e) => set('correlation_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-distribution-days §5 — 시장 지수 분산일 게이트 */}
      <Card title="시장 분산일">
        <p className="mb-3 text-xs text-fg-subtle">
          지수가 거래량을 늘리며 내린 날(분산일)이 최근 거래일 안에 기준 이상이면 신규 매수를 하지 않습니다(기본: 0.2% 이상 하락·25거래일·5일). 코스닥 종목은 KOSDAQ, 그 밖은 KOSPI 로 셉니다. 기록만이면 판정 결과만 판단 근거에 남깁니다. 기준은 판단 임계값(distribution_decline_pct·distribution_window·distribution_threshold)으로 바꿉니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.distribution_mode}>
            <select
              aria-label="분산일 게이트 모드"
              value={form.distribution_mode}
              onChange={(e) => set('distribution_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      {/* ma-extra-confirmation §5 — 약세 체제 추가 확인 */}
      <Card title="약세 체제 추가 확인">
        <p className="mb-3 text-xs text-fg-subtle">
          약한 체제의 신규 매수는 확인 요소를 정한 개수 이상 갖춰야 합니다. 요소는 외국인+기관 5일 누적 순매수 &gt; 0(수급)과 시장 브리프 강도 상위 업종(주도 업종) 두 가지이며 서버가 셉니다. 모르는 요소는 세지 않고, 둘 다 모르면 판정하지 않습니다. 기록만이면 판정 결과만 판단 근거에 남깁니다.
        </p>
        <div className="mb-3 grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.extra_confirmation_mode}>
            <select
              aria-label="약세 추가 확인 모드"
              value={form.extra_confirmation_mode}
              onChange={(e) => set('extra_confirmation_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <p className="mb-2 text-xs text-fg-muted">체제별 필요 개수 (0 이면 확인하지 않음, 최대 2)</p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {REGIMES.map((r) => (
            <Field key={r} label={REGIME_LABELS[r]}>
              <input
                aria-label={`${REGIME_LABELS[r]} 추가 확인 필요 개수`}
                type="number"
                min={0}
                max={2}
                value={String(form.extra_confirmation_by_regime?.[r] ?? 0)}
                onChange={(e) =>
                  set('extra_confirmation_by_regime', {
                    ...form.extra_confirmation_by_regime,
                    [r]: Number(e.target.value),
                  })
                }
                className={inputClass}
              />
            </Field>
          ))}
        </div>
        {errors.extra_confirmation_by_regime && (
          <p className="mt-2 text-xs text-danger">{errors.extra_confirmation_by_regime}</p>
        )}
      </Card>

      {/* ma-high-position §5.1 — 고점 대비 위치 */}
      <Card title="고점 대비 위치">
        <p className="mb-3 text-xs text-fg-subtle">
          현재가가 최근 250봉 고점의 몇 %인지 보고, 기준보다 낮으면 신규 매수를 하지 않습니다. 기록만이면 판정 결과만 판단 근거에 남깁니다. 시세·고점을 모르거나 봉이 모자라면(기본 200봉) 막지 않습니다. 최소 봉 수는 판단 임계값(high_position_min_bars)으로 바꿉니다.
        </p>
        <div className="mb-3 grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.high_position_mode}>
            <select
              aria-label="고점 대비 위치 모드"
              value={form.high_position_mode}
              onChange={(e) => set('high_position_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <p className="mb-2 text-xs text-fg-muted">체제별 기준 (%, 30~95 · 비우면 판정하지 않음)</p>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {REGIMES.map((r) => (
            <Field key={r} label={REGIME_LABELS[r]}>
              <input
                aria-label={`${REGIME_LABELS[r]} 고점 대비 기준`}
                type="number"
                step="0.1"
                min={30}
                max={95}
                placeholder="판정 안 함"
                value={String(form.high_position_by_regime?.[r] ?? '')}
                onChange={(e) => setOverride('high_position_by_regime', r, e.target)}
                className={inputClass}
              />
            </Field>
          ))}
        </div>
        {errors.high_position_by_regime && (
          <p className="mt-2 text-xs text-danger">{errors.high_position_by_regime}</p>
        )}
      </Card>

      {/* ma-missing-price-levels §5.4 — 서버 가격 후보 */}
      <Card title="가격 후보">
        <p className="mb-3 text-xs text-fg-subtle">
          판단이 목표가·손절가를 비우면 서버가 일봉 고점·저점에서 찾은 가장 가까운 가격으로 채웁니다. 기록만이면 채웠을 때의 손익비·손절폭만 판단 근거에 남깁니다. 판단이 정한 가격은 바꾸지 않습니다.
        </p>
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="모드" error={errors.level_candidates_mode}>
            <select
              aria-label="가격 후보 모드"
              value={form.level_candidates_mode ?? 'shadow'}
              onChange={(e) => set('level_candidates_mode', e.target.value)}
              className={inputClass}
            >
              {MACRO_MODES.map((m) => (
                <option key={m} value={m}>
                  {MACRO_MODE_LABELS[m]}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>

      <Card title="매매 원칙">
        <div className="grid gap-3 md:grid-cols-3">
          <Field label="판단에 넣을 원칙 수" error={errors.max_principles}>
            <input aria-label="판단에 넣을 원칙 수" {...num('max_principles')} />
          </Field>
        </div>
        <label className="mt-3 inline-flex items-center gap-2 text-sm">
          <input type="checkbox" checked={form.principle_auto_activate} onChange={(e) => set('principle_auto_activate', e.target.checked)} />
          새 원칙 후보를 바로 켜기 (끄면 운영자가 인사이트 탭에서 켠다)
        </label>
      </Card>

      <Card title="실행자와 데이터 서버">
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="실행 사용자 ID (필수)" error={errors.run_as_user_id}>
            <input
              aria-label="실행 사용자 ID"
              value={form.run_as_user_id ?? ''}
              onChange={(e) => set('run_as_user_id', e.target.value || null)}
              className={inputClass}
            />
          </Field>
          {SERVER_FIELDS.map((s) => (
            <Field key={s.key} label={s.label} error={errors[s.key]}>
              {serverItems.length > 0 ? (
                <select
                  aria-label={s.label}
                  value={form[s.key] ?? ''}
                  onChange={(e) => set(s.key, e.target.value || null)}
                  className={inputClass}
                >
                  <option value="">지정 안 함</option>
                  {serverItems.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                      {m.is_active ? '' : ' (비활성)'}
                    </option>
                  ))}
                </select>
              ) : (
                // 서버 목록을 못 읽으면(권한 등) ID 를 직접 넣는다
                <input
                  aria-label={s.label}
                  value={form[s.key] ?? ''}
                  onChange={(e) => set(s.key, e.target.value || null)}
                  className={inputClass}
                  placeholder="MCP 서버 ID"
                />
              )}
            </Field>
          ))}
        </div>
      </Card>

      {canManage && (
        <div className="flex items-center justify-end gap-3">
          {save.isError && (
            <p role="alert" className="text-sm text-danger">
              {marketAnalysisErrorMessage(save.error, '설정을 저장하지 못했습니다.')}
            </p>
          )}
          {save.isSuccess && <p role="status" className="text-sm text-success">저장했습니다.</p>}
          <Button isPending={save.isPending} pendingText="저장 중…" onClick={submit}>
            설정 저장
          </Button>
        </div>
      )}
    </fieldset>
  );
};

const SettingsTab = ({ canManage }: SettingsTabProps) => {
  const query = useMarketSettings();
  const save = useSaveSettings();
  if (query.isLoading) return <Loading />;
  if (query.isError) return <ErrorBox error={query.error} fallback="설정을 불러오지 못했습니다." />;
  const settings = query.data;
  if (!settings) return null;
  return (
    <div className="space-y-5">
      {!canManage && (
        <p className="rounded-xl border border-border bg-surface-muted px-4 py-2 text-sm text-fg-muted">
          보기 권한만 있어 설정을 바꿀 수 없습니다.
        </p>
      )}
      <SwitchRow settings={settings} canManage={canManage} />
      <SettingsForm key={query.dataUpdatedAt} initial={settings} canManage={canManage} save={save} />
      <RoleAgentTable canManage={canManage} />
    </div>
  );
};

export default SettingsTab;
