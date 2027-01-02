import { describe, expect, it } from 'vitest';

import { missingSubAgentsNotice, ownedUsageNames, subAgentLabel } from './subAgentReference';

describe('missingSubAgentsNotice', () => {
  it('이름을 쉼표로 이어 안내한다', () => {
    expect(missingSubAgentsNotice(['B', 'C'])).toBe(
      '삭제되어 사용하지 않은 하위 에이전트: B, C',
    );
  });

  it('없으면 null (구 서버 응답 포함)', () => {
    expect(missingSubAgentsNotice([])).toBeNull();
    expect(missingSubAgentsNotice(undefined)).toBeNull();
    expect(missingSubAgentsNotice(null)).toBeNull();
  });
});

describe('subAgentLabel', () => {
  it('삭제된 하위만 이름 뒤에 표시한다', () => {
    expect(subAgentLabel('B', true)).toBe('B (삭제됨)');
    expect(subAgentLabel('B', false)).toBe('B');
    expect(subAgentLabel('B', undefined)).toBe('B');
  });
});

describe('ownedUsageNames', () => {
  const refs = (n: number) =>
    Array.from({ length: n }, (_, i) => ({ agent_id: `p${i}`, name: `봇${i}` }));

  it('5개까지는 모두, 넘으면 나머지 수를 쓴다', () => {
    expect(ownedUsageNames(refs(2))).toBe('봇0, 봇1');
    expect(ownedUsageNames(refs(5))).toBe('봇0, 봇1, 봇2, 봇3, 봇4');
    expect(ownedUsageNames(refs(7))).toBe('봇0, 봇1, 봇2, 봇3, 봇4 외 2개');
  });
});
