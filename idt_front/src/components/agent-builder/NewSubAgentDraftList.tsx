import type { NewSubAgentDraft } from '@/types/agentBuilder';

interface NewSubAgentDraftListProps {
  drafts: NewSubAgentDraft[];
  /** 도구 id → 화면 이름 */
  toolName: (toolId: string) => string;
  onRemove: (index: number) => void;
}

/**
 * 저장 시 함께 만들 하위 에이전트 초안 목록 (wizard-role-subagents §5.2, FR-07).
 *
 * 위저드 역할 분담에서 온 초안을 서브에이전트 섹션 안에 보여준다. 이름·지침·도구
 * 편집은 하지 않고 빼기만 한다 — 세부 수정은 저장 후 각 에이전트 편집에서.
 */
const NewSubAgentDraftList = ({ drafts, toolName, onRemove }: NewSubAgentDraftListProps) => (
  <ul className="space-y-2">
    {drafts.map((draft, index) => (
      <li
        key={`${draft.name}-${index}`}
        className="rounded-xl border border-dashed border-violet-200 bg-violet-50/40 px-4 py-2.5"
      >
        <span className="flex items-center gap-2">
          <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-zinc-700">
            {draft.name}
          </span>
          <span className="rounded-full bg-violet-100 px-2 py-0.5 text-[11px] font-medium text-violet-600">
            저장 시 생성
          </span>
          <button
            type="button"
            onClick={() => onRemove(index)}
            aria-label={`${draft.name} 빼기`}
            className="rounded-lg px-2 py-1 text-[12px] font-medium text-zinc-400 transition-colors hover:bg-red-50 hover:text-red-500"
          >
            빼기
          </button>
        </span>
        {draft.description && (
          <span className="mt-0.5 block truncate text-[12px] text-zinc-500">
            {draft.description}
          </span>
        )}
        <span className="mt-1.5 flex flex-wrap gap-1">
          {draft.toolIds.map((id) => (
            <span
              key={id}
              className="rounded-full bg-white px-2 py-0.5 text-[11px] text-zinc-600 ring-1 ring-zinc-200"
            >
              {toolName(id)}
            </span>
          ))}
        </span>
      </li>
    ))}
  </ul>
);

export default NewSubAgentDraftList;
