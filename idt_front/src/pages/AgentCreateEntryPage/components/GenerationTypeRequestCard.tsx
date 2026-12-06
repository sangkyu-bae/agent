// Design Ref: builder-doc-type-guard §5.1 — 위저드 문서 유형 카드.
// 문서생성기를 고르면 요청 문장으로 섹션 초안을 받아 편집·확정한다.
// 상태(draft·confirmed)는 부모가 들고, 카드는 요청 진행·안내만 로컬로 둔다.
// 초안 요청 중에도 부모의 [건너뛰기]/[계속]은 잠그지 않는다 (§5.4).
import { useEffect, useRef, useState } from 'react';
import DocumentGeneratorConfigPanel from '@/components/agent-builder/DocumentGeneratorConfigPanel';
import { useDraftGenerationOutline } from '@/hooks/useDocumentGenerator';
import {
  EMPTY_GENERATOR_DRAFT,
  GENERATOR_SKIPPED_NOTICE,
  OUTLINE_DEGRADED_MESSAGE,
  OUTLINE_LOADING_MESSAGE,
  OUTLINE_REQUEST_LIMITS,
} from '@/types/documentGenerator';
import type { DocumentGeneratorDraft } from '@/types/documentGenerator';
import { countFilledSections, outlineResponseToDraft } from '@/utils/documentGenerator';

export interface GenerationTypeRequestCardProps {
  userRequest: string;
  purpose?: string;
  agentName: string;
  draft: DocumentGeneratorDraft | null;
  confirmed: boolean;
  /** 프롬프트 단계 진입 후 읽기 전용 이력 */
  locked?: boolean;
  onDraftChange: (draft: DocumentGeneratorDraft) => void;
  onConfirmedChange: (confirmed: boolean) => void;
}

const GenerationTypeRequestCard = ({
  userRequest,
  purpose = '',
  agentName,
  draft,
  confirmed,
  locked = false,
  onDraftChange,
  onConfirmedChange,
}: GenerationTypeRequestCardProps) => {
  const outline = useDraftGenerationOutline();
  const [degraded, setDegraded] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const requestedRef = useRef(false);

  // 요청만 보낸다 — 상태 변경은 응답 후에만 (effect 에서 불려도 동기 setState 없음).
  // mutate() 콜백이 아니라 mutateAsync 의 Promise 로 받는다: 개발 모드 StrictMode 의
  // 이중 마운트에서 옵저버가 다시 붙으면 mutate 콜백이 버려져 로딩이 끝나지 않았다.
  // 서버 제한 길이를 넘으면 422 → 빈 카드가 되므로 잘라 보낸다 (Act-1 G-2).
  const sendRequest = () => {
    const purposeText = purpose.slice(0, OUTLINE_REQUEST_LIMITS.purpose);
    const nameText = agentName.slice(0, OUTLINE_REQUEST_LIMITS.agentName);
    outline
      .mutateAsync({
        user_request: userRequest.slice(0, OUTLINE_REQUEST_LIMITS.userRequest),
        ...(purposeText ? { purpose: purposeText } : {}),
        ...(nameText ? { agent_name: nameText } : {}),
      })
      .then((res) => {
        setDegraded(res.degraded);
        onDraftChange(outlineResponseToDraft(res, agentName));
      })
      .catch(() => {
        setDegraded(true);
        onDraftChange({ ...EMPTY_GENERATOR_DRAFT, name: agentName });
      })
      .finally(() => setRegenerating(false));
  };

  // [다시 만들기] — 이전 안내·확정 상태를 지운 뒤 다시 요청
  const handleRegenerate = () => {
    setDegraded(false);
    setRegenerating(true);
    onConfirmedChange(false);
    sendRequest();
  };

  // 카드가 처음 열릴 때 1회만 자동 요청 (이미 초안이 있거나 잠겼으면 요청하지 않음).
  // sendRequest 는 매 렌더 새로 만들어지지만 ref 가드로 1회만 실행된다.
  useEffect(() => {
    if (locked || draft !== null || requestedRef.current) return;
    requestedRef.current = true;
    sendRequest();
  });

  // 첫 요청 중에는 draft 가 아직 null 이다 — 옵저버 상태(isPending)에 기대지 않는다.
  const loading = regenerating || (!locked && draft === null);
  const filled = countFilledSections(draft);
  const summary = `✓ 문서 유형 확정 · 섹션 ${filled} · ${(draft?.outputFormat ?? 'docx').toUpperCase()}`;

  return (
    <section
      aria-label="문서 유형"
      className="space-y-3 rounded-2xl border border-zinc-200 bg-white p-4"
    >
      <div>
        <h3 className="text-[14px] font-semibold text-zinc-900">문서 유형</h3>
        {!locked && !confirmed && !degraded && (
          <p className="mt-1 text-[12.5px] text-zinc-500">
            문서생성기가 쓸 목차입니다. 요청을 보고 초안을 만들었습니다. 고친 뒤 확정하세요.
          </p>
        )}
      </div>

      {locked && !confirmed && (
        <p className="text-[12.5px] text-amber-600">{GENERATOR_SKIPPED_NOTICE}</p>
      )}

      {confirmed && (
        <div className="flex items-center justify-between">
          <p className="text-[12.5px] font-medium text-emerald-700">{summary}</p>
          {!locked && (
            <button
              type="button"
              onClick={() => onConfirmedChange(false)}
              className="rounded-lg px-2.5 py-1.5 text-[12px] font-medium text-zinc-500 hover:bg-zinc-100"
            >
              수정
            </button>
          )}
        </div>
      )}

      {!locked && !confirmed && (
        <>
          {loading && (
            <p className="text-[12.5px] text-violet-500">{OUTLINE_LOADING_MESSAGE}</p>
          )}
          {degraded && !loading && (
            <p className="text-[12.5px] text-amber-600">{OUTLINE_DEGRADED_MESSAGE}</p>
          )}
          <DocumentGeneratorConfigPanel draft={draft} onChange={onDraftChange} />
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={handleRegenerate}
              disabled={loading}
              className="rounded-xl px-3 py-2 text-[12.5px] font-medium text-zinc-500 transition-colors hover:bg-zinc-100 disabled:opacity-50"
            >
              다시 만들기
            </button>
            <button
              type="button"
              onClick={() => onConfirmedChange(true)}
              disabled={loading || filled === 0}
              className="rounded-xl bg-zinc-900 px-3 py-2 text-[12.5px] font-medium text-white transition-all hover:bg-zinc-800 disabled:cursor-not-allowed disabled:opacity-40"
            >
              확정
            </button>
          </div>
        </>
      )}
    </section>
  );
};

export default GenerationTypeRequestCard;
