// Design Ref: sub-agent-reference-integrity §5.1 — 삭제된 하위 에이전트 안내 문구.
import type { AgentUsageItem } from '@/types/agentBuilder';

/** 실행에서 뺀 하위 에이전트 안내. 없으면 null (구 서버 응답은 필드가 없다). */
export const missingSubAgentsNotice = (names: string[] | null | undefined): string | null =>
  names && names.length
    ? `삭제되어 사용하지 않은 하위 에이전트: ${names.join(', ')}`
    : null;

export const DELETED_SUB_AGENT_HINT =
  '삭제된 에이전트는 실행할 때 제외됩니다. 제거하거나 다른 에이전트로 바꿔 주세요.';

/** 배지를 둘 자리가 없는 목록용 이름. */
export const subAgentLabel = (name: string, deleted: boolean | undefined): string =>
  deleted ? `${name} (삭제됨)` : name;

const MAX_USAGE_NAMES = 5;

/** 삭제 확인창의 내 에이전트 이름 — 5개까지, 나머지는 수로. */
export const ownedUsageNames = (owned: AgentUsageItem[]): string => {
  const names = owned.slice(0, MAX_USAGE_NAMES).map((a) => a.name).join(', ');
  const rest = owned.length - MAX_USAGE_NAMES;
  return rest > 0 ? `${names} 외 ${rest}개` : names;
};
