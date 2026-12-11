import { SUB_AGENT_SOURCE_LABEL } from '@/types/agentPipeline';
import type { PipelineSubAgentSuggestion } from '@/types/agentPipeline';

interface ExistingAgentSuggestionsProps {
  /** 서버가 이름·설명만 보고 고른 기존 에이전트 (최대 3). */
  suggestions: PipelineSubAgentSuggestion[];
  /** 사용자가 체크한 agent_id. 기본은 비어 있다(체크 해제로 제안). */
  selectedIds: string[];
  /** 도구 확정 이후 — 체크 묶음 대신 연결 개수 한 줄만 보인다. */
  locked?: boolean;
  onToggle: (agentId: string) => void;
}

const sourceLabel = (sourceType: string): string | null =>
  SUB_AGENT_SOURCE_LABEL[sourceType as keyof typeof SUB_AGENT_SOURCE_LABEL] ??
  null;

/**
 * 쓸 만한 기존 에이전트 체크 묶음 (wizard-existing-subagent-recommend Design §5.1).
 *
 * 체크한 항목은 복사가 아니라 참조로 붙는다 — 그래서 원본 변경이 전파된다는
 * 안내를 함께 보인다. 추천이 없으면 섹션 자체를 숨긴다.
 */
const ExistingAgentSuggestions = ({
  suggestions,
  selectedIds,
  locked = false,
  onToggle,
}: ExistingAgentSuggestionsProps) => {
  if (locked) {
    const count = suggestions.filter((s) => selectedIds.includes(s.agent_id)).length;
    if (count === 0) return null;
    return (
      <p className="text-[12.5px] text-zinc-500">기존 에이전트 {count}개 연결</p>
    );
  }
  if (suggestions.length === 0) return null;

  return (
    <div className="space-y-2">
      <h3 className="text-[13.5px] font-semibold text-zinc-900">
        쓸 만한 기존 에이전트
      </h3>
      <ul className="space-y-2">
        {suggestions.map((s) => {
          const label = sourceLabel(s.source_type);
          return (
            <li key={s.agent_id}>
              <label className="flex cursor-pointer items-start gap-3 rounded-2xl border border-zinc-200 bg-white p-4 transition-all hover:border-zinc-300">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(s.agent_id)}
                  onChange={() => onToggle(s.agent_id)}
                  aria-label={s.name}
                  className="mt-1 h-4 w-4 accent-violet-600"
                />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2">
                    <span className="text-[13.5px] font-medium text-zinc-900">
                      {s.name}
                    </span>
                    {label && (
                      <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-[11px] font-medium text-zinc-600">
                        {label}
                      </span>
                    )}
                  </span>
                  {s.description && (
                    <span className="mt-0.5 block text-[12px] leading-relaxed text-zinc-500">
                      {s.description}
                    </span>
                  )}
                  {s.task && (
                    <span className="mt-1 block text-[12px] text-zinc-600">
                      맡길 일: {s.task}
                    </span>
                  )}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      <p className="text-[12px] text-zinc-500">
        체크하면 하위 에이전트로 붙습니다. 원본이 바뀌면 이 에이전트 동작도 바뀝니다.
      </p>
    </div>
  );
};

export default ExistingAgentSuggestions;
