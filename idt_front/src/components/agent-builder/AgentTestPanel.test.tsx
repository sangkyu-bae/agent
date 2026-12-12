import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { createWrapper } from '@/__tests__/mocks/wrapper';
import type { AgentBuilderFormData } from '@/types/agentBuilder';
import AgentTestPanel from './AgentTestPanel';

const FORM = {
  name: '봇',
  systemPrompt: '지침',
  openers: [],
  maxIterations: 25,
  tokenLimit: 50000,
} as unknown as AgentBuilderFormData;

const renderPanel = (extra: Partial<Parameters<typeof AgentTestPanel>[0]> = {}) =>
  render(
    <AgentTestPanel
      mode="edit"
      agentId="a-1"
      agentName="봇"
      form={FORM}
      onApplyDraft={vi.fn()}
      selectedSkills={[]}
      onSkillToggle={vi.fn()}
      stagedSchedules={[]}
      onStagedScheduleAdd={vi.fn()}
      onStagedScheduleRemove={vi.fn()}
      onMaxIterationsChange={vi.fn()}
      onTokenLimitChange={vi.fn()}
      onOpenersChange={vi.fn()}
      {...extra}
    />,
    { wrapper: createWrapper() },
  );

const pressed = (name: string) =>
  screen.getByRole('button', { name }).getAttribute('aria-pressed');

describe('AgentTestPanel 탭 제어 (builder-save-robustness F-2)', () => {
  it('tab 을 주지 않으면 기본 탭은 테스트다', () => {
    renderPanel();
    expect(pressed('테스트')).toBe('true');
    expect(pressed('오프너')).toBe('false');
  });

  it('tab 을 주면 그 탭을 보여준다', () => {
    renderPanel({ tab: 'opener', onTabChange: vi.fn() });
    expect(pressed('오프너')).toBe('true');
    expect(pressed('테스트')).toBe('false');
  });

  it('제어 모드에서 탭을 누르면 onTabChange 를 부른다', async () => {
    const onTabChange = vi.fn();
    renderPanel({ tab: 'opener', onTabChange });
    await userEvent.click(screen.getByRole('button', { name: '테스트' }));
    expect(onTabChange).toHaveBeenCalledWith('test');
  });

  it('비제어 모드에서 탭을 누르면 내부 상태로 바뀐다', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: '오프너' }));
    expect(pressed('오프너')).toBe('true');
  });
});
