import { useState } from 'react';
import LoadingButton from '@/components/common/LoadingButton';
import type { PipelineRole, PipelineRolePlan } from '@/types/agentPipeline';

interface RolesStepProps {
  /** 서버가 제안한(또는 확정한) 역할 계획. */
  plan: PipelineRolePlan;
  /** 도구 id → 화면 이름 (카탈로그 기준, 없으면 id 그대로). */
  toolName: (toolId: string) => string;
  isPending: boolean;
  /** 프롬프트 단계 진입 후 읽기 전용 이력 표시. */
  locked?: boolean;
  /** 남은 담당으로 진행한다 — 서버가 다시 검증한다(LLM 재계획 없음). */
  onConfirm: (roles: PipelineRole[]) => void;
  /** 나누지 않고 하나의 에이전트로 진행한다. */
  onDecline: () => void;
  /** wizard-existing-subagent-recommend: 이미 연결한 기존 에이전트 이름 (읽기 전용). */
  existingNames?: string[];
}

const MIN_ROLES = 2;

const ToolChips = ({ ids, toolName }: { ids: string[]; toolName: (id: string) => string }) => (
  <span className="mt-2 flex flex-wrap gap-1.5">
    {ids.map((id) => (
      <span
        key={id}
        className="rounded-full bg-zinc-100 px-2 py-0.5 text-[11.5px] font-medium text-zinc-600"
      >
        {toolName(id)}
      </span>
    ))}
  </span>
);

/**
 * 역할 분담 확인 카드 (wizard-role-subagents Design §5.1).
 *
 * 서버가 계획한 담당(최대 3)과 이 에이전트(부모)가 맡을 결과물 도구를 보여준다.
 * 사용자는 담당을 빼거나, 나누지 않거나, 그대로 진행할 수 있다. 세부 수정은
 * 저장 후 각 에이전트 편집에서 한다(Plan FR-07).
 */
const RolesStep = ({
  plan,
  toolName,
  isPending,
  locked = false,
  onConfirm,
  onDecline,
  existingNames = [],
}: RolesStepProps) => {
  const [removed, setRemoved] = useState<string[]>([]);
  const kept = plan.roles.filter((r) => !removed.includes(r.name));
  // wizard-tool-dependencies §5.1 — 담당에 배정되지 않은 수집 도구는 따로 보인다.
  const directTools = plan.direct_tool_ids ?? [];
  const parentTools = [
    ...plan.parent_tool_ids.filter((id) => !directTools.includes(id)),
    ...plan.roles.filter((r) => removed.includes(r.name)).flatMap((r) => r.tool_ids),
  ];

  return (
    <div className="space-y-4">
      <div>
        <div className="flex items-center justify-between">
          <h2 className="text-[15px] font-semibold text-zinc-900">역할 분담</h2>
          {locked && (
            <span className="text-[12.5px] font-medium text-violet-500">✓ 확정</span>
          )}
        </div>
        {!locked && (
          <p className="mt-1 text-[12.5px] text-zinc-500">
            {plan.mode === 'explicit'
              ? '요청하신 담당으로 나눴어요'
              : '도구가 여러 곳에 걸쳐 있어요. 역할로 나눌까요?'}
          </p>
        )}
      </div>

      {existingNames.length > 0 && (
        <p className="text-[12.5px] text-zinc-600">
          기존 에이전트: {existingNames.join(', ')}
        </p>
      )}

      {plan.note && (
        <div
          role="status"
          className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12.5px] text-amber-800"
        >
          {plan.note}
        </div>
      )}

      <ul className="space-y-2">
        {kept.map((role) => (
          <li
            key={role.name}
            className="rounded-2xl border border-zinc-200 bg-white p-4"
          >
            <span className="flex items-start gap-2">
              <span className="min-w-0 flex-1">
                <span className="block text-[13.5px] font-medium text-zinc-900">
                  {role.name}
                </span>
                {role.description && (
                  <span className="mt-0.5 block text-[12px] leading-relaxed text-zinc-500">
                    {role.description}
                  </span>
                )}
              </span>
              {!locked && (
                <button
                  type="button"
                  onClick={() => setRemoved((prev) => [...prev, role.name])}
                  disabled={isPending}
                  aria-label={`${role.name} 빼기`}
                  className="rounded-lg px-2 py-1 text-[12px] font-medium text-zinc-400 transition-colors hover:bg-red-50 hover:text-red-500 disabled:cursor-not-allowed"
                >
                  빼기
                </button>
              )}
            </span>
            <ToolChips ids={role.tool_ids} toolName={toolName} />
          </li>
        ))}
        <li className="rounded-2xl border border-dashed border-violet-200 bg-violet-50/40 p-4">
          <span className="block text-[13.5px] font-medium text-zinc-900">
            이 에이전트 (결과 정리)
          </span>
          <span className="mt-0.5 block text-[12px] text-zinc-500">
            각 담당의 결과를 모아 최종 결과물을 만듭니다
          </span>
          <ToolChips ids={parentTools} toolName={toolName} />
          {directTools.length > 0 && (
            <span className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[11.5px] font-medium text-zinc-500">직접 사용:</span>
              <ToolChips ids={directTools} toolName={toolName} />
            </span>
          )}
        </li>
      </ul>

      {!locked && kept.length < MIN_ROLES && (
        <p className="text-[12px] text-zinc-500">
          담당이 2개보다 적으면 나누지 않고 진행합니다
        </p>
      )}

      {!locked && (
        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onDecline}
            disabled={isPending}
            className="rounded-xl border border-zinc-200 bg-zinc-50 px-4 py-2.5 text-[13.5px] font-medium text-zinc-600 transition-all hover:border-zinc-300 hover:bg-zinc-100 disabled:cursor-not-allowed"
          >
            나누지 않기
          </button>
          <LoadingButton
            isPending={isPending}
            pendingText="프롬프트 만드는 중…"
            onClick={() => onConfirm(kept.length >= MIN_ROLES ? kept : [])}
            className="flex items-center justify-center rounded-xl bg-violet-600 px-4 py-2.5 text-[13.5px] font-medium text-white shadow-sm transition-all hover:bg-violet-700 active:scale-95 disabled:opacity-60"
          >
            이대로 진행
          </LoadingButton>
        </div>
      )}
    </div>
  );
};

export default RolesStep;
