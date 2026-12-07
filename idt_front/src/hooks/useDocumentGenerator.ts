// builder-doc-type-guard Design §5.3: 문서 유형 초안 mutation (stateless — 캐시 무효화 없음)
import { useMutation } from '@tanstack/react-query';
import { documentGeneratorService } from '@/services/documentGeneratorService';
import type {
  OutlineDraftRequest,
  OutlineDraftResponse,
} from '@/types/documentGenerator';

export const useDraftGenerationOutline = () =>
  useMutation<OutlineDraftResponse, Error, OutlineDraftRequest>({
    mutationFn: (request) => documentGeneratorService.draftOutline(request),
  });
