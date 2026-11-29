// agent-reasoning-effort §5.2 — 입력창 툴바의 추론 강도 메뉴
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import ChatInput from './ChatInput';

describe('ChatInput — 추론 강도 메뉴', () => {
  it('선택지가 없으면(미지원 모델·일반 채팅) 메뉴를 숨긴다', () => {
    render(<ChatInput onSend={vi.fn()} effortOptions={[]} />);
    expect(screen.queryByRole('button', { name: /추론 강도/ })).not.toBeInTheDocument();
  });

  it('현재 선택을 버튼에 보여 준다 (기본이면 "기본")', () => {
    const { rerender } = render(
      <ChatInput onSend={vi.fn()} effortOptions={['low', 'high']} reasoningEffort={null} />,
    );
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('기본');
    rerender(
      <ChatInput onSend={vi.fn()} effortOptions={['low', 'high']} reasoningEffort="high" />,
    );
    expect(screen.getByRole('button', { name: /추론 강도/ })).toHaveTextContent('높음');
  });

  it('메뉴에서 고르면 onReasoningEffortChange 로 알린다 (에이전트 기본 = null)', async () => {
    const onChange = vi.fn();
    render(
      <ChatInput
        onSend={vi.fn()}
        effortOptions={['low', 'high']}
        reasoningEffort="high"
        onReasoningEffortChange={onChange}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: /추론 강도/ }));
    expect(screen.getAllByRole('menuitemradio')).toHaveLength(3);
    await userEvent.click(screen.getByRole('menuitemradio', { name: '낮음' }));
    expect(onChange).toHaveBeenLastCalledWith('low');

    await userEvent.click(screen.getByRole('button', { name: /추론 강도/ }));
    await userEvent.click(screen.getByRole('menuitemradio', { name: '에이전트 기본' }));
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it('선택된 항목은 aria-checked 로 표시된다', async () => {
    render(
      <ChatInput onSend={vi.fn()} effortOptions={['low', 'high']} reasoningEffort="low" />,
    );
    await userEvent.click(screen.getByRole('button', { name: /추론 강도/ }));
    expect(screen.getByRole('menuitemradio', { name: '낮음' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
  });
});
