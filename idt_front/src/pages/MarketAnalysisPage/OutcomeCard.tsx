// ma-outcome-tracking §5 — 관심종목 탭 '판단 후 성과' 카드.
// 매수 판단 뒤 5·10·20거래일 결과를 사유·신호·손익비·점수·체제·판단 장치별로 보인다. 판정은 바꾸지 않는다.
// 탭의 기간(오늘·7일·30일)과 별개로 자기 기간을 가진다 — 5거래일 결과는 7일 안에 거의 없다.
import { useState } from 'react';
import Button from '@/components/ui/Button';
import {
  useMarketOutcomeStats,
  useOutcomeRunNow,
  useRefreshDecisionsAfterOutcomeRun,
} from '@/hooks/useMarketAnalysis';
import {
  OUTCOME_AXES,
  OUTCOME_AXIS_LABELS,
  OUTCOME_DECISION_LABELS,
  OUTCOME_HORIZONS,
  OUTCOME_NOTE,
  OUTCOME_PERIOD_LABELS,
  OUTCOME_PERIODS,
  OUTCOME_RUN_ERROR_LABELS,
  OUTCOME_RUN_STATUS_LABELS,
  REGIME_LABELS,
  type OutcomeAxis,
  type OutcomeGroup,
  type OutcomeHorizon,
  type OutcomePeriod,
  type OutcomeStats,
} from '@/types/marketAnalysis';
import { formatPctPoint, formatRate, marketAnalysisErrorMessage } from '@/utils/marketAnalysis';
import { cn } from '@/utils/cn';
import { ExtremeLists, GroupTable, OutcomeDeviceTable } from './OutcomeTables';
import { Card, Empty, ErrorBox, Loading } from './parts';

interface OutcomeCardProps {
  canManage: boolean;
}

const regimeLabel = (key: string) => (key === 'unknown' ? '체제 미확인' : (REGIME_LABELS[key] ?? key));

interface ChoiceProps<T extends string | number> {
  label: string;
  options: readonly T[];
  value: T;
  onChange: (value: T) => void;
  text: (value: T) => string;
}

const Choice = <T extends string | number>({ label, options, value, onChange, text }: ChoiceProps<T>) => (
  <div role="group" aria-label={label} className="flex flex-wrap gap-1">
    {options.map((o) => (
      <button
        key={o}
        type="button"
        aria-pressed={value === o}
        onClick={() => onChange(o)}
        className={cn(
          'rounded-full border px-3 py-1 text-sm transition-colors duration-150',
          value === o
            ? 'border-brand-200 bg-brand-50 text-brand-700'
            : 'border-border text-fg-muted hover:bg-surface-muted',
        )}
      >
        {text(o)}
      </button>
    ))}
  </div>
);

const RunButton = ({ running }: { running: boolean }) => {
  const run = useOutcomeRunNow();
  const busy = running || run.isPending;
  return (
    <div className="flex items-center gap-2">
      {run.isError && (
        <span role="alert" className="text-xs text-danger">
          {marketAnalysisErrorMessage(run.error, '성과 갱신을 시작하지 못했습니다.')}
        </span>
      )}
      <Button variant="secondary" size="sm" disabled={busy} onClick={() => run.mutate()}>
        {busy ? '갱신 중' : '지금 갱신'}
      </Button>
    </div>
  );
};

const OutcomeCard = ({ canManage }: OutcomeCardProps) => {
  const [period, setPeriod] = useState<OutcomePeriod>('90d');
  const [horizon, setHorizon] = useState<OutcomeHorizon>(5);
  const [regime, setRegime] = useState('');
  const query = useMarketOutcomeStats({ period, horizon, regime: regime || undefined });
  const running = query.data?.run.running ?? false;
  useRefreshDecisionsAfterOutcomeRun(running);

  // 지금 고른 체제는 결과가 0건이어도 선택지에 남긴다
  const regimes = Array.from(
    new Set([...(query.data?.by_regime ?? []).map((g) => g.key), ...(regime ? [regime] : [])]),
  );

  return (
    <Card
      label="판단 후 성과"
      title="판단 후 성과"
      actions={canManage ? <RunButton running={running} /> : undefined}
    >
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <Choice
            label="성과 기간"
            options={OUTCOME_PERIODS}
            value={period}
            onChange={setPeriod}
            text={(p) => OUTCOME_PERIOD_LABELS[p]}
          />
          <Choice
            label="측정 기간"
            options={OUTCOME_HORIZONS}
            value={horizon}
            onChange={setHorizon}
            text={(h) => `${h}거래일`}
          />
          <label className="flex items-center gap-1 text-fg-muted">
            체제
            <select
              aria-label="성과 체제"
              value={regime}
              onChange={(e) => setRegime(e.target.value)}
              className="rounded border border-border px-2 py-1"
            >
              <option value="">전체</option>
              {regimes.map((key) => (
                <option key={key} value={key}>
                  {regimeLabel(key)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <Body query={query} />
        <p className="text-xs text-fg-muted">※ {OUTCOME_NOTE}</p>
      </div>
    </Card>
  );
};

const Body = ({ query }: { query: ReturnType<typeof useMarketOutcomeStats> }) => {
  const [axis, setAxis] = useState<OutcomeAxis>('reason');
  if (query.isLoading) return <Loading />;
  if (query.isError || !query.data) {
    return <ErrorBox error={query.error} fallback="판단 후 성과를 불러오지 못했습니다." />;
  }
  const data = query.data;
  if (data.coverage.decisions === 0) return <Empty>이 기간 매수 판단이 없습니다.</Empty>;
  const groups = {
    reason: data.by_reason,
    signal: data.by_signal,
    rr: data.by_rr,
    score: data.by_score,
    regime: data.by_regime,
  }[axis];
  return (
    <div className="space-y-3">
      <Coverage data={data} />
      <RunNote run={data.run} />
      {data.coverage.measured === 0 ? (
        <p className="text-fg-muted">
          {data.horizon}거래일이 지난 판단이 아직 없습니다. 장 마감 뒤 갱신되면 채워집니다.
        </p>
      ) : (
        <>
          <Overall data={data} />
          <Choice
            label="성과 기준"
            options={OUTCOME_AXES}
            value={axis}
            onChange={setAxis}
            text={(a) => OUTCOME_AXIS_LABELS[a]}
          />
          <GroupTable axis={axis} groups={groups} />
          <OutcomeDeviceTable devices={data.devices} />
          <ExtremeLists missed={data.missed} avoided={data.avoided} />
        </>
      )}
    </div>
  );
};

const Coverage = ({ data }: { data: OutcomeStats }) => {
  const c = data.coverage;
  const day = data.run.as_of;
  const parts = [`측정 ${c.measured}`, `대기 ${c.waiting}`, `거래정지 ${c.halted}`];
  if (c.excluded > 0) parts.push(`제외 ${c.excluded}`);
  if (c.no_price > 0) parts.push(`판단가 없음 ${c.no_price}`);
  if (day) parts.push(`${day} 종가 기준`);
  return <p className="text-fg-muted">{parts.join(' · ')}</p>;
};

/** 마지막 갱신이 실패·일부 실패였으면 사유를 보인다 */
const RunNote = ({ run }: { run: OutcomeStats['run'] }) => {
  const last = run.last;
  if (!last || last.status === 'done') return null;
  const parts = [OUTCOME_RUN_STATUS_LABELS[last.status] ?? last.status];
  if (last.failed > 0) parts.push(`실패 ${last.failed}종목`);
  if (last.error) parts.push(OUTCOME_RUN_ERROR_LABELS[last.error] ?? last.error);
  return <p className="text-xs text-warning">마지막 갱신: {parts.join(' · ')}</p>;
};

const upRate = (value: number | null) => (value === null ? '-' : `${value.toFixed(1)}%`);

const groupLine = (label: string, g: OutcomeGroup) =>
  `${label} ${g.n}건 · 중앙값 ${formatRate(g.median)} · 평균 ${formatRate(g.avg)} · 상승 ${upRate(g.up_rate)} · 지수 대비 ${formatPctPoint(g.excess_median)}`;

const Overall = ({ data }: { data: OutcomeStats }) => {
  const r = data.reach;
  return (
    <ul className="space-y-1">
      <li>
        {groupLine('전체', data.overall)}
        {data.overall.sample_short && <span className="ml-1 text-xs text-fg-subtle">· 표본 부족</span>}
      </li>
      {data.by_decision.map((g) => (
        <li key={g.key} className="text-fg-muted">
          {groupLine(OUTCOME_DECISION_LABELS[g.key] ?? g.key, g)}
        </li>
      ))}
      <li className="text-fg-muted">
        20거래일 안 도달: 목표 먼저 {r.target} · 손절 먼저 {r.stop} · 같은 날 {r.both} · 미도달 {r.none} ·
        판정 전 {r.waiting} · 목표·손절 없음 {r.no_levels}
      </li>
    </ul>
  );
};

export default OutcomeCard;
