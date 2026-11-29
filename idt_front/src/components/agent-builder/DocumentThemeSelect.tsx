// document-theme Design §5.3·D11: 문서생성기 설정 모달의 테마 선택 + 테마 관리 링크
import { ExternalLink } from 'lucide-react';
import { useDocumentThemes } from '@/hooks/useDocumentThemes';
import {
  DOCUMENT_THEMES_PATH,
  THEME_UNAVAILABLE_WARNING,
} from '@/types/documentGenerator';
import { WORD_FONT_NOTICE } from '@/types/documentTheme';

interface DocumentThemeSelectProps {
  themeId: string | null;
  /** 편집 진입 시 연결돼 있던 테마 이름 (목록에 없을 때 표시용) */
  themeName?: string | null;
  /** false면 연결 테마가 삭제됐거나 권한이 없어 기본 모양으로 생성된다 */
  themeAvailable?: boolean;
  onChange: (themeId: string | null) => void;
}

const DocumentThemeSelect = ({
  themeId,
  themeName = null,
  themeAvailable = true,
  onChange,
}: DocumentThemeSelectProps) => {
  // Design §5.2-3: "테마 관리" 새 탭에서 만든 테마가 모달로 돌아오면 바로 보이게 (G-3)
  const { data } = useDocumentThemes(
    { scope: 'accessible', size: 200 },
    { refreshOnFocus: true },
  );
  const themes = data?.themes ?? [];
  const missing = themeId !== null && !themes.some((t) => t.id === themeId);
  const unavailable = themeId !== null && !themeAvailable;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <label htmlFor="docgen-theme" className="text-[12.5px] font-semibold text-zinc-600">
          문서 테마
        </label>
        <a
          href={DOCUMENT_THEMES_PATH}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-[12px] font-medium text-brand-700 hover:underline"
        >
          테마 관리
          <ExternalLink size={12} strokeWidth={1.75} aria-hidden />
        </a>
      </div>
      <select
        id="docgen-theme"
        value={themeId ?? ''}
        onChange={(e) => onChange(e.target.value || null)}
        className="w-full rounded-xl border border-zinc-200 bg-white px-3 py-2 text-[13px] text-zinc-800 outline-none transition-colors focus:border-violet-400"
      >
        <option value="">테마 없음 (기본 모양)</option>
        {themes.map((t) => (
          <option key={t.id} value={t.id}>{t.name}</option>
        ))}
        {missing && (
          <option value={themeId}>
            {`${themeName ?? '알 수 없는 테마'}${unavailable ? ' (사용 불가)' : ''}`}
          </option>
        )}
      </select>
      {unavailable && (
        <p role="alert" className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[12.5px] text-amber-700">
          ⚠ {THEME_UNAVAILABLE_WARNING}
        </p>
      )}
      {themeId && !unavailable && (
        <p className="text-[12px] text-zinc-500">{WORD_FONT_NOTICE}</p>
      )}
    </div>
  );
};

export default DocumentThemeSelect;
