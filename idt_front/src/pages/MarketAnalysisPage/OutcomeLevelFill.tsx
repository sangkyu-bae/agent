// ma-level-fill-outcome §5 — '판단 후 성과' 카드의 "서버 후보로 채웠다면" 영역.
// 가격 후보 장치가 채웠을 목표가·손절가에 실제로 닿았는지와, 가격 조건 통과·미통과 그룹의 수익률을 보인다.
// 판정은 바꾸지 않는다. 채움 판단이 없거나 응답에 블록이 없으면(이전 버전 서버) 그리지 않는다.
import {
  OUTCOME_FILL_GROUP_LABELS,
  OUTCOME_FILL_NOTE,
  OUTCOME_FILL_TITLE,
  type OutcomeFillReach,
  type OutcomeGroup,
  type OutcomeLevelFill as LevelFill,
} from '@/types/marketAnalysis';
import { outcomeGroupLine } from '@/utils/marketAnalysis';

interface OutcomeLevelFillProps {
  data: LevelFill | undefined;
}

const reachLine = (r: OutcomeFillReach) =>
  `목표 먼저 ${r.target} · 손절 먼저 ${r.stop} · 같은 날 ${r.both} · 미도달 ${r.none} · 판정 전 ${r.waiting} · 판정 불가 ${r.invalid}`;

const GroupLine = ({ label, group }: { label: string; group: OutcomeGroup }) => (
  <li className="text-fg-muted">
    {outcomeGroupLine(label, group)}
    {group.sample_short && <span className="ml-1 text-xs text-fg-subtle">· 표본 부족</span>}
  </li>
);

const OutcomeLevelFill = ({ data }: OutcomeLevelFillProps) => {
  if (!data || data.n === 0) return null;
  const backfilled = data.backfilled > 0 ? ` (그중 나중에 계산 ${data.backfilled}건)` : '';
  return (
    <section aria-label={OUTCOME_FILL_TITLE} className="space-y-1 border-t border-border pt-3">
      <p className="font-medium">
        {OUTCOME_FILL_TITLE} {data.n}건{backfilled}
      </p>
      <ul className="space-y-1">
        <li className="text-fg-muted">채운 가격 기준 도달: {reachLine(data.reach)}</li>
        <li className="text-fg-muted">그중 가격 조건 통과: {reachLine(data.reach_price_ok)}</li>
        <GroupLine label={OUTCOME_FILL_GROUP_LABELS.price_ok} group={data.price_ok} />
        <GroupLine label={OUTCOME_FILL_GROUP_LABELS.price_fail} group={data.price_fail} />
      </ul>
      <p className="text-xs text-fg-muted">※ {OUTCOME_FILL_NOTE}</p>
    </section>
  );
};

export default OutcomeLevelFill;
