// Design Ref: agent-reasoning-effort §5.1 — 추론 강도 값·표시 라벨 (백엔드 ReasoningEffortValue 와 같은 집합)

/** 낮은 순. 모델이 받는 단계는 LlmModel.reasoning_efforts 가 정한다. */
export const REASONING_EFFORT_LABEL = {
  none: '사고 안 함',
  minimal: '최소',
  low: '낮음',
  medium: '보통',
  high: '높음',
  xhigh: '매우 높음',
  max: '최대',
} as const;

export type ReasoningEffort = keyof typeof REASONING_EFFORT_LABEL;
