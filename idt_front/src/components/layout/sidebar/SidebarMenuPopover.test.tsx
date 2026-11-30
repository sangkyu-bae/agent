import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SidebarMenuPopover from './SidebarMenuPopover';

const rect = (top: number, bottom: number, right = 200): DOMRect =>
  ({ top, bottom, left: right - 24, right, width: 24, height: bottom - top, x: right - 24, y: top, toJSON: () => ({}) }) as DOMRect;

let anchor: HTMLButtonElement;

const renderAt = (anchorRect: DOMRect, menuHeight: number) => {
  anchor = document.createElement('button');
  document.body.appendChild(anchor);
  vi.spyOn(anchor, 'getBoundingClientRect').mockReturnValue(anchorRect);
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(menuHeight);
  render(
    <SidebarMenuPopover anchor={anchor} onClose={vi.fn()} label="테스트 메뉴">
      <button type="button" role="menuitem">항목</button>
    </SidebarMenuPopover>,
  );
  return screen.getByRole('menu', { name: '테스트 메뉴' });
};

afterEach(() => {
  vi.restoreAllMocks();
  anchor?.remove();
});

describe('SidebarMenuPopover 위치 (화면 확인에서 찾은 잘림 결함)', () => {
  it('아래 공간이 충분하면 트리거 아래에 붙는다', () => {
    window.innerHeight = 735;
    const menu = renderAt(rect(100, 124), 170);
    expect(menu.style.top).toBe('128px');
  });

  it('아래 공간이 부족하면 트리거 위로 펼친다', () => {
    window.innerHeight = 735;
    const menu = renderAt(rect(640, 664), 170);
    // 640 - 4(간격) - 170
    expect(menu.style.top).toBe('466px');
  });

  it('위아래 모두 부족하면 화면 위 여백에 붙인다(내부 스크롤)', () => {
    window.innerHeight = 300;
    const menu = renderAt(rect(150, 174), 400);
    expect(menu.style.top).toBe('8px');
  });
});
