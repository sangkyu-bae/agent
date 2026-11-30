# sidebar-agent-folders Planning Document

> **Summary**: 채팅 사이드바의 에이전트 목록을 즐겨찾기 · 사용자 폴더 · 그 외로 나누어 정리하고, 20개에서 잘리는 목록을 전부 보여 준다. 정리 상태는 DB에 사용자별로 저장한다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 사이드바는 `GET /agents/my`의 첫 페이지(기본 20개, 만든 날짜 최신순)만 받아 오래된 에이전트가 목록에서 사라진다. "고정됨"은 구독 에이전트에만 저장되고 화면에서 켤 방법도 없어, 에이전트가 늘수록 원하는 에이전트를 찾기 어렵다. |
| **Solution** | 사용자별 즐겨찾기 테이블과 폴더·폴더 소속 테이블을 새로 만들고, 사이드바 전용 조회가 에이전트 전체와 정리 상태를 한 번에 돌려준다. 항목 ⋯ 메뉴로 즐겨찾기와 폴더를 지정한다. |
| **Function/UX Effect** | 사이드바가 즐겨찾기 → 폴더(이름순) → 그 외 순서로 묶이고, 에이전트 수와 관계없이 전부 보이며, 상단 검색으로 이름을 바로 찾는다. 출처(내 것·구독·포크)는 항목 배지로 표시한다. |
| **Core Value** | 에이전트 소유자(P2)가 업무 단위로 에이전트를 정리해 두고, 다른 기기·브라우저에서도 같은 정리 상태로 일을 이어 간다. |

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

### 1.1 Purpose

채팅 사이드바에서 사용자가 자기 에이전트를 즐겨찾기와 폴더로 정리하고, 개수 제한 없이 모든 에이전트를 볼 수 있게 한다.

### 1.2 Background

코드 확인 결과(2026-11-30, master `62af73e`):

- `GET /api/v1/agents/my`는 `size` 기본값 20(최대 100)이다 (`idt/src/api/routes/agent_builder_router.py:212`). 사이드바는 `useMyAgents()`를 파라미터 없이 호출해 첫 페이지만 받는다 (`idt_front/src/components/layout/AgentChatLayout.tsx:81`).
- 유스케이스는 소유·포크·구독을 모두 메모리에 모은 뒤 `created_at` 내림차순으로 잘라 반환한다 (`list_my_agents_use_case.py:83-86`). 21번째 이후의 오래된 에이전트는 사이드바에 나타나지 않는다.
- "고정됨" 그룹은 `agent_subscription.is_pinned`(V017)로만 판정한다. 소유·포크 에이전트는 항상 `is_pinned=False`다 (`list_my_agents_use_case.py:130`).
- `useTogglePin` 훅은 있지만 화면에서 쓰는 곳이 없다. 사용자가 고정을 켤 방법이 없다.
- 지난 `sidebar-agent-list` 사이클(PR #91, `docs/archive/2026-11/sidebar-agent-list/`)에서 "폴더 생성·사용자 정의 폴더(백엔드 필요)"를 이월했다. 그룹 접기 상태는 `layoutStore.collapsedAgentGroups`(localStorage persist)에 있다.

즐겨찾기와 폴더는 에이전트의 속성이 아니라 사용자별 정리 상태다. 같은 구독 에이전트라도 사용자마다 폴더가 다르므로 `agent_definition`이나 `agent_subscription`에 붙이지 않고 사용자 기준 테이블로 둔다.

### 1.3 Related Documents

- 이전 사이클: `docs/archive/2026-11/sidebar-agent-list/sidebar-agent-list.plan.md` (§이월 항목)
- ERD: `docs/wiki/backend/db/erd-agent.md` (agent_definition · agent_subscription, user_id 문자열 소프트 참조)
- 화면↔API 지도: `docs/wiki/frontend/screens/agent-screens.md`
- 배포 의존성: `docs/wiki/ops/migration-deploy-deps.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] Flyway V107: 즐겨찾기 테이블, 폴더 테이블, 폴더 소속 테이블 생성 + `agent_subscription.is_pinned=1` 행을 즐겨찾기로 복사
- [ ] 사이드바 전용 조회 API: 사용자의 에이전트 전체(상한 500) + 즐겨찾기 여부 + 소속 폴더 ID 목록 + 폴더 목록
- [ ] 즐겨찾기 켜기/끄기 API (소유·포크·구독 모두)
- [ ] 폴더 CRUD API (생성 · 이름 변경 · 삭제) 와 에이전트의 폴더 소속 지정 API
- [ ] 구독 해지·에이전트 삭제 시 즐겨찾기·폴더 소속 행 정리 + 조회 시 삭제·해지된 에이전트 제외
- [ ] 사이드바 그룹 재구성: SUPER AI Agent(맨 위 고정) → 즐겨찾기 → 폴더(이름순) → 그 외
- [ ] 출처 그룹(내 에이전트/구독/포크)을 없애고 항목 배지로 표시
- [ ] 에이전트 항목 ⋯ 메뉴: 즐겨찾기 켜기/끄기, 폴더 지정(체크 목록 + 새 폴더 만들기)
- [ ] 폴더 제목 ⋯ 메뉴: 이름 변경, 삭제(확인 단계 포함)
- [ ] 사이드바 상단 이름 검색 (클라이언트 필터, 그룹 구조 유지)
- [ ] 폴더 접기 상태를 기존 `collapsedAgentGroups`에 폴더 ID 키로 확장
- [ ] `useTogglePin`·구독 PATCH의 `is_pinned` 정리 (즐겨찾기 API로 연결하거나 제거, Design에서 결정)

### 2.2 Out of Scope

- 드래그 앤 드롭 (다음 사이클)
- 폴더·에이전트 수동 정렬 (`sort_order` 컬럼은 만들되 이번에는 쓰지 않음)
- 중첩 폴더
- 폴더 공유(다른 사용자·부서와 같은 폴더 보기)
- `agent_subscription.is_pinned` 컬럼 삭제 (배포가 안정된 뒤 별도)
- 에이전트 스토어 "내 에이전트" 탭의 정리 기능

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 사이드바는 사용자의 소유·포크·구독 에이전트를 개수 제한 없이(서버 상한 500) 모두 표시한다 | High | Pending |
| FR-02 | 사용자는 어떤 출처의 에이전트든 즐겨찾기를 켜고 끌 수 있고, 상태는 DB에 저장된다 | High | Pending |
| FR-03 | 사용자는 폴더를 만들고 이름을 바꾸고 삭제할 수 있다. 폴더는 1단계이며 사용자별이다 | High | Pending |
| FR-04 | 한 에이전트를 여러 폴더에 넣을 수 있다. 폴더마다 해당 에이전트가 표시된다 | High | Pending |
| FR-05 | 그룹 순서는 SUPER AI Agent → 즐겨찾기 → 폴더(이름순) → 그 외. 즐겨찾기인 에이전트는 즐겨찾기 그룹에만 표시하고 폴더에는 표시하지 않는다 | High | Pending |
| FR-06 | "그 외"는 즐겨찾기가 아니고 어떤 폴더에도 속하지 않은 에이전트다 | High | Pending |
| FR-07 | 그룹 안 에이전트는 만든 날짜 최신순, 폴더는 이름순으로 자동 정렬한다 | Medium | Pending |
| FR-08 | 폴더를 삭제하면 폴더와 소속 연결만 지우고 에이전트는 그대로 둔다. 다른 폴더에도 없으면 "그 외"로 간다 | High | Pending |
| FR-09 | 구독 해지·에이전트 삭제 시 해당 사용자의 즐겨찾기·폴더 소속 행을 정리하고, 조회에서도 삭제·해지된 에이전트를 제외한다 | High | Pending |
| FR-10 | 폴더는 사용자당 최대 50개, 이름 1~30자(앞뒤 공백 제거), 같은 사용자 안에서 같은 이름 금지. 위반 시 422와 사유 문구 | Medium | Pending |
| FR-11 | 에이전트 항목 ⋯ 메뉴에서 즐겨찾기 토글과 폴더 지정(체크 목록, 새 폴더 만들기)을 한다 | High | Pending |
| FR-12 | 폴더 제목 ⋯ 메뉴에서 이름 변경과 삭제를 한다. 삭제는 확인 단계를 거친다 | Medium | Pending |
| FR-13 | 사이드바 상단 검색은 이름·설명으로 거르고, 결과도 그룹 구조로 보여 준다. 빈 그룹은 숨긴다 | Medium | Pending |
| FR-14 | 출처(내 것·구독·포크)는 항목 배지로 표시한다 | Low | Pending |
| FR-15 | 기존 `agent_subscription.is_pinned=1` 행은 V107에서 즐겨찾기로 복사한다 | Medium | Pending |
| FR-16 | 다른 사용자의 폴더 ID나 접근 권한 없는 에이전트 ID로 요청하면 404를 돌려준다 | High | Pending |
| FR-17 | 기존 `GET /agents/my`의 응답·페이지네이션은 바꾸지 않는다 (스토어 탭·게시 모달 호환) | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | 에이전트 200개 · 폴더 50개에서 사이드바 조회 p95 < 300ms (로컬). 조회는 테이블별 1회 일괄 조회, 에이전트당 개별 조회 금지 | pytest 호출 수 검증 + 로컬 실측 |
| Performance | 즐겨찾기·폴더 지정은 낙관적 갱신으로 화면 반영이 즉시 일어난다. 실패 시 되돌리고 토스트 | Vitest + MSW |
| Security | 모든 변경 API는 소유자(user_id) 일치 검사. 타 사용자 폴더는 존재 여부도 노출하지 않음(404) | pytest |
| Accessibility | ⋯ 메뉴는 키보드로 열고 닫히며(Enter/Escape), 폴더 지정 체크 목록은 `role="menuitemcheckbox"` | RTL |
| Compatibility | V107 미적용 상태에서 기존 `/agents/my`는 계속 동작한다 (신규 테이블만 읽는 경로 분리) | 마이그레이션 배포 의존성 문서에 기록 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 에이전트 25개(소유·포크·구독 혼합) 사용자에서 사이드바에 25개 모두 보인다
- [ ] SC-2: 소유·포크·구독 에이전트 각각 즐겨찾기를 켜면 새로고침과 다른 브라우저에서도 즐겨찾기 그룹에 있다
- [ ] SC-3: 한 에이전트를 폴더 2개에 넣으면 두 폴더에 보이고, 즐겨찾기를 켜면 두 폴더에서 빠지고 즐겨찾기에만 보인다
- [ ] SC-4: 폴더를 삭제해도 에이전트 수는 줄지 않고, 소속이 없어진 에이전트는 "그 외"에 나타난다
- [ ] SC-5: 구독 해지·에이전트 삭제 후 해당 행이 DB에 남지 않고 사이드바에도 나타나지 않는다
- [ ] SC-6: 폴더 51번째 생성, 31자 이름, 같은 이름은 422와 사유 문구로 거절된다
- [ ] SC-7: 스토어 "내 에이전트" 탭과 게시 모달이 기존과 같이 동작한다 (회귀 테스트 통과)
- [ ] SC-8: V107 적용 후 기존 `is_pinned=1` 구독이 즐겨찾기로 보인다

### 4.2 Quality Criteria

- [ ] 백엔드: 신규 도메인·유스케이스·리포지토리 pytest (TDD), master 상시 실패 목록 외 신규 실패 0
- [ ] 프론트: Vitest + RTL + MSW, `npm run lint`·`tsc` master 대비 신규 오류 0
- [ ] 실제 화면 확인 (사용자가 서버 기동, 브라우저로 SC-1~4 확인)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| `/agents/my`를 바꾸면 스토어 탭 페이지네이션과 게시 모달이 깨짐 | High | Medium | 사이드바 전용 조회를 분리하고 기존 엔드포인트는 손대지 않는다 (FR-17, SC-7) |
| 구독 해지·삭제 경로가 여러 곳이라 정리 누락 → 고아 행 | Medium | Medium | 조회 시 유효 에이전트와 교집합으로 거르는 것을 1차 방어로 두고, 해지·삭제 유스케이스에서 2차 정리. 해지·삭제 경로 전체를 Design에서 목록화 |
| 현재 유스케이스가 구독마다 `find_by_id`를 따로 호출(N+1). 전체 로드로 바꾸면 느려짐 | Medium | High | 사이드바 조회는 ID 목록 일괄 조회로 작성. 기존 유스케이스의 N+1은 보고만 하고 이번 범위에서 고치지 않음(필요 시 Design에서 판단) |
| 여러 폴더 소속 + 즐겨찾기 우선 규칙이 직관과 다를 수 있음 | Low | Medium | ⋯ 메뉴 폴더 체크 목록에 즐겨찾기 상태일 때 "즐겨찾기에 표시 중" 안내 문구 |
| 운영 Flyway 순서: V106(ma-judgement-criteria)이 아직 미머지 | Medium | Medium | 번호는 V107로 잡고, 먼저 머지되면 outOfOrder 여부를 배포 의존성 문서에 기록 |
| 접기 상태 localStorage에 삭제된 폴더 키가 쌓임 | Low | High | persist merge에서 유효 키만 남기는 기존 방식을 폴더 ID에도 적용 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| 신규 즐겨찾기 테이블 (가칭 `user_agent_favorite`) | DB | (user_id, agent_id) UQ, created_at |
| 신규 폴더 테이블 (가칭 `agent_folder`) | DB | id, user_id, name, sort_order, created_at/updated_at, UQ(user_id, name) |
| 신규 폴더 소속 테이블 (가칭 `agent_folder_item`) | DB | (folder_id, agent_id) UQ, folder 삭제 시 CASCADE, agent_id는 소프트 참조 |
| `agent_subscription.is_pinned` | DB | 값만 V107에서 복사, 컬럼 유지, 코드에서 더 읽지 않음 |
| 사이드바 조회 / 즐겨찾기 / 폴더 API | API | 신규 (경로는 Design에서 확정) |
| `PATCH /agents/{id}/subscribe`의 `is_pinned` | API | 즐겨찾기로 연결하거나 제거 (Design 결정) |
| 구독 해지 · 에이전트 삭제 유스케이스 | Application | 즐겨찾기·폴더 소속 정리 추가 |
| `AppSidebar` · `sidebar/AgentList` | Frontend | 그룹 구조 변경, ⋯ 메뉴, 검색 |
| `layoutStore.collapsedAgentGroups` | Frontend | 키에 폴더 ID 추가, 출처 그룹 키 제거 |
| `src/types/agent.ts` · 서비스 · 훅 · `constants/api.ts` · `queryKeys` | Frontend | 신규 타입·엔드포인트·쿼리 키 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `GET /agents/my` | READ | `AgentChatLayout.tsx:81` → `useAgentSubscription.useMyAgents()` (사이드바·헤더 selectedAgent) | 사이드바 전용 조회로 교체. 헤더 선택 에이전트 계산(`AgentChatLayout.tsx:127-140`)도 새 데이터로 |
| `GET /agents/my` | READ | `pages/AgentStorePage/index.tsx:64` → `useAgentStore.useMyAgents` (페이지네이션) | 변경 없음 (검증 필요) |
| `GET /agents/my` | READ | `components/agent-store/PublishAgentModal.tsx:12` (`filter: 'owned'`) | 변경 없음 (검증 필요) |
| `queryKeys.agent.my` | INVALIDATE | `useAgentBuilder.ts:78` (저장 후 사이드바 갱신), 구독/해지/포크 훅 | 사이드바 신규 쿼리 키도 함께 무효화해야 함 |
| `agent_subscription.is_pinned` | READ | `list_my_agents_use_case.py:71` | 남겨 두거나 즐겨찾기 테이블로 교체 (Design) |
| `agent_subscription.is_pinned` | UPDATE | `agent_builder_router.py:515` (PATCH 구독), `useTogglePin`(화면 사용처 없음) | Design 결정 |
| `MyAgent.is_pinned` / `SIDEBAR_AGENT_GROUP.PINNED` | READ | `sidebar/AgentList.tsx:29-30,67` | 즐겨찾기 필드로 교체 |
| `collapsedAgentGroups` | READ/WRITE | `sidebar/AgentList.tsx:90-91`, `layoutStore` persist merge | 키 체계 변경 |
| 구독 해지 | DELETE | `DELETE /agents/{id}/subscribe` 유스케이스 | 정리 추가 |
| 에이전트 삭제 | DELETE(soft) | `delete_agent_use_case.py` | 소유자 + 구독자 전원의 즐겨찾기·소속 정리 필요 여부 Design에서 확정 (조회 필터로 1차 방어) |

### 6.3 Verification

- [ ] 위 소비처가 변경 후에도 동작함을 테스트로 확인
- [ ] 신규 변경 API에 소유자 검사 적용
- [ ] `/agents/my` 응답 필드 변경 없음

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps with backend | ☐ |
| **Enterprise** | Strict layer separation, DI | Complex architectures | ☑ |

기존 `idt/` 구조(domain / application / infrastructure / api, DI)를 따른다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 저장 위치 | 기존 컬럼 확장 / 신규 테이블 | 신규 테이블 3개 | 소유·포크·구독을 같은 방식으로 다루고, 사용자별 상태를 에이전트 정의와 분리 (사용자 결정) |
| 폴더 구조 | 1단계 단일 소속 / 1단계 다중 소속 / 중첩 | 1단계 다중 소속 | 사용자 결정. 소속은 별도 연결 테이블 |
| 그룹 배치 | 출처 그룹 유지 / 즐겨찾기→폴더→그 외 | 즐겨찾기→폴더→그 외, 즐겨찾기 우선 | 사용자 결정. 출처는 배지 |
| 20개 제한 | 전체 로드+검색 / 더 보기 / 무한 스크롤 | 사이드바 전용 전체 로드(상한 500)+클라이언트 검색 | 그룹별 표시에 전체 데이터가 필요 |
| 조작 방식 | ⋯ 메뉴 / 메뉴+D&D | ⋯ 메뉴 | 사용자 결정. D&D 다음 사이클 |
| 정렬 | 자동 / 수동 | 자동 (폴더 이름순, 에이전트 최신순) | 사용자 결정. `sort_order`는 예약 |
| is_pinned | 이전+유지 / 이전+삭제 / 무시 | 값 이전, 컬럼 유지 | 사용자 결정. 롤백 여지 |
| 상태 관리 | 서버 상태 | TanStack Query + 낙관적 갱신, 접기는 Zustand persist | 기존 패턴 |
| API 형태 | `/agents/my` 확장 / 사이드바 전용 | 사이드바 전용 조회 + 리소스별 변경 API | FR-17 호환. 세부 경로는 Design |

### 7.3 Clean Architecture Approach

```
idt/
  db/migration/V107__create_agent_folder_and_favorite.sql
  src/domain/agent_folder/            (엔티티·정책: 이름 규칙, 폴더 상한)
  src/application/agent_folder/       (사이드바 조회, 즐겨찾기 토글, 폴더 CRUD, 소속 지정)
  src/infrastructure/agent_folder/    (모델·리포지토리)
  src/api/routes/                     (라우터 — 신규 또는 agent_builder_router 확장, Design 결정)
idt_front/
  src/types/agent.ts (또는 agentFolder.ts)
  src/services/ · src/hooks/ · src/constants/api.ts · src/lib/queryKeys.ts
  src/components/layout/sidebar/AgentList.tsx (+ 메뉴 컴포넌트)
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종 (루트 · `idt/` · `idt_front/`) 과 `idt/docs/rules/`
- [x] ESLint (React Compiler 포함) · TypeScript 설정
- [x] TDD 공통 원칙 (pytest / Vitest + RTL + MSW)

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 런타임 상수 위치 | 존재 | 컴포넌트 파일에서 상수 export 금지, `as const`는 `src/types/*.ts` | High |
| API 에러 | 존재 | `authApiClient` 에러는 `ApiError(message,status,code)` — 422 사유 문구를 `message`로 표시 | High |
| 마이그레이션 | 존재 | Flyway `V107__*.sql`, DDL FK는 SQL이 진실 (folder_item → folder CASCADE) | High |
| 포맷 | 존재 | idt_front에 prettier 일괄 적용 금지 | Medium |

### 8.3 Environment Variables Needed

없음.

---

## 9. Next Steps

1. [ ] `/pdca design sidebar-agent-folders` — API 경로, 사이드바 조회 응답 모양, is_pinned PATCH 처리, 삭제 정리 경로 목록 확정
2. [ ] worktree `../wt/sidebar-agent-folders`에서 구현 (로컬 DB에 V107 적용 기록 남기기)
3. [ ] 배포 의존성 문서 갱신 대상 표시 (V107은 신규 테이블이라 미적용 시 사이드바 조회만 실패)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 (사용자 결정 8건 반영) | 배상규 |
