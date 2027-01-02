import type { AgentUsages } from '@/types/agentBuilder';
import { ownedUsageNames } from '@/utils/subAgentReference';

interface AgentUsageWarningProps {
  usages: AgentUsages | undefined;
  isLoading: boolean;
  isError: boolean;
}

/**
 * 삭제 확인창의 사용처 안내 (sub-agent-reference-integrity §5.2).
 * 쓰는 곳이 없으면 아무것도 그리지 않는다. 다른 사람의 에이전트는 수만 온다.
 */
const AgentUsageWarning = ({ usages, isLoading, isError }: AgentUsageWarningProps) => {
  if (isLoading) {
    return (
      <p role="status" className="mt-3 text-[13px] text-zinc-500">
        사용 중인 에이전트를 확인하고 있습니다
      </p>
    );
  }
  if (isError) {
    return (
      <p className="mt-3 rounded-md border border-warning-border bg-warning-bg px-3 py-2 text-[13px] text-warning">
        사용 중인 에이전트를 확인하지 못했습니다. 다른 에이전트가 하위로 쓰고 있을 수 있습니다.
      </p>
    );
  }
  if (!usages || (usages.owned.length === 0 && usages.other_count === 0)) return null;

  return (
    <div className="mt-3 rounded-md border border-warning-border bg-warning-bg px-3 py-2 text-[13px] text-warning">
      <p>
        이 에이전트를 하위로 쓰는 에이전트가 있습니다. 삭제하면 그 에이전트들은 이 에이전트 없이
        실행됩니다.
      </p>
      <ul className="mt-1 list-disc pl-4">
        {usages.owned.length > 0 && (
          <li className="break-words">{`내 에이전트: ${ownedUsageNames(usages.owned)}`}</li>
        )}
        {usages.other_count > 0 && <li>{`다른 사람의 에이전트 ${usages.other_count}개`}</li>}
      </ul>
    </div>
  );
};

export default AgentUsageWarning;
