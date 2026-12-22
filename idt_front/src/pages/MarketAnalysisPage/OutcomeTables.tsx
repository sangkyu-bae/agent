// ma-outcome-tracking §5.3 — '판단 후 성과' 카드 안의 표: 기준별 그룹 · 판단 장치 비교 · 놓친 기회/회피한 손실.
// 숫자와 건수만 보인다. 기준을 바꾸라는 문구는 넣지 않는다.
import {
  MACRO_MODE_LABELS,
  OUTCOME_AXIS_LABELS,
  OUTCOME_RR_LABELS,
  REGIME_LABELS,
  SHADOW_DEVICE_LABELS,
  SIGNAL_RULE_LABELS,
  SKIP_REASON_LABELS,
  type OutcomeAxis,
  type OutcomeDevice,
  type OutcomeExtreme,
  type OutcomeGroup,
} from '@/types/marketAnalysis';
import { formatPctPoint, formatRate } from '@/utils/marketAnalysis';
import { Table, Td, Th } from './parts';

const reasonLabel = (code: string) => SKIP_REASON_LABELS[code] ?? code;

/** 그룹 키를 기준에 맞는 한글 이름으로 */
const groupLabel = (axis: OutcomeAxis, key: string): string => {
  if (axis === 'reason') return reasonLabel(key);
  if (axis === 'signal') return SIGNAL_RULE_LABELS[key] ?? key;
  if (axis === 'rr') return OUTCOME_RR_LABELS[key] ?? key;
  if (axis === 'score') return key === 'none' ? '점수 없음' : `${key}점`;
  return key === 'unknown' ? '체제 미확인' : (REGIME_LABELS[key] ?? key);
};

const upRate = (value: number | null) => (value === null ? '-' : `${value.toFixed(1)}%`);

const ShortMark = ({ group }: { group: OutcomeGroup }) =>
  group.sample_short ? (
    <span className="ml-1 text-xs text-fg-subtle">
      · <span>표본 부족</span>
    </span>
  ) : null;

export const GroupTable = ({ axis, groups }: { axis: OutcomeAxis; groups: OutcomeGroup[] }) => {
  const label = `${OUTCOME_AXIS_LABELS[axis]}별 성과`;
  if (groups.length === 0) {
    return <p className="text-fg-muted">이 기준으로 측정된 판단이 없습니다.</p>;
  }
  return (
    <Table label={label}>
      <thead>
        <tr>
          <Th>구분</Th>
          <Th right>건수</Th>
          {axis === 'reason' && <Th right>이 사유만</Th>}
          <Th right>중앙값</Th>
          <Th right>평균</Th>
          <Th right>상승 비율</Th>
          <Th right>지수 대비(중앙값)</Th>
        </tr>
      </thead>
      <tbody>
        {groups.map((g) => (
          <tr key={g.key}>
            <Td>
              {groupLabel(axis, g.key)}
              <ShortMark group={g} />
            </Td>
            <Td right>{g.n}</Td>
            {axis === 'reason' && <Td right>{g.only_n ?? '-'}</Td>}
            <Td right>{formatRate(g.median)}</Td>
            <Td right>{formatRate(g.avg)}</Td>
            <Td right>{upRate(g.up_rate)}</Td>
            <Td right>{formatPctPoint(g.excess_median)}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
};

const sideCell = (group: OutcomeGroup) =>
  group.n === 0 ? '-' : `${group.n}건 · ${formatRate(group.median)}`;

export const OutcomeDeviceTable = ({ devices }: { devices: OutcomeDevice[] }) => {
  if (devices.length === 0) return null;
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-fg-muted">판단 장치 (막힘 대상과 해당 없음의 결과)</p>
      <Table label="판단 장치별 성과">
        <thead>
          <tr>
            <Th>판단 장치</Th>
            <Th>모드</Th>
            <Th right>막힘 대상 (건수 · 중앙값)</Th>
            <Th right>해당 없음 (건수 · 중앙값)</Th>
          </tr>
        </thead>
        <tbody>
          {devices.map((d) => (
            <tr key={d.id}>
              <Td>
                {SHADOW_DEVICE_LABELS[d.id] ?? d.id}
                <ShortMark group={d.blocked} />
              </Td>
              <Td>{MACRO_MODE_LABELS[d.mode] ?? d.mode}</Td>
              <Td right>{sideCell(d.blocked)}</Td>
              <Td right>{sideCell(d.clear)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <p className="text-xs text-fg-subtle">
        막힘 대상 = 그 장치가 막았거나 켜면 막을 판단. 장치 기록이 없는 판단은 양쪽 모두에서 뺍니다. 표본 부족은 막힘 대상 20건 미만.
      </p>
    </div>
  );
};

const ExtremeList = ({ title, items }: { title: string; items: OutcomeExtreme[] }) => (
  <section aria-label={title} className="min-w-0 flex-1 space-y-1">
    <p className="text-xs font-medium text-fg-muted">{title}</p>
    {items.length === 0 ? (
      <p className="text-fg-muted">해당 없음</p>
    ) : (
      <ul className="space-y-1">
        {items.map((e) => (
          <li key={e.decision_id}>
            <span className="font-medium">{e.name ?? e.symbol}</span>{' '}
            <span className="text-xs text-fg-muted">{e.symbol}</span> · {e.horizon}거래일 ·{' '}
            {formatRate(e.return_pct)}
            {e.reasons.length > 0 && (
              <span className="text-xs text-fg-muted"> · {e.reasons.map(reasonLabel).join(', ')}</span>
            )}
          </li>
        ))}
      </ul>
    )}
  </section>
);

export const ExtremeLists = ({
  missed,
  avoided,
}: {
  missed: OutcomeExtreme[];
  avoided: OutcomeExtreme[];
}) => (
  <div className="flex flex-wrap gap-4">
    <ExtremeList title="놓친 기회 (보류 뒤 오른 종목)" items={missed} />
    <ExtremeList title="회피한 손실 (보류 뒤 내린 종목)" items={avoided} />
  </div>
);
