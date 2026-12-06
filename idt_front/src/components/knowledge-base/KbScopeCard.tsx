/**
 * KB 공개 범위 카드 + 변경 모달 (kb-scope-publish-sync Design §5.1)
 *
 * 소유자·ADMIN 만 변경 버튼을 본다. DEPARTMENT 는 내 소속 부서에서 고른다
 * (서버도 소속 부서만 받는다). 좁히기가 막히면 409 의 에이전트 목록을 보인다.
 */
import { useState } from 'react';
import Modal from '@/components/common/Modal';
import { useUpdateKbScope } from '@/hooks/useKnowledgeBases';
import { useAuthStore } from '@/store/authStore';
import { SCOPE_LABELS } from '@/types/collection';
import type { CollectionScope, KnowledgeBaseInfo } from '@/types/ragToolConfig';
import { kbScopeNarrowingBlocked } from '@/utils/kbScope';

const SCOPE_OPTIONS: { value: CollectionScope; label: string; hint: string }[] = [
  { value: 'PERSONAL', label: '개인', hint: '나만 볼 수 있습니다' },
  { value: 'DEPARTMENT', label: '부서 공개', hint: '선택한 부서 사용자가 볼 수 있습니다' },
  { value: 'PUBLIC', label: '전체 공개', hint: '모든 사용자가 볼 수 있습니다' },
];

const VISIBILITY_TEXT: Record<string, string> = {
  private: '비공개',
  department: '부서 공개',
  public: '전체 공개',
};

interface KbScopeCardProps {
  kb: KnowledgeBaseInfo;
}

const KbScopeCard = ({ kb }: KbScopeCardProps) => {
  const user = useAuthStore((s) => s.user);
  const [open, setOpen] = useState(false);
  const canChange = !!user && (user.role === 'admin' || user.id === kb.owner_id);
  const deptName = user?.departments?.find((d) => d.id === kb.department_id)?.name;
  const badge = SCOPE_LABELS[kb.scope];

  return (
    <section className="mt-4 rounded-2xl border border-zinc-200 bg-white p-5">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-[13.5px] font-semibold text-zinc-800">공개 범위</h3>
          <p className="mt-1 flex items-center gap-2 text-[12.5px] text-zinc-500">
            <span
              className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11.5px] font-semibold ${badge.bg} ${badge.color}`}
            >
              {badge.label}
            </span>
            {kb.scope === 'DEPARTMENT' && <span>{deptName ?? kb.department_id}</span>}
          </p>
        </div>
        {canChange && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="rounded-xl border border-zinc-200 px-4 py-2 text-[12.5px] font-medium text-zinc-600 transition-all hover:border-zinc-300 hover:bg-zinc-50"
          >
            공개 범위 변경
          </button>
        )}
      </div>
      {open && <KbScopeModal kb={kb} onClose={() => setOpen(false)} />}
    </section>
  );
};

const KbScopeModal = ({ kb, onClose }: { kb: KnowledgeBaseInfo; onClose: () => void }) => {
  const departments = useAuthStore((s) => s.user?.departments) ?? [];
  const mutation = useUpdateKbScope();
  const [scope, setScope] = useState<CollectionScope>(kb.scope);
  const [deptId, setDeptId] = useState(kb.department_id ?? '');
  const blocked = kbScopeNarrowingBlocked(mutation.error);
  const needsDept = scope === 'DEPARTMENT' && !deptId;

  const save = () =>
    mutation.mutate(
      {
        kbId: kb.kb_id,
        body: { scope, department_id: scope === 'DEPARTMENT' ? deptId : null },
      },
      { onSuccess: onClose },
    );

  return (
    <Modal
      title="공개 범위 변경"
      size="md"
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-zinc-200 bg-zinc-50 px-5 py-2.5 text-[13.5px] font-medium text-zinc-600 hover:bg-zinc-100"
          >
            취소
          </button>
          <button
            type="button"
            onClick={save}
            disabled={needsDept || mutation.isPending}
            className="rounded-xl bg-violet-600 px-5 py-2.5 text-[13.5px] font-medium text-white shadow-sm hover:bg-violet-700 disabled:opacity-50"
          >
            범위 저장
          </button>
        </>
      }
    >
      <div className="space-y-2">
        {SCOPE_OPTIONS.map((o) => (
          <label
            key={o.value}
            className={`flex cursor-pointer items-center gap-3 rounded-xl border p-3 ${
              scope === o.value ? 'border-violet-400 bg-violet-50' : 'border-zinc-200'
            }`}
          >
            <input
              type="radio"
              name="kb-scope"
              aria-label={`${o.label} — ${o.hint}`}
              checked={scope === o.value}
              onChange={() => setScope(o.value)}
              className="accent-violet-600"
            />
            <span className="text-[13.5px] font-medium text-zinc-800">{o.label}</span>
            <span className="text-[12px] text-zinc-400">{o.hint}</span>
          </label>
        ))}
      </div>
      {scope === 'DEPARTMENT' && (
        <select
          aria-label="공개할 부서"
          value={deptId}
          onChange={(e) => setDeptId(e.target.value)}
          className="mt-3 w-full rounded-xl border border-zinc-200 px-3 py-2 text-[13px]"
        >
          <option value="">부서를 선택하세요</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      )}
      {blocked ? (
        <div className="mt-4 rounded-xl bg-amber-50 p-3 text-[12.5px] text-amber-800">
          <p>더 넓게 공개된 에이전트가 이 지식베이스를 사용해 범위를 좁힐 수 없습니다.</p>
          <ul className="mt-2 list-disc pl-5">
            {blocked.agents.map((a) => (
              <li key={a.agent_id}>
                {a.name} ({VISIBILITY_TEXT[a.visibility] ?? a.visibility})
              </li>
            ))}
          </ul>
        </div>
      ) : (
        mutation.isError && (
          <p className="mt-4 text-[12px] text-red-500">{mutation.error.message}</p>
        )
      )}
    </Modal>
  );
};

export default KbScopeCard;
