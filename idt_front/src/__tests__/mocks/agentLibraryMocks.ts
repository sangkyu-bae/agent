// sidebar-agent-folders MSW 핸들러 (Design §8.3) — 메모리 상태를 갖는다. JSON 본문만 쓴다(formData 금지).
import { http, HttpResponse } from 'msw';
import { API_ENDPOINTS } from '@/constants/api';
import type { SidebarAgent, SidebarFolder, SidebarLibraryResponse } from '@/types/agentLibrary';

export const mockSidebarAgent = (overrides: Partial<SidebarAgent> = {}): SidebarAgent => ({
  agent_id: 'agent-1',
  name: '여신 심사 보조',
  description: '심사 서류 요약',
  source_type: 'owned',
  visibility: 'private',
  temperature: 0.3,
  owner_user_id: '7',
  forked_from: null,
  is_pinned: false,
  created_at: '2026-11-30T09:00:00',
  openers: [],
  is_favorite: false,
  folder_ids: [],
  ...overrides,
});

export const mockSidebarFolder = (overrides: Partial<SidebarFolder> = {}): SidebarFolder => ({
  folder_id: 'folder-1',
  name: '심사',
  created_at: '2026-11-30T09:00:00',
  ...overrides,
});

interface LibraryState {
  agents: SidebarAgent[];
  folders: SidebarFolder[];
  truncated: boolean;
}

let state: LibraryState = { agents: [], folders: [], truncated: false };
let folderSeq = 0;

export const seedAgentLibrary = (next: Partial<LibraryState>) => {
  state = {
    agents: (next.agents ?? []).map((a) => ({ ...a, folder_ids: [...a.folder_ids] })),
    // 핸들러가 객체를 직접 고치므로 시드 원본(테스트 상수)이 오염되지 않게 복사한다
    folders: (next.folders ?? []).map((f) => ({ ...f })),
    truncated: next.truncated ?? false,
  };
};

export const resetAgentLibrary = () => {
  seedAgentLibrary({});
  folderSeq = 0;
};

const snapshot = (): SidebarLibraryResponse => ({
  agents: state.agents,
  folders: [...state.folders].sort((a, b) => a.name.localeCompare(b.name)),
  total: state.agents.length,
  truncated: state.truncated,
});

const notFoundAgent = () =>
  HttpResponse.json({ detail: '에이전트를 찾을 수 없습니다' }, { status: 404 });
const notFoundFolder = () =>
  HttpResponse.json({ detail: '폴더를 찾을 수 없습니다' }, { status: 404 });

const validateName = (raw: unknown, excludeId?: string) => {
  const name = typeof raw === 'string' ? raw.trim() : '';
  if (!name || name.length > 30) {
    return { error: HttpResponse.json({ detail: '폴더 이름은 1~30자로 입력하세요' }, { status: 422 }) };
  }
  const dup = state.folders.some(
    (f) => f.folder_id !== excludeId && f.name.toLowerCase() === name.toLowerCase(),
  );
  if (dup) {
    return { error: HttpResponse.json({ detail: '같은 이름의 폴더가 이미 있습니다' }, { status: 422 }) };
  }
  return { name };
};

const setFavorite = (agentId: string, on: boolean) => {
  const agent = state.agents.find((a) => a.agent_id === agentId);
  if (!agent) return notFoundAgent();
  agent.is_favorite = on;
  agent.is_pinned = on;
  return HttpResponse.json({ agent_id: agentId, is_favorite: on });
};

export const agentLibraryHandlers = [
  http.get(`*${API_ENDPOINTS.AGENT_SIDEBAR}`, () => HttpResponse.json(snapshot())),

  http.put(`*/api/v1/agents/:agentId/favorite`, ({ params }) =>
    setFavorite(String(params.agentId), true),
  ),
  http.delete(`*/api/v1/agents/:agentId/favorite`, ({ params }) =>
    setFavorite(String(params.agentId), false),
  ),

  http.put(`*/api/v1/agents/:agentId/folders`, async ({ params, request }) => {
    const agent = state.agents.find((a) => a.agent_id === params.agentId);
    if (!agent) return notFoundAgent();
    const body = (await request.json()) as { folder_ids: string[] };
    const ids = [...new Set(body.folder_ids)];
    if (ids.some((id) => !state.folders.some((f) => f.folder_id === id))) return notFoundFolder();
    agent.folder_ids = ids;
    return HttpResponse.json({ agent_id: agent.agent_id, folder_ids: ids });
  }),

  http.post(`*${API_ENDPOINTS.AGENT_FOLDER_LIST}`, async ({ request }) => {
    const body = (await request.json()) as { name: unknown };
    if (state.folders.length >= 50) {
      return HttpResponse.json({ detail: '폴더는 50개까지 만들 수 있습니다' }, { status: 422 });
    }
    const checked = validateName(body.name);
    if (checked.error) return checked.error;
    folderSeq += 1;
    const folder = mockSidebarFolder({ folder_id: `folder-new-${folderSeq}`, name: checked.name });
    state.folders.push(folder);
    return HttpResponse.json(folder, { status: 201 });
  }),

  http.patch(`*/api/v1/agent-folders/:folderId`, async ({ params, request }) => {
    const folder = state.folders.find((f) => f.folder_id === params.folderId);
    if (!folder) return notFoundFolder();
    const body = (await request.json()) as { name: unknown };
    const checked = validateName(body.name, folder.folder_id);
    if (checked.error) return checked.error;
    folder.name = checked.name;
    return HttpResponse.json(folder);
  }),

  http.delete(`*/api/v1/agent-folders/:folderId`, ({ params }) => {
    const before = state.folders.length;
    state.folders = state.folders.filter((f) => f.folder_id !== params.folderId);
    if (state.folders.length === before) return notFoundFolder();
    state.agents.forEach((a) => {
      a.folder_ids = a.folder_ids.filter((id) => id !== params.folderId);
    });
    return new HttpResponse(null, { status: 204 });
  }),
];
