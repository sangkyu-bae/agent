# sidebar-agent-folders Design Document

> **Summary**: 채팅 사이드바 에이전트 목록을 즐겨찾기 · 사용자 폴더 · 그 외로 나누고 전체를 보여 준다. 새 모듈 `agent_folder`와 사이드바 전용 조회 `GET /api/v1/agents/my/sidebar`로 구현하며, 기존 `/agents/my`는 바꾸지 않는다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Planning Doc**: [sidebar-agent-folders.plan.md](../../01-plan/features/sidebar-agent-folders.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 사이드바가 20개까지만 보여 주고 정리 수단이 없어, 에이전트가 늘면 찾을 수 없다 |
| **WHO** | 에이전트를 여러 개 만들거나 구독한 사용자(P2 KB 운영자·에이전트 소유자 중심) |
| **RISK** | `/agents/my` 기본 동작 변경 시 스토어 "내 에이전트" 탭 페이지네이션이 깨짐 → 사이드바 전용 조회를 분리하고 기존 엔드포인트는 그대로 둔다 |
| **SUCCESS** | 에이전트 21개 이상에서 전부 표시, 즐겨찾기·폴더 지정이 새로고침·다른 브라우저에서 유지, 폴더 삭제 시 에이전트 손실 0 |
| **SCOPE** | 백엔드(V107 마이그레이션 · 도메인 · API) → 프론트(타입·서비스·훅 · 사이드바 그룹 · ⋯ 메뉴 · 검색) |

---

## 1. Overview

### 1.1 Design Goals

- 사이드바 조회 한 번으로 에이전트 전체(상한 500)와 즐겨찾기·폴더 상태를 받는다. 조회 수는 에이전트 수와 관계없이 고정(5회)이다.
- 즐겨찾기·폴더는 사용자별 상태로 에이전트 정의와 분리한다. 소유·포크·구독을 같은 방식으로 다룬다.
- 기존 `/agents/my`, 스토어 탭, 게시 모달은 동작이 바뀌지 않는다.
- 구독 해지, 에이전트 삭제, 자동 포크가 일어나도 고아 행이 남지 않고 사용자가 정리한 위치가 유지된다.

### 1.2 Design Principles

- **조회 시 거르기 + 변경 시 정리**: 화면에는 라이브러리(소유·포크·구독 중이며 삭제되지 않은 에이전트)와 교집합인 행만 내보낸다. 정리 누락이 있어도 화면에는 나타나지 않는다.
- **기존 유스케이스에는 선택 주입**: `SubscribeUseCase`, `AutoForkService`, `DeleteAgentUseCase`에 `placement_service=None`을 추가한다. 기존 생성자 호출과 테스트 픽스처는 그대로 동작한다.
- **폴더 소속은 집합 교체**: 한 에이전트의 폴더 목록을 `PUT`으로 통째로 바꾼다. 체크 목록 화면과 맞고, 같은 요청을 다시 보내도 결과가 같다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: Minimal | Option B: Clean | Option C: Pragmatic |
|----------|:-:|:-:|:-:|
| **Approach** | `agent_builder`에 추가, `/agents/my?size=500` 재사용 | 새 도메인 + 기존 목록 조회 리팩터링 + `is_pinned` 경로 제거 | 새 모듈 `agent_folder` + 사이드바 전용 조회, `/my` 무변경 |
| **New Files** | ~4 | ~16 | ~14 |
| **Modified Files** | ~8 | ~14 | ~10 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Medium | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | Medium (구독마다 무거운 개별 조회 최대 500회) | High (스토어 탭 회귀) | Low |
| **Recommendation** | — | — | **Selected** |

**Selected**: Option C — **Rationale**: 기존 `/my` 경로는 구독마다 `find_by_id`(워커·미들웨어 포함 조회)를 호출한다. 이 경로를 500건으로 늘리면 느려지고, 고치면 스토어 탭이 영향을 받는다. 사이드바만 요약 컬럼 일괄 조회로 분리하면 두 문제를 함께 피한다.

### 2.1 Component Diagram

```
[AppSidebar / AgentList]
   │ useAgentLibrary()            ─── GET  /api/v1/agents/my/sidebar
   │ useToggleFavorite()          ─── PUT|DELETE /api/v1/agents/{id}/favorite
   │ useSetAgentFolders()         ─── PUT  /api/v1/agents/{id}/folders
   │ useCreate/Rename/DeleteFolder ── POST|PATCH|DELETE /api/v1/agent-folders[/{folder_id}]
   ▼
[agent_library_router]  (src/api/routes/agent_library_router.py)
   ▼
[application/agent_folder]
   GetSidebarLibraryUseCase ── AgentLibraryReader (요약 조회) + FavoriteRepo + FolderRepo + OpenerRepo
   FavoriteUseCase / FolderUseCase / SetAgentFoldersUseCase
   AgentPlacementService ◄── SubscribeUseCase.unsubscribe / update_pin
                         ◄── AutoForkService.fork_for_subscribers (포크로 이동)
                         ◄── DeleteAgentUseCase (남은 행 정리)
   ▼
[infrastructure/agent_folder]  MySQL: user_agent_favorite, agent_folder, agent_folder_item
```

### 2.2 Data Flow

```
사이드바 진입 → GET /agents/my/sidebar
  → reader: agent_definition LEFT JOIN user_agent_subscription (1쿼리, LIMIT 501)
  → favorites(user) 1쿼리 · folders(user) 1쿼리 · folder_items(user의 폴더) 1쿼리 · openers(agent_ids) 1쿼리
  → 라이브러리 밖 agent_id 행은 버림 → 응답
⋯ 메뉴 조작 → 낙관적 갱신(캐시 수정) → API → 성공: 유지 / 실패: 되돌림 + 토스트 → onSettled 재조회
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| GetSidebarLibraryUseCase | AgentLibraryReader, AgentFavoriteRepository, AgentFolderRepository, opener_repo(`list_by_agent_ids`) | 사이드바 응답 조립 |
| FavoriteUseCase / SetAgentFoldersUseCase | AgentLibraryReader.is_in_library | 라이브러리 밖 에이전트 거절(404) |
| AgentPlacementService | 두 리포지토리 | 해지·삭제·자동 포크 시 행 정리·이동 |
| SubscribeUseCase / AutoForkService / DeleteAgentUseCase | AgentPlacementService (선택 주입) | 정리 호출 |

---

## 3. Data Model

### 3.1 Entity Definition

```python
# src/domain/agent_folder/entities.py
@dataclass
class AgentFolder:
    id: str            # UUID
    user_id: str
    name: str          # FolderNamePolicy.normalize 결과
    sort_order: int    # 예약 (이번 사이클 0 고정)
    created_at: datetime
    updated_at: datetime

# src/domain/agent_folder/policies.py
class FolderNamePolicy:
    MAX_LENGTH = 30
    @staticmethod
    def normalize(raw: str) -> str: ...   # strip, 빈 문자열·31자 이상이면 FolderNameInvalidError

class FolderLimitPolicy:
    MAX_FOLDERS_PER_USER = 50
```

즐겨찾기와 폴더 소속은 (user_id, agent_id) / (folder_id, agent_id) 쌍만 의미가 있어 별도 엔티티를 두지 않고 리포지토리가 ID 집합으로 다룬다.

### 3.2 Entity Relationships

```
users(소프트 참조) 1 ── N agent_folder 1 ── N agent_folder_item N ── 1 agent_definition(소프트 참조)
users(소프트 참조) 1 ── N user_agent_favorite N ── 1 agent_definition(소프트 참조)
```

- `agent_id`는 FK를 두지 않는다. `agent_definition`은 소프트 삭제라 CASCADE가 동작하지 않고, create_all로 만든 테이블이라 콜레이션 불일치(errno 3780, V037·V103 선례) 위험이 있다. 정리는 애플리케이션이 맡는다(§2.3).
- `agent_folder_item.folder_id → agent_folder.id`만 `ON DELETE CASCADE` FK를 둔다. 같은 마이그레이션에서 만든 두 테이블이라 콜레이션이 같다.

### 3.3 Database Schema — `V107__create_agent_folder_and_favorite.sql`

```sql
-- sidebar-agent-folders Design §3.3
-- 테이블 레벨 COLLATE를 명시하지 않는다(DB 기본 상속, V103 선례).
-- agent_id는 소프트 참조: agent_definition은 소프트 삭제라 정리는 애플리케이션이 맡는다.
CREATE TABLE user_agent_favorite (
    id         VARCHAR(36)  NOT NULL COMMENT '행 ID (UUID)',
    user_id    VARCHAR(100) NOT NULL COMMENT '사용자 ID',
    agent_id   VARCHAR(36)  NOT NULL COMMENT '에이전트 ID (소프트 참조)',
    created_at DATETIME     NOT NULL COMMENT '즐겨찾기 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_user_agent_favorite (user_id, agent_id),
    INDEX ix_user_agent_favorite_agent (agent_id)
) ENGINE=InnoDB COMMENT='사이드바 즐겨찾기 (sidebar-agent-folders)';

CREATE TABLE agent_folder (
    id         VARCHAR(36)  NOT NULL COMMENT '폴더 ID (UUID)',
    user_id    VARCHAR(100) NOT NULL COMMENT '소유자 user_id',
    name       VARCHAR(30)  NOT NULL COMMENT '폴더 이름 (앞뒤 공백 제거)',
    sort_order INT          NOT NULL DEFAULT 0 COMMENT '수동 정렬 예약 (미사용)',
    created_at DATETIME     NOT NULL COMMENT '생성 시각 (UTC)',
    updated_at DATETIME     NOT NULL COMMENT '수정 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_agent_folder_user_name (user_id, name),
    INDEX ix_agent_folder_user (user_id)
) ENGINE=InnoDB COMMENT='사이드바 사용자 폴더 (sidebar-agent-folders)';

CREATE TABLE agent_folder_item (
    folder_id  VARCHAR(36) NOT NULL COMMENT '폴더 ID',
    agent_id   VARCHAR(36) NOT NULL COMMENT '에이전트 ID (소프트 참조)',
    created_at DATETIME    NOT NULL COMMENT '추가 시각 (UTC)',
    PRIMARY KEY (folder_id, agent_id),
    INDEX ix_agent_folder_item_agent (agent_id),
    CONSTRAINT fk_agent_folder_item_folder FOREIGN KEY (folder_id)
        REFERENCES agent_folder(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='폴더-에이전트 소속 (다중 소속 허용)';

-- Plan FR-15: 기존 구독 고정을 즐겨찾기로 복사 (컬럼은 유지)
INSERT INTO user_agent_favorite (id, user_id, agent_id, created_at)
SELECT UUID(), s.user_id, s.agent_id, s.subscribed_at
FROM user_agent_subscription s
WHERE s.is_pinned = 1;
```

- 같은 이름 금지는 DB 기본 콜레이션(대소문자 구분 없음) 기준이다. "Work"와 "work"는 같은 이름으로 본다.
- ORM 모델은 `src/infrastructure/agent_folder/models.py`에 같은 정의로 둔다. ORM에는 FK를 선언하지 않고 DDL이 진실이다(위키 erd-agent-run 패턴).

---

## 4. API Specification

### 4.1 Endpoint List

| Method | Path | Description | Auth |
|--------|------|-------------|------|
| GET | `/api/v1/agents/my/sidebar` | 사이드바 라이브러리 전체 (에이전트 + 폴더) | Required |
| PUT | `/api/v1/agents/{agent_id}/favorite` | 즐겨찾기 켜기 (멱등) | Required |
| DELETE | `/api/v1/agents/{agent_id}/favorite` | 즐겨찾기 끄기 (멱등) | Required |
| PUT | `/api/v1/agents/{agent_id}/folders` | 에이전트의 폴더 소속 집합 교체 | Required |
| POST | `/api/v1/agent-folders` | 폴더 생성 | Required |
| PATCH | `/api/v1/agent-folders/{folder_id}` | 폴더 이름 변경 | Required |
| DELETE | `/api/v1/agent-folders/{folder_id}` | 폴더 삭제 (소속만 정리) | Required |
| PATCH | `/api/v1/agents/{agent_id}/subscribe` | **기존** — 내부를 즐겨찾기로 연결 (요청·응답 모양 유지) | Required |

라우터: 새 파일 `src/api/routes/agent_library_router.py`. `main.py`에서 `agent_builder_router`보다 **먼저** `include_router` 한다. `GET /agents/my/sidebar`는 2단 경로라 `GET /agents/{agent_id}`와 겹치지 않지만, 등록 순서로 한 번 더 막는다.

### 4.2 Detailed Specification

#### `GET /api/v1/agents/my/sidebar`

**Response (200):**
```json
{
  "agents": [
    {
      "agent_id": "uuid", "name": "여신 심사 보조", "description": "...",
      "source_type": "owned | forked | subscribed",
      "visibility": "private", "temperature": 0.3,
      "owner_user_id": "12", "forked_from": null,
      "is_pinned": true,
      "openers": ["..."], "llm_model_id": "uuid", "created_at": "2026-11-30T01:00:00",
      "is_favorite": true,
      "folder_ids": ["folder-uuid-1", "folder-uuid-2"]
    }
  ],
  "folders": [ { "folder_id": "folder-uuid-1", "name": "심사", "created_at": "..." } ],
  "total": 37,
  "truncated": false
}
```

- `agents` 항목은 `MyAgentSummary`를 상속한 `SidebarAgentSummary`다. 채팅 헤더가 쓰는 `toAgentSummary()`가 그대로 동작한다.
- `is_pinned`는 호환용으로 `is_favorite`와 같은 값을 넣는다.
- `folder_ids`에는 라이브러리 안 에이전트에 대한 소속만 담는다. 즐겨찾기 우선 표시는 프론트가 판단한다(§5.2). 서버는 사실만 준다.
- 정렬: `agents`는 `created_at` 내림차순, `folders`는 `name` 오름차순.
- 상한: 500건. reader가 501건을 가져와 넘으면 500건만 주고 `truncated=true`.
- `total`은 **반환한 에이전트 수**다. 잘렸을 때 실제 전체 수가 아니다(전체 수를 세는 추가 쿼리를 두지 않음). 화면은 `truncated`로 안내한다. (v0.2 정정)

#### `PUT /api/v1/agents/{agent_id}/favorite` · `DELETE` 동일 경로

**Response (200):** `{ "agent_id": "uuid", "is_favorite": true }`
- 이미 켜져 있거나 꺼져 있어도 200(멱등).
- 라이브러리 밖 에이전트 → 404 `AGENT_NOT_IN_LIBRARY`.

#### `PUT /api/v1/agents/{agent_id}/folders`

**Request:** `{ "folder_ids": ["folder-uuid-1"] }` (빈 배열 = 모든 폴더에서 뺌, 최대 50개, 중복 제거)
**Response (200):** `{ "agent_id": "uuid", "folder_ids": ["folder-uuid-1"] }`
- 하나라도 본인 폴더가 아니면 전체 거절 404 `FOLDER_NOT_FOUND` (부분 적용 없음).
- 라이브러리 밖 에이전트 → 404 `AGENT_NOT_IN_LIBRARY`.

#### `POST /api/v1/agent-folders`

**Request:** `{ "name": "심사" }` → **Response (201):** `{ "folder_id": "uuid", "name": "심사", "created_at": "..." }`
- 422: `FOLDER_NAME_INVALID`(빈 이름·30자 초과), `FOLDER_NAME_DUPLICATE`, `FOLDER_LIMIT_EXCEEDED`(51번째).
- 같은 이름 동시 생성은 UQ 위반(IntegrityError)을 `FOLDER_NAME_DUPLICATE`로 바꾼다.

#### `PATCH /api/v1/agent-folders/{folder_id}`

**Request:** `{ "name": "심사 2팀" }` → **Response (200):** 폴더 객체. 오류는 POST와 같고, 타 사용자 폴더는 404.

#### `DELETE /api/v1/agent-folders/{folder_id}`

**Response (204).** `agent_folder_item`은 FK CASCADE로 함께 지워진다. 에이전트와 즐겨찾기는 건드리지 않는다. 타 사용자 폴더는 404.

#### 기존 `PATCH /api/v1/agents/{agent_id}/subscribe` (변경)

- 구독이 없으면 지금처럼 404.
- `is_pinned` 값에 따라 즐겨찾기를 켜거나 끄고, `user_agent_subscription.is_pinned` 컬럼도 같은 값으로 쓴다(롤백 대비, 기존 `/my` 응답과 일치).
- 응답 `is_pinned`는 즐겨찾기 값이다.

---

## 5. UI/UX Design

### 5.1 Screen Layout

```
┌ 사이드바 ─────────────────────────┐
│ [🔍 에이전트 검색            ]   │
│  에이전트          [+폴더] [↻]   │
│  ✦ SUPER AI Agent                │  ← 기존처럼 맨 위 고정
│ ▾ ★ 즐겨찾기 3                   │
│    여신 심사 보조        구독 ⋯  │  ← hover/focus 시 ⋯
│ ▾ 📁 심사 4                  ⋯   │  ← 폴더 제목 ⋯ (이름 변경·삭제)
│    ...                           │
│ ▸ 📁 마케팅 0                ⋯   │
│      (비어 있음)                 │
│ ▾ 그 외 12                       │
│    ...                           │
│ ⚠ 500개까지만 표시합니다 (truncated일 때) │
└──────────────────────────────────┘

에이전트 ⋯ 메뉴 (portal, role="menu")
  ☆ 즐겨찾기에 추가 / ★ 즐겨찾기 해제
  ───────────
  폴더
  ☑ 심사            (menuitemcheckbox)
  ☐ 마케팅
  + 새 폴더 만들기   → 인라인 입력, Enter 생성 후 이 에이전트에 바로 추가
  (즐겨찾기 상태이면) "즐겨찾기에 있어 폴더에는 표시되지 않습니다"
```

### 5.2 그룹 규칙 (순수 함수 `buildSidebarGroups`)

입력: `agents`, `folders`, `search` → 출력: `{ key, kind: 'favorite'|'folder'|'other', label, folderId?, agents[] }[]`

1. `search`가 있으면 이름·설명 소문자 포함으로 먼저 거른다.
2. 즐겨찾기 그룹: `is_favorite`인 에이전트.
3. 폴더 그룹(이름순): `folder_ids`에 폴더 ID가 있고 `is_favorite`가 아닌 에이전트. 한 에이전트가 여러 폴더에 동시에 보일 수 있다.
4. 그 외: `is_favorite`가 아니고, 존재하는 폴더 ID를 하나도 갖지 않은 에이전트.
5. 빈 그룹: 검색 중에는 모두 숨긴다. 검색이 없을 때 폴더 그룹은 비어 있어도 보이고("비어 있음"), 즐겨찾기·그 외는 비면 숨긴다.
6. 각 그룹 안 순서는 서버 순서(`created_at` 내림차순)를 유지한다.
7. 검색 중에는 접힌 그룹도 펼쳐서 보여 준다(접기 상태 자체는 바꾸지 않음).

그룹 키: `favorite`, `other`, `folder:<folder_id>`. `layoutStore.collapsedAgentGroups`가 이 키를 저장한다.

### 5.3 User Flow

```
즐겨찾기: 항목 ⋯ → 즐겨찾기에 추가 → 항목이 즐겨찾기 그룹으로 즉시 이동
폴더 지정: 항목 ⋯ → 폴더 체크 → 해당 폴더에 즉시 표시 (메뉴는 열린 채 유지, 여러 개 체크 가능)
새 폴더: [+폴더] 또는 항목 ⋯ → 새 폴더 만들기 → 이름 입력 Enter → (항목 메뉴에서 만든 경우) 그 에이전트를 새 폴더에 추가
이름 변경: 폴더 ⋯ → 이름 변경 → 제목이 입력란으로 바뀜 → Enter 저장 / Escape 취소
폴더 삭제: 폴더 ⋯ → 삭제 → ConfirmDialog "폴더만 삭제되고 안의 에이전트는 그대로 남습니다" → 확인
```

### 5.4 Component List

| Component | Location | Responsibility |
|-----------|----------|----------------|
| `AgentList` (수정) | `src/components/layout/sidebar/AgentList.tsx` | 검색 입력, `buildSidebarGroups` 결과 렌더, 그룹 접기, truncated 안내 |
| `AgentItemMenu` (신규) | `src/components/layout/sidebar/AgentItemMenu.tsx` | 항목 ⋯ 메뉴: 즐겨찾기 토글, 폴더 체크 목록, 새 폴더 |
| `FolderHeaderMenu` (신규) | `src/components/layout/sidebar/FolderHeaderMenu.tsx` | 폴더 ⋯ 메뉴: 이름 변경 진입, 삭제(ConfirmDialog) |
| `FolderNameInput` (신규) | `src/components/layout/sidebar/FolderNameInput.tsx` | 생성·이름 변경 공용 인라인 입력 (30자 제한, Enter/Escape, 서버 422 문구 표시) |
| `buildSidebarGroups` (신규) | `src/utils/sidebarGroups.ts` | §5.2 규칙 순수 함수 |
| `AppSidebar` (수정) | `src/components/layout/AppSidebar.tsx` | `folders`, `truncated` props 전달 |
| `AgentChatLayout` (수정) | `src/components/layout/AgentChatLayout.tsx` | `useMyAgents()` → `useAgentLibrary()` |

메뉴는 사이드바 스크롤 영역에 잘리지 않도록 `createPortal(document.body)`로 띄우고, 트리거의 `getBoundingClientRect()`로 위치를 잡는다. 열 때 첫 항목 포커스, Escape·바깥 클릭으로 닫고 트리거로 포커스를 돌려준다(`EffortMenu` 패턴).

출처 배지: `subscribed` → "구독", `forked` → "포크". 가장 흔한 `owned`는 배지를 달지 않는다.

### 5.5 Page UI Checklist

#### 채팅 사이드바

- [ ] 검색 입력: placeholder "에이전트 검색", 지우기 버튼(값이 있을 때)
- [ ] 섹션 헤더: "에이전트", [+폴더] 버튼(aria-label "새 폴더"), [↻] 새로고침(기존)
- [ ] SUPER AI Agent 항목 맨 위 (⋯ 메뉴 없음)
- [ ] 그룹 헤더: 접기 화살표, 아이콘(★/📁/없음), 이름, 개수, 폴더만 ⋯ 버튼
- [ ] 빈 폴더: "비어 있음" 문구
- [ ] 에이전트 항목: 이름, 설명 1줄, 출처 배지(구독·포크), 즐겨찾기 별(기존 Star 재사용), hover·focus 시 ⋯
- [ ] 에이전트 ⋯ 메뉴: 즐겨찾기 토글 1개, "폴더" 소제목, 폴더별 체크 항목, "새 폴더 만들기", 즐겨찾기 상태 안내 문구
- [ ] 폴더 ⋯ 메뉴: "이름 변경", "삭제"
- [ ] 삭제 확인 대화상자: 제목 "폴더 삭제", 본문 안내, [취소] [삭제]
- [ ] 검색 결과 없음: "검색 결과가 없습니다"
- [ ] truncated: "에이전트가 많아 500개까지만 표시합니다. 검색을 이용하세요."
- [ ] 로딩·오류·재시도: 기존 문구 유지

---

## 6. Error Handling

### 6.1 Error Code Definition

| HTTP | Code (domain error) | Message (detail) | 발생 |
|------|---------------------|------------------|------|
| 404 | `AgentNotInLibraryError` | 에이전트를 찾을 수 없습니다 | 라이브러리 밖·삭제된 에이전트 |
| 404 | `FolderNotFoundError` | 폴더를 찾을 수 없습니다 | 없는 폴더·타 사용자 폴더 (존재 여부 노출 안 함) |
| 422 | `FolderNameInvalidError` | 폴더 이름은 1~30자로 입력하세요 | 빈 이름·30자 초과 |
| 422 | `FolderNameDuplicateError` | 같은 이름의 폴더가 이미 있습니다 | UQ 위반 포함 |
| 422 | `FolderLimitExceededError` | 폴더는 50개까지 만들 수 있습니다 | 51번째 생성 |
| 422 | (Pydantic) | — | `folder_ids` 51개 이상, 타입 오류 |

도메인 오류는 `src/domain/agent_folder/errors.py`에 두고 라우터에서 HTTPException으로 바꾼다. 기존 라우터 관례(`detail=str`)를 따른다.

### 6.2 프론트 처리

- `authApiClient` 인터셉터가 `ApiError(message, status, code)`로 바꾼다. 422는 `FolderNameInput` 아래에 `err.message`를 그대로 보여 준다(`err.response` 사용 금지).
- 즐겨찾기·폴더 지정 실패: 캐시를 되돌리고 토스트 "변경하지 못했습니다. 다시 시도하세요."
- 404(다른 탭에서 해지·삭제): 토스트 후 사이드바 재조회.

---

## 7. Security Considerations

- [ ] 모든 쿼리는 `current_user.id`로 범위를 제한한다. 폴더 변경·삭제는 `WHERE id=:folder_id AND user_id=:user_id`.
- [ ] 타 사용자 폴더·에이전트는 403이 아닌 404로 응답해 존재 여부를 숨긴다.
- [ ] 즐겨찾기·폴더 지정 대상은 `is_in_library(user, agent)`를 통과해야 한다. 볼 권한 없는 에이전트 ID를 저장할 수 없다.
- [ ] 폴더 이름은 React 텍스트로만 렌더한다(HTML 삽입 없음).
- [ ] `folder_ids` 요청 상한 50으로 큰 요청을 막는다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| L0 단위 | 도메인 정책, 유스케이스(가짜 리포지토리), `buildSidebarGroups`, layoutStore merge | pytest / Vitest | Do |
| L0 통합 | 리포지토리·reader SQL (로컬 MySQL), 라우터 (TestClient + dependency override) | pytest | Do |
| L0 UI | AgentList·AgentItemMenu·FolderHeaderMenu·훅 낙관적 갱신 | Vitest + RTL + MSW | Do |
| L1 API | 실서버 curl 시나리오 | curl | Check |
| L2/L3 화면 | 사용자가 서버 기동 후 브라우저 확인 | Chrome | Check |

### 8.2 백엔드 테스트 시나리오 (pytest)

| # | 대상 | 시나리오 | 기대 |
|---|------|---------|------|
| B1 | FolderNamePolicy | "  심사  " / "" / 31자 | "심사" / Invalid / Invalid |
| B2 | FolderUseCase.create | 50개 보유 상태에서 생성 | FolderLimitExceededError |
| B3 | FolderUseCase.create | 같은 이름, IntegrityError 발생 | FolderNameDuplicateError |
| B4 | FolderUseCase.rename/delete | 타 사용자 폴더 | FolderNotFoundError |
| B5 | SetAgentFoldersUseCase | 본인 폴더 1 + 타인 폴더 1 | 전체 거절, 기존 소속 유지 |
| B6 | SetAgentFoldersUseCase | [A,B] → [B,C] | 소속이 정확히 {B,C} |
| B7 | FavoriteUseCase | 라이브러리 밖 에이전트 | AgentNotInLibraryError |
| B8 | FavoriteUseCase | 두 번 켜기 | 행 1개, 오류 없음 |
| B9 | GetSidebarLibraryUseCase | 소유 10·포크 5·구독 10 | 25개, source_type 정확, 조회 호출 5회 고정 |
| B10 | GetSidebarLibraryUseCase | 해지된 에이전트의 즐겨찾기·소속 행 잔존 | 응답에서 제외 |
| B11 | GetSidebarLibraryUseCase | 501개 | 500개 + truncated=true |
| B12 | SubscribeUseCase.unsubscribe | placement_service 주입 | 해당 사용자의 즐겨찾기·소속 삭제 |
| B13 | SubscribeUseCase.update_pin | is_pinned=true | 즐겨찾기 생성 + 컬럼 갱신 + 응답 true |
| B14 | AutoForkService | 구독자 즐겨찾기 + 폴더 2개 | 새 포크 ID로 이동, 원본 ID 행 0 |
| B15 | AutoForkService | 이미 포크를 가진 구독자 | 기존 포크 ID로 이동 |
| B16 | DeleteAgentUseCase | 소유자 즐겨찾기 존재 | 삭제 후 해당 agent_id 행 0 |
| B17 | placement_service=None | 기존 생성자 호출 | 기존 테스트 전부 통과 |
| B18 | Router | 각 엔드포인트 정상·404·422 매핑 | 상태 코드·detail |
| B19 | Router | `GET /agents/my` 응답 | 변경 전 스냅샷과 같은 필드 |
| B20 | Migration | 로컬 DB에 V107 적용 | is_pinned=1 구독 수 = 즐겨찾기 수 |

### 8.3 프론트 테스트 시나리오 (Vitest)

| # | 대상 | 시나리오 | 기대 |
|---|------|---------|------|
| F1 | buildSidebarGroups | 즐겨찾기 + 폴더 소속 에이전트 | 즐겨찾기에만 있음 |
| F2 | buildSidebarGroups | 2개 폴더 소속 | 두 폴더에 모두 있음 |
| F3 | buildSidebarGroups | 없는 폴더 ID만 가진 에이전트 | 그 외 |
| F4 | buildSidebarGroups | 검색 + 빈 폴더 | 빈 그룹 숨김 |
| F5 | AgentList | 25개 응답 | 25개 렌더 |
| F6 | AgentItemMenu | 즐겨찾기 클릭 | 즉시 즐겨찾기 그룹으로 이동(낙관적), PUT 호출 |
| F7 | AgentItemMenu | PUT 500 | 원위치 + 토스트 |
| F8 | AgentItemMenu | 폴더 체크 | PUT folders 본문이 체크 집합 |
| F9 | AgentItemMenu | 키보드 Enter 열기 / Escape 닫기 / 포커스 복귀 | 통과 |
| F10 | FolderNameInput | 422 FOLDER_NAME_DUPLICATE | 입력란 아래 서버 문구 |
| F11 | FolderHeaderMenu | 삭제 확인 | DELETE 호출, 에이전트는 그 외로 |
| F12 | layoutStore merge | 저장값 `['pinned','owned','folder:x','favorite']` | `['folder:x','favorite']` |
| F13 | AgentChatLayout | 선택 에이전트 헤더 | 새 데이터로 기존과 같은 표시 |

MSW 핸들러는 JSON 본문만 쓴다(`formData()` 금지, 메모리 기록).

### 8.4 L1 API (Check 단계, 실서버)

| # | Endpoint | Test | Expected |
|---|----------|------|----------|
| 1 | GET /agents/my/sidebar | 토큰 없이 | 401 |
| 2 | GET /agents/my/sidebar | 정상 | 200, agents·folders·total·truncated |
| 3 | POST /agent-folders | 31자 | 422 |
| 4 | PUT /agents/{id}/folders | 타인 폴더 ID | 404 |
| 5 | DELETE /agent-folders/{id} | 정상 | 204, 재조회 시 에이전트 유지 |
| 6 | GET /agents/my | 정상 | 기존과 같은 모양 |

### 8.5 Seed Data

| Entity | Minimum | Key Fields |
|--------|:-------:|-----------|
| 소유 에이전트 | 15 | 서로 다른 created_at |
| 구독 에이전트 | 8 | 1건은 is_pinned=1 (V107 복사 확인) |
| 포크 에이전트 | 2 | forked_from 설정 |

로컬 시드는 스크래치 스크립트로 만들고 확인 후 지운다(DB에 남기는 경우 메모리에 기록).

---

## 9. Clean Architecture

### 9.1 Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| AgentFolder, FolderNamePolicy, FolderLimitPolicy, errors, repository·reader 인터페이스 | Domain | `src/domain/agent_folder/` |
| GetSidebarLibraryUseCase, FavoriteUseCase, FolderUseCase, SetAgentFoldersUseCase, AgentPlacementService, schemas | Application | `src/application/agent_folder/` |
| ORM 모델, FolderRepository, FavoriteRepository, AgentLibraryReader | Infrastructure | `src/infrastructure/agent_folder/` |
| agent_library_router | Interface | `src/api/routes/agent_library_router.py` |
| 타입 | Front Domain | `src/types/agentLibrary.ts` |
| 서비스·훅 | Front Application | `src/services/agentLibraryService.ts`, `src/hooks/useAgentLibrary.ts` |
| 그룹 규칙 | Front Utils | `src/utils/sidebarGroups.ts` |
| 컴포넌트 | Front Presentation | `src/components/layout/sidebar/` |

### 9.2 Dependency Rules

- `application/agent_folder`는 `domain/agent_folder` 인터페이스만 안다. reader SQL은 infrastructure에만 있다.
- `application/agent_builder`(Subscribe·AutoFork·Delete)는 `AgentPlacementService`를 생성자 인자로만 받는다(import는 `TYPE_CHECKING`).
- `domain/agent_folder`는 `agent_builder` 도메인을 import하지 않는다. source_type은 reader가 계산해 DTO로 넘긴다.

---

## 10. Coding Convention Reference

| Item | Rule |
|------|------|
| 런타임 상수 | 컴포넌트 파일에서 export 금지. 그룹 키 상수 `SIDEBAR_GROUP = { FAVORITE: 'favorite', OTHER: 'other' } as const`와 `FOLDER_GROUP_PREFIX`는 `src/types/agentLibrary.ts` |
| 쿼리 키 | `queryKeys.agent.library: () => [...queryKeys.agent.all, 'library'] as const` — 기존 `agent.all` 무효화(구독·해지·수정)가 사이드바도 갱신. `agent.my(params)`와 겹치지 않게 'my' 아래에 두지 않음 |
| 무효화 추가 | 에이전트 생성·삭제 훅에도 `queryKeys.agent.all` 무효화 추가 (지금은 생성 시 사이드바가 갱신되지 않음) |
| React Compiler | `useEffect` deps 억제 주석 금지, `useCallback`+deps |
| 포맷 | prettier 일괄 적용 금지, 변경 줄만 |
| 로깅 | 유스케이스 start/done/failed + request_id (기존 패턴) |
| 테스트 실행 | 백엔드 `uv run python -m pytest`, 프론트 회귀 `--no-file-parallelism` |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V107__create_agent_folder_and_favorite.sql          (신규)
  src/domain/agent_folder/{__init__,entities,policies,errors,interfaces}.py          (신규)
  src/application/agent_folder/{__init__,schemas,get_sidebar_library_use_case,
      favorite_use_case,folder_use_case,set_agent_folders_use_case,placement_service}.py  (신규)
  src/infrastructure/agent_folder/{__init__,models,folder_repository,
      favorite_repository,library_reader}.py                          (신규)
  src/api/routes/agent_library_router.py                              (신규)
  src/application/agent_builder/subscribe_use_case.py                 (수정: unsubscribe 정리, update_pin 연결)
  src/application/agent_builder/auto_fork_service.py                  (수정: 포크로 이동)
  src/application/agent_builder/delete_agent_use_case.py              (수정: 남은 행 정리)
  src/api/main.py                                                     (수정: DI, include_router 순서)
  tests/... (각 모듈 대응)
idt_front/
  src/types/agentLibrary.ts                       (신규)
  src/services/agentLibraryService.ts             (신규)
  src/hooks/useAgentLibrary.ts                    (신규)
  src/utils/sidebarGroups.ts                      (신규)
  src/components/layout/sidebar/AgentItemMenu.tsx      (신규)
  src/components/layout/sidebar/FolderHeaderMenu.tsx   (신규)
  src/components/layout/sidebar/FolderNameInput.tsx    (신규)
  src/components/layout/sidebar/AgentList.tsx     (수정)
  src/components/layout/AppSidebar.tsx            (수정)
  src/components/layout/AgentChatLayout.tsx       (수정)
  src/store/layoutStore.ts                        (수정: 키 체계, merge, pruneFolderKey)
  src/constants/api.ts · src/lib/queryKeys.ts     (수정)
  src/hooks/useAgentSubscription.ts               (수정: useTogglePin 삭제)
  src/hooks/useAgentBuilder.ts                    (수정: 생성·삭제 시 agent.all 무효화)
  src/types/agent.ts                              (수정: SIDEBAR_AGENT_GROUP 제거 또는 교체)
  src/mocks/handlers (신규 핸들러)
```

### 11.2 Implementation Order

1. [ ] V107 작성 + 로컬 DB 적용 (적용 사실을 메모리에 기록, 재적용 금지)
2. [ ] 도메인 정책·오류 테스트 → 구현
3. [ ] 리포지토리·reader 통합 테스트 → 구현 (조회 5회 고정 확인)
4. [ ] 유스케이스 + placement_service 테스트 → 구현
5. [ ] Subscribe·AutoFork·Delete 연결 (선택 주입, 기존 테스트 무수정 통과 확인)
6. [ ] 라우터 + DI + `/agents/my` 스냅샷 회귀
7. [ ] 프론트 타입·서비스·훅·쿼리 키·MSW
8. [ ] `buildSidebarGroups` + layoutStore merge
9. [ ] AgentList·메뉴·입력 컴포넌트, AgentChatLayout 교체
10. [ ] lint·tsc·회귀, 화면 확인(사용자 서버 기동)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| DB·도메인·인프라 | `module-1` | V107, domain/agent_folder, 리포지토리·reader + 테스트 | 25 |
| 유스케이스·기존 연결 | `module-2` | application/agent_folder, Subscribe·AutoFork·Delete 연결 + 테스트 | 25 |
| API | `module-3` | 라우터, DI, include 순서, `/my` 회귀 | 15 |
| 프론트 데이터 계층 | `module-4` | 타입·서비스·훅·쿼리 키·MSW·layoutStore·`buildSidebarGroups` | 20 |
| 사이드바 UI | `module-5` | AgentList 재구성, ⋯ 메뉴 2종, 이름 입력, 검색, AgentChatLayout 교체 | 30 |
| 확인 | `module-6` | lint·tsc·전체 회귀, L1 curl, 화면 확인 | 10 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 50 |
| Session 2 | Do | `--scope module-3,module-4` | 35 |
| Session 3 | Do | `--scope module-5,module-6` | 40 |
| Session 4 | Check + Report | 전체 | 30 |

작업 공간: worktree `../wt/sidebar-agent-folders`, 브랜치 `feature/sidebar-agent-folders`. worktree의 `idt_front/node_modules`는 junction으로 연결한다(정리 시 junction 먼저 제거).

---

## 12. 구현 시 확인할 사항

- DI에서 `AgentPlacementService`가 호출하는 유스케이스와 **같은 AsyncSession**을 쓰는지 확인한다. 다르면 해지와 정리가 다른 트랜잭션으로 갈라진다.
- `AutoForkService`의 "이미 포크 보유" 분기(`auto_fork_service.py:49-53`)에서 기존 포크 ID를 찾아 이동한다(B15).
- `agent_definition.status` 값이 `deleted` 외에 더 있는지 reader 작성 전에 확인한다.
- 기존 `ListMyAgentsUseCase`의 구독별 개별 조회는 이번 범위에서 고치지 않는다(보고만 함).
- 배포: V107은 신규 테이블만 만든다. 미적용 시 사이드바 조회·폴더 API만 실패하고 `/agents/my`는 동작한다. 단 `SubscribeUseCase.update_pin`·`unsubscribe`가 새 테이블을 쓰므로 **해지와 PATCH 구독도 실패한다**. 배포 의존성 문서에 기록한다.
- 운영 Flyway: V106(ma-judgement-criteria)보다 먼저 머지되면 outOfOrder 설정을 확인한다.

---

## 13. 구현 중 변경 (v0.2)

Do 단계에서 테스트·화면 확인으로 발견해 바꾼 점. 분석 문서 §3(D-1~D-6)과 같다.

| # | 원래 설계 | 바꾼 구현 | 이유 |
|---|----------|-----------|------|
| D-1 | layoutStore 키 교체는 module-4 | module-5(AgentList와 같은 커밋) | AgentList가 구 키를 써서 중간 커밋 tsc가 깨짐 |
| D-2 | 실패 시 토스트 | 에이전트 목록 위 한 줄 안내(`role="alert"`, 4초 뒤 사라짐) | 공용 토스트가 없음 |
| D-3 | 메뉴 컴포넌트가 변경 훅 사용 | AgentList가 변경 훅을 갖고 메뉴는 콜백만 받음 | 메뉴·폴더 제목이 낙관적 갱신으로 바로 언마운트되면 `mutate` 콜백(실패 안내·접힘 키 정리)이 불리지 않음 |
| D-4 | 항목마다 ⋯ 메뉴 | AgentList가 메뉴를 하나만 띄우고 항목엔 ⋯ 버튼만 | 폴더 지정으로 항목이 다른 그룹으로 옮겨져도 메뉴가 열린 채 남아야 함(§5.3) |
| D-5 | 무효화는 생성·삭제 훅만 추가(§10) | 스토어 구독·해지·포크·고정 훅에도 `agent.all` 무효화 | 스토어에서 구독해도 사이드바가 안 바뀌던 기존 문제 |
| D-6 | 메뉴는 트리거 아래 | 아래 공간이 모자라면 위로, 둘 다 모자라면 화면 위 여백 + 내부 스크롤 | 화면 확인에서 아래쪽 항목 메뉴가 화면 밖으로 잘림 |

추가 파일: `sidebar/SidebarMenuPopover.tsx`(메뉴 2종 공용 포털·위치 계산), `AgentChatLayout.test.tsx`(F13).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — Option C, 자동 포크 시 이동, PATCH 구독을 즐겨찾기로 연결 | 배상규 |
| 0.2 | 2026-11-30 | §4.2 `total` 의미 정정, §13 구현 중 변경 D-1~D-6 반영 (Check G-3·G-4) | 배상규 |
