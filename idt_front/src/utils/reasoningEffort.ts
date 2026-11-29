// Design Ref: agent-reasoning-effort §5 — 모델별 지원 단계와 무효 값 정리
import type { LlmModel } from '@/types/llmModel';
import { REASONING_EFFORT_LABEL, type ReasoningEffort } from '@/types/reasoningEffort';

const isEffort = (value: string): value is ReasoningEffort => value in REASONING_EFFORT_LABEL;

/** 모델이 받는 추론 강도(낮은 순). 모델 미발견·구버전 응답은 빈 배열 = 메뉴 숨김. */
export const supportedEffortsOf = (model: LlmModel | undefined): ReasoningEffort[] =>
  (model?.reasoning_efforts ?? []).filter(isEffort);

/** 지원 목록에 없으면 null(모델 기본값)로 되돌린다 — 모델을 바꿨을 때 쓴다. */
export const keepIfSupported = (
  effort: ReasoningEffort | null,
  supported: readonly ReasoningEffort[],
): ReasoningEffort | null => (effort !== null && supported.includes(effort) ? effort : null);
