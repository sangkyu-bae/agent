// Design Ref: sidebar-agent-folders §5.4, §6.2 — 폴더 생성·이름 변경 공용 인라인 입력.
// Enter 저장 / Escape 취소. 서버 422 사유(ApiError.message)는 입력칸 아래에 그대로 보여 준다.
import { useState, type KeyboardEvent } from 'react';
import { FOLDER_NAME_MAX_LENGTH } from '@/types/agentLibrary';

interface FolderNameInputProps {
  initialValue?: string;
  ariaLabel: string;
  placeholder?: string;
  onSubmit: (name: string) => Promise<unknown>;
  onCancel: () => void;
}

const FolderNameInput = ({
  initialValue = '',
  ariaLabel,
  placeholder = '폴더 이름',
  onSubmit,
  onCancel,
}: FolderNameInputProps) => {
  const [value, setValue] = useState(initialValue);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async () => {
    const name = value.trim();
    if (!name || name === initialValue.trim()) {
      onCancel();
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onSubmit(name);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : '저장하지 못했습니다');
      setPending(false);
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    // 메뉴·사이드바의 Escape 처리보다 먼저 받는다
    e.stopPropagation();
    if (e.key === 'Enter') {
      e.preventDefault();
      void submit();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      onCancel();
    }
  };

  return (
    <div className="px-2 py-1">
      <input
        autoFocus
        type="text"
        value={value}
        maxLength={FOLDER_NAME_MAX_LENGTH}
        disabled={pending}
        aria-label={ariaLabel}
        aria-invalid={error ? true : undefined}
        placeholder={placeholder}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={handleKeyDown}
        className="w-full rounded-md border border-sidebar-border bg-sidebar-hover px-2 py-1 text-sm text-sidebar-fg placeholder:text-sidebar-fg-muted focus:border-brand-500 focus:outline-none"
      />
      {error && (
        <p role="alert" className="mt-1 text-xs text-red-400">
          {error}
        </p>
      )}
    </div>
  );
};

export default FolderNameInput;
