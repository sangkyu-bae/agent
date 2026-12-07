// builder-doc-type-guard Design §8.3 F-7 — 저장 차단·초안 변환 (순수 함수)
import { describe, expect, it } from 'vitest';
import {
  DOCUMENT_GENERATOR_TOOL_ID,
  EMPTY_GENERATOR_DRAFT,
  GENERATOR_TYPE_REQUIRED_MESSAGE,
} from '@/types/documentGenerator';
import type { DocumentGeneratorDraft } from '@/types/documentGenerator';
import {
  countFilledSections,
  outlineResponseToDraft,
  validateGeneratorDraftForSave,
} from './documentGenerator';

const draft = (titles: string[]): DocumentGeneratorDraft => ({
  ...EMPTY_GENERATOR_DRAFT,
  name: '보고서',
  sections: titles.map((title) => ({ title, guidance: '' })),
});

describe('validateGeneratorDraftForSave', () => {
  it('문서생성기가 없으면 통과', () => {
    expect(validateGeneratorDraftForSave(['internal:tavily_search'], null)).toBeNull();
  });

  it('생성: 문서생성기 + 섹션 0 → 오류', () => {
    expect(validateGeneratorDraftForSave([DOCUMENT_GENERATOR_TOOL_ID], null)).toBe(
      GENERATOR_TYPE_REQUIRED_MESSAGE,
    );
  });

  it('생성: 제목이 빈 섹션만 있으면 오류', () => {
    expect(
      validateGeneratorDraftForSave([DOCUMENT_GENERATOR_TOOL_ID], draft(['  '])),
    ).toBe(GENERATOR_TYPE_REQUIRED_MESSAGE);
  });

  it('생성: 섹션이 있으면 통과', () => {
    expect(
      validateGeneratorDraftForSave([DOCUMENT_GENERATOR_TOOL_ID], draft(['개요'])),
    ).toBeNull();
  });

  it('수정: 원래 문서생성기가 있던 에이전트는 섹션 0 이어도 통과 (SC-5)', () => {
    expect(
      validateGeneratorDraftForSave([DOCUMENT_GENERATOR_TOOL_ID], null, [
        'document_generator',
      ]),
    ).toBeNull();
  });

  it('수정: 새로 붙이면 섹션 0 → 오류', () => {
    expect(
      validateGeneratorDraftForSave([DOCUMENT_GENERATOR_TOOL_ID], null, [
        'tavily_search',
      ]),
    ).toBe(GENERATOR_TYPE_REQUIRED_MESSAGE);
  });
});

describe('outlineResponseToDraft / countFilledSections', () => {
  it('응답을 드래프트로 바꾸고 이름이 비면 에이전트 이름을 쓴다', () => {
    const d = outlineResponseToDraft(
      {
        name: '',
        description: '설명',
        sections: [{ title: '개요', guidance: '요약' }],
        output_format: 'pdf',
        degraded: false,
      },
      '투자 검토',
    );
    expect(d.name).toBe('투자 검토');
    expect(d.outputFormat).toBe('pdf');
    expect(d.sections).toEqual([{ title: '개요', guidance: '요약' }]);
    expect(d.themeId).toBeNull();
    expect(countFilledSections(d)).toBe(1);
  });
});
