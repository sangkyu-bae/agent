import { useState } from 'react';
import type { CatalogTool } from '@/types/toolCatalog';

interface SameServerSuggestionsProps {
  /** 도구 카드에 이미 보이는 도구(추천 + 직접 추가). */
  visibleIds: string[];
  catalogTools: CatalogTool[];
  onToggle: (toolId: string) => void;
}

interface ServerGroup {
  serverId: string;
  title: string;
  siblings: CatalogTool[];
}

/** 카드에 보이는 MCP 도구의 서버마다, 카드에 없는 같은 서버 도구를 모은다. */
const buildGroups = (visibleIds: string[], catalogTools: CatalogTool[]): ServerGroup[] => {
  const visible = new Set(visibleIds);
  const byId = new Map(catalogTools.map((t) => [t.tool_id, t]));
  const serverIds: string[] = [];
  for (const id of visibleIds) {
    const serverId = byId.get(id)?.mcp_server_id;
    if (byId.get(id)?.source === 'mcp' && serverId && !serverIds.includes(serverId)) {
      serverIds.push(serverId);
    }
  }
  return serverIds
    .map((serverId) => {
      const members = catalogTools.filter((t) => t.mcp_server_id === serverId);
      return {
        serverId,
        title: members.find((t) => t.mcp_server_name)?.mcp_server_name ?? serverId,
        siblings: members.filter((t) => !visible.has(t.tool_id)),
      };
    })
    .filter((group) => group.siblings.length > 0);
};

/**
 * 같은 서버 도구 제안 (tool-recommendation-coverage Design §5.1, FR-07).
 *
 * 추천에 들어온 MCP 서버의 나머지 도구를 접힌 묶음으로 보여준다 — 추천이 놓친
 * 도구(예: 현재가 조회)를 목록 전체를 뒤지지 않고 켤 수 있게. 내부 도구 묶음은
 * 제안하지 않는다. 체크하면 선택되어 카드 본문으로 올라가고 여기서는 빠진다.
 */
const SameServerSuggestions = ({
  visibleIds,
  catalogTools,
  onToggle,
}: SameServerSuggestionsProps) => {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const groups = buildGroups(visibleIds, catalogTools);
  if (groups.length === 0) return null;

  const flip = (serverId: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(serverId)) next.delete(serverId);
      else next.add(serverId);
      return next;
    });

  return (
    <div className="space-y-2">
      {groups.map((group) => {
        const expanded = open.has(group.serverId);
        return (
          <div
            key={group.serverId}
            className="rounded-2xl border border-dashed border-zinc-200 bg-zinc-50/60"
          >
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => flip(group.serverId)}
              className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-[12.5px] font-medium text-zinc-600 transition-colors hover:text-violet-600"
            >
              <span aria-hidden>{expanded ? '▾' : '▸'}</span>
              {`${group.title} 도구 ${group.siblings.length}개 더 보기`}
            </button>
            {expanded && (
              <ul className="space-y-1 px-4 pb-3">
                {group.siblings.map((tool) => (
                  <li key={tool.tool_id}>
                    <label className="flex cursor-pointer items-start gap-3 rounded-xl px-2 py-1.5 hover:bg-white">
                      <input
                        type="checkbox"
                        checked={false}
                        onChange={() => onToggle(tool.tool_id)}
                        aria-label={tool.name}
                        className="mt-0.5 h-4 w-4 accent-violet-600"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block text-[13px] text-zinc-800">{tool.name}</span>
                        {tool.description && (
                          <span className="block truncate text-[11.5px] text-zinc-500">
                            {tool.description}
                          </span>
                        )}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
};

export default SameServerSuggestions;
