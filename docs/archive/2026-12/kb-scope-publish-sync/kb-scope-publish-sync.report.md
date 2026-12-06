# kb-scope-publish-sync Completion Report

> **Summary**: KB 소유자·ADMIN 이 KB 공개 범위를 바꿀 수 있고(넓히기·좁히기), 에이전트 공개가 KB 범위로 막히면 공개 모달에서 확인 한 번으로 KB 를 넓혀 다시 공개한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-06
> **Status**: Completed (미커밋, worktree `../wt/kb-scope-publish-sync`)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 출처 | 다음 기능 후보 정찰 `docs/proposals/2026-12-05.md` §2-1, agent-kb-quick-setup 이월 |
| 대상 | P2(KB 운영자·에이전트 소유자) · S1 "에이전트에 KB 연결 → 부서에 배포" |
| 기간 | 2026-12-05 ~ 12-06 (Plan → Design → Do module-1~5 → Check → Act-1 → Report) |
| 마이그레이션 | 없음 (기존 컬럼) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| 일치율 | Check 95.4% → Act-1 98.4% |
| Success Criteria | 6/7 Met, 1 Partial (Not Met 0) |
| 결함 | Critical 0, Important 1·Minor 7 — 모두 처리(코드 4·문서 4) |
| 백엔드 | 관련 795 passed, 전체 15,880 passed · 63 failed = 기준과 동일(신규 0) |
| 프론트 | 새 테스트 10 passed, 관련 34파일 211 passed(실패 3 = master 동일 1 + 부하 시간초과 2) |
| 실DB E2E | 인프로세스 TestClient + 로컬 MySQL — 모든 단계 통과 |

### 1.3 Value Delivered

| Perspective | Content |
|---|---|
| **Problem** | 빌더에서 만든 KB 는 항상 개인 범위였고 범위를 바꾸는 API 가 없었다. 그 KB 를 붙인 에이전트를 부서에 공개하면 409("최대 허용: 'private'")로 막히고 화면에서 풀 방법이 없었다. |
| **Solution** | `PATCH /knowledge-bases/{id}/scope` 로 소유자·ADMIN 이 범위를 바꾼다. `kb-` 자동 생성 컬렉션은 권한 행도 같은 요청에서 함께 바뀐다. 에이전트 공개가 KB 로 막히면 같은 409 에 `KB_SCOPE_TOO_NARROW`·필요 범위·대상 부서·KB 목록(`can_change`)을 싣는다. |
| **Function/UX Effect** | 공개 모달: 막히면 "연결된 지식베이스 n개를 '부서 공개'로 넓혀야 공개할 수 있습니다" → [넓히고 공개] 한 번으로 끝. 남의 KB 면 소유자에게 요청하라는 안내만. KB 상세: 범위 배지와 변경 모달, 좁히기가 막히면 더 넓게 공개된 에이전트 목록. 실DB에서 409 → 넓힘 → 공개 200 → 좁힘 409 를 확인. |
| **Core Value** | P2 가 S1 의 마지막 단계(부서 배포)를 화면 안에서 끝낸다. 범위를 넓히는 일은 사람이 확인창에서 확정하고, 이미 공개된 에이전트를 깨뜨리는 좁히기는 막는다. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 근거 |
|---|---|---|---|
| SC-1 | 범위 변경 규칙 단위 테스트 | ✅ Met | `test_scope_change_policy.py`, `test_update_scope.py`(13) |
| SC-2 | kb- 권한 동반 변경·공유 컬렉션 불변·함께 롤백 | ✅ Met | T-4·T-8, 실DB에서 권한 행 DEPARTMENT 커밋 확인 |
| SC-3 | 공개 409 구조화 detail, 기존 문구 유지 | ✅ Met | `test_agent_builder_router_kb_scope.py`, T-11 |
| SC-4 | KB 사용 에이전트 조회(SQLite·MySQL) | ✅ Met | `test_agent_usage_reader.py` + 실DB 좁히기 409 가 에이전트를 찾음 |
| SC-5 | 공개 모달 확인 → 넓힘 → 재공개, 남의 KB 안내 | ✅ Met | `PublishAgentModal.test.tsx` F-3~5·G-3·G-4 |
| SC-6 | 로컬 E2E | ⚠️ Partial | API·DB 는 통과, 브라우저 화면 미확인, `can_change=false` 실DB 재현 불가(부서 소속 사용자가 ADMIN 하나뿐) |
| SC-7 | 회귀 없음 | ✅ Met | 백엔드 전체 실패 목록이 기준과 같음, 프론트 실패는 기존·부하 |

**Overall Success Rate**: 6/7 (86%)

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|---|---|---|---|
| Plan | 공개 모달 확인창(자동 확장 아님) | ✅ | [넓히고 공개] 를 눌러야 KB 가 바뀐다 |
| Plan | 좁히기 포함 — 더 넓게 공개된 사용 에이전트가 있으면 409+목록 | ✅ | 실DB 확인 |
| Plan | 컬렉션 권한은 `kb-` 자동 생성만 동반 | ✅ | 공유 컬렉션 불변 테스트 |
| Plan | 부서 일치 검사(A부서 에이전트×B부서 KB) 이월 | ✅ | 기존 동작 유지 |
| Design | C안: KB UseCase 메서드 + 정책 순수 함수 + 조회 포트 + ValueError 상속 예외 | ✅ | knowledge_base → agent_builder 저장소 직접 의존 없음 |
| Do | 공개 막힘 상태 코드를 409 로 유지(설계 v0.1 의 422 는 오기) | 정정 | 기존 클라이언트 상태 처리 불변 |
| Do | ADMIN 은 소속 밖 부서도 지정(API) | ✅ | Act-1 에서 화면은 소속 부서만으로 정리(Design v0.3) |

## 2. Related Documents

| 문서 | 경로 |
|---|---|
| Plan | `docs/01-plan/features/kb-scope-publish-sync.plan.md` |
| Design (v0.3) | `docs/02-design/features/kb-scope-publish-sync.design.md` |
| Analysis | `docs/03-analysis/kb-scope-publish-sync.analysis.md` |
| 제안 | `docs/proposals/2026-12-05.md` §2-1 |

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|---|
| FR-01 | 소유자·ADMIN 만 변경(403) | ✅ |
| FR-02 | DEPARTMENT 부서 필수·소속(ADMIN 예외) | ✅ |
| FR-03 | 같은 값은 그대로(부서 검증보다 먼저 — Act-1) | ✅ |
| FR-04 | 좁히기 409 + 에이전트 목록(owned) | ✅ |
| FR-05 | kb- 컬렉션 권한 동반, 권한 행 없으면 경고 | ✅ |
| FR-06 | 공개 막힘 구조화 detail(409) | ✅ |
| FR-07 | 공개 모달 확인 → 넓힘 → 재공개, 남의 KB 안내, 부서 선택 | ✅ |
| FR-08 | KB 상세 범위 카드·변경 모달·409 목록 | ✅ |
| FR-09 | 변경 후 KB 쿼리 무효화 | ✅ |
| FR-10 | 범위 변경 로그(전후·부서·컬렉션 동반 여부) | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 마이그레이션 | 0 |
| 하위 호환 | 409 상태·"최대 허용" 문구 유지, 기존 `except ValueError` 경로 유지 |
| 트랜잭션 | 요청 세션 하나 — 권한 UPDATE 실패 시 KB 도 롤백 |

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| domain | `knowledge_base/{policy.py, interfaces.py, errors.py(신규)}` |
| application | `knowledge_base/use_case.py`(update_scope), `agent_builder/update_agent_use_case.py`(구조화 오류) |
| infrastructure | `knowledge_base/{repository.py, agent_usage_reader.py(신규)}` |
| interface | `knowledge_base_router.py`(PATCH /scope), `agent_builder_router.py`(409 매핑), `main.py`(DI) |
| frontend | `KbScopeCard.tsx`(신규), `PublishAgentModal.tsx`, `utils/kbScope.ts`(신규), 타입·상수·서비스·훅·MSW, KB 상세 배치 |
| 테스트 | 백엔드 신규 5파일 + 기존 3파일 보강, 프론트 신규 2파일 |
| E2E 스크립트 | scratchpad `kbs_e2e.py`(결과 `kbs_e2e_out.json`) |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 | 조건 |
|---|---|---|
| 브라우저 화면 확인(KB 상세 카드·공개 모달 확인 단계) | 실행 중 서버가 다른 worktree·메인 코드 | worktree 서버 기동 시 |
| `can_change=false` 실DB 재현 | 로컬 부서 소속 사용자가 ADMIN 하나 | 일반 사용자에 부서 배정 후 |
| 부서 일치 검사(A부서 에이전트 × B부서 KB) | Plan 범위 밖 | 별도 사이클 |
| 실행 경로의 KB 범위 검사(좁혀진 KB 를 이미 공개된 에이전트가 계속 검색) | 좁히기 409 로 예방, 실행 경로 검사는 범위 밖 | 별도 사이클 |
| ADMIN 의 소속 밖 부서 지정 화면 | Act-1 결정 — API 로만 | 요청 시 |
| 배포 | 마이그레이션 없음, 백엔드 → 프론트 | 다음 배포 |

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 97% | 98% |
| Functional | 93% | 98% |
| Contract | 97% | 99% |
| 종합(정적) | 95.4% | 98.4% |

### 5.2 Resolved Issues

| # | 내용 | 처리 |
|---|---|---|
| G-1 (Important) | ADMIN 소속 밖 부서를 화면에서 못 고름 | 설계 v0.3: 화면은 소속 부서만, ADMIN 소속 밖은 API |
| G-2 | fail-closed 테스트 없음 | 테스트 추가 |
| G-3 | 모달 닫기 후 확인 단계 잔존 | 닫기 reset, 선택 변경 시 오류 문구 지움 |
| G-4 | 소속 부서 0개 안내 없음 | 안내 문구·버튼 비활성 |
| G-5 | 남의 에이전트 agent_id 노출 문서 모호 | 문서 명시 |
| G-6 | 같은 값 재저장이 422 가능 | 같은 값 판정을 먼저 |
| G-7 | 잘못된 scope detail 형식 | 문서 명시(Pydantic 422) |
| G-8 | 422 오기 | docstring·Plan 409 로 |

## 6. Lessons Learned

### 6.1 Keep
- 공개 막힘 예외를 `ValueError` 상속으로 만들어 기존 호출부·테스트(`match="최대 허용"`)를 하나도 고치지 않았다.
- 인프로세스 TestClient + 로컬 MySQL E2E 로 SQLite 테스트가 못 잡는 JSON 조회·커밋을 확인했다.

### 6.2 Problem
- 설계 단계에서 기존 상태 코드를 코드로 확인하지 않아 422 로 잘못 적었다(실제 409).
- `ruff check --fix` 를 기존 파일 하나에 돌렸는데 관계없는 import 를 지웠다 — 되돌리고 손으로 다시 넣었다.
- gap-detector 는 Write 도구가 없어 결과 파일 지시가 실패했다 — transcript 에서 추출했다.

### 6.3 Try
- 설계에 기존 응답을 적을 때는 라우터의 오류 매핑 함수를 먼저 읽는다.
- 기존 파일엔 `ruff --fix` 금지, 새 파일만.
- gap-detector 결과는 처음부터 transcript 추출을 전제로 한다.

## 7. Process Improvement Suggestions

- 로컬 시드에 "부서 소속 일반 사용자"를 하나 두면 권한 분기(can_change=false 등)를 실DB로 확인할 수 있다.

## 8. Next Steps

- [ ] 커밋·PR (master 가 앞서 있어 merge 확인)
- [ ] 화면 확인(이월)
- [ ] archive

## 9. Changelog

### v1.0.0 (2026-12-06)
- Added: `PATCH /api/v1/knowledge-bases/{kb_id}/scope` (409 `KB_SCOPE_NARROWING_BLOCKED`)
- Changed: 에이전트 공개 막힘 409 detail 을 `KB_SCOPE_TOO_NARROW` 구조로(문구·상태 유지)
- Added: KB 상세 공개 범위 카드, 공개 모달 KB 확인 단계

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-06 | 완료 보고서 | 배상규 |
