// document-theme Design §5: 테마 목록·상세·변경·미리보기 훅
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { documentThemeService } from '@/services/documentThemeService';
import { queryKeys } from '@/lib/queryKeys';
import type {
  CreateDocumentThemeRequest,
  ListDocumentThemesRequest,
  PreviewDocumentThemeRequest,
  UpdateDocumentThemeRequest,
} from '@/types/documentTheme';

interface ThemeListQueryOptions {
  /** 다른 탭(테마 관리)에서 만든 테마를 돌아오자마자 보여야 하는 곳에서 켠다 (G-3) */
  refreshOnFocus?: boolean;
}

export const useDocumentThemes = (
  params: ListDocumentThemesRequest = {},
  { refreshOnFocus = false }: ThemeListQueryOptions = {},
) =>
  useQuery({
    queryKey: queryKeys.documentTheme.list(params),
    queryFn: () => documentThemeService.getThemes(params),
    ...(refreshOnFocus ? { refetchOnWindowFocus: 'always' as const, staleTime: 0 } : {}),
  });

export const useDocumentTheme = (id: string | null) =>
  useQuery({
    queryKey: queryKeys.documentTheme.detail(id ?? ''),
    queryFn: () => documentThemeService.getTheme(id as string),
    enabled: !!id,
  });

const invalidateThemes = (qc: ReturnType<typeof useQueryClient>) =>
  qc.invalidateQueries({ queryKey: queryKeys.documentTheme.all });

export const useCreateDocumentTheme = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateDocumentThemeRequest) => documentThemeService.createTheme(data),
    onSuccess: () => invalidateThemes(qc),
  });
};

export const useUpdateDocumentTheme = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: UpdateDocumentThemeRequest }) =>
      documentThemeService.updateTheme(id, data),
    onSuccess: () => invalidateThemes(qc),
  });
};

export const useDeleteDocumentTheme = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => documentThemeService.deleteTheme(id),
    onSuccess: () => invalidateThemes(qc),
  });
};

/** 견본 PDF — 캐시하지 않는다(편집 중 값이 계속 바뀜). */
export const usePreviewDocumentTheme = () =>
  useMutation({
    mutationFn: (data: PreviewDocumentThemeRequest) => documentThemeService.previewTheme(data),
  });
