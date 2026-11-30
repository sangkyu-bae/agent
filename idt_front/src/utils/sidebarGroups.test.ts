import { describe, expect, it } from 'vitest';
import { buildSidebarGroups, folderGroupKey, isSidebarGroupKey } from './sidebarGroups';
import type { SidebarAgent, SidebarFolder } from '@/types/agentLibrary';

const agent = (id: string, over: Partial<SidebarAgent> = {}): SidebarAgent => ({
  agent_id: id,
  name: `name-${id}`,
  description: '',
  source_type: 'owned',
  visibility: 'private',
  temperature: 0.3,
  owner_user_id: '7',
  forked_from: null,
  is_pinned: false,
  created_at: '2026-11-30T09:00:00',
  is_favorite: false,
  folder_ids: [],
  ...over,
});

const folder = (id: string, name: string): SidebarFolder => ({
  folder_id: id,
  name,
  created_at: '2026-11-30T09:00:00',
});

const summary = (groups: ReturnType<typeof buildSidebarGroups>) =>
  groups.map((g) => [g.key, g.agents.map((a) => a.agent_id)]);

describe('buildSidebarGroups — sidebar-agent-folders §5.2', () => {
  it('순서는 즐겨찾기 → 폴더(서버 순서=이름순) → 그 외', () => {
    const groups = buildSidebarGroups(
      [
        agent('a', { is_favorite: true }),
        agent('b', { folder_ids: ['F2'] }),
        agent('c', { folder_ids: ['F1'] }),
        agent('d'),
      ],
      [folder('F1', '마케팅'), folder('F2', '심사')],
      '',
    );
    expect(summary(groups)).toEqual([
      ['favorite', ['a']],
      ['folder:F1', ['c']],
      ['folder:F2', ['b']],
      ['other', ['d']],
    ]);
    expect(groups.map((g) => g.label)).toEqual(['즐겨찾기', '마케팅', '심사', '그 외']);
    expect(groups[1].kind).toBe('folder');
    expect(groups[1].folderId).toBe('F1');
  });

  it('F1: 즐겨찾기 + 폴더 소속이면 즐겨찾기에만 보인다', () => {
    const groups = buildSidebarGroups(
      [agent('a', { is_favorite: true, folder_ids: ['F1'] })],
      [folder('F1', '심사')],
      '',
    );
    expect(summary(groups)).toEqual([
      ['favorite', ['a']],
      ['folder:F1', []],
    ]);
  });

  it('F2: 두 폴더 소속이면 두 폴더에 모두 보인다', () => {
    const groups = buildSidebarGroups(
      [agent('a', { folder_ids: ['F1', 'F2'] })],
      [folder('F1', 'x'), folder('F2', 'y')],
      '',
    );
    expect(summary(groups)).toEqual([
      ['folder:F1', ['a']],
      ['folder:F2', ['a']],
    ]);
  });

  it('F3: 존재하지 않는 폴더 ID만 가진 에이전트는 그 외', () => {
    const groups = buildSidebarGroups([agent('a', { folder_ids: ['gone'] })], [], '');
    expect(summary(groups)).toEqual([['other', ['a']]]);
  });

  it('검색이 없으면 빈 폴더도 보이고, 빈 즐겨찾기·그 외는 숨긴다', () => {
    const groups = buildSidebarGroups([], [folder('F1', '빈 폴더')], '');
    expect(summary(groups)).toEqual([['folder:F1', []]]);
  });

  it('F4: 검색 중에는 빈 그룹을 모두 숨긴다', () => {
    const groups = buildSidebarGroups(
      [agent('a', { name: '여신 심사', folder_ids: ['F1'] }), agent('b', { name: '마케팅' })],
      [folder('F1', '심사'), folder('F2', '빈 폴더')],
      '여신',
    );
    expect(summary(groups)).toEqual([['folder:F1', ['a']]]);
  });

  it('검색은 이름·설명을 대소문자 무시로 찾고 앞뒤 공백을 무시한다', () => {
    const groups = buildSidebarGroups(
      [agent('a', { name: 'Loan Helper' }), agent('b', { description: '대출 LOAN 상담' }), agent('c')],
      [],
      '  loan ',
    );
    expect(summary(groups)).toEqual([['other', ['a', 'b']]]);
  });

  it('그룹 안 순서는 입력(서버 created_at 내림차순) 순서를 유지한다', () => {
    const groups = buildSidebarGroups([agent('z'), agent('a'), agent('m')], [], '');
    expect(summary(groups)).toEqual([['other', ['z', 'a', 'm']]]);
  });
});

describe('그룹 키 유틸', () => {
  it('folderGroupKey', () => {
    expect(folderGroupKey('abc')).toBe('folder:abc');
  });

  it('isSidebarGroupKey는 favorite·other·folder:<id>만 허용한다', () => {
    expect(isSidebarGroupKey('favorite')).toBe(true);
    expect(isSidebarGroupKey('other')).toBe(true);
    expect(isSidebarGroupKey('folder:x')).toBe(true);
    expect(isSidebarGroupKey('folder:')).toBe(false);
    expect(isSidebarGroupKey('pinned')).toBe(false);
    expect(isSidebarGroupKey('owned')).toBe(false);
    expect(isSidebarGroupKey(3)).toBe(false);
    expect(isSidebarGroupKey(null)).toBe(false);
  });
});
