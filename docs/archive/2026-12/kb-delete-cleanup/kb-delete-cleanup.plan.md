# kb-delete-cleanup Planning Document

> **Summary**: KB 삭제가 상태값만 `deleted` 로 바꾸고 문서·청크·원본·자동 컬렉션을 남겨, 삭제된 KB 를 쓰던 에이전트가 그 문서로 계속 답할 수 있다. 삭제 요청 안에서 KB 소속 문서를 기존 단건 삭제 경로로 모두 지우고, 성공하면 KB 를 삭제한다. 예전에 삭제된 KB 의 잔여물은 관리자 일괄 정리 API 로 지운다
>
> **Project**: sangplusbot (idt — 지식베이스)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **출처**: `docs/proposals/2026-12-05.md` §2-3, 이월(2026-11 answer-citation-verification·document-revision·agent-kb-quick-setup)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | KB 를 지워도 문서 메타데이터·Qdrant·ES 청크·원본 파일·자동 생성 컬렉션이 남는다. 에이전트 RAG 도구는 `kb_id` 로만 거르고 KB 상태를 보지 않아, 삭제된 KB 를 쓰던 에이전트가 지운 문서로 답할 수 있다. 되살리는 경로도 없어(DB 직접 수정만 가능) 남긴 데이터는 롤백에도 쓰이지 않는다 |
| **Solution** | KB 삭제 UseCase 가 소속 문서마다 기존 문서 단건 삭제 경로(저장소 정리 → 메타데이터 → 요약 잡 → 원본·그래프 훅)를 재사용하고, 모두 성공하면 자동 생성(`kb-`) 컬렉션을 통째로 지운 뒤 KB 를 `deleted` 로 바꾼다. 일부 실패하면 KB 를 남기고 실패 수를 돌려줘 다시 누르면 이어서 정리한다. 관리자 일괄 정리 API 가 이미 `deleted` 인 KB 의 잔여물을 같은 경로로 지운다 |
| **Function/UX Effect** | KB 삭제 확인창에 "문서·검색 데이터가 함께 지워지며 되돌릴 수 없음" 문구, 완료 시 정리된 문서·청크 수. 실패하면 남은 문서 수와 다시 시도 안내 |
| **Core Value** | 소유자가 지운 데이터로 답하지 않는다(금융·정책 문서의 보수 원칙). KB 를 만들고 지우는 시행착오가 저장소를 쌓지 않고, DB 직접 정리가 필요 없다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 삭제된 KB 의 데이터가 남아 에이전트 답변에 쓰일 수 있고 저장소가 쌓인다. 남긴 데이터는 복구 경로가 없어 롤백에도 쓰이지 않는다 |
| **WHO** | KB 운영자·에이전트 소유자(P2, S1), 관리자(예전 잔여물 정리) |
| **RISK** | 공유 컬렉션을 통째로 지우는 사고, 문서 수가 많을 때 요청 시간, 일부 실패 시 반쯤 지워진 KB, 요약 진행 중 문서, 되돌릴 수 없음 |
| **SUCCESS** | 삭제 후 KB 소속 문서·청크·원본 0, 자동 컬렉션만 삭제·공유 컬렉션 유지, 일부 실패 시 KB 유지·재시도로 완료, 관리자 일괄 정리로 로컬 잔여물 0, 기존 단건 삭제 무변경 |
| **SCOPE** | KB 삭제 정리 + 관리자 일괄 정리 API + 확인창·결과 문구. 복구 기간·복구 API, KB 사용 에이전트 경고, 검색 시 KB 상태 확인, 백그라운드 잡은 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

KB 삭제를 "상태만 바꾸기"에서 "소속 데이터를 모두 지우고 삭제"로 바꾸고, 예전에 남은 데이터도 같은 경로로 지운다.

### 1.2 Background — 코드·설계·로컬 (2026-12-05)

| 항목 | 값 |
|---|---|
| 현재 KB 삭제 | `KnowledgeBaseUseCase.delete` → `soft_delete`(status=`deleted`), 로그 "vectors remain until cleanup", 응답 "Stored vectors remain until cleanup." |
| soft delete 의 원래 이유 | `idt/docs/archive/2026-07/knowledge-base-scoping` Design D4 — "고아 payload 정리(후속 kb-vector-cleanup)를 위해 kb_id 추적 보존". 롤백 목적 아님, 후속 정리는 만들어지지 않음 |
| 복구 경로 | 없음 (API·화면 없음, `find_by_id` 는 active 만) |
| 검색 누수 | `tool_factory.py:410` RAG 도구가 `metadata_filter.kb_id` 로만 거름 — KB 상태 확인 없음 |
| 문서 단건 삭제 | `DeleteKbDocumentUseCase` → `DeleteDocumentUseCase.delete_verified`: Qdrant·ES 엄격 삭제 → `document_metadata` → 활동 로그 → `_notify_deleted`(원본 파일·그래프 훅) + 요약 잡 삭제. 요약 진행 중이면 409 |
| 자동 컬렉션 | `AutoProvisionCollectionAssigner` — `kb-{kb_id[:8]}`, `KbQuickSetupPolicy.is_auto_collection`, `rollback` 이 같은 기준으로 자동 컬렉션만 삭제 |
| 로컬 | KB active 6·deleted 22, 문서 active 11·deleted 8. deleted KB 컬렉션 22개 중 `kb-` 자동 19, 공유 3(`wiki_knowledge`, `l3-kbdoc-e0c1fd`(KB 2개), `hwp_e2e_…`) |

---

## 2. Scope

### 2.1 In Scope

- [ ] KB 삭제 UseCase: 권한 확인 → 소속 문서 목록 → 문서마다 단건 삭제 경로 → 모두 성공 시 자동 컬렉션 삭제 → KB `deleted`
- [ ] 일부 실패: KB 유지, 응답에 정리·실패 수, 재호출 시 남은 문서만 처리(멱등)
- [ ] 자동 컬렉션 삭제 조건: `kb-` 접두 + 다른 active KB 가 같은 컬렉션을 쓰지 않음, 권한 행 포함
- [ ] 관리자 일괄 정리 API: `deleted` KB 전체(또는 지정)에 같은 정리 적용, 결과 수 반환
- [ ] 라우터 응답 모양(정리 문서·청크 수, 실패 수) + 프론트 확인창·결과 문구

### 2.2 Out of Scope

- 복구 기간·복구 API(사용자 결정: 즉시 정리, 롤백 없음)
- KB 사용 에이전트 경고·차단(kb-scope-publish-sync 의 조회 이후)
- 검색 시 KB 상태 확인(정리 후에는 데이터가 없어 불필요)
- 백그라운드 잡·마이그레이션
- `search_history` 의 `kb_id` 행(이력 — 유지)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | KB 삭제는 소유자·관리자만(기존 `can_delete`), 문서 삭제 권한 판정은 KB 삭제 권한으로 대신한다(타인 업로드 문서 포함) | High |
| FR-02 | 소속 문서마다 기존 엄격 삭제(`delete_verified`)·요약 잡 삭제를 재사용 — Qdrant·ES·메타데이터·원본·그래프 훅이 단건 삭제와 같게 | High |
| FR-03 | 모든 문서 정리 성공 시에만 자동 컬렉션 삭제와 KB `deleted` | High |
| FR-04 | 일부 실패(저장소 오류·요약 진행 중): KB 는 active 유지, 응답에 정리·실패 문서 수와 실패 사유 요약, 재호출 시 남은 문서만 | High |
| FR-05 | 자동 컬렉션(`kb-` 접두)은 다른 active KB 가 쓰지 않을 때만 컬렉션·권한 행 삭제. 공유 컬렉션은 이 KB 문서만 지우고 유지 | High |
| FR-06 | 관리자 일괄 정리 API: `deleted` KB 의 남은 문서·자동 컬렉션을 같은 경로로, KB 별 결과(정리·실패 수) 반환, 다시 실행해도 안전 | High |
| FR-07 | 응답: 정리 문서 수·Qdrant/ES 청크 수·실패 수·컬렉션 삭제 여부. 메시지에서 "vectors remain" 제거 | Medium |
| FR-08 | 프론트 확인창 "문서·검색 데이터가 함께 지워지고 되돌릴 수 없습니다", 결과 토스트(정리 수), 일부 실패 시 다시 시도 안내 | Medium |
| FR-09 | 문서 0건 KB 도 정상 삭제(자동 컬렉션 삭제 포함) | Medium |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 안전 | 공유 컬렉션 통째 삭제 0, 기존 문서 단건 삭제 동작 불변 |
| 시간 | 문서 수에 비례(순차). 로컬 최대 KB 기준 실측 기록 |
| 로그 | KB·문서별 request_id, 실패는 스택 포함 |
| 규칙 | Thin DDD, 함수 40줄·if 2단계, 한 요청 세션 규칙 |

---

## 4. Success Criteria

- [ ] SC-1: 삭제 후 해당 KB 의 `document_metadata`·Qdrant·ES 청크·원본 파일 0 (테스트 + 로컬 실측)
- [ ] SC-2: 자동 컬렉션은 삭제·권한 행 0, 공유 컬렉션은 유지되고 다른 KB 문서 무손상
- [ ] SC-3: 일부 실패 시 KB active 유지·응답에 실패 수, 재호출로 완료
- [ ] SC-4: 요약 진행 중 문서가 있으면 그 문서는 실패로 세고 나머지는 정리
- [ ] SC-5: 관리자 일괄 정리로 로컬 deleted KB 22개의 남은 문서 8건·자동 컬렉션 정리, 공유 3개 유지, 재실행 시 0건
- [ ] SC-6: 프론트 확인창·결과 문구
- [ ] SC-7: 기존 KB·문서 삭제·컬렉션 테스트 묶음 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 공유 컬렉션 삭제 | High | Low | `kb-` 접두 + 다른 active KB 미사용 두 조건, 테스트로 고정 |
| 문서가 많아 요청이 오래 걸림 | Medium | Low | 순차 처리·시간 실측, 길면 후속으로 백그라운드 전환 |
| 반쯤 지워진 KB | Medium | Medium | 실패 시 KB active 유지 + 재호출 멱등(남은 문서만) |
| 되돌릴 수 없음 | Medium | Medium | 확인창 문구, 사용자 결정으로 수용 |
| 삭제된 KB 의 자동 컬렉션을 다른 데서 참조 | Low | Low | active KB 참조만 확인(에이전트 참조는 범위 밖 — 빈 결과) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| KB 삭제 UseCase | Application | 정리 순회 |
| 문서 단건 삭제 | Application | 재사용(권한 판정만 KB 기준으로 우회하는 진입점) |
| 컬렉션 삭제 | Application | 자동 컬렉션 삭제 재사용 |
| KB 라우터 | API | 삭제 응답, 관리자 정리 엔드포인트 |
| KB 화면 | Frontend | 확인창·결과 문구, 타입 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `DELETE /knowledge-bases/{id}` | KB 목록 화면 | 응답 키 추가·메시지 변경 |
| `DeleteKbDocumentUseCase` | 문서 단건 삭제 | 무변경(재사용만) |
| 자동 컬렉션 rollback | 빠른 구성 | 같은 판정 기준 공유 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 삭제 정책 | 복구 기간 / 즉시 정리 / 누수만 차단 | **즉시 정리, 롤백 없음** (사용자 결정) | soft delete 는 롤백용이 아니었고 복구 경로도 없음 |
| 시점 | 요청 안 / 백그라운드 | **요청 안, 정리 성공 후 KB 삭제** (사용자 결정) | 마이그레이션 0, 실패 시 재시도로 이어서 |
| 컬렉션 | 자동만 삭제 / 모두 유지 | **자동(`kb-`) 컬렉션만 통째로** (사용자 결정) | rollback 과 같은 기준 |
| 예전 잔여물 | 관리자 API / 범위 밖 | **관리자 일괄 정리 API** (사용자 결정) | 남은 데이터가 답변에 쓰일 수 있음 |
| 사용 에이전트 | 범위 밖 / 경고 / 차단 | **범위 밖** (사용자 결정) | kb-scope-publish-sync 조회 이후 연결 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/kb-delete-cleanup` (프론트 변경 → node_modules junction, 삭제 전 먼저 제거)
- 마이그레이션 없음
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`
- 로컬 일괄 정리 실측은 Qdrant·ES 기동 필요(사용자가 서버 기동)

---

## 9. Next Steps

1. [ ] Design: 문서 삭제 재사용 진입점(KB 권한으로 대신하는 방법), 문서 목록 조회, 실패 집계 모양, 관리자 API 경로·권한, 응답 스키마
2. [ ] `/pdca design kb-delete-cleanup`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 초안 — 즉시 정리(롤백 없음, soft delete 원래 목적·복구 경로 없음·검색 누수 근거)·요청 안 처리·자동 컬렉션만 삭제·관리자 일괄 정리·사용 에이전트 범위 밖 (사용자 결정), 로컬 deleted KB 22·남은 문서 8 | 배상규 |
