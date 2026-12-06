// builder-doc-type-guard Design §4.1: 문서 유형 초안 서비스 (무저장)
import authApiClient from './api/authClient';
import { API_ENDPOINTS } from '@/constants/api';
import type {
  OutlineDraftRequest,
  OutlineDraftResponse,
} from '@/types/documentGenerator';

export const documentGeneratorService = {
  /** 요청 문장 → 섹션 초안. LLM 실패도 200 + degraded=true. */
  draftOutline: async (
    request: OutlineDraftRequest,
  ): Promise<OutlineDraftResponse> => {
    const response = await authApiClient.post<OutlineDraftResponse>(
      API_ENDPOINTS.DOCUMENT_GENERATOR_OUTLINE_DRAFT,
      request,
      { timeout: 60_000 }, // 서버 LLM 시간 초과 20초 + 여유
    );
    return response.data;
  },
};
