// wizard-existing-subagent-recommend Design §5.1 / §5.4 — 기존 에이전트 체크 묶음.
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { PipelineSubAgentSuggestion } from '@/types/agentPipeline';
import ExistingAgentSuggestions from './ExistingAgentSuggestions';

const SUGGESTIONS: PipelineSubAgentSuggestion[] = [
  {
    agent_id: 'ag-1',
    name: '여신규정 담당',
    description: '여신 내규 조항을 찾아 답한다',
    source_type: 'owned',
    task: '규정 조항 확인',
  },
  {
    agent_id: 'ag-2',
    name: '리스크 검토 담당',
    description: '리스크 항목을 점검한다',
    source_type: 'department',
    task: '',
  },
];

describe('ExistingAgentSuggestions', () => {
  it('추천이 없으면 아무것도 그리지 않는다', () => {
    const { container } = render(
      <ExistingAgentSuggestions
        suggestions={[]}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('제목·이름·설명·맡길 일·출처 배지·참조 안내를 보이고 기본은 체크 해제다', () => {
    render(
      <ExistingAgentSuggestions
        suggestions={SUGGESTIONS}
        selectedIds={[]}
        onToggle={vi.fn()}
      />,
    );
    expect(screen.getByText('쓸 만한 기존 에이전트')).toBeInTheDocument();
    expect(screen.getByText('여신규정 담당')).toBeInTheDocument();
    expect(screen.getByText('여신 내규 조항을 찾아 답한다')).toBeInTheDocument();
    expect(screen.getByText('맡길 일: 규정 조항 확인')).toBeInTheDocument();
    expect(screen.getByText('내 것')).toBeInTheDocument();
    expect(screen.getByText('부서 공개')).toBeInTheDocument();
    expect(
      screen.getByText(/체크하면 하위 에이전트로 붙습니다/),
    ).toBeInTheDocument();
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes).toHaveLength(2);
    boxes.forEach((box) => expect(box).not.toBeChecked());
  });

  it('체크하면 agent_id 로 onToggle 을 부른다', async () => {
    const onToggle = vi.fn();
    render(
      <ExistingAgentSuggestions
        suggestions={SUGGESTIONS}
        selectedIds={[]}
        onToggle={onToggle}
      />,
    );
    await userEvent.click(
      screen.getByRole('checkbox', { name: /리스크 검토 담당/ }),
    );
    expect(onToggle).toHaveBeenCalledWith('ag-2');
  });

  it('잠기면 체크 묶음 대신 연결 개수 한 줄만 보인다', () => {
    render(
      <ExistingAgentSuggestions
        suggestions={SUGGESTIONS}
        selectedIds={['ag-1']}
        locked
        onToggle={vi.fn()}
      />,
    );
    expect(screen.getByText('기존 에이전트 1개 연결')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('잠겼는데 체크한 게 없으면 아무것도 그리지 않는다', () => {
    const { container } = render(
      <ExistingAgentSuggestions
        suggestions={SUGGESTIONS}
        selectedIds={[]}
        locked
        onToggle={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
