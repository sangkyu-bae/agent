import { useState } from 'react';
import Modal from '@/components/common/Modal';
import { useMyAgents, usePublishAgent } from '@/hooks/useAgentStore';
import { useUpdateKbScope } from '@/hooks/useKnowledgeBases';
import { useAuthStore } from '@/store/authStore';
import type { MyAgentSummary, PublishAgentRequest } from '@/types/agentStore';
import type { KbScopeTooNarrowDetail } from '@/types/knowledgeBase';
import { kbScopeTooNarrow } from '@/utils/kbScope';

interface PublishAgentModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const PublishAgentModal = ({ isOpen, onClose }: PublishAgentModalProps) => {
  const { data } = useMyAgents({ filter: 'owned' });
  const publishMutation = usePublishAgent();

  const scopeMutation = useUpdateKbScope();

  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [visibility, setVisibility] = useState<'public' | 'department'>('public');
  // kb-scope-publish-sync §5.2 — 공개가 KB 범위로 막혔을 때의 확인 단계
  const [kbStep, setKbStep] = useState<KbScopeTooNarrowDetail | null>(null);
  const [kbDeptId, setKbDeptId] = useState('');
  const [widenError, setWidenError] = useState<string | null>(null);

  if (!isOpen) return null;

  const privateAgents =
    data?.agents.filter((a: MyAgentSummary) => a.visibility === 'private') ?? [];

  const reset = () => {
    setSelectedAgentId(null);
    setVisibility('public');
    setKbStep(null);
    setWidenError(null);
  };

  // Analysis G-3 — 취소로 닫아도 다음에 열 때 이전 확인 단계가 남지 않게
  const handleClose = () => {
    reset();
    onClose();
  };

  const clearKbStep = () => {
    setKbStep(null);
    setWidenError(null);
  };

  const publish = (body: PublishAgentRequest) => {
    if (!selectedAgentId) return;
    publishMutation.mutate(
      { agentId: selectedAgentId, body },
      {
        onSuccess: () => {
          reset();
          onClose();
        },
        onError: (err) => {
          const narrow = kbScopeTooNarrow(err);
          setKbStep(narrow);
          setKbDeptId(narrow?.target_department_id ?? '');
        },
      },
    );
  };

  const handlePublish = () => publish({ visibility });

  // 확인 → KB 를 차례로 넓히고 같은 공개를 다시 보낸다 (사람이 확정 — 자동 확장 아님)
  const handleWiden = async () => {
    if (!kbStep) return;
    const deptId = kbStep.required_scope === 'DEPARTMENT' ? kbDeptId : null;
    setWidenError(null);
    try {
      for (const kb of kbStep.kbs) {
        await scopeMutation.mutateAsync({
          kbId: kb.kb_id,
          body: { scope: kbStep.required_scope, department_id: deptId },
        });
      }
    } catch (err) {
      setWidenError(err instanceof Error ? err.message : '지식베이스 범위를 바꾸지 못했습니다');
      return;
    }
    publish(
      visibility === 'department' && deptId
        ? { visibility, department_id: deptId }
        : { visibility },
    );
  };

  const canWiden = !!kbStep && kbStep.kbs.every((kb) => kb.can_change);
  const needsDept =
    !!kbStep && kbStep.required_scope === 'DEPARTMENT' && !kbStep.target_department_id;

  return (
    <Modal
      title="내 에이전트 스토어 등록"
      size="lg"
      onClose={handleClose}
      footer={
        <>
          <button
            onClick={handleClose}
            className="rounded-xl border border-zinc-200 bg-zinc-50 px-5 py-2.5 text-[13.5px] font-medium text-zinc-600 transition-all hover:border-zinc-300 hover:bg-zinc-100"
          >
            취소
          </button>
          {kbStep ? (
            canWiden && (
              <button
                onClick={handleWiden}
                disabled={
                  (needsDept && !kbDeptId) || scopeMutation.isPending || publishMutation.isPending
                }
                className="rounded-xl bg-violet-600 px-5 py-2.5 text-[13.5px] font-medium text-white shadow-sm transition-all hover:bg-violet-700 active:scale-95 disabled:opacity-50"
              >
                넓히고 공개
              </button>
            )
          ) : (
            <button
              onClick={handlePublish}
              disabled={!selectedAgentId || publishMutation.isPending}
              className="rounded-xl bg-violet-600 px-5 py-2.5 text-[13.5px] font-medium text-white shadow-sm transition-all hover:bg-violet-700 active:scale-95 disabled:opacity-50"
            >
              {publishMutation.isPending ? '등록 중...' : '등록하기'}
            </button>
          )}
        </>
      }
    >
      {/* Agent selection */}
      <section>
        <h3 className="text-[11.5px] font-semibold uppercase tracking-widest text-violet-500">
          등록할 에이전트 선택
        </h3>
        <p className="mt-1 text-[12px] text-zinc-400">
          비공개(private) 에이전트만 표시됩니다
        </p>
        <div className="mt-3 max-h-48 space-y-2 overflow-y-auto">
          {privateAgents.length === 0 ? (
            <p className="py-4 text-center text-[13px] text-zinc-400">
              등록 가능한 에이전트가 없습니다
            </p>
          ) : (
            privateAgents.map((agent: MyAgentSummary) => (
              <label
                key={agent.agent_id}
                className={`flex cursor-pointer items-center gap-3 rounded-xl border p-3 transition-all ${
                  selectedAgentId === agent.agent_id
                    ? 'border-violet-400 bg-violet-50'
                    : 'border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50'
                }`}
              >
                <input
                  type="radio"
                  name="publish-agent"
                  checked={selectedAgentId === agent.agent_id}
                  onChange={() => {
                    setSelectedAgentId(agent.agent_id);
                    clearKbStep();
                  }}
                  className="accent-violet-600"
                />
                <div>
                  <p className="text-[13.5px] font-medium text-zinc-800">
                    {agent.name}
                  </p>
                  <p className="mt-0.5 text-[12px] text-zinc-400">
                    {agent.description || '설명 없음'}
                  </p>
                </div>
              </label>
            ))
          )}
        </div>
      </section>

      {/* Visibility */}
      <section className="mt-6">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-widest text-violet-500">
          공개 범위
        </h3>
        <div className="mt-3 space-y-2">
          <label
            className={`flex cursor-pointer items-center gap-3 rounded-xl border p-3 transition-all ${
              visibility === 'public'
                ? 'border-violet-400 bg-violet-50'
                : 'border-zinc-200 hover:border-zinc-300'
            }`}
          >
            <input
              type="radio"
              name="visibility"
              checked={visibility === 'public'}
              onChange={() => {
                setVisibility('public');
                clearKbStep();
              }}
              className="accent-violet-600"
            />
            <div>
              <p className="text-[13.5px] font-medium text-zinc-800">전체 공개</p>
              <p className="text-[12px] text-zinc-400">모든 사용자가 볼 수 있습니다</p>
            </div>
          </label>
          <label
            className={`flex cursor-pointer items-center gap-3 rounded-xl border p-3 transition-all ${
              visibility === 'department'
                ? 'border-violet-400 bg-violet-50'
                : 'border-zinc-200 hover:border-zinc-300'
            }`}
          >
            <input
              type="radio"
              name="visibility"
              checked={visibility === 'department'}
              onChange={() => {
                setVisibility('department');
                clearKbStep();
              }}
              className="accent-violet-600"
            />
            <div>
              <p className="text-[13.5px] font-medium text-zinc-800">부서 공개</p>
              <p className="text-[12px] text-zinc-400">같은 부서 사용자만 볼 수 있습니다</p>
            </div>
          </label>
        </div>
      </section>

      {kbStep && (
        <KbScopeConfirm
          detail={kbStep}
          canWiden={canWiden}
          needsDept={needsDept}
          deptId={kbDeptId}
          onDeptChange={setKbDeptId}
        />
      )}

      {/* Error */}
      {widenError && <p className="mt-4 text-[12px] text-red-500">{widenError}</p>}
      {publishMutation.isError && !kbStep && (
        <p className="mt-4 text-[12px] text-red-500">
          {publishMutation.error.message}
        </p>
      )}
    </Modal>
  );
};

interface KbScopeConfirmProps {
  detail: KbScopeTooNarrowDetail;
  canWiden: boolean;
  needsDept: boolean;
  deptId: string;
  onDeptChange: (id: string) => void;
}

const KbScopeConfirm = ({ detail, canWiden, needsDept, deptId, onDeptChange }: KbScopeConfirmProps) => {
  const departments = useAuthStore((s) => s.user?.departments) ?? [];
  const target = detail.required_scope === 'PUBLIC' ? '전체 공개' : '부서 공개';
  return (
    <section className="mt-6 rounded-xl bg-amber-50 p-4 text-[12.5px] text-amber-900">
      {canWiden ? (
        <p>
          연결된 지식베이스 {detail.kbs.length}개를 &apos;{target}&apos; 범위로 넓혀야 공개할 수
          있습니다.
        </p>
      ) : (
        <p>
          다른 사용자의 지식베이스가 연결돼 있어 공개할 수 없습니다. 소유자에게 범위 변경을
          요청하세요.
        </p>
      )}
      <ul className="mt-2 list-disc pl-5">
        {detail.kbs.map((kb) => (
          <li key={kb.kb_id}>{kb.name}</li>
        ))}
      </ul>
      {canWiden && needsDept && departments.length === 0 && (
        <p className="mt-3 text-red-600">
          소속 부서가 없어 부서 공개로 넓힐 수 없습니다. 관리자에게 부서 등록을 요청하세요.
        </p>
      )}
      {canWiden && needsDept && departments.length > 0 && (
        <select
          aria-label="지식베이스를 공개할 부서"
          value={deptId}
          onChange={(e) => onDeptChange(e.target.value)}
          className="mt-3 w-full rounded-xl border border-amber-200 bg-white px-3 py-2 text-[13px]"
        >
          <option value="">부서를 선택하세요</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      )}
    </section>
  );
};

export default PublishAgentModal;
