# kb-delete-cleanup Design Document

> **Summary**: 새 `KbCleanupUseCase` 하나가 KB 삭제(사용자)와 예전 잔여물 일괄 정리(관리자)를 맡는다. 소속 문서마다 기존 `delete_checked`(저장소 엄격 삭제 → 메타데이터 → 원본·그래프 훅) + 요약 잡 확인을 재사용하고, 모두 성공하면 자동 컬렉션을 지운 뒤 KB 를 `deleted` 로 바꾼다
>
> **Project**: sangplusbot (idt — 지식베이스)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **Planning Doc**: [kb-delete-cleanup.plan.md](../../01-plan/features/kb-delete-cleanup.plan.md)
> **Architecture**: C안 — 정리 UseCase 하나 (사용자 결정)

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

### 1.1 설계안 비교

| | A KB UseCase 에 순회 추가 | B 삭제·일괄 UseCase 분리 + 포트 | **C 정리 UseCase 하나** |
|---|---|---|---|
| 의존 | KB UseCase 가 문서·컬렉션 삭제까지 | 포트 추가, 순회 두 번 | 새 UseCase 가 기존 부품 조립 |
| deleted KB 처리 | 가드 우회 필요 | 같음 | `delete_checked` 직접 |
| 선택 | | | **✓** |

### 1.2 확인한 사실 (코드)

- `KbDocumentGuard.ensure` → `KnowledgeBaseUseCase.get` → `find_by_id`(active 만). 이미 `deleted` 인 KB 는 가드를 못 지나므로, 정리는 가드 없이 `DeleteKbDocumentUseCase.delete_checked(ctx, user, rid)` 를 쓴다(권한은 KB 단위로 이미 확인).
- `delete_checked` = `delete_verified`(Qdrant·ES 엄격 → `document_metadata` 삭제 → 활동 로그 → `_notify_deleted`: 원본 파일·그래프 훅) + 요약 잡 행 삭제. 저장소 실패 시 예외, 메타데이터는 남아 재시도 가능.
- 요약 진행 중 판정은 `_ensure_not_busy`(비공개) — 공개 메서드 `ensure_not_busy` 로 연다(동작 불변).
- 자동 컬렉션 판정 `KbQuickSetupPolicy.is_auto_collection(name)`(`kb-` 접두), 삭제는 `CollectionManagementUseCase.delete_collection`(권한 행 `on_collection_deleted`·활동 로그 포함).
- (v0.2) Qdrant 컬렉션이 이미 없으면 `count` 가 404 로 실패해 단건 삭제가 영구히 막혔다 → `DeleteDocumentUseCase._delete_qdrant_chunks` 는 `collection_exists` 가 거짓이면 0 청크(사용자 결정, Do 중 발견).
- 세션: 요청 세션 하나에 묶여 끝에 커밋. 문서별 저장소 실패는 DB 예외가 아니므로 잡아서 다음 문서로 넘어가도 세션은 유효.

---

## 2. Architecture

```
DELETE /knowledge-bases/{kb_id}                 POST /knowledge-bases/admin/cleanup-deleted
        │ (소유자·관리자)                                   │ (관리자)
        ▼                                                   ▼
KbCleanupUseCase.delete_kb(kb_id, user)        KbCleanupUseCase.cleanup_deleted(user, kb_ids?)
        │ KB 조회(active)·can_delete                        │ deleted KB 목록(지정 없으면 전체)
        └──────────────┬────────────────────────────────────┘
                       ▼
           _purge(kb, user) -> KbPurgeResult
             ├ find_by_kb_id(kb_id) 전체 페이지
             ├ 문서마다: ensure_not_busy → delete_checked  (실패는 집계 후 계속)
             ├ 실패 0 이면: 자동 컬렉션 & 다른 active KB 미사용 → delete_collection
             └ 실패 0 이면(사용자 경로): soft_delete
```

---

## 3. Data Model

### 3.1 도메인 (`domain/knowledge_base/cleanup.py`, 신규)

```python
@dataclass(frozen=True)
class KbPurgeResult:
    kb_id: str
    documents_deleted: int
    qdrant_chunks: int
    es_chunks: int
    failed: tuple[KbPurgeFailure, ...]   # (document_id, reason) — reason: "busy" | "store_error"
    collection_deleted: bool
    kb_deleted: bool

    @property
    def complete(self) -> bool: return not self.failed

def collection_removable(name: str, other_active_users: int) -> bool:
    """자동 컬렉션(kb- 접두)이고 다른 active KB 가 쓰지 않을 때만."""
```

### 3.2 저장소 추가 (`KnowledgeBaseRepository` + 포트)

| 메서드 | 용도 |
|---|---|
| `find_deleted(request_id, kb_ids=None)` | 관리자 정리 대상(status=deleted) |
| `count_active_by_collection(name, exclude_kb_id, request_id)` | 컬렉션 공유 여부 |

마이그레이션 없음.

---

## 4. API

### 4.1 `DELETE /api/v1/knowledge-bases/{kb_id}` (응답 확장)

```json
{
  "kb_id": "…",
  "message": "Knowledge base deleted with 3 documents.",
  "documents_deleted": 3, "qdrant_chunks": 120, "es_chunks": 120,
  "failed_documents": 0, "collection_deleted": true, "kb_deleted": true
}
```

- 일부 실패: **200**, `kb_deleted=false`, `failed_documents>0`, message "Some documents could not be deleted. Try again." (재시도 가능한 정상 응답). 권한 403·없음 404 는 기존과 같음.
- (v0.2) `KbMessageResponse` 를 상속한 `KbDeleteResponse`(필드 필수, 기존 키 유지) + `failed: [{document_id, reason}]`(Analysis G-3).

### 4.2 `POST /api/v1/knowledge-bases/admin/cleanup-deleted` (신규, 관리자)

- 요청 `{ "kb_ids": ["…"] | null }`, 비관리자 403.
- 응답 `{ "results": [KbPurgeResult…], "total_documents_deleted": n, "total_failed": m }`.
- 라우터 등록은 POST `""`(생성) 앞 — 모든 `/{kb_id}/...` POST 보다 먼저(경로 순서 테스트, Analysis G-7).

---

## 5. 동작 상세

### 5.1 `delete_kb`

1. `kb_repo.find_by_id`(active) 없으면 ValueError(404), `policy.can_delete` 아니면 PermissionError(403).
2. `_purge(kb, user, rid, soft_delete=True)`.

### 5.2 `_purge`

1. 문서 목록: `find_by_kb_id(kb_id, rid)` 를 페이지를 넘기며 모두(`active_only=False` — superseded 버전 포함).
2. 문서마다 `_purge_one`: `ensure_not_busy` → `KbDocumentContext(kb_id, document_id, collection_name, filename, chunk_strategy, kb, uploader_id)` 로 `delete_checked`. `DocumentBusyError` → `busy`, 그 밖의 예외 → `store_error`(로그에 스택·document_id). **DB 예외(SQLAlchemyError)는 잡지 않고 올린다**(세션 무효 → 요청 실패 → 재시도).
3. 실패 0 이고 문서가 쓰던 컬렉션(KB 의 `collection_name`)이 `collection_removable` 이면 `CollectionManagementUseCase.purge_collection` — 있으면 삭제(True), 이미 없으면 권한 행만 지움(False). (v0.2, Analysis G-1)
4. 실패 0 이고 사용자 경로면 `soft_delete`. 관리자 경로는 이미 deleted.
5. 결과 VO 반환, 로그 1줄(kb_id·수·실패 수).

### 5.3 `cleanup_deleted`

- 관리자만(`user.role == ADMIN`, 아니면 PermissionError).
- 대상 KB 마다 `_purge(soft_delete=False)`, 결과 목록. 문서 0·컬렉션 없음이면 0 건 결과(멱등).

### 5.4 문서 단건 삭제 변경

- `DeleteKbDocumentUseCase._ensure_not_busy` → 공개 `ensure_not_busy`(내부 호출부 이름만 변경).

---

## 6. UI

- `DeleteKnowledgeBaseDialog`: 본문 "이 지식베이스의 문서와 검색 데이터가 함께 지워지며 되돌릴 수 없습니다." 추가.
- 삭제 성공(`kb_deleted`): (v0.2) 프로젝트에 토스트가 없어 목록 위 `role=status` 안내 "{이름} 지식베이스와 문서 {n}건을 지웠습니다." — 다음 삭제를 시작하면 지운다(Analysis G-6).
- 일부 실패(`kb_deleted=false`): 대화상자 유지, 오류 줄 "문서 {failed}건을 지우지 못했습니다. 잠시 후 다시 시도해 주세요." (목록은 그대로).
- 타입 `KbMessageResponse` 에 선택 필드 6개. 관리자 정리는 화면 없음.

---

## 7. Error Handling

| 상황 | 처리 |
|---|---|
| 요약 진행 중 문서 | 실패(busy)로 세고 계속, KB 유지 |
| Qdrant/ES 오류 | 실패(store_error), 메타데이터 남음 → 재시도 |
| 컬렉션이 이미 없음 | 권한 행만 지움, `collection_deleted=false` (v0.2) |
| 컬렉션 삭제 실패 | 경고 로그, `collection_deleted=false`, KB 는 삭제(문서는 비었음) |
| DB 오류 | 요청 실패(500), 세션 롤백 → 저장소만 지워진 문서는 재시도 때 저장소 0건 삭제로 통과 |

---

## 8. Test Plan

| ID | 위치 | 내용 |
|---|---|---|
| C1 | domain `test_kb_cleanup.py` | `collection_removable`: kb- + 0 → True, kb- + 1 → False, 공유 이름 → False; `complete` |
| C2 | app `test_kb_cleanup_use_case.py` | 문서 3건 모두 성공 → delete_checked 3회·자동 컬렉션 삭제·soft_delete·수 합계 |
| C3 | 〃 | 1건 busy·1건 저장소 오류 → 나머지 정리, KB 유지, failed 2(reason), 컬렉션 유지 |
| C4 | 〃 | 공유 컬렉션(`wiki_knowledge`)·다른 active KB 가 쓰는 kb- 컬렉션 → 컬렉션 삭제 안 함 |
| C5 | 〃 | 권한 없음 403·없음 404, 문서 0 KB → 컬렉션 삭제 + soft_delete |
| C6 | 〃 | `cleanup_deleted`: 비관리자 거부, deleted KB 2개 처리·soft_delete 호출 없음, 재실행 0건 |
| C7 | 〃 | DB 예외는 전파 |
| C8 | infra | `find_deleted`·`count_active_by_collection` (SQLite) |
| C9 | API | DELETE 응답 필드, 일부 실패 200·kb_deleted=false, 관리자 엔드포인트 403/200, 경로 우선순위 |
| C10 | 기존 | `DeleteKbDocumentUseCase` 테스트 그대로(ensure_not_busy 이름) |
| F1 | 프론트 | 확인창 문구, 성공 토스트 수, 일부 실패 오류 줄 |
| R1 | 로컬 | 관리자 정리로 deleted KB 22 → 남은 문서 0, 공유 3 컬렉션 유지, 재실행 0건 (Qdrant·ES 기동 필요) |

---

## 9. Clean Architecture

- domain: `cleanup.py`(VO·판정), 포트 메서드 2개.
- application: `KbCleanupUseCase`(조립만 — 판정은 도메인).
- infrastructure: 저장소 2 메서드.
- interfaces: 라우터 2곳, DI.

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, Repository 내부 commit 금지, 한 요청 한 세션, 로그에 request_id·스택, 프론트 상수는 `src/types`.

---

## 11. Implementation Guide

### 11.1 순서

1. 도메인 VO·판정, 저장소 2 메서드(+포트).
2. `ensure_not_busy` 공개, `KbCleanupUseCase`.
3. 라우터·DI(삭제 응답, 관리자 엔드포인트).
4. 프론트 확인창·결과 문구.
5. 로컬 관리자 정리 실측.

### 11.2 Files

| 구분 | 파일 |
|---|---|
| 신규 | `domain/knowledge_base/cleanup.py`, `application/knowledge_base/cleanup_use_case.py`, 테스트 3개, 프론트 테스트 1 |
| 수정 | `domain/knowledge_base/interfaces.py`(포트), `infrastructure/knowledge_base/repository.py`, `application/knowledge_base/delete_document_use_case.py`(공개 이름), `api/routes/knowledge_base_router.py`, `api/main.py`(DI), 프론트 `DeleteKnowledgeBaseDialog.tsx`·`KnowledgeBasesPage`·타입·훅 |

### 11.3 Session Guide

| Module | 범위 | 테스트 |
|---|---|---|
| module-1 | 도메인·저장소·UseCase | C1~C8, C10 |
| module-2 | 라우터·DI | C9 |
| module-3 | 프론트 + 로컬 실측 | F1, R1 |

권장: 세션 1 = module-1·2, 세션 2 = module-3.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.2 | 2026-12-05 | Do·Act-1 반영 — 컬렉션 없으면 0 청크, purge_collection(권한 행), KbDeleteResponse+failed, 관리자 경로 위치, 목록 위 안내 문구, 옛 KnowledgeBaseUseCase.delete 제거, DI 컬렉션 팩토리 필수 | 배상규 |
| 0.1 | 2026-12-05 | 초안 — C안(KbCleanupUseCase), 가드 대신 delete_checked 직접(deleted KB), 일부 실패 200·kb_deleted=false, 관리자 POST admin/cleanup-deleted, ensure_not_busy 공개 | 배상규 |
