# kb-delete-cleanup Analysis Report

> **Feature**: kb-delete-cleanup (KB 삭제 시 데이터 즉시 정리 + 관리자 일괄 정리)
> **Date**: 2026-12-05
> **Code**: worktree `wt/kb-delete-cleanup` (feat/kb-delete-cleanup, 미커밋, base 161edd8)
> **Docs**: Plan v0.1, Design v0.2
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·로컬 실측·DB 확인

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

## Strategic Alignment

- 삭제된 KB 의 문서·청크가 실제로 사라졌다(로컬 실측). 에이전트가 지운 문서로 답할 근거 데이터가 없어짐.
- Do 중 발견한 결함(컬렉션이 없으면 단건 삭제가 영구 실패)을 고쳐, 컬렉션이 먼저 사라진 KB 도 정리된다.

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 문서·청크·원본 0 | ✅ | C2, 실측 문서 8·Qdrant 4·ES 60, 재조회 남은 문서 0 |
| SC-2 자동 컬렉션만·권한 행 0 | ⚠️ | 공유 `wiki_knowledge` 유지·active 문서 11 무손상. **이미 없던 자동 컬렉션 2개의 권한 행이 남음**(G-1, DB 확인) |
| SC-3 일부 실패 시 KB 유지·재시도 | ✅ | C3, 라우터 일부 실패 200 |
| SC-4 요약 진행 중 | ✅ | C3(busy) |
| SC-5 관리자 일괄 정리 | ✅ | 22 KB, 재실행 0건 |
| SC-6 화면 | ✅ | F1 2건, 프론트 451 passed |
| SC-7 회귀 | ✅ | KB 회귀 541(실패 4는 master 상시 실패 `test_collection_router_embedding`), 단건 삭제 96, DI 3 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 97% | 93% | 97% | **95.4%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

## Gap List

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | **Important** | 100%(DB 확인) | `cleanup_use_case._drop_collection` + `CollectionManagementUseCase.delete_collection` | Qdrant 컬렉션이 이미 없으면 `delete_collection` 이 not found 로 멈춰 `on_collection_deleted`(권한 행 삭제)가 불리지 않음. 로컬에 `kb-9699bd8b`·`kb-d811f1e8` 권한 행 2개 남음 | 컬렉션이 없을 때도 권한 행을 지우는 경로 |
| G-2 | Minor | 90% | `KnowledgeBaseUseCase.delete` | soft_delete 만 하는 옛 메서드가 호출자 없이 남음 | 제거 |
| G-3 | Minor | 85% | DELETE 응답 | Plan FR-04 "실패 사유 요약" 이 DELETE 응답에 없음(관리자 응답엔 있음) | `failed` 목록(문서·사유) 추가 |
| G-4 | Minor | 70% | `main.create_kb_document_delete_factory` | `collection_use_case_factory=None` 기본값인데 cleanup_factory 가 그대로 호출 | 기본값 제거 |
| G-5 | Minor | 80% | `_drop_collection` | 컬렉션 없음과 다른 오류를 구분하지 않아 경고 로그가 쌓임 | G-1 과 함께 정리 |
| G-6 | Minor | 75% | `KnowledgeBasesPage` | 삭제 안내 문구가 다음 삭제를 시작해도 남음 | 삭제 시작 시 초기화 |
| G-7 | Minor | 70% | `test_kb_cleanup_router.py` | 관리자 경로 우선순위 테스트 없음 | 단언 1개 |
| D-1~4 | 문서 | 100% | Design §1.2·§4·§6·§7 | 토스트→목록 위 안내 문구, 컬렉션 없으면 0 청크, 관리자 경로 등록 위치, `KbDeleteResponse` 하위 클래스 | Design v0.2 |

## Act-1 (2026-12-05)

| # | 처리 | 확인 |
|---|---|---|
| G-1·G-5 | `CollectionManagementUseCase.purge_collection` — 있으면 삭제, 없으면 권한 행만 | Red → Green, 로컬 재실행으로 남은 권한 행 2 → 0 |
| G-2 | 옛 `KnowledgeBaseUseCase.delete` 와 그 테스트 제거 | 회귀 통과 |
| G-3 | DELETE 응답 `failed`(문서·사유) | Red → Green |
| G-4 | DI 컬렉션 팩토리 필수 인자 | 배선 테스트 |
| G-6 | 다음 삭제 시작 시 안내 문구 초기화 | Red → Green |
| G-7 | 관리자 경로가 `/{kb_id}` POST 보다 먼저인지 테스트 | 통과(기존 정상) |
| D-1~4 | Design v0.2 | — |

## Quality

- 함수 40줄·if 2단계 준수, 도메인 → 인프라 참조 없음, 저장소 commit 없음, 한 요청 한 세션.
- 새 파일 ruff 0, 수정 파일은 master 대비 위반 증가 0. 프론트 eslint·tsc 변경 파일 0.
- 실측 중 그래프 훅이 로컬 Neo4j 인증 오류(best-effort, 정리에는 영향 없음).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.2 | 2026-12-05 | Act-1 — G-1~G-7·D-1~4 처리, 100% |
| 0.1 | 2026-12-05 | 초안 — 정적 95.4%, Important 1(G-1, DB 로 확인), Minor 6, 문서 4 |
