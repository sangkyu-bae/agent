// ma-entry-gate-diagnostics §5 — 관심종목 탭 '미진입 사유' 카드.
// 진입을 막는 사유 분포와, 손익비·손절폭 기준을 바꿨을 때의 근사(what-if)를 보인다. 판정은 바꾸지 않는다.
// analysis I-1·I-2 — 체제 선택·what-if 입력은 로딩·실패·빈 상태에서도 그대로 둔다(되돌릴 수 있게).
import { useState, type FormEvent } from 'react';
import { useMarketGateStats } from '@/hooks/useMarketAnalysis';
import {
  LEVELS_MISSING_LABELS,
  REGIME_LABELS,
  SKIP_REASON_LABELS,
  WATCHLIST_PERIOD_LABELS,
  type GateStats,
  type WatchlistPeriod,
} from '@/types/marketAnalysis';
import DeviceTable from './DeviceTable';
import { Card, Empty, ErrorBox, Loading, Table, Td, Th } from './parts';

interface GateStatsCardProps {
  period: WatchlistPeriod;
}

type WhatIf = { min_rr?: number; max_stop_pct?: number };

const reasonLabel = (code: string) => SKIP_REASON_LABELS[code] ?? code;
const regimeLabel = (value: string) => REGIME_LABELS[value] ?? value;
const RANGE_HINT = '0보다 크고 100 이하인 값만 넣을 수 있습니다.';

/** 빈 칸은 기본값(설정값), 범위 밖·숫자 아님은 null */
const parseWhatIf = (text: string): number | undefined | null => {
  if (text.trim() === '') return undefined;
  const n = Number(text);
  return Number.isFinite(n) && n > 0 && n <= 100 ? n : null;
};

const GateStatsCard = ({ period }: GateStatsCardProps) => {
  const [regime, setRegime] = useState('');
  const [rrDraft, setRrDraft] = useState('');
  const [stopDraft, setStopDraft] = useState('');
  const [invalid, setInvalid] = useState(false);
  const [whatif, setWhatif] = useState<WhatIf>({});
  const query = useMarketGateStats({ period, regime: regime || undefined, ...whatif });
  const data = query.data;

  const apply = (e: FormEvent) => {
    e.preventDefault();
    const rr = parseWhatIf(rrDraft);
    const stop = parseWhatIf(stopDraft);
    setInvalid(rr === null || stop === null);
    if (rr === null || stop === null) return;
    setWhatif({ min_rr: rr, max_stop_pct: stop });
  };

  // 지금 고른 체제는 결과가 0건이어도 선택지에 남긴다
  const regimes = Array.from(new Set([...Object.keys(data?.by_regime ?? {}), ...(regime ? [regime] : [])]));

  return (
    <Card label="미진입 사유" title="미진입 사유">
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1 text-fg-muted">
            체제
            <select
              aria-label="체제"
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
          <form onSubmit={apply} className="flex flex-wrap items-center gap-2">
            <span className="text-fg-muted">what-if</span>
            <label className="flex items-center gap-1">
              손익비
              <input
                aria-label="what-if 손익비"
                inputMode="decimal"
                value={rrDraft}
                placeholder={String(data?.thresholds.min_rr ?? '')}
                onChange={(e) => setRrDraft(e.target.value)}
                className="w-16 rounded border border-border px-2 py-1"
              />
            </label>
            <label className="flex items-center gap-1">
              손절폭
              <input
                aria-label="what-if 손절폭"
                inputMode="decimal"
                value={stopDraft}
                placeholder={String(data?.thresholds.max_stop_pct ?? '')}
                onChange={(e) => setStopDraft(e.target.value)}
                className="w-16 rounded border border-border px-2 py-1"
              />
              %
            </label>
            <button
              type="submit"
              className="rounded-full border border-brand-200 bg-brand-50 px-3 py-1 text-brand-700"
            >
              적용
            </button>
          </form>
        </div>
        {invalid && <p className="text-xs text-danger">{RANGE_HINT}</p>}
        <Body period={period} query={query} />
        <p className="text-xs text-fg-muted">
          ※ what-if 는 가격 조건만 바꾼 근사치입니다. 점수·섹터·추세 조건은 그대로입니다.
        </p>
      </div>
    </Card>
  );
};

const Body = ({
  period,
  query,
}: {
  period: WatchlistPeriod;
  query: ReturnType<typeof useMarketGateStats>;
}) => {
  if (query.isLoading) return <Loading />;
  if (query.isError || !query.data) {
    return <ErrorBox error={query.error} fallback="미진입 사유를 불러오지 못했습니다." />;
  }
  const data = query.data;
  if (data.total === 0) return <Empty>이 기간 매수 판단이 없습니다.</Empty>;
  return (
    <div className="space-y-3">
      <p className="text-fg-muted">
        {WATCHLIST_PERIOD_LABELS[period]} · 매수 판단 {data.total} · 진입 {data.entered}
      </p>
      <p>
        {Object.entries(data.by_regime)
          .map(([key, n]) => `${regimeLabel(key)} ${n}`)
          .join(' · ')}
      </p>
      <ReasonTable data={data} />
      <Summary data={data} />
      <p>
        what-if 결과 → 가격 조건 해소 {data.whatif.price_cleared} · 진입 {data.whatif.would_enter}
      </p>
      {/* ma-shadow-review §5 — shadow 판단 장치 표 */}
      <DeviceTable devices={data.devices} />
    </div>
  );
};

const ReasonTable = ({ data }: { data: GateStats }) => (
  <Table label="미진입 사유 분포">
    <thead>
      <tr>
        <Th>사유</Th>
        <Th right>건수</Th>
      </tr>
    </thead>
    <tbody>
      {data.reasons.map((r) => (
        <tr key={r.code}>
          <Td>{reasonLabel(r.code)}</Td>
          <Td right>{r.count}</Td>
        </tr>
      ))}
    </tbody>
  </Table>
);

const Summary = ({ data }: { data: GateStats }) => {
  const after = data.after_score
    .map((a) => `${a.codes.length ? a.codes.map(reasonLabel).join(' + ') : '남은 사유 없음'} ${a.count}`)
    .join(' · ');
  const cause = data.missing_both_cause;
  const rr = data.rr;
  const lc = data.level_candidates;
  return (
    <ul className="space-y-1">
      <li>
        점수 통과 {data.score_passed}건 뒤 남은 사유: {after || '없음'}
      </li>
      <li>
        가격 비움: {LEVELS_MISSING_LABELS.both} {data.missing.both} (재료 없음 {cause.material_absent} · 재료
        있음 {cause.material_present} · 진단 전 {cause.unknown}) · {LEVELS_MISSING_LABELS.target_only}{' '}
        {data.missing.target_only} · {LEVELS_MISSING_LABELS.stop_only} {data.missing.stop_only}
      </li>
      {/* ma-missing-price-levels §5.4 — 서버 가격 후보 */}
      {lc && lc.recorded > 0 && (
        <li>
          {`서버 후보: 채울 수 있음 ${lc.fillable} · 가격 조건 통과 ${lc.price_ok} · 위 저항 없음 ${lc.no_resistance} · 아래 지지 없음 ${lc.no_support}`}
          {lc.applied > 0 ? ` · 실제 채움 ${lc.applied}` : ''}
        </li>
      )}
      <li>{`가격 조건 진단이 있는 기록 ${data.with_levels} / ${data.with_gate}건`}</li>
      <li>
        {rr.median === null
          ? '손익비 기록 없음'
          : `손익비 중앙값 ${rr.median} (${rrBasis(data.thresholds)} 이상 ${rr.at_or_above_min}건 / ${rr.n}건)`}
      </li>
    </ul>
  );
};

// ma-regime-price-limits §6 — 체제별 기준이 하나라도 있으면 표시
const hasOverrides = (o?: { min_rr: Record<string, number>; max_stop_pct: Record<string, number> }) =>
  !!o && (Object.keys(o.min_rr).length > 0 || Object.keys(o.max_stop_pct).length > 0);

// Analysis G-7 — 덮어쓰기가 있으면 건수는 행별 체제 기준이라 기본 기준값 대신 '체제별 기준'
const rrBasis = (t: GateStats['thresholds']) =>
  hasOverrides(t.regime_overrides) ? '체제별 기준' : `기준 ${t.min_rr}`;

export default GateStatsCard;
