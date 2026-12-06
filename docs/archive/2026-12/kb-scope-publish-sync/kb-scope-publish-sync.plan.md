# kb-scope-publish-sync Planning Document

> **Summary**: KB 소유자가 KB 공개 범위(PERSONAL·DEPARTMENT·PUBLIC)를 바꿀 수 있게 하고, 에이전트를 공개할 때 연결된 KB가 좁아서 막히면 공개 화면에서 확인을 받아 KB 범위를 함께 넓힌다. 좁히기는 이 KB를 쓰는 에이전트가 더 넓게 공개돼 있으면 막고 그 목록을 보여 준다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **출처**: `docs/proposals/2026-12-05.md` §2-1, agent-kb-quick-setup 이월(`docs/archive/2026-11/_INDEX.md:52`)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 빌더에서 바로 만든 KB는 항상 PERSONAL 이고, 만든 뒤 범위를 바꾸는 API가 없다. 이 KB를 붙인 에이전트를 부서·전체에 공개하면 409("컬렉션 scope 제한으로 visibility를 … 최대 허용: 'private'")가 나고, 사용자가 화면에서 풀 방법이 없다. |
| **Solution** | KB 범위 변경 UseCase·API(소유자·ADMIN, 넓히기·좁히기)를 추가한다. 자동 생성(`kb-`) 컬렉션은 권한 행도 같은 범위로 맞춘다. 에이전트 공개가 KB 범위로 막히면 구조화된 오류(막는 KB 목록)를 돌려주고, 공개 모달이 "연결된 KB를 함께 넓힐까요?" 확인을 받아 KB 범위를 바꾼 뒤 공개를 다시 시도한다. |
| **Function/UX Effect** | KB 상세 화면에서 공개 범위를 바꾼다(부서 선택 포함). 에이전트 공개 모달에서 KB 때문에 막히면 확인창 한 번으로 끝난다. 좁히기는 더 넓게 공개된 에이전트가 이 KB를 쓰면 막히고 그 에이전트 목록이 보인다. |
| **Core Value** | P2(KB 운영자·에이전트 소유자)가 S1 "에이전트에 KB 연결 → 부서에 배포"를 화면 안에서 끝낸다. 범위를 넓히는 일은 사람이 확인창에서 확정한다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 빌더에서 만든 KB가 항상 개인 범위라 그 KB를 쓰는 에이전트를 부서에 공개할 수 없고, 화면에서 풀 방법이 없다 |
| **WHO** | P2 KB 운영자·에이전트 소유자 — 빌더로 에이전트와 KB를 만들어 부서에 배포하는 사람 |
| **RISK** | 범위 좁히기가 이미 공개된 에이전트·다른 사용자 검색을 깨뜨림 → 더 넓게 공개된 에이전트가 쓰면 막는다. 공유 컬렉션 권한을 잘못 바꿔 다른 KB 노출이 바뀜 → `kb-` 자동 생성 컬렉션만 함께 바꾼다 |
| **SUCCESS** | 빌더 KB를 붙인 에이전트를 공개 모달에서 확인 한 번으로 부서 공개 성공, KB 상세에서 범위 변경, 좁히기 차단 시 에이전트 목록 표시, 권한 없는 사용자 403, 공유 컬렉션 권한 불변 |
| **SCOPE** | KB 범위 변경 도메인 규칙·UseCase·API → KB 사용 에이전트 조회 → 에이전트 공개 구조화 오류 → 프론트 KB 상세 범위 변경·공개 모달 확인창 |

---

## 1. Overview

### 1.1 Purpose

KB 공개 범위를 소유자가 바꿀 수 있게 하고, 에이전트 공개가 KB 범위로 막히는 경우를 공개 화면 안에서 확인 한 번으로 풀게 한다.

### 1.2 Background — 코드에서 확인한 사실 (2026-12-05, 161edd8)

- 빌더 KB 빠른 구성은 `LeftConfigPanel.tsx:421` 에서 `visibility="private"` 고정 → `scopeForVisibility` 로 PERSONAL 생성.
- KB 라우터 쓰기 엔드포인트: POST 생성·업로드, PATCH `/{kb_id}/chunking` 하나, DELETE. **범위 변경 없음.** UseCase 메서드도 create/list/get/delete/update_chunking/update_revision_mode 뿐.
- 에이전트 공개 판정 `update_agent_use_case._validate_visibility_scope`: KB 워커는 **KB 범위만** 본다(`kb-rag-filter D7` — 컬렉션 권한 조회 제외). 범위 등급만 비교(`VisibilityPolicy.clamp_visibility`), 부서 일치는 보지 않는다. 막히면 `ValueError` → "최대 허용" 문구라 **409** 문자열(Do 에서 확인, v0.1 은 422 로 잘못 적음).
- 실행 시 RAG 도구는 `kb_id` 를 metadata_filter 에 넣어 검색(`tool_factory.py:410`) — 실행 경로엔 KB 범위 검사가 없다. 따라서 **KB 범위만 넓히면 공개가 풀린다.**
- 권한: `KnowledgeBasePolicy.can_manage_settings` = 소유자·ADMIN. `validate_scope` = DEPARTMENT 면 department_id 필수·본인 소속 부서.
- 컬렉션: 자동 생성 컬렉션은 `kb-{kb_id[:8]}` (`KbQuickSetupPolicy.is_auto_collection`), 생성 시 권한 행도 KB 와 같은 범위. 사용자 선택 컬렉션은 다른 KB 와 공유될 수 있다. `collection_permissions` 와 `knowledge_base.scope` 는 FK·동기화가 없다(위키 erd-kb v2).
- KB 를 쓰는 에이전트 조회는 없다 — `agent_tool.tool_config`(JSON) 의 `kb_id` 를 읽는 새 조회가 필요하다.
- 프론트 공개 모달 `PublishAgentModal.tsx` 는 `{ visibility }` 만 보내고 오류는 일반 처리. KB 상세 화면 `pages/KnowledgeBaseDetailPage`.

### 1.3 Related Documents

- 제안: `docs/proposals/2026-12-05.md` §2-1
- 선행: `docs/archive/2026-11/agent-kb-quick-setup/` (scopeForVisibility, 자동 생성 컬렉션)
- 위키: `docs/wiki/backend/db/erd-kb.md`, `docs/wiki/frontend/screens/kb-screens.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: KB 범위 변경 규칙 — 권한(소유자·ADMIN), DEPARTMENT 부서 검증, 좁히기 판정(사용 에이전트 공개 범위와 비교)
- [ ] 조회: KB 를 쓰는 활성 에이전트(id·이름·공개 범위·소유자) — `agent_tool.tool_config.kb_id`
- [ ] UseCase·API: `PATCH /api/v1/knowledge-bases/{kb_id}/scope` `{scope, department_id?}` — 같은 트랜잭션에서 `kb-` 자동 생성 컬렉션의 권한 행도 같은 범위로
- [ ] 좁히기 차단 응답: 409 + 막는 에이전트 목록
- [ ] 에이전트 공개(수정) 시 KB 범위로 막히면 구조화된 409(기존 상태 유지): 코드 + 막는 KB 목록(id·이름·현재 범위·요청자가 바꿀 수 있는지)
- [ ] 프론트 KB 상세: 공개 범위 표시·변경(부서 선택), 좁히기 차단 시 에이전트 목록
- [ ] 프론트 공개 모달: KB 로 막히면 확인창 "연결된 KB n개를 '부서/전체'로 넓힐까요?" → 확인 시 KB 범위 변경 → 공개 재시도. 바꿀 수 없는 KB(남의 KB)는 안내만
- [ ] API 계약 동기화(타입·서비스·훅·엔드포인트 상수·MSW)

### 2.2 Out of Scope

- 에이전트 공개 시 KB 범위 자동 확장(확인 없이) — 사람이 확정하는 원칙
- 부서 일치 검사(에이전트 A부서 공개 × KB B부서) — 기존 동작 유지, 이월 후보로 기록
- 사용자 선택 공유 컬렉션의 권한 변경
- 빌더 화면의 KB 생성 시 범위 선택 필드(빌더는 공개 범위 필드가 없음 — 공개는 공개 모달에서)
- 빌더 저장 경로의 확인창(빌더 저장이 KB 로 막히는 경우는 구조화 오류의 KB 이름 안내까지만)
- KB 삭제 시 정리(별도 후보 `kb-delete-cleanup`)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | KB 범위 변경은 소유자·ADMIN 만(`can_manage_settings`). 아니면 403 | High | Pending |
| FR-02 | DEPARTMENT 로 바꿀 때 department_id 필수, 요청자 소속 부서(ADMIN 은 Design 에서 정함). PERSONAL·PUBLIC 이면 department_id 는 비운다 | High | Pending |
| FR-03 | 같은 범위·같은 부서면 변경 없음(200, 그대로) | Low | Pending |
| FR-04 | 좁히기(등급 하락: PUBLIC→DEPARTMENT→PERSONAL)는 이 KB 를 쓰는 활성 에이전트 중 새 범위가 허용하는 최대 공개 범위보다 넓게 공개된 에이전트가 있으면 409 + 에이전트 목록(id·이름·공개 범위·owned). 소유자 id 는 노출하지 않음 | High | Pending |
| FR-05 | 범위 변경과 같은 UseCase·같은 세션에서, KB 의 `collection_name` 이 자동 생성(`kb-` 접두) 컬렉션이면 그 권한 행 scope·department_id 도 같이 바꾼다. 아니면 건드리지 않는다 | High | Pending |
| FR-06 | 에이전트 공개(수정) 판정이 KB 범위로 막히면 detail 을 구조화(상태는 기존 409 유지 — Design v0.2): `code: "KB_SCOPE_TOO_NARROW"`, `max_visibility`, `kbs: [{kb_id, name, scope, can_change}]`. 사람이 읽는 메시지는 유지(기존 클라이언트 호환) | High | Pending |
| FR-07 | 공개 모달: FR-06 응답이면 확인창. 확인 시 `can_change` KB 를 요청 공개 범위에 맞는 범위로 넓히고(department 는 에이전트 부서, 없으면 확인창에서 내 소속 부서를 고름) 공개를 다시 보낸다. 바꿀 수 없는 KB 가 있으면 확인 대신 안내 | High | Pending |
| FR-08 | KB 상세: 현재 범위 표시, 소유자·ADMIN 에게만 변경 컨트롤. DEPARTMENT 선택 시 소속 부서 목록에서 고름. 409 면 막는 에이전트 목록 | High | Pending |
| FR-09 | 변경 후 KB 목록·상세·에이전트 공개 판정이 새 범위를 바로 쓴다(캐시 무효화) | Medium | Pending |
| FR-10 | 범위 변경은 로그(요청 id·KB·이전→이후 범위·컬렉션 권한 동반 변경 여부)를 남긴다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement |
|----------|----------|-------------|
| 마이그레이션 | 0 (기존 컬럼) | 코드 |
| 하위 호환 | 기존 409 상태·"최대 허용" 메시지 유지, 기존 공개·KB API 응답 불변 | 테스트 |
| 트랜잭션 | KB 범위·컬렉션 권한은 한 세션에서 함께 커밋 또는 함께 롤백 | 테스트 |
| 권한 | 권한 판정은 domain 정책 한 곳 | 리뷰 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~10, TDD (pytest, Vitest+MSW)
- [ ] API 계약 동기화
- [ ] 화면 확인(KB 상세 변경, 공개 모달 확인창)
- [ ] PR 머지

### 4.2 Quality Criteria

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | 범위 변경 규칙 단위 테스트(권한·부서·넓히기·좁히기 차단·같은 값) | pytest |
| SC-2 | 자동 생성 컬렉션 권한 동반 변경, 공유 컬렉션 불변, 실패 시 함께 롤백 | pytest |
| SC-3 | 에이전트 공개 409 구조화 detail(KB 목록·can_change), 기존 문구 유지 | pytest |
| SC-4 | KB 사용 에이전트 조회 정확(삭제 에이전트 제외, 여러 워커) — SQLite·MySQL JSON 경로 | pytest + 로컬 DB |
| SC-5 | 공개 모달 확인창 → KB 범위 변경 → 공개 재시도 성공, 남의 KB 는 안내만 | Vitest |
| SC-6 | 로컬 E2E: 빌더 KB 붙인 에이전트를 부서 공개 — 409 → 확인 → 성공, 좁히기 409 목록 | 화면 |
| SC-7 | 회귀 없음 | pytest·vitest |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 좁히기로 이미 공개된 에이전트의 다른 사용자 검색이 계속 됨(실행 경로엔 KB 범위 검사가 없음) | High | Medium | 더 넓게 공개된 에이전트가 쓰면 좁히기 409(FR-04). 실행 경로 검사 추가는 범위 밖, 이월 기록 |
| 공유 컬렉션 권한을 바꿔 다른 KB 노출 변화 | High | Low | `kb-` 자동 생성 컬렉션만 동반 변경(FR-05), 공유 컬렉션 불변 테스트 |
| JSON 조회가 SQLite(테스트)·MySQL(운영)에서 다르게 동작 | Medium | Medium | SQLAlchemy JSON 경로 표현 사용 + 로컬 MySQL 확인(SC-4) |
| 확인창에서 부서 선택이 모호(에이전트 부서 없음·여러 소속) | Medium | Medium | Design 에서 규칙 확정, 모호하면 선택 목록 |
| 409 detail 형식 변경이 기존 클라이언트를 깨뜨림 | Medium | Low | 상태 코드 유지, message 에 기존 문구 + 필드 추가 |
| 부서 불일치(A부서 에이전트 × B부서 KB) 통과 | Medium | Low | 기존 동작, 이월 후보로 기록 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|---|---|---|
| `knowledge_base.scope`·`department_id` | DB(기존) | 범위 변경 UPDATE 경로 추가 |
| `collection_permissions` (kb- 컬렉션만) | DB(기존) | 동반 UPDATE |
| KB 저장소 인터페이스 | Domain/Infra | `update_scope` 추가 |
| 에이전트 저장소 | Infra | KB 사용 에이전트 조회 추가 |
| `UpdateAgentUseCase._validate_visibility_scope` | Application | 구조화 오류(409 유지) |
| KB 라우터 | API | PATCH `/scope` |
| 에이전트 수정·공개 라우터 | API | 409 detail 구조화 |
| 프론트 KB 상세·공개 모달·타입·서비스·훅 | UI | 범위 변경·확인창 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|---|---|---|---|
| `knowledge_base.scope` | READ | `KnowledgeBasePolicy.can_read*`·`find_accessible`(목록)·에이전트 생성·수정 판정 | 새 값 바로 반영 — 의도 |
| `collection_permissions` | READ | 컬렉션 목록·검색 권한, `_lookup_collection_scopes`(kb_id 없는 워커) | kb- 컬렉션만 변경 — 그 컬렉션을 kb_id 없이 쓰는 워커는 드묾, Design 에서 확인 |
| 409 공개 오류 | READ | `PublishAgentModal`, 빌더 저장 오류 표시 | detail 문자열 유지, 필드 추가 |
| `scopeForVisibility` | READ | `KnowledgeDocsBlock` | 확인창에서 재사용 |

### 6.3 Verification

- [ ] KB 목록·상세 기존 테스트 통과
- [ ] 에이전트 생성·수정·공개 기존 테스트 통과("최대 허용" 문자열 단언 포함)
- [ ] 컬렉션 권한 기존 테스트 통과

---

## 7. Architecture Considerations

- 레벨: 기존 Thin DDD. 범위 변경 판정(권한·부서·좁히기)은 domain 정책, 조회·트랜잭션은 application UseCase, 저장은 infrastructure.
- 좁히기 판정에 쓰는 "범위 → 최대 공개 범위"는 기존 `VisibilityPolicy.max_visibility_for_scopes` 를 재사용한다.
- Design 에서 비교할 것: (A) KB UseCase 에 메서드 추가 (B) 전용 UseCase + 에이전트 조회 포트 (C) 절충. 에이전트 저장소에 의존하는 방향(knowledge_base → agent_builder)을 포트로 끊을지 결정.

## 8. Convention Prerequisites

- DB 세션: Repository 내부 commit 금지, 한 UseCase 한 세션 (`idt/docs/rules/db-session.md`)
- 함수 40줄·if 중첩 2단계
- 프론트 상수는 `src/types`·`src/constants/api.ts`, MSW `formData()` 금지
- worktree `../wt/kb-scope-publish-sync`, idt_front node_modules junction

## 9. Next Steps

1. `/pdca design kb-scope-publish-sync`
2. Do (백엔드 → 계약 동기화 → 프론트)
3. 로컬 E2E(SC-6)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 최초 작성 — 확인창 방식·좁히기 포함·kb- 컬렉션만 동반·부서 일치 이월 | 배상규 |
