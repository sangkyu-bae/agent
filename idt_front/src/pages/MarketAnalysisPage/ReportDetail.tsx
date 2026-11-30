// stock-analysis-agents §9.4 리포트 상세 — 머리 사실 · 요약 · 전략 · 섹션 6(접기) · 근거 · 연결된 판단.
// 실패·공란 섹션은 "데이터 없음" (Design U10 · L2 #4).
import Badge from '@/components/ui/Badge';
import MarkdownRenderer from '@/components/chat/MarkdownRenderer';
import { useMarketReport } from '@/hooks/useMarketAnalysis';
import {
  DECISION_LABELS,
  EVIDENCE_SOURCE_LABELS,
  EVIDENCE_STATUS_KEY_LABELS,
  MOMENTUM_SIGNAL_LABELS,
  SECTOR_SOURCE_LABELS,
  REGIME_LABELS,
  REPORT_STATUS_LABELS,
  SECTION_ROLE_LABELS,
  SIGNAL_RULE_LABELS,
  type MarketReportDetail,
} from '@/types/marketAnalysis';
import {
  formatKst,
  formatSignalValues,
  formatUsd,
  signalArrow,
  translateSkipReason,
  decisionGateNotes,
} from '@/utils/marketAnalysis';
import { BackButton, Card, Empty, ErrorBox, Loading } from './parts';
import DecisionEvidence from './DecisionEvidence';

interface ReportDetailProps {
  id: number;
  onBack: () => void;
}

const ReportDetail = ({ id, onBack }: ReportDetailProps) => {
  const query = useMarketReport(id);
  if (query.isLoading) return <Loading />;
  if (query.isError) return <ErrorBox error={query.error} fallback="리포트를 불러오지 못했습니다." />;
  const r = query.data;
  if (!r) return null;
  const h = r.header_facts;

  return (
    <div className="space-y-4">
      <BackButton onClick={onBack} />
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold text-fg">
          {r.name ?? r.symbol} <span className="text-sm font-normal text-fg-muted">{r.symbol}</span>
        </h2>
        <Badge tone={r.status === 'done' ? 'success' : r.status === 'failed' ? 'danger' : 'warning'}>
          {REPORT_STATUS_LABELS[r.status] ?? r.status}
        </Badge>
        {r.provisional && <Badge tone="warning">장중 미확정</Badge>}
        <span className="text-sm text-fg-muted">
          {r.trade_date} · 체제 {r.regime ? (REGIME_LABELS[r.regime] ?? r.regime) : '-'} · 비용{' '}
          {formatUsd(r.cost_usd)}
        </span>
      </div>

      <Card title="머리 사실 (도구 결과 그대로)">
        {h ? (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm md:grid-cols-4">
            <div><dt className="text-xs text-fg-muted">현재가</dt><dd className="tabular-nums">{h.price ?? '데이터 없음'}</dd></div>
            <div><dt className="text-xs text-fg-muted">등락률</dt><dd className="tabular-nums">{h.change_rate ? `${h.change_rate}%` : '데이터 없음'}</dd></div>
            <div><dt className="text-xs text-fg-muted">거래량</dt><dd className="tabular-nums">{h.volume ?? '데이터 없음'}</dd></div>
            <div><dt className="text-xs text-fg-muted">조회 시각</dt><dd>{h.as_of ?? '-'}</dd></div>
          </dl>
        ) : (
          <Empty>데이터 없음</Empty>
        )}
        {/* 신호 값은 scan_signals 결과 그대로 (Design §9.4 머리 사실 "신호 값", G3) */}
        <ul className="mt-3 space-y-1 text-sm">
          {r.signals.map((s, i) => {
            const values = formatSignalValues(s.values);
            return (
              <li key={`${s.rule}-${i}`} className="flex flex-wrap items-center gap-2">
                <Badge tone="brand">
                  {SIGNAL_RULE_LABELS[s.rule ?? ''] ?? s.rule} {signalArrow(s.direction)}
                  {values && <span className="ml-1 font-normal tabular-nums">{values}</span>}
                  {s.provisional && <span className="ml-1 font-normal">· 미확정</span>}
                </Badge>
              </li>
            );
          })}
        </ul>
      </Card>

      <JudgementFactsCard h={h} />

      <Card title="핵심 요약">
        {r.summary ? <MarkdownRenderer content={r.summary} /> : <Empty>데이터 없음</Empty>}
      </Card>

      <Card title="투자 시나리오">
        {r.strategy ? <MarkdownRenderer content={r.strategy} /> : <Empty>데이터 없음</Empty>}
      </Card>

      <Card title="섹션">
        <div className="space-y-2">
          {r.sections.map((s) => {
            const ok = s.status === 'done' && !!s.content?.trim();
            return (
              <details key={s.role} className="rounded-md border border-border px-3 py-2">
                <summary className="cursor-pointer text-sm font-medium text-fg">
                  {SECTION_ROLE_LABELS[s.role] ?? s.role}
                  {!ok && <span className="ml-2 text-xs text-warning">데이터 없음</span>}
                </summary>
                <div className="mt-2 text-sm">
                  {ok ? <MarkdownRenderer content={s.content as string} /> : <p className="text-fg-muted">데이터 없음</p>}
                </div>
              </details>
            );
          })}
        </div>
      </Card>

      <Card title="근거">
        {r.evidence.length === 0 ? (
          <Empty>근거 기록이 없습니다.</Empty>
        ) : (
          <ul className="space-y-1 text-sm">
            {r.evidence.map((e, i) => (
              <li key={`${e.tool}-${i}`}>
                <details>
                  <summary className="cursor-pointer">
                    <span className="font-medium">{EVIDENCE_SOURCE_LABELS[e.source] ?? e.source}</span>{' '}
                    <code className="text-xs">{e.tool}</code>{' '}
                    <span className="text-xs text-fg-muted">{formatKst(e.fetched_at)}</span>
                    {e.is_error && (
                      <Badge tone="danger" className="ml-2">
                        오류
                      </Badge>
                    )}
                  </summary>
                  <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-surface-sunken p-2 text-xs whitespace-pre-wrap">
                    {e.payload ?? '데이터 없음'}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="판단">
        {r.decisions.length === 0 ? (
          <Empty>이 리포트로 내린 판단이 없습니다.</Empty>
        ) : (
          <ul className="space-y-2 text-sm">
            {r.decisions.map((d) => (
              <li key={d.id} className="rounded-md border border-border px-3 py-2">
                <p className="flex flex-wrap items-center gap-2">
                  <Badge tone={d.decision === 'enter' ? 'success' : 'neutral'}>
                    {DECISION_LABELS[d.decision] ?? d.decision}
                  </Badge>
                  <span className="text-fg-muted">점수 {d.score ?? '-'}</span>
                </p>
                {d.rationale && <p className="mt-1 whitespace-pre-wrap">{d.rationale}</p>}
                {translateSkipReason(d.skip_reason).map((t) => (
                  <p key={t} className="mt-1 text-xs text-warning">{t}</p>
                ))}
                {decisionGateNotes(d).map((n) => (
                  <p key={n} className="mt-1 text-xs text-warning">{n}</p>
                ))}
                <DecisionEvidence decision={d} showRationale={false} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
};

type HeaderFacts = NonNullable<MarketReportDetail['header_facts']>;

const streakText = (n: number | null | undefined): string => {
  if (n === null || n === undefined) return '데이터 없음';
  if (n === 0) return '순매수·순매도 없음';
  return n > 0 ? `연속 순매수 ${n}일` : `연속 순매도 ${-n}일`;
};

const pct = (v: string | null | undefined): string => (v ? `${Number(v) > 0 ? '+' : ''}${v}%` : '데이터 없음');

/** ma-judgement-criteria §6.1 — 서버가 계산한 판단 사실 (이전 리포트에는 없다) */
const JudgementFactsCard = ({ h }: { h: HeaderFacts | null }) => {
  const f = h?.judgement_facts;
  if (!h || !f) return null;
  const sector = h.sector;
  const sectorText = sector?.name
    ? `${sector.name} (${SECTOR_SOURCE_LABELS[sector.source] ?? sector.source})`
    : '미확인';
  const rows: [string, string][] = [
    ['섹터', sectorText],
    ['종가', f.close ?? '데이터 없음'],
    ['20일선 대비', pct(f.gap_ma20_pct)],
    ['20일선 기울기', pct(f.ma20_slope_pct)],
    ['거래량 배수', f.volume_ratio ? `${f.volume_ratio}배` : '데이터 없음'],
    ['외국인+기관', streakText(f.smart_streak)],
    [
      '고점',
      f.near_high_pct ? `최근 ${f.high_n_bars ?? '-'}봉 고점 대비 ${f.near_high_pct}%` : '데이터 없음',
    ],
    ['업종 20봉 / 시장', `${pct(f.sector_change_20d)} / ${pct(f.board_change_20d)}`],
  ];
  const gate =
    h.trend_gate === true ? '추세 게이트 걸림' : h.trend_gate === false ? '추세 게이트 통과' : '추세 게이트 판정 불가';
  return (
    <Card title="판단 사실 (서버 계산)">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm md:grid-cols-4">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-fg-muted">{label}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        {(h.signals_code ?? []).length > 0 ? (
          (h.signals_code ?? []).map((code) => (
            <Badge key={code} tone="brand">
              {MOMENTUM_SIGNAL_LABELS[code] ?? code}
            </Badge>
          ))
        ) : (
          <span className="text-fg-muted">서버 판정 모멘텀 신호 없음</span>
        )}
        <Badge tone={h.trend_gate ? 'danger' : 'neutral'}>{gate}</Badge>
        {h.overheated && <Badge tone="warning">과열</Badge>}
      </div>
      {h.evidence_status && (
        <p className="mt-2 flex flex-wrap gap-x-3 text-xs text-fg-subtle">
          {Object.entries(h.evidence_status).map(([key, status]) => (
            <span key={key}>{`${EVIDENCE_STATUS_KEY_LABELS[key] ?? key} ${status}`}</span>
          ))}
        </p>
      )}
    </Card>
  );
};

export default ReportDetail;
