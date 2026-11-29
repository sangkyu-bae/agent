import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import type { LlmModel } from '@/types/llmModel';
import ModelSettingsModal from './ModelSettingsModal';

const MODELS: LlmModel[] = [
  {
    id: 'm1',
    provider: 'anthropic',
    model_name: 'claude-haiku-4-5',
    display_name: 'claude-haiku-4-5',
    description: null,
    max_tokens: null,
    is_active: false,
    is_default: true,
  },
  {
    id: 'm2',
    provider: 'openai',
    model_name: 'gpt-4o',
    display_name: 'gpt-4o',
    description: null,
    max_tokens: null,
    is_active: true,
    is_default: false,
  },
];

describe('ModelSettingsModal', () => {
  it('isOpen=false면 렌더되지 않는다', () => {
    render(
      <ModelSettingsModal
        isOpen={false}
        models={MODELS}
        current={{ model: 'claude-haiku-4-5', temperature: 0.7 }}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByText('모델 설정')).toBeNull();
  });

  it('모델 변경 + 저장 시 onApply가 선택값으로 호출된다', async () => {
    const onApply = vi.fn();
    const onClose = vi.fn();
    render(
      <ModelSettingsModal
        isOpen
        models={MODELS}
        current={{ model: 'claude-haiku-4-5', temperature: 0.7 }}
        onApply={onApply}
        onClose={onClose}
      />,
    );

    await userEvent.click(screen.getByRole('combobox'));
    await userEvent.click(screen.getByRole('option', { name: /gpt-4o/ }));
    await userEvent.click(screen.getByRole('button', { name: '저장' }));

    expect(onApply).toHaveBeenCalledWith({ model: 'gpt-4o', temperature: 0.7, reasoningEffort: null });
    expect(onClose).toHaveBeenCalled();
  });

  it('취소 시 onApply 없이 onClose만 호출된다', async () => {
    const onApply = vi.fn();
    const onClose = vi.fn();
    render(
      <ModelSettingsModal
        isOpen
        models={MODELS}
        current={{ model: 'claude-haiku-4-5', temperature: 0.7 }}
        onApply={onApply}
        onClose={onClose}
      />,
    );

    await userEvent.click(screen.getByRole('button', { name: '취소' }));
    expect(onApply).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it('최대 토큰/Top P/Top K 입력은 비활성이다', () => {
    render(
      <ModelSettingsModal
        isOpen
        models={MODELS}
        current={{ model: 'claude-haiku-4-5', temperature: 0.7 }}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    const disabledInputs = screen
      .getAllByPlaceholderText('(선택)')
      .filter((el) => (el as HTMLInputElement).disabled);
    expect(disabledInputs).toHaveLength(3);
  });

  it('활성 키가 없으면 경고 배너를 표시한다', () => {
    render(
      <ModelSettingsModal
        isOpen
        models={[MODELS[0]]}
        current={{ model: 'claude-haiku-4-5', temperature: 0.7 }}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText(/API 키가 등록되지 않았습니다/)).toBeTruthy();
  });

  it('로딩 중에는 스켈레톤을 표시하고 모델 select를 숨긴다', () => {
    render(
      <ModelSettingsModal
        isOpen
        isLoading
        current={{ model: '', temperature: 0.7 }}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(document.querySelector('.animate-pulse')).not.toBeNull();
    expect(screen.queryByRole('combobox')).toBeNull();
  });

  it('에러 상태에서 다시 시도 버튼 클릭 시 onRetry가 호출된다', async () => {
    const onRetry = vi.fn();
    render(
      <ModelSettingsModal
        isOpen
        isError
        onRetry={onRetry}
        current={{ model: '', temperature: 0.7 }}
        onApply={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText('모델 목록을 불러올 수 없습니다')).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: /다시 시도/ }));
    expect(onRetry).toHaveBeenCalled();
  });
});

// ── agent-reasoning-effort §5.1: 추론 강도 선택 ──────────────────────────
const EFFORT_MODELS: LlmModel[] = [
  {
    id: 'c55',
    provider: 'anthropic',
    model_name: 'claude-sonnet-5-5',
    display_name: 'Sonnet 5.5',
    description: null,
    max_tokens: null,
    is_active: true,
    is_default: false,
    reasoning_efforts: ['low', 'medium', 'high', 'xhigh', 'max'],
  },
  {
    id: 'c46',
    provider: 'anthropic',
    model_name: 'claude-sonnet-4-6',
    display_name: 'Sonnet 4.6',
    description: null,
    max_tokens: null,
    is_active: true,
    is_default: false,
    reasoning_efforts: ['low', 'medium', 'high', 'max'],
  },
  {
    id: 'g4o',
    provider: 'openai',
    model_name: 'gpt-4o',
    display_name: 'gpt-4o',
    description: null,
    max_tokens: null,
    is_active: true,
    is_default: false,
    reasoning_efforts: [],
  },
];

describe('ModelSettingsModal — 추론 강도', () => {
  const renderModal = (
    current: { model: string; temperature: number; reasoningEffort: string | null },
    onApply = vi.fn(),
  ) => {
    render(
      <ModelSettingsModal
        isOpen
        models={EFFORT_MODELS}
        current={current as never}
        onApply={onApply}
        onClose={vi.fn()}
      />,
    );
    return onApply;
  };

  it('추론을 지원하지 않는 모델이면 추론 강도 선택이 없다', () => {
    renderModal({ model: 'gpt-4o', temperature: 0.7, reasoningEffort: null });
    expect(screen.queryByRole('combobox', { name: '추론 강도' })).toBeNull();
  });

  it('지원 모델이면 그 모델 단계만 보인다(Sonnet 4.6 에 매우 높음 없음)', async () => {
    renderModal({ model: 'claude-sonnet-4-6', temperature: 0.7, reasoningEffort: null });
    await userEvent.click(screen.getByRole('combobox', { name: '추론 강도' }));
    expect(screen.getByRole('option', { name: '모델 기본값' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: '최대' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '매우 높음' })).toBeNull();
  });

  it('고른 값이 저장 시 onApply 로 전달된다', async () => {
    const onApply = renderModal({
      model: 'claude-sonnet-5-5',
      temperature: 0.7,
      reasoningEffort: null,
    });
    await userEvent.click(screen.getByRole('combobox', { name: '추론 강도' }));
    await userEvent.click(screen.getByRole('option', { name: '낮음' }));
    await userEvent.click(screen.getByRole('button', { name: '저장' }));
    expect(onApply).toHaveBeenCalledWith({
      model: 'claude-sonnet-5-5',
      temperature: 0.7,
      reasoningEffort: 'low',
    });
  });

  it('모델을 바꿔 현재 값이 무효가 되면 모델 기본값(null)으로 되돌린다', async () => {
    const onApply = renderModal({
      model: 'claude-sonnet-5-5',
      temperature: 0.7,
      reasoningEffort: 'xhigh',
    });
    await userEvent.click(screen.getByRole('combobox', { name: '모델' }));
    await userEvent.click(screen.getByRole('option', { name: /Sonnet 4\.6/ }));
    await userEvent.click(screen.getByRole('button', { name: '저장' }));
    expect(onApply).toHaveBeenCalledWith({
      model: 'claude-sonnet-4-6',
      temperature: 0.7,
      reasoningEffort: null,
    });
  });
});

describe('ModelSettingsModal — 모델 목록을 못 읽었을 때 (Act-1 M-2)', () => {
  it('목록 로딩 중 저장해도 저장된 추론 강도를 지우지 않는다', async () => {
    const onApply = vi.fn();
    render(
      <ModelSettingsModal
        isOpen
        isLoading
        current={{ model: 'claude-sonnet-5-5', temperature: 0.7, reasoningEffort: 'medium' }}
        onApply={onApply}
        onClose={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: '저장' }));
    expect(onApply).toHaveBeenCalledWith({
      model: 'claude-sonnet-5-5',
      temperature: 0.7,
      reasoningEffort: 'medium',
    });
  });

  it('현재 모델이 목록에 없으면(미등록 모델 유지) 저장값을 그대로 둔다', async () => {
    const onApply = vi.fn();
    render(
      <ModelSettingsModal
        isOpen
        models={EFFORT_MODELS}
        current={{ model: 'ghost-model', temperature: 0.7, reasoningEffort: 'low' }}
        onApply={onApply}
        onClose={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: '저장' }));
    expect(onApply).toHaveBeenCalledWith(
      expect.objectContaining({ reasoningEffort: 'low' }),
    );
  });
});
