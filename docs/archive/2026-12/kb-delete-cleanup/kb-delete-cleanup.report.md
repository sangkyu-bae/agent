# kb-delete-cleanup Completion Report

> **Feature**: kb-delete-cleanup (KB 삭제 시 데이터 즉시 정리 + 관리자 일괄 정리)
> **Date**: 2026-12-06
> **Author**: 배상규
> **Code**: worktree `wt/kb-delete-cleanup` (feat/kb-delete-cleanup, 미커밋, base 161edd8)
> **Docs**: Plan v0.1 · Design v0.2 · Analysis v0.2
> **출처**: `docs/proposals/2026-12-05.md` §2-3, 2026-11 이월(answer-citation-verification·document-revision·agent-kb-quick-setup)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | KB 를 지우면 소속 문서의 메타데이터·Qdrant·ES 청크·원본 파일·자동 생성 컬렉션까지 지우고, 이미 삭제된 KB 의 잔여물은 관리자 일괄 정리로 지운다 |
| 기간 | 2026-12-05 ~ 2026-12-06 (Plan → Design → Do 3모듈 → Check → Act-1) |
| 범위 | 백엔드(정리 UseCase·저장소 조회 2·컬렉션 purge·라우터 2·DI) + 단건 삭제 결함 수정 + 프론트(확인창·결과 안내) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 95.4% → **100%** (Act-1, 정적) |
| Success Criteria | **7/7** |
| 테스트 | 백엔드 KB·문서 삭제·컬렉션 542 passed(실패 4는 master 상시 실패 `test_collection_router_embedding`), 프론트 KB 141 passed |
| 로컬 실측 | 삭제 상태 KB 22개 → 문서 8·Qdrant 청크 4·ES 청크 60·자동 컬렉션 2 삭제, 남은 권한 행 2 → 0, 재실행 0건 |
| 마이그레이션 | 없음 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | KB 삭제는 상태값만 바꿔 문서·청크·원본·자동 컬렉션이 남았고, RAG 도구는 `kb_id` 로만 걸러 삭제된 KB 의 문서로 답할 수 있었다. soft delete 는 원래 "후속 정리용"이었고 복구 경로도 없었다 |
| **Solution** | `KbCleanupUseCase` 가 소속 문서마다 기존 단건 삭제 경로(`delete_checked`)를 재사용하고, 모두 성공하면 자동(`kb-`) 컬렉션을 `purge_collection` 으로 지운 뒤 KB 를 삭제한다. 일부 실패면 KB 를 남겨 다시 누르면 이어서 지운다. 관리자 `POST /knowledge-bases/admin/cleanup-deleted` 가 예전 잔여물을 같은 경로로 지운다 |
| **Function/UX Effect** | 확인창 "문서와 검색 데이터가 함께 지워지며 되돌릴 수 없습니다", 완료 시 "{이름} 지식베이스와 문서 N건을 지웠습니다", 일부 실패 시 확인창 유지 + 다시 시도 안내. 로컬에서 남아 있던 잔여 데이터를 실제로 모두 지웠다 |
| **Core Value** | 소유자가 지운 문서로 에이전트가 답하지 않는다. KB 를 만들고 지우는 시행착오가 저장소를 쌓지 않고, DB 직접 정리가 필요 없다(S1) |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 문서·청크·원본 0 | ✅ | C2, 실측 후 남은 문서 0 |
| SC-2 자동 컬렉션만·권한 행 0 | ✅ | C4, 공유 `wiki_knowledge` 유지·active 문서 11 무손상, Act-1 후 권한 행 0 |
| SC-3 일부 실패 시 KB 유지·재시도 | ✅ | C3, 라우터 일부 실패 200 + `failed` 목록 |
| SC-4 요약 진행 중 | ✅ | C3(busy) |
| SC-5 관리자 일괄 정리 | ✅ | 22 KB 정리, 재실행 0건 |
| SC-6 화면 | ✅ | F1 2건(+안내 초기화) |
| SC-7 회귀 | ✅ | 542·141 passed |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 즉시 정리·롤백 없음 (사용자, "롤백용 아니냐" 재검토 후) | soft delete 는 knowledge-base-scoping D4 의 "후속 정리용 kb_id 보존", 복구 API 없음, 남긴 데이터가 답변에 쓰일 수 있음 | 상태값 삭제 → 실제 정리 |
| 요청 안에서, 정리 성공 후 KB 삭제 (사용자) | 마이그레이션 0, 재시도로 이어감 | 일부 실패 200·`kb_deleted=false` |
| 자동(`kb-`) 컬렉션만 통째 삭제 (사용자) | 빠른 구성 롤백과 같은 기준 | 공유 컬렉션 3개 유지 확인 |
| 관리자 일괄 정리 포함 (사용자) | 예전 잔여물도 답변에 쓰일 수 있음 | 로컬 22 KB 정리 |
| KB 사용 에이전트 경고는 범위 밖 (사용자) | kb-scope-publish-sync 의 조회 이후 | 정리 후 그 에이전트 검색은 빈 결과 |
| Design C안 — 정리 UseCase 하나 | 단건 가드는 active KB 만 통과 → deleted KB 는 `delete_checked` 직접 | 두 경로 한 구현 |
| 컬렉션 없으면 0 청크 (Do, 사용자) | `count` 404 로 단건 삭제가 영구 실패 — 로컬 문서 8건 중 6건 해당 | 단건 삭제에도 적용 |
| `purge_collection` (Act-1) | 컬렉션이 이미 없으면 권한 행이 남음(DB 확인 2개) | 권한 행 2 → 0 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/kb-delete-cleanup.plan.md` |
| Design | `docs/02-design/features/kb-delete-cleanup.design.md` |
| Analysis | `docs/03-analysis/kb-delete-cleanup.analysis.md` |
| 원래 설계 | `idt/docs/archive/2026-07/knowledge-base-scoping` Design D4 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 소유자·관리자만, KB 권한으로 문서 권한 대신 | ✅ | |
| FR-02 단건 삭제 경로 재사용 | ✅ | `delete_checked` |
| FR-03 모두 성공 시에만 컬렉션·KB 삭제 | ✅ | |
| FR-04 일부 실패: KB 유지·수·사유 | ✅ | Act-1 `failed` 목록 |
| FR-05 자동 컬렉션만, 다른 active KB 미사용 | ✅ | `purge_collection` |
| FR-06 관리자 일괄 정리·멱등 | ✅ | |
| FR-07 응답 수·"vectors remain" 제거 | ✅ | |
| FR-08 확인창·결과 문구 | ✅ | 토스트 대신 목록 위 안내(프로젝트에 토스트 없음) |
| FR-09 문서 0 KB | ✅ | |

### 3.2 Non-Functional

- 공유 컬렉션 통째 삭제 0, 기존 단건 삭제 동작은 "컬렉션 없음" 처리만 추가.
- 한 요청 한 세션, DB 예외는 전파, 저장소 실패는 집계 후 계속.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/knowledge_base/cleanup.py`, `application/knowledge_base/cleanup_use_case.py`, 테스트 4(`test_kb_cleanup*.py`·`test_cleanup_queries.py`·`test_kb_cleanup_router.py`) |
| 수정(백엔드) | KB 포트·저장소(`find_deleted`·`count_active_by_collection`), `collection/use_case.py`(`purge_collection`), `doc_browse/delete_document_use_case.py`(컬렉션 없음 0 청크), `knowledge_base/delete_document_use_case.py`(`ensure_not_busy`), `knowledge_base/use_case.py`(옛 delete 제거), 라우터, `main.py` DI |
| 수정(프론트) | `DeleteKnowledgeBaseDialog.tsx`, `KnowledgeBasesPage/index.tsx`, `types/knowledgeBase.ts`, `knowledgeBaseService.ts`, 목 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| 삭제 확인창의 KB 사용 에이전트 경고 | kb-scope-publish-sync 의 "KB 사용 에이전트 조회" 이후 연결 |
| 운영 배포 후 관리자 일괄 정리 1회 실행 | 운영에 쌓인 삭제 KB 잔여물 — 배포 후 수동 실행 |
| 그래프 훅 Neo4j 인증 | 로컬 실측에서 best-effort 훅이 인증 오류(정리 결과엔 영향 없음) — 로컬 Neo4j 설정 |
| 프론트 KB 테스트 부하 시 시간 초과 | 생성·업로드·검색 13건이 병렬 실행 때 5초 초과, 단독 통과(기존 성격) |

### 4.2 On Hold

- 복구 기간·복구 API, 검색 시 KB 상태 확인, 백그라운드 잡.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1·G-5 | `purge_collection` — 없는 컬렉션은 권한 행만, 로컬 2 → 0 |
| G-2 | 옛 `KnowledgeBaseUseCase.delete` 제거 |
| G-3 | DELETE 응답 `failed` |
| G-4 | DI 컬렉션 팩토리 필수 |
| G-6 | 안내 문구 초기화 |
| G-7 | 관리자 경로 순서 테스트 |
| D-1~4 | Design v0.2 |

## 6. Lessons Learned

### 6.1 Keep
- 실측 전에 대상 목록을 읽기 전용으로 먼저 뽑아, 컬렉션이 이미 없는 KB 가 대부분이라는 것을 알고 단건 삭제 결함을 실행 전에 찾았다.
- "롤백용 아니냐"는 질문에 원래 설계 문서·복구 경로·검색 누수 근거로 답해 정책을 다시 정했다.

### 6.2 Problem
- 컬렉션 삭제의 "없음" 처리(권한 행)를 Design 에서 놓쳐 Check 에서 DB 로 확인했다(G-1).
- gap-detector 가 보고서 파일을 쓰지 못해(도구 없음) transcript 에서 꺼냈다.

### 6.3 Try
- 외부 저장소 삭제는 "대상이 이미 없음" 경로를 Design 오류 표에 기본으로 넣는다.

## 7. Process Improvement Suggestions

- 다른 저장소(ES 인덱스·원본 파일)도 "이미 없음"을 성공으로 보는지 같은 기준으로 점검할 후보.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **백엔드 → 프론트** (마이그레이션 없음). 배포 후 관리자 일괄 정리 1회.

### 8.2 Next PDCA Cycle
- kb-scope-publish-sync 진행 후 삭제 확인창에 사용 에이전트 경고.

## 9. Changelog

### v1.0.0 (2026-12-06)
- 추가: KB 삭제 시 소속 문서·청크·원본·자동 컬렉션 정리, `POST /knowledge-bases/admin/cleanup-deleted`, `CollectionManagementUseCase.purge_collection`.
- 변경: `DELETE /knowledge-bases/{id}` 응답(정리 수·실패 목록·`kb_deleted`), Qdrant 컬렉션이 없으면 단건 삭제가 0 청크로 진행.
- 제거: `KnowledgeBaseUseCase.delete`(상태값만 바꾸던 경로).

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-06 | 완료 보고 — 100%, SC 7/7, 로컬 잔여물 정리 실측 | 배상규 |
