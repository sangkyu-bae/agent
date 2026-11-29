// document-theme Design §5: 문서 테마 관리 화면 (/document-themes, D11)
// 패턴 A: 고정 헤더 + 스크롤 본문 (AgentChatLayout main은 overflow hidden)
import { useState } from 'react';
import { Plus } from 'lucide-react';
import Button from '@/components/ui/Button';
import PageHeader from '@/components/ui/PageHeader';
import Tabs from '@/components/ui/Tabs';
import ThemeEditorForm from '@/components/document-theme/ThemeEditorForm';
import ThemeList from '@/components/document-theme/ThemeList';
import ThemePreviewPane from '@/components/document-theme/ThemePreviewPane';
import {
  useCreateDocumentTheme,
  useDeleteDocumentTheme,
  useDocumentTheme,
  useDocumentThemes,
  usePreviewDocumentTheme,
  useUpdateDocumentTheme,
} from '@/hooks/useDocumentThemes';
import { useAuthStore } from '@/store/authStore';
import { DEFAULT_THEME_SPEC } from '@/types/documentTheme';
import type {
  DocumentThemeDetail,
  ThemeFormValues,
  ThemeListScope,
  ThemeSpec,
} from '@/types/documentTheme';

const NEW_THEME = 'new';

const SCOPE_TABS = [
  { key: 'mine', label: '내 테마' },
  { key: 'accessible', label: '사용 가능' },
];

const EMPTY_FORM: ThemeFormValues = {
  name: '',
  description: '',
  spec: DEFAULT_THEME_SPEC,
  logoDataUrl: null,
  visibility: 'private',
  departmentId: null,
};

const formFromDetail = (detail: DocumentThemeDetail): ThemeFormValues => ({
  name: detail.name,
  description: detail.description,
  spec: detail.spec,
  logoDataUrl: detail.logo_data_url,
  visibility: detail.visibility,
  departmentId: detail.department_id,
});

const errorMessage = (error: unknown) => (error ? (error as Error).message : null);

const DocumentThemesPage = () => {
  const [scope, setScope] = useState<ThemeListScope>('mine');
  const [selected, setSelected] = useState<string | null>(null);
  const departments = useAuthStore((s) => s.user?.departments) ?? [];

  const list = useDocumentThemes({ scope });
  const themes = list.data?.themes ?? [];
  // 선택이 없으면 첫 항목을 연다 (effect 없이 파생)
  const activeId = selected ?? themes[0]?.id ?? null;
  const isNew = activeId === NEW_THEME;
  const detail = useDocumentTheme(activeId && !isNew ? activeId : null);

  const create = useCreateDocumentTheme();
  const update = useUpdateDocumentTheme();
  const remove = useDeleteDocumentTheme();
  const preview = usePreviewDocumentTheme();

  const select = (id: string | null) => {
    setSelected(id);
    preview.reset();
    create.reset();
    update.reset();
  };

  const changeScope = (key: string) => {
    setScope(key as ThemeListScope);
    select(null);
  };

  const handleSave = (values: ThemeFormValues, logoChanged: boolean) => {
    const base = {
      name: values.name.trim(),
      description: values.description,
      spec: values.spec,
      visibility: values.visibility,
      department_id: values.visibility === 'department' ? values.departmentId : null,
    };
    if (isNew) {
      create.mutate(
        { ...base, logo_data_url: values.logoDataUrl },
        {
          onSuccess: (created) => {
            setScope('mine');
            setSelected(created.id);
          },
        },
      );
      return;
    }
    if (!activeId) return;
    // 로고: 바꾸지 않았으면 키를 보내지 않는다(유지). null = 삭제 (백엔드 3상태)
    update.mutate({
      id: activeId,
      data: logoChanged ? { ...base, logo_data_url: values.logoDataUrl } : base,
    });
  };

  const handleDelete = () => {
    if (!activeId || isNew) return;
    remove.mutate(activeId, { onSuccess: () => select(null) });
  };

  const handlePreview = (spec: ThemeSpec, logoDataUrl: string | null) =>
    preview.mutate({ spec, logo_data_url: logoDataUrl });

  const editorKey = isNew ? NEW_THEME : `${activeId}:${detail.data?.updated_at ?? ''}`;
  const showEditor = isNew || (activeId !== null && detail.data !== undefined);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      <PageHeader
        title="문서 테마"
        subtitle="문서생성기가 만드는 PDF·Word의 글꼴, 색, 여백, 머리글과 바닥글을 정합니다."
        actions={
          <Button
            variant="primary"
            size="sm"
            leadingIcon={<Plus size={16} strokeWidth={1.75} aria-hidden />}
            onClick={() => select(NEW_THEME)}
          >
            새 테마
          </Button>
        }
        tabs={
          <Tabs
            items={SCOPE_TABS}
            value={scope}
            onChange={changeScope}
            aria-label="테마 범위"
          />
        }
      />
      <div style={{ flex: 1, overflowY: 'auto' }}>
        <div className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[260px_1fr]">
          <aside>
            <ThemeList
              themes={themes}
              selectedId={isNew ? null : activeId}
              isLoading={list.isLoading}
              onSelect={select}
            />
          </aside>
          <section className="min-w-0 space-y-6">
            {showEditor ? (
              <ThemeEditorForm
                key={editorKey}
                initial={isNew || !detail.data ? EMPTY_FORM : formFromDetail(detail.data)}
                isNew={isNew}
                readOnly={!isNew && !detail.data?.can_edit}
                canDelete={!isNew && !!detail.data?.can_delete}
                usageCount={detail.data?.usage_count ?? 0}
                departments={departments}
                isSaving={create.isPending || update.isPending}
                isDeleting={remove.isPending}
                isPreviewing={preview.isPending}
                saveError={errorMessage(create.error ?? update.error ?? remove.error)}
                onSave={handleSave}
                onDelete={handleDelete}
                onPreview={handlePreview}
              />
            ) : (
              !list.isLoading &&
              themes.length > 0 && (
                <p className="text-sm text-fg-subtle">테마를 불러오는 중입니다…</p>
              )
            )}
            {showEditor && (
              <ThemePreviewPane
                blob={preview.data ?? null}
                isPending={preview.isPending}
                errorMessage={errorMessage(preview.error)}
              />
            )}
          </section>
        </div>
      </div>
    </div>
  );
};

export default DocumentThemesPage;
