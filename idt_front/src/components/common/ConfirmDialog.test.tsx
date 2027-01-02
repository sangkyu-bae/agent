import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import ConfirmDialog from './ConfirmDialog';

const renderDialog = (extra: Partial<Parameters<typeof ConfirmDialog>[0]> = {}) => {
  const onClose = vi.fn();
  const onConfirm = vi.fn();
  render(
    <ConfirmDialog
      isOpen
      title="에이전트 등록 완료"
      description="저장했습니다."
      confirmLabel="테스트하기"
      cancelLabel="목록으로"
      variant="info"
      onClose={onClose}
      onConfirm={onConfirm}
      {...extra}
    />,
  );
  return { onClose, onConfirm };
};

describe('ConfirmDialog onCancel (builder-save-robustness F-1)', () => {
  it('onCancel 이 있으면 취소 버튼은 onCancel 만 부른다', async () => {
    const onCancel = vi.fn();
    const { onClose, onConfirm } = renderDialog({ onCancel });
    await userEvent.click(screen.getByRole('button', { name: '목록으로' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('onCancel 이 있어도 ESC 는 onClose 를 부른다(닫기 = 머무름)', async () => {
    const onCancel = vi.fn();
    const { onClose } = renderDialog({ onCancel });
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onCancel).not.toHaveBeenCalled();
  });

  it('onCancel 이 없으면 취소 버튼은 기존대로 onClose 를 부른다', async () => {
    const { onClose } = renderDialog();
    await userEvent.click(screen.getByRole('button', { name: '목록으로' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('확인 버튼은 onConfirm 을 부른다', async () => {
    const { onConfirm } = renderDialog();
    await userEvent.click(screen.getByRole('button', { name: '테스트하기' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});

describe('ConfirmDialog confirmDisabled (sub-agent-reference-integrity §5.2)', () => {
  it('확인만 막고 문구와 취소는 그대로 둔다', async () => {
    const { onClose, onConfirm } = renderDialog({ confirmDisabled: true });
    const confirm = screen.getByRole('button', { name: '테스트하기' });
    expect(confirm).toBeDisabled();
    await userEvent.click(confirm);
    expect(onConfirm).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: '목록으로' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
