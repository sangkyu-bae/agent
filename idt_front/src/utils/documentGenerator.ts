// doc-generator Design §5: 드래프트 ↔ 요청/프리필 변환 (순수 함수)
import {
  DOCUMENT_GENERATOR_TOOL_ID,
  EMPTY_GENERATOR_DRAFT,
  GENERATOR_TYPE_REQUIRED_MESSAGE,
} from '@/types/documentGenerator';
import type {
  DocumentGenerationTypeInfo,
  DocumentGenerationTypeRequest,
  DocumentGeneratorDraft,
  OutlineDraftResponse,
} from '@/types/documentGenerator';

/**
 * 드래프트 → 생성/수정 payload.
 * 섹션이 없으면 undefined = 백엔드 "변경 안 함/미등록" (추출기 규약 동형).
 */
export const buildDocumentGenerationTypeRequest = (
  draft: DocumentGeneratorDraft | null | undefined,
  fallbackName: string,
): DocumentGenerationTypeRequest | undefined => {
  if (!draft || draft.sections.length === 0) return undefined;
  return {
    name: draft.name.trim() || fallbackName,
    description: draft.description,
    sections: draft.sections.map((s) => ({
      title: s.title,
      guidance: s.guidance,
    })),
    output_format: draft.outputFormat,
    mcp_html_to_doc_tool_id: draft.mcpHtmlToDocToolId,
    // document-theme §4.1: null = 테마 없음 (수정 시 연결 해제)
    theme_id: draft.themeId ?? null,
  };
};

/** GET detail 프리필 스냅샷 → 폼 드래프트 (FR-12). */
export const draftFromGenerationTypeInfo = (
  info: DocumentGenerationTypeInfo,
): DocumentGeneratorDraft => ({
  name: info.name,
  description: info.description ?? '',
  sections: (info.sections ?? []).map((s) => ({
    title: s.title,
    guidance: s.guidance ?? '',
  })),
  outputFormat: info.output_format === 'pdf' ? 'pdf' : 'docx',
  mcpHtmlToDocToolId: info.mcp_html_to_doc_tool_id ?? '',
  themeId: info.theme_id ?? null,
  themeName: info.theme_name ?? null,
  themeAvailable: info.theme_available ?? true,
});

// ── builder-doc-type-guard ─────────────────────────────────────────────

/** 제목이 있는 섹션 수 — 빈 제목 행은 서버 SectionPolicy 가 거부한다. */
export const countFilledSections = (
  draft: DocumentGeneratorDraft | null | undefined,
): number => (draft?.sections ?? []).filter((s) => s.title.trim() !== '').length;

/** 초안 응답 → 폼 드래프트. 이름이 비면 에이전트 이름으로 채운다 (§4.2). */
export const outlineResponseToDraft = (
  res: OutlineDraftResponse,
  fallbackName: string,
): DocumentGeneratorDraft => ({
  ...EMPTY_GENERATOR_DRAFT,
  name: res.name.trim() || fallbackName,
  description: res.description,
  sections: res.sections.map((s) => ({ title: s.title, guidance: s.guidance ?? '' })),
  outputFormat: res.output_format === 'pdf' ? 'pdf' : 'docx',
});

const hasGenerator = (toolIds: readonly string[] | undefined): boolean =>
  (toolIds ?? []).some(
    (id) => id === DOCUMENT_GENERATOR_TOOL_ID || id === 'document_generator',
  );

/**
 * 저장 전 화면 차단 (Design §6.2 와 같은 규칙).
 * - 생성: 문서생성기가 있고 제목 있는 섹션이 0개면 오류.
 * - 수정: 원래 문서생성기가 있던 에이전트는 막지 않는다 (Plan FR-08 / SC-5).
 * originalToolIds 가 undefined 면 생성으로 본다.
 */
export const validateGeneratorDraftForSave = (
  tools: readonly string[],
  draft: DocumentGeneratorDraft | null | undefined,
  originalToolIds?: readonly string[],
): string | null => {
  if (!hasGenerator(tools)) return null;
  if (originalToolIds !== undefined && hasGenerator(originalToolIds)) return null;
  return countFilledSections(draft) > 0 ? null : GENERATOR_TYPE_REQUIRED_MESSAGE;
};
