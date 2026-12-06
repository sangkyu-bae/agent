import ConfirmDialog from '@/components/common/ConfirmDialog';

interface DeleteKnowledgeBaseDialogProps {
  isOpen: boolean;
  kbName: string;
  onClose: () => void;
  onConfirm: () => void;
  isPending: boolean;
  error: string | null;
}

const DeleteKnowledgeBaseDialog = ({
  isOpen,
  kbName,
  onClose,
  onConfirm,
  isPending,
  error,
}: DeleteKnowledgeBaseDialogProps) => (
  <ConfirmDialog
    isOpen={isOpen}
    title="지식베이스 삭제"
    description={
      <>
        <span className="font-semibold text-zinc-900">{kbName}</span>{' '}
        지식베이스를 삭제할까요? 문서와 검색 데이터가 함께 지워지며 되돌릴 수
        없습니다.
      </>
    }
    confirmLabel="삭제"
    variant="danger"
    onClose={onClose}
    onConfirm={onConfirm}
    isPending={isPending}
    error={error}
  />
);

export default DeleteKnowledgeBaseDialog;
