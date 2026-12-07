// tool-recommendation-coverage Design §5.1 / §8.4 F-1~F-3 — 같은 서버 도구 접힌 묶음.
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { CatalogTool } from '@/types/toolCatalog';
import SameServerSuggestions from './SameServerSuggestions';

const mcp = (server: string, serverName: string, tool: string): CatalogTool => ({
  tool_id: `mcp:${server}:${tool}`,
  source: 'mcp',
  name: tool,
  description: `${tool} 설명`,
  mcp_server_id: server,
  mcp_server_name: serverName,
  requires_env: [],
  is_builtin: false,
  category: null,
  max_tool_calls: null,
});

const internal = (tool: string): CatalogTool => ({
  tool_id: `internal:${tool}`,
  source: 'internal',
  name: tool,
  description: '',
  mcp_server_id: null,
  mcp_server_name: null,
  requires_env: [],
  is_builtin: false,
  category: null,
  max_tool_calls: null,
});

const CATALOG: CatalogTool[] = [
  mcp('kis', 'mcp-kis-server', 'get_price_history'),
  mcp('kis', 'mcp-kis-server', 'get_quote'),
  mcp('kis', 'mcp-kis-server', 'get_quotes'),
  mcp('dart', 'mcp-dart-server', 'find_corp'),
  internal('excel_export'),
  internal('tavily_search'),
];

const renderIt = (props: Partial<Parameters<typeof SameServerSuggestions>[0]> = {}) => {
  const onToggle = vi.fn();
  render(
    <SameServerSuggestions
      visibleIds={['mcp:kis:get_price_history', 'mcp:dart:find_corp', 'internal:excel_export']}
      catalogTools={CATALOG}
      onToggle={onToggle}
      {...props}
    />,
  );
  return { onToggle, user: userEvent.setup() };
};

describe('SameServerSuggestions', () => {
  it('F-1 형제 도구가 있는 서버만 접힌 버튼으로 보인다', () => {
    renderIt();
    const button = screen.getByRole('button', { name: 'mcp-kis-server 도구 2개 더 보기' });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('get_quote')).not.toBeInTheDocument();
    // dart 는 형제가 없어 표시하지 않는다
    expect(screen.queryByText(/mcp-dart-server/)).not.toBeInTheDocument();
  });

  it('F-2 펼쳐서 체크하면 onToggle 을 부른다', async () => {
    const { onToggle, user } = renderIt();
    await user.click(screen.getByRole('button', { name: 'mcp-kis-server 도구 2개 더 보기' }));
    const box = screen.getByRole('checkbox', { name: /get_quote$/ });
    expect(box).not.toBeChecked();
    await user.click(box);
    expect(onToggle).toHaveBeenCalledWith('mcp:kis:get_quote');
  });

  it('F-3 내부 도구만 있으면 렌더하지 않는다', () => {
    const { container } = render(
      <SameServerSuggestions
        visibleIds={['internal:excel_export']}
        catalogTools={CATALOG}
        onToggle={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('F-3 형제가 모두 카드에 있으면 렌더하지 않는다', () => {
    const { container } = render(
      <SameServerSuggestions
        visibleIds={['mcp:kis:get_price_history', 'mcp:kis:get_quote', 'mcp:kis:get_quotes']}
        catalogTools={CATALOG}
        onToggle={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('서버 이름이 없으면 서버 id 로 표시한다', () => {
    renderIt({
      catalogTools: [
        { ...mcp('x1', '', 'a'), mcp_server_name: null },
        { ...mcp('x1', '', 'b'), mcp_server_name: null },
      ],
      visibleIds: ['mcp:x1:a'],
    });
    expect(screen.getByRole('button', { name: 'x1 도구 1개 더 보기' })).toBeInTheDocument();
  });
});
