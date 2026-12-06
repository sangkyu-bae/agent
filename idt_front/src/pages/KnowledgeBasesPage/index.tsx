import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '@/lib/queryKeys';
import {
  useKnowledgeBases,
  useCreateKnowledgeBase,
  useDeleteKnowledgeBase,
} from '@/hooks/useKnowledgeBases';
import { useAuthStore } from '@/store/authStore';
import { ApiError } from '@/services/api/ApiError';
import KnowledgeBaseTable from '@/components/knowledge-base/KnowledgeBaseTable';
import CreateKnowledgeBaseModal from '@/components/knowledge-base/CreateKnowledgeBaseModal';
import DeleteKnowledgeBaseDialog from '@/components/knowledge-base/DeleteKnowledgeBaseDialog';

const KB_ERROR_MAP: Record<number, string> = {
  403: '권한이 없습니다',
  404: '지식베이스를 찾을 수 없습니다',
  409: '같은 이름의 지식베이스가 이미 있습니다',
  422: '입력값을 확인해주세요 (부서/컬렉션)',
};

// 생성 API는 프로파일 누락도 422로 돌려준다 (knowledge_base_router create)
const isChunkingProfileMissing = (error: unknown): boolean =>
  error instanceof ApiError &&
  error.status === 422 &&
  /Chunking profile .* not found/.test(error.message);

const CHUNKING_PROFILE_MISSING_MESSAGE =
  '선택한 청킹 프로파일이 삭제되었습니다. 목록을 다시 불러왔으니 프로파일을 다시 선택해주세요';

const getMutationError = (error: Error | null): string | null => {
  if (!error) return null;
  if (isChunkingProfileMissing(error)) return CHUNKING_PROFILE_MISSING_MESSAGE;
  if (error instanceof ApiError && KB_ERROR_MAP[error.status]) {
    return KB_ERROR_MAP[error.status];
  }
  return error.message || '요청 처리 중 오류가 발생했습니다';
};

const KnowledgeBasesPage = () => {
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  // kb-delete-cleanup §6 — 정리 결과 안내(성공)·일부 실패 안내(확인창 유지)
  const [deleteNotice, setDeleteNotice] = useState<string | null>(null);
  const [partialError, setPartialError] = useState<string | null>(null);

  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const kbList = useKnowledgeBases();
  const createMutation = useCreateKnowledgeBase();
  const deleteMutation = useDeleteKnowledgeBase();

  const knowledgeBases = kbList.data ?? [];
  const deleteTargetKb = knowledgeBases.find(
    (kb) => kb.kb_id === deleteTarget,
  );

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <h1 className="text-3xl font-bold tracking-tight text-zinc-900">
          지식베이스
        </h1>
        <p className="mt-2 text-[14px] text-zinc-500">
          문서를 지식베이스 단위로 모아두면 에이전트가 그 범위만 검색합니다.
        </p>

        {deleteNotice && (
          <p role="status" className="mt-4 text-[13px] text-zinc-600">
            {deleteNotice}
          </p>
        )}

        <div className="mt-6">
          <KnowledgeBaseTable
            knowledgeBases={knowledgeBases}
            isLoading={kbList.isLoading}
            isError={kbList.isError}
            currentUserId={user?.id ?? null}
            currentUserRole={user?.role ?? null}
            onRefresh={() => kbList.refetch()}
            onCreate={() => {
              createMutation.reset();
              setCreateOpen(true);
            }}
            onDelete={(kbId) => {
              deleteMutation.reset();
              setDeleteNotice(null); // Analysis G-6
              setDeleteTarget(kbId);
            }}
          />
        </div>

        <CreateKnowledgeBaseModal
          isOpen={createOpen}
          onClose={() => setCreateOpen(false)}
          onSubmit={(data) => {
            createMutation.mutate(data, {
              onSuccess: () => setCreateOpen(false),
              onError: (err) => {
                if (isChunkingProfileMissing(err)) {
                  queryClient.invalidateQueries({
                    queryKey: queryKeys.chunkingProfiles.all,
                  });
                }
              },
            });
          }}
          isPending={createMutation.isPending}
          error={getMutationError(createMutation.error)}
        />

        <DeleteKnowledgeBaseDialog
          isOpen={deleteTarget !== null}
          kbName={deleteTargetKb?.name ?? ''}
          onClose={() => {
            setPartialError(null);
            setDeleteTarget(null);
          }}
          onConfirm={() => {
            if (!deleteTarget) return;
            const name = deleteTargetKb?.name ?? '';
            setPartialError(null);
            deleteMutation.mutate(deleteTarget, {
              onSuccess: (res) => {
                if (!res.kb_deleted) {
                  setPartialError(
                    `문서 ${res.failed_documents}건을 지우지 못했습니다. 잠시 후 다시 시도해 주세요.`,
                  );
                  return;
                }
                setDeleteNotice(
                  `${name} 지식베이스와 문서 ${res.documents_deleted}건을 지웠습니다.`,
                );
                setDeleteTarget(null);
              },
            });
          }}
          isPending={deleteMutation.isPending}
          error={partialError ?? getMutationError(deleteMutation.error)}
        />
      </div>
    </div>
  );
};

export default KnowledgeBasesPage;
