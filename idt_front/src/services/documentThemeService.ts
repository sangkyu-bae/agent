// document-theme Design §4.1: /api/v1/document-themes
import authApiClient from '@/services/api/authClient';
import { API_ENDPOINTS } from '@/constants/api';
import type {
  CreateDocumentThemeRequest,
  DocumentThemeDetail,
  DocumentThemeListResponse,
  ListDocumentThemesRequest,
  PreviewDocumentThemeRequest,
  UpdateDocumentThemeRequest,
} from '@/types/documentTheme';

export const documentThemeService = {
  /** 목록 — GET + 쿼리 (D16). 기본 scope=mine. */
  getThemes: async (
    params: ListDocumentThemesRequest = {},
  ): Promise<DocumentThemeListResponse> => {
    const { data } = await authApiClient.get<DocumentThemeListResponse>(
      API_ENDPOINTS.DOCUMENT_THEMES,
      { params: { scope: 'mine', page: 1, size: 50, ...params } },
    );
    return data;
  },

  getTheme: async (id: string): Promise<DocumentThemeDetail> => {
    const { data } = await authApiClient.get<DocumentThemeDetail>(
      API_ENDPOINTS.DOCUMENT_THEME_DETAIL(id),
    );
    return data;
  },

  createTheme: async (req: CreateDocumentThemeRequest): Promise<DocumentThemeDetail> => {
    const { data } = await authApiClient.post<DocumentThemeDetail>(
      API_ENDPOINTS.DOCUMENT_THEMES,
      req,
    );
    return data;
  },

  updateTheme: async (
    id: string,
    req: UpdateDocumentThemeRequest,
  ): Promise<DocumentThemeDetail> => {
    const { data } = await authApiClient.put<DocumentThemeDetail>(
      API_ENDPOINTS.DOCUMENT_THEME_DETAIL(id),
      req,
    );
    return data;
  },

  deleteTheme: async (id: string): Promise<void> => {
    await authApiClient.delete(API_ENDPOINTS.DOCUMENT_THEME_DETAIL(id));
  },

  /** 저장 전 값으로 견본 PDF — 변환이 오래 걸릴 수 있어 타임아웃을 늘린다. */
  previewTheme: async (req: PreviewDocumentThemeRequest): Promise<Blob> => {
    const { data } = await authApiClient.post<Blob>(
      API_ENDPOINTS.DOCUMENT_THEME_PREVIEW,
      req,
      { responseType: 'blob', timeout: 120_000 },
    );
    return data;
  },
};
