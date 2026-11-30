// macro-sector-brief §5 — 회차별 시장 브리프 카드 (대시보드 최신 · 회차 상세 공용).
// 강·약 업종은 서버가 설정 N 과 부호 조건으로 골라 준 목록(top/bottom)을 그대로 그린다.
import Badge from '@/components/ui/Badge';
import {
  BRIEF_STATUS_LABELS,
  MACRO_BASIS_LABELS,
  MACRO_BOARD_LABELS,
  MACRO_DOWNGRADE_LABELS,
  MACRO_MODE_LABELS,
  MACRO_SEVERITY_LABELS,
  type BriefRiskEvent,
  type BriefSectorPick,
  type MarketBriefView,
  type SectorStrengthRow,
} from '@/types/marketAnalysis';
import { formatPctPoint } from '@/utils/marketAnalysis';
import { Card, Empty, Table } from './parts';

interface MarketBriefCardProps {
  brief: MarketBriefView | null | undefined;
  emptyText: string;
}

const BOARDS = ['kospi', 'kosdaq'] as const;
const SEVERITY_TONE: Record<string, 'danger' | 'warning' | 'neutral'> = {
  high: 'danger',
  medium: 'warning',
};

const severityLabel = (s: string) => MACRO_SEVERITY_LABELS[s] ?? s;

// macro-brief-high-scope §5.1 — 강등 사유, 또는 high 가 일부 업종에만 감점될 때 그 업종
const riskNote = (e: BriefRiskEvent): string | null => {
  if (e.downgrade) {
    const from = severityLabel(e.raw_severity ?? 'high');
    const reason = MACRO_DOWNGRADE_LABELS[e.downgrade] ?? e.downgrade;
    return `${from}→${severityLabel(e.severity)} · ${reason}`;
  }
  const confirmed = e.confirmed_sectors;
  if (e.severity === 'high' && confirmed && confirmed.length < e.affected_sectors.length) {
    return confirmed.length > 0 ? `감점 업종: ${confirmed.join(', ')}` : null;
  }
  return null;
};

const downgradedCount = (brief: MarketBriefView) =>
  Object.values(brief.downgraded ?? {}).reduce((sum, n) => sum + n, 0);

const relOf = (p: BriefSectorPick, basis: string) =>
  basis === 'median' ? p.rel_median_pct : p.rel_pct;

const pct = (v: number | null | undefined) =>
  v === null || v === undefined ? '데이터 없음' : `${v > 0 ? '+' : ''}${v.toFixed(2)}%`;

const SectorLine = ({
  label,
  picks,
  basis,
}: {
  label: string;
  picks: Record<string, BriefSectorPick[]>;
  basis: string;
}) => (
  <div className="flex flex-wrap gap-x-4 gap-y-1">
    <span className="w-16 shrink-0 text-xs font-medium text-fg-subtle">{label}</span>
    {BOARDS.map((b) => (
      <span key={b} className="text-fg">
        <span className="text-xs text-fg-muted">{MACRO_BOARD_LABELS[b]} </span>
        {(picks[b] ?? []).length === 0
          ? '없음'
          : (picks[b] ?? []).map((p) => `${p.sector} ${formatPctPoint(relOf(p, basis))}`).join(' · ')}
      </span>
    ))}
  </div>
);

// 화면 확인(2026-11-30): 서버 순서(업종 코드 순)로는 강·약을 읽기 어렵다 — 시장별 순위 순, 순위 없는 행은 뒤로
const byBoardRank = (a: SectorStrengthRow, b: SectorStrengthRow) =>
  BOARDS.indexOf(a.board as (typeof BOARDS)[number]) - BOARDS.indexOf(b.board as (typeof BOARDS)[number]) ||
  (a.rank ?? Number.MAX_SAFE_INTEGER) - (b.rank ?? Number.MAX_SAFE_INTEGER);

const StrengthTable = ({ rows }: { rows: SectorStrengthRow[] }) => (
  <details className="mt-3">
    <summary className="cursor-pointer text-xs text-brand-600 hover:text-brand-700">전체 업종 강도</summary>
    <div className="mt-2">
      <Table label="업종 강도">
        <thead>
          <tr className="text-xs text-fg-muted">
            <th className="px-3 py-2">시장</th>
            <th className="px-3 py-2 text-right">순위</th>
            <th className="px-3 py-2">업종</th>
            <th className="px-3 py-2 text-right">등락</th>
            <th className="px-3 py-2 text-right">시장 대비</th>
            <th className="px-3 py-2 text-right">중앙값 대비</th>
            <th className="px-3 py-2">상태</th>
          </tr>
        </thead>
        <tbody>
          {[...rows].sort(byBoardRank).map((r) => (
            <tr key={`${r.board}-${r.code}`} className="border-t border-border">
              <td className="px-3 py-1.5">{MACRO_BOARD_LABELS[r.board] ?? r.board}</td>
              <td className="px-3 py-1.5 text-right tabular-nums">{r.rank ?? '-'}</td>
              <td className="px-3 py-1.5">{r.sector}</td>
              <td className="px-3 py-1.5 text-right tabular-nums">{pct(r.change_pct)}</td>
              <td className="px-3 py-1.5 text-right tabular-nums">{formatPctPoint(r.rel_pct)}</td>
              <td className="px-3 py-1.5 text-right tabular-nums">{formatPctPoint(r.rel_median_pct)}</td>
              <td className="px-3 py-1.5 text-xs text-fg-muted">
                {r.rank === null && r.change_pct !== null
                  ? '순위 제외'
                  : (BRIEF_STATUS_LABELS[r.status] ?? r.status)}
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
    </div>
  </details>
);

const BriefBody = ({ brief }: { brief: MarketBriefView }) => (
  <div className="space-y-2 text-sm">
    <p className="text-xs text-fg-muted">
      {brief.trade_date} · {BOARDS.map((b) => `${MACRO_BOARD_LABELS[b]} ${pct(brief.board_change[b])}`).join(' · ')}{' '}
      · {brief.bars}봉 · {MACRO_BASIS_LABELS[brief.basis] ?? brief.basis}
    </p>
    <SectorLine label="강한 업종" picks={brief.top} basis={brief.basis} />
    <SectorLine label="약한 업종" picks={brief.bottom} basis={brief.basis} />
    {brief.risk_events.length > 0 && (
      <ul className="space-y-1">
        {brief.risk_events.map((e) => {
          const note = riskNote(e);
          return (
            <li key={`${e.title}-${e.source_date}`} className="flex flex-wrap items-baseline gap-2">
              <Badge tone={SEVERITY_TONE[e.severity] ?? 'neutral'}>{severityLabel(e.severity)}</Badge>
              <span className="text-fg">{e.title}</span>
              <span className="text-xs text-fg-muted">
                {e.affected_sectors.join(', ')} · {e.source_date}
                {e.source ? ` · ${e.source}` : ''}
              </span>
              {note && <span className="basis-full pl-1 text-xs text-fg-subtle">{note}</span>}
            </li>
          );
        })}
      </ul>
    )}
    {brief.themes.length > 0 && (
      <p className="text-xs text-fg-muted">
        테마{' '}
        {brief.themes
          .map((t) => `${t.name} — ${t.sectors.join(', ')}${t.source_date ? ` (${t.source_date})` : ''}`)
          .join(' · ')}
      </p>
    )}
    {brief.summary && <p className="text-fg-secondary">{brief.summary}</p>}
    {downgradedCount(brief) > 0 && (
      <p className="text-xs text-fg-subtle">high 강등 {downgradedCount(brief)}건</p>
    )}
    {brief.llm_status !== 'OK' && (
      <p className="text-xs text-fg-subtle">
        검색 보강 없음 ({BRIEF_STATUS_LABELS[brief.llm_status] ?? brief.llm_status})
      </p>
    )}
    {brief.strengths && brief.strengths.length > 0 && <StrengthTable rows={brief.strengths} />}
  </div>
);

const MarketBriefCard = ({ brief, emptyText }: MarketBriefCardProps) => (
  <Card
    title="시장 브리프"
    label="시장 브리프"
    actions={
      brief ? (
        <div className="flex gap-1.5">
          {brief.provisional && <Badge tone="warning">장중 미확정</Badge>}
          <Badge tone={brief.mode === 'live' ? 'success' : 'neutral'}>
            {MACRO_MODE_LABELS[brief.mode] ?? brief.mode}
          </Badge>
        </div>
      ) : undefined
    }
  >
    {brief ? <BriefBody brief={brief} /> : <Empty>{emptyText}</Empty>}
  </Card>
);

export default MarketBriefCard;
