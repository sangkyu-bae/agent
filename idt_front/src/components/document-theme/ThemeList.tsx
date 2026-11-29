// document-theme Design §5.3: 테마 목록 (이름·공개 범위·사용 수)
import { Image as ImageIcon } from 'lucide-react';
import Badge from '@/components/ui/Badge';
import EmptyState from '@/components/ui/EmptyState';
import { cn } from '@/utils/cn';
import { THEME_VISIBILITY_OPTIONS } from '@/types/documentTheme';
import type { DocumentThemeSummary } from '@/types/documentTheme';

interface ThemeListProps {
  themes: DocumentThemeSummary[];
  selectedId: string | null;
  isLoading: boolean;
  onSelect: (id: string) => void;
}

const visibilityLabel = (value: string) =>
  THEME_VISIBILITY_OPTIONS.find((o) => o.value === value)?.label ?? value;

const ThemeList = ({ themes, selectedId, isLoading, onSelect }: ThemeListProps) => {
  if (isLoading) {
    return <p className="px-2 py-4 text-sm text-fg-subtle">테마를 불러오는 중입니다…</p>;
  }
  if (themes.length === 0) {
    return (
      <EmptyState
        title="테마가 없습니다"
        description="새 테마를 만들어 문서 모양을 정하세요."
      />
    );
  }
  return (
    <ul aria-label="테마 목록" className="space-y-1">
      {themes.map((theme) => {
        const selected = theme.id === selectedId;
        return (
          <li key={theme.id}>
            <button
              type="button"
              aria-pressed={selected}
              onClick={() => onSelect(theme.id)}
              className={cn(
                'w-full rounded-md border px-3 py-2.5 text-left transition-colors duration-150',
                selected
                  ? 'border-brand-200 bg-brand-50'
                  : 'border-transparent hover:bg-surface-sunken',
              )}
            >
              <span className="flex items-center gap-1.5 text-base font-medium text-fg">
                {theme.name}
                {theme.has_logo && (
                  <ImageIcon size={14} strokeWidth={1.75} aria-hidden className="text-fg-subtle" />
                )}
              </span>
              <span className="mt-1 flex items-center gap-1.5">
                <Badge tone={theme.visibility === 'private' ? 'neutral' : 'info'}>
                  {visibilityLabel(theme.visibility)}
                </Badge>
                <span className="text-xs text-fg-subtle">사용 {theme.usage_count}</span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
};

export default ThemeList;
