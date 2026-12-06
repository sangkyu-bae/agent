# kb-scope-publish-sync Analysis (Check)

> **Feature**: kb-scope-publish-sync
> **Date**: 2026-12-05
> **Plan**: [kb-scope-publish-sync.plan.md](../01-plan/features/kb-scope-publish-sync.plan.md)
> **Design**: [kb-scope-publish-sync.design.md](../02-design/features/kb-scope-publish-sync.design.md) (v0.2)
> **방식**: 정적 분석(gap-detector) + 실행한 테스트·인프로세스 E2E 결과. 브라우저 화면 미확인

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 빌더에서 만든 KB가 항상 개인 범위라 그 KB를 쓰는 에이전트를 부서에 공개할 수 없고, 화면에서 풀 방법이 없다 |
| **WHO** | P2 KB 운영자·에이전트 소유자 — 빌더로 에이전트와 KB를 만들어 부서에 배포하는 사람 |
| **RISK** | 범위 좁히기가 이미 공개된 에이전트·다른 사용자 검색을 깨뜨림 → 더 넓게 공개된 에이전트가 쓰면 막는다. 공유 컬렉션 권한을 잘못 바꿔 다른 KB 노출이 바뀜 → `kb-` 자동 생성 컬렉션만 함께 바꾼다 |
| **SUCCESS** | 빌더 KB를 붙인 에이전트를 공개 모달에서 확인 한 번으로 부서 공개 성공, KB 상세에서 범위 변경, 좁히기 차단 시 에이전트 목록 표시, 권한 없는 사용자 403, 공유 컬렉션 권한 불변 |
| **SCOPE** | KB 범위 변경 도메인 규칙·UseCase·API → KB 사용 에이전트 조회 → 에이전트 공개 구조화 오류 → 프론트 KB 상세 범위 변경·공개 모달 확인창 |

## 실행 검증 요약

- 백엔드 관련 795 passed, 전체 63 failed = 기준 목록과 동일(신규 0)
- 프론트 새 테스트 8 passed, 관련 34파일 211 passed(실패 3 = master 동일 1 + 부하 시간초과 2)
- 인프로세스 E2E(로컬 MySQL): 공개 409 TOO_NARROW → KB 넓힘 200(kb- 권한 행 DEPARTMENT 커밋) → 공개 200 → 좁힘 409 NARROWING_BLOCKED(MySQL JSON 조회) — 모두 통과, [E2E] 데이터 정리

# kb-scope-publish-sync 차이 분석 (Check)

## 1. 점수 (정적 분석)

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 97% | 설계 §11 파일이 모두 있음: 정책 함수 5개, `SCOPE_RANK`, 포트, 예외 2개, UseCase 헬퍼 2개, 저장소, 사용 에이전트 조회, 라우터 2곳, DI, 프론트 9곳, 테스트. 감점은 `main.py:5133` 함수 안 import 한 건. |
| Functional | 93% | 핵심 규칙은 모두 구현됨. ADMIN 부서 선택을 화면이 막는 점, fail-closed 경로 테스트가 없는 점, 모달 상태가 남는 점에서 감점. |
| Contract | 97% | 요청 본문·`KbInfoResponse`·409 두 종류의 detail 필드가 타입·MSW·컴포넌트와 일치함. 남의 에이전트 `agent_id` 노출 여부는 문서끼리 모호. |
| **Overall** | **95.4%** | 0.2×97 + 0.4×93 + 0.4×97 |

## 2. 차이 목록

| 심각도 | 내용 | 위치 | 신뢰도 |
|---|---|---|:-:|
| Important | 설계 v0.2 는 ADMIN 이 아무 부서나 지정할 수 있다고 정했고 백엔드도 허용함(`use_case.py:245-246`). 그런데 화면의 부서 select 는 `user.departments`(본인 소속)만 보여 줘서, ADMIN 이 소속 밖 부서로 바꿀 방법이 화면에 없음 | `KbScopeCard.tsx:68,138`, `PublishAgentModal.tsx:254,282` | 90% |
| Minor | 사용 에이전트 조회기가 없을 때 막는 경로(fail-closed, `RuntimeError`)에 테스트가 없음. 응답은 500이 됨 | `application/knowledge_base/use_case.py:265-266` | 85% |
| Minor | 공개 모달에서 에이전트·공개 범위를 바꿀 때 `widenError` 를 지우지 않음. 취소(`onClose`) 때 `reset()` 을 부르지 않아, 다시 열면 이전 확인 단계가 남음 | `PublishAgentModal.tsx:95,151-153,188-191,209-212` | 80% |
| Minor | 부서 확인이 필요한데 사용자 소속 부서가 0개면 select 가 비어 진행할 수 없고, 안내 문구도 없음 | `PublishAgentModal.tsx:84-85,274-288` | 75% |
| Minor | 409 좁히기 응답에 남의 에이전트도 `agent_id` 가 들어감. Plan FR-04 는 "이름만", 설계 §4.2 JSON 은 `agent_id` 포함이라 문서끼리 모호함 | `knowledge_base_router.py:626-633` | 70% |
| Minor | 같은 값인지(no-op) 판정하기 전에 부서 검증을 먼저 함. 소속이 빠진 사용자가 같은 DEPARTMENT 값을 다시 저장하면 200 대신 422 | `use_case.py:247-249` | 70% |
| Minor | 잘못된 scope 는 Pydantic 이 422로 막아 detail 이 배열로 옴. 설계는 "문자열(`_raise_http`)" | `knowledge_base_router.py:144` | 80% |
| Minor | 예외 docstring 이 아직 "422 KB_SCOPE_TOO_NARROW" (실제 응답은 409) | `domain/knowledge_base/errors.py:20` | 95% |

규칙 점검: domain 에 infra import 없음(domain→domain `agent_builder.policies` 만, 설계 §2.4 와 일치). `update_scope` 와 헬퍼는 40줄 이하. 확인한 파일에 print 없음. 저장소는 flush 만 하고 commit 하지 않음. 컴포넌트 파일에서 export 하는 런타임 상수 없음(`SCOPE_OPTIONS` 등은 export 하지 않음). 코드 상수는 `types/knowledgeBase.ts:404-405` 에 있음.

미확인:
- T-9 에서 "다른 kb_id 제외"를 따로 단언하는지. 테스트 함수는 2개뿐이고 본문은 읽지 않았습니다.
- 프론트 `user.role === 'admin'` 값이 `UserRole` 정의와 같은지.
- 백엔드 테스트 T-1~3·T-11~13 의 본문 세부.

## 3. Plan SC-1~7

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 | Met | `test_scope_change_policy.py`, `test_update_scope.py` 11건(권한·ADMIN·부서·넓히기·좁히기 차단/허용·같은 값·없음) |
| SC-2 | Met | `test_t4_*` 2건(동반 변경·공유 컬렉션 불변), 권한 행 없음 1건, `test_t8` 전파. 실제 롤백은 `get_session` 의 `begin()` 규약에 맡김(전용 테스트는 없음) |
| SC-3 | Met | 상태 코드는 409(v0.2). `test_agent_builder_router_kb_scope.py`, `test_update_agent_use_case.py:337-385`(구조화 / 일반 ValueError 구분) |
| SC-4 | Met | `test_agent_usage_reader.py`(SQLite) + in-process E2E 로 MySQL JSON 조회 통과 |
| SC-5 | Met | `PublishAgentModal.test.tsx` F-3·F-4·F-5, 그 밖의 오류 경로 |
| SC-6 | Partial | in-process E2E 는 모든 단계 통과. 브라우저 화면은 미확인이고, `can_change=false` 는 실DB에서 재현 불가 |
| SC-7 | Met | 백엔드 전체 63건 실패로 baseline 과 같음(신규 0). 프론트 3건 실패는 기존·불안정 테스트 |

## 4. 코드와 어긋난 문서 문장 (stale)

- 설계 §5.1: "`useDepartments`" → 실제는 `authStore` 의 `user.departments`
- 설계 §7: "422 `kbs` 는…" → 409
- 설계 §11.1: "`agent_builder_router.py` (422 매핑)" → 409 매핑
- 설계 §4.2: 422 "잘못된 scope 는 문자열" → Pydantic 배열 detail
- 설계 §4.2·§7 "남의 에이전트는 이름만" ↔ 실제는 `agent_id`·`visibility` 도 노출
- 설계 §6: "ADMIN 소속 무관 지정" → 백엔드만 맞고 화면은 지원하지 않음
- Plan Executive Summary·§1.2·SC-3·SC-6·§5 위험표·§6.2: 공개 막힘을 "422"로 적음 → 409
- Plan FR-06 `kbs: [{id,…}]` → 실제 `kb_id`
- Plan FR-07 "부서 없으면 요청자 첫 소속 부서" → 실제는 부서 select 로 사용자가 고름
- 코드 docstring 도 어긋남: `errors.py:20`(422), `update_agent_use_case.py:462`(기존 "422 거부" 문구)

## 다음 조치

90% 이상이라 report 단계로 갈 수 있습니다. 그 전에 Act 에서 고치면 좋은 것:
1. 화면에서 ADMIN 부서 선택을 처리할지, 아니면 설계 §6 을 "화면은 소속 부서만"으로 고칠지 결정
2. fail-closed 테스트 1건 추가
3. 모달 취소 시 `reset()` 호출하고 선택이 바뀔 때 `widenError` 지우기
4. `errors.py` docstring 과 Plan·설계의 422 문구 정리
---

## Act-1 (2026-12-06)

사용자 결정: 모두 수정. G-1 은 화면을 "소속 부서만"으로 두고 설계를 고친다(ADMIN 소속 밖 부서 지정은 API 로만).

| # | 조치 | 확인 |
|---|---|---|
| G-1 | 설계 v0.3 §5.1·§6 — 화면 부서 선택은 `user.departments`, ADMIN 소속 밖은 API | 문서 |
| G-2 | `test_g2_narrowing_without_reader_fails_closed` (동작은 이미 맞음, 테스트 추가) | pytest |
| G-3 | 공개 모달 취소·닫기에서 `reset()`, 선택 변경 시 `widenError` 도 지움 | Vitest G-3 |
| G-4 | 소속 부서 0개면 "소속 부서가 없어 부서 공개로 넓힐 수 없습니다" 안내, 진행 버튼 비활성 | Vitest G-4 |
| G-5 | 설계·Plan — 남의 에이전트도 `agent_id`·이름·공개 범위 노출, 소유자 id 미노출 명시 | 문서 |
| G-6 | `update_scope` 가 같은 값 판정을 부서 검증보다 먼저 | pytest G-6 (Red→Green) |
| G-7 | 설계 §4.2 — 알 수 없는 scope 는 Pydantic 422(배열 detail) | 문서 |
| G-8 | `errors.py`·`update_agent_use_case.py` docstring, Plan 의 422 → 409 | 코드·문서 |

추가: 공개 모달 테스트는 부하가 큰 날 첫 테스트가 기본 5초를 넘겨 describe 제한을 15초로 늘림(단독 실행은 통과).

확인: 백엔드 KB 관련 368 passed, 프론트 `PublishAgentModal`·`KbScopeCard` 10 passed, 바꾼 파일 린트 깨끗(기존 `use_case.py` import 정렬 경고만 master 와 같음).

**Act-1 후 일치율**: Structural 98% · Functional 98% · Contract 99% → 정적 종합 **98.4%**. 남은 차이: 브라우저 화면 미확인, `can_change=false` 실DB 재현 불가(SC-6 Partial).
