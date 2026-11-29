// Design Ref: agent-reasoning-effort §5 — 모델별 지원 단계와 무효 값 정리
import { describe, it, expect } from 'vitest';
import type { LlmModel } from '@/types/llmModel';
import { keepIfSupported, supportedEffortsOf } from './reasoningEffort';

const model = (over: Partial<LlmModel>): LlmModel => ({
  id: 'm',
  provider: 'anthropic',
  model_name: 'claude-sonnet-5-5',
  display_name: 'Sonnet',
  description: null,
  max_tokens: null,
  is_active: true,
  is_default: false,
  ...over,
});

describe('supportedEffortsOf', () => {
  it('모델의 reasoning_efforts 를 그대로 돌려준다', () => {
    expect(supportedEffortsOf(model({ reasoning_efforts: ['low', 'high'] }))).toEqual([
      'low',
      'high',
    ]);
  });

  it('모델이 없거나 필드가 없으면(구버전 응답) 빈 배열', () => {
    expect(supportedEffortsOf(undefined)).toEqual([]);
    expect(supportedEffortsOf(model({}))).toEqual([]);
  });

  it('알 수 없는 값은 버린다', () => {
    expect(
      supportedEffortsOf(model({ reasoning_efforts: ['low', 'turbo'] as never })),
    ).toEqual(['low']);
  });
});

describe('keepIfSupported', () => {
  it('지원 목록에 있으면 유지', () => {
    expect(keepIfSupported('low', ['low', 'medium'])).toBe('low');
  });

  it('없으면 null(모델 기본값)', () => {
    expect(keepIfSupported('xhigh', ['low', 'max'])).toBeNull();
    expect(keepIfSupported('low', [])).toBeNull();
  });

  it('null 은 null', () => {
    expect(keepIfSupported(null, ['low'])).toBeNull();
  });
});
