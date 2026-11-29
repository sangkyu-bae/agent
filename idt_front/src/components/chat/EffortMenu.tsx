// Design Ref: agent-reasoning-effort §5.2 — 입력창 툴바의 추론 강도 메뉴.
// 고른 값은 페이지가 보관한다(바꿀 때까지 유지). null = 에이전트 기본(서버 저장값).
import { useEffect, useRef, useState } from 'react';
import { Brain, Check } from 'lucide-react';
import Button from '@/components/ui/Button';
import { REASONING_EFFORT_LABEL, type ReasoningEffort } from '@/types/reasoningEffort';
import { cn } from '@/utils/cn';

interface EffortMenuProps {
  options: ReasoningEffort[];
  value: ReasoningEffort | null;
  onChange?: (value: ReasoningEffort | null) => void;
  disabled?: boolean;
}

const EffortMenu = ({ options, value, onChange, disabled = false }: EffortMenuProps) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handlePointer = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handlePointer);
    document.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('mousedown', handlePointer);
      document.removeEventListener('keydown', handleKey);
    };
  }, [open]);

  const choose = (next: ReasoningEffort | null) => {
    onChange?.(next);
    setOpen(false);
  };

  const items: Array<{ key: string; label: string; value: ReasoningEffort | null }> = [
    { key: 'default', label: '에이전트 기본', value: null },
    ...options.map((e) => ({ key: e, label: REASONING_EFFORT_LABEL[e], value: e })),
  ];

  return (
    <div ref={rootRef} className="relative">
      <Button
        variant={value ? 'primary' : 'secondary'}
        size="sm"
        onClick={() => setOpen((v) => !v)}
        disabled={disabled}
        aria-label="추론 강도"
        aria-haspopup="menu"
        aria-expanded={open}
        title="추론 강도 — 높을수록 답이 깊어지고 비용·시간이 늘어납니다"
        leadingIcon={<Brain className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
      >
        {value ? REASONING_EFFORT_LABEL[value] : '기본'}
      </Button>

      {open && (
        <div
          role="menu"
          aria-label="추론 강도 선택"
          className="absolute bottom-full left-0 z-20 mb-2 min-w-[160px] overflow-hidden rounded-xl border border-zinc-200 bg-white py-1 shadow-lg"
        >
          {items.map((item) => {
            const checked = item.value === value;
            return (
              <button
                key={item.key}
                type="button"
                role="menuitemradio"
                aria-checked={checked}
                onClick={() => choose(item.value)}
                className={cn(
                  'flex w-full items-center justify-between gap-3 px-3.5 py-2 text-left text-[13px] transition-colors hover:bg-zinc-50',
                  checked ? 'font-semibold text-violet-700' : 'text-zinc-700',
                )}
              >
                {item.label}
                {checked && <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default EffortMenu;
