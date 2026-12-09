// wizard-role-subagents Design §5.1 / §8.4 F-1~F-3 — 역할 분담 카드.
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { PipelineRolePlan } from '@/types/agentPipeline';
import RolesStep from './RolesStep';

const PLAN: PipelineRolePlan = {
  mode: 'explicit',
  roles: [
    {
      name: '공시·재무 담당',
      description: '공시와 재무를 조사',
      tool_ids: ['mcp:dart:find_corp', 'mcp:dart:get_financials'],
      instruction: '공시 지침',
    },
    {
      name: '시세 담당',
      description: '주가를 분석',
      tool_ids: ['mcp:kis:get_quote'],
      instruction: '시세 지침',
    },
  ],
  parent_tool_ids: ['internal:document_generator'],
  note: '',
};

const NAMES: Record<string, string> = {
  'mcp:dart:find_corp': 'find_corp',
  'mcp:dart:get_financials': '재무 조회',
  'mcp:kis:get_quote': '현재가',
  'internal:document_generator': '문서생성기',
};

const renderStep = (overrides: Partial<Parameters<typeof RolesStep>[0]> = {}) => {
  const onConfirm = vi.fn();
  const onDecline = vi.fn();
  render(
    <RolesStep
      plan={PLAN}
      toolName={(id) => NAMES[id] ?? id}
      isPending={false}
      onConfirm={onConfirm}
      onDecline={onDecline}
      {...overrides}
    />,
  );
  return { onConfirm, onDecline, user: userEvent.setup() };
};

describe('RolesStep', () => {
  it('명시 요청이면 담당 카드와 부모 카드를 보여준다 (F-1)', () => {
    renderStep();
    expect(screen.getByText('요청하신 담당으로 나눴어요')).toBeInTheDocument();
    expect(screen.getByText('공시·재무 담당')).toBeInTheDocument();
    expect(screen.getByText('공시와 재무를 조사')).toBeInTheDocument();
    expect(screen.getByText('재무 조회')).toBeInTheDocument();
    expect(screen.getByText('시세 담당')).toBeInTheDocument();
    expect(screen.getByText('이 에이전트 (결과 정리)')).toBeInTheDocument();
    expect(screen.getByText('문서생성기')).toBeInTheDocument();
  });

  it('제안이면 나눌지 묻는다', () => {
    renderStep({ plan: { ...PLAN, mode: 'suggested' } });
    expect(screen.getByText(/역할로 나눌까요\?/)).toBeInTheDocument();
  });

  it('합친 안내(note)를 보여준다', () => {
    renderStep({ plan: { ...PLAN, note: '요청한 담당 4개 중 3개로 합쳤습니다' } });
    expect(screen.getByText('요청한 담당 4개 중 3개로 합쳤습니다')).toBeInTheDocument();
  });

  it('[이대로 진행]은 남은 담당만 넘긴다 (F-2)', async () => {
    const { onConfirm, user } = renderStep({
      plan: {
        ...PLAN,
        roles: [
          ...PLAN.roles,
          { name: '뉴스 담당', description: '뉴스', tool_ids: ['x'], instruction: '뉴스 지침' },
        ],
      },
    });
    await user.click(screen.getByRole('button', { name: '뉴스 담당 빼기' }));
    expect(screen.queryByText('뉴스 담당')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '이대로 진행' }));
    expect(onConfirm).toHaveBeenCalledWith(PLAN.roles);
  });

  it('뺀 담당의 도구는 부모 카드로 옮겨 보여준다', async () => {
    const { user } = renderStep();
    await user.click(screen.getByRole('button', { name: '시세 담당 빼기' }));
    const parent = screen.getByText('이 에이전트 (결과 정리)').closest('li')!;
    expect(parent).toHaveTextContent('현재가');
    expect(
      screen.getByText('담당이 2개보다 적으면 나누지 않고 진행합니다'),
    ).toBeInTheDocument();
  });

  it('[나누지 않기]는 onDecline 을 부른다 (F-3)', async () => {
    const { onDecline, user } = renderStep();
    await user.click(screen.getByRole('button', { name: '나누지 않기' }));
    expect(onDecline).toHaveBeenCalledTimes(1);
  });

  it('잠기면 버튼 없이 확정 표시만 남는다', () => {
    renderStep({ locked: true });
    expect(screen.getByText('✓ 확정')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '이대로 진행' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /빼기/ })).not.toBeInTheDocument();
  });

  it('요청 중에는 버튼을 막는다', () => {
    renderStep({ isPending: true });
    expect(screen.getByRole('button', { name: '나누지 않기' })).toBeDisabled();
  });

  // wizard-tool-dependencies Design §5.1 (T-17, FR-09)
  it('담당에 배정되지 않은 도구는 "직접 사용" 줄에 보인다', () => {
    renderStep({
      plan: {
        ...PLAN,
        parent_tool_ids: ['internal:document_generator', 'mcp:news:search'],
        direct_tool_ids: ['mcp:news:search'],
      },
      toolName: (id) => ({ ...NAMES, 'mcp:news:search': '뉴스 검색' })[id] ?? id,
    });
    const direct = screen.getByText('직접 사용:').parentElement as HTMLElement;
    expect(direct).toHaveTextContent('뉴스 검색');
    expect(direct).not.toHaveTextContent('문서생성기');
    expect(screen.getAllByText('뉴스 검색')).toHaveLength(1);
  });

  it('직접 사용 도구가 없으면 그 줄을 그리지 않는다', () => {
    renderStep();
    expect(screen.queryByText('직접 사용:')).not.toBeInTheDocument();
  });
});
