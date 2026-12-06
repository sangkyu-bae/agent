# feedback-wiki-draft-repo-fix 완료 보고서

> **기능**: 👎+이유 → 위키 초안 저장소 생성 결함 수정
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-06
> **상태**: 완료 (Check 100%)
> **코드 위치**: worktree `wt/feedback-wiki-draft-repo-fix`, 브랜치 `fix/feedback-wiki-draft-repo-fix` (base `1befe9ca`, 미커밋)

---

## Executive Summary

### 1.1 개요

| 항목 | 내용 |
|------|------|
| 출처 | `docs/proposals/2026-12-05.md` §2-6, 최초 발견 2026-11-08 팀장 보고 시연 |
| 기간 | 2026-12-06 (Plan → Design → Do → Check → Report) |
| 범위 | 백엔드만. 마이그레이션 0, 화면 0, API 변경 0 |
| 설계안 | A안: `get_feedback_wiki_service()` 안 지역 빌더, 서비스 `repo_builder` 필수 |

### 1.2 결과 요약

| 항목 | 결과 |
|------|------|
| 일치율 | **100%** (Act 없음) |
| 성공 기준 | **6/6** |
| 소스 변경 | 수정 2 (약 25줄) |
| 테스트 | 신규 4, 수정 1 |
| 전체 회귀 | 15,939 passed / 55 failed — 상시 실패 목록과 동일, 신규 0 |
| 로컬 실런 | 👎+이유 1건 → draft 1건 (메시지 925) |

### 1.3 전달한 가치

| 관점 | 내용 |
|------|------|
| **문제** | 플래그를 켜도 👎+이유에서 위키 초안이 한 건도 만들어지지 않았다. 기본 저장소 빌더가 `WikiArticleRepository`를 인자 2개로 만들어 TypeError가 났고, 예외가 warning으로 삼켜졌다. |
| **해결** | `get_feedback_wiki_service()`가 위키 벡터 스택 기반 빌더를 주입한다. 기본 빌더를 지우고 `repo_builder`를 필수 인자로 바꿨다. 예상 못한 예외는 error 수준과 스택으로 남긴다. |
| **기능·사용자 효과** | 실런에서 👎와 이유("지점장 전결 한도는 3,700만 원, 초과분은 본부 여신심사부 승인")를 남기자, 해당 에이전트 위키 "피드백" 경로에 draft "개인 신용대출 지점장 전결 한도"(confidence 0.80)가 생겼다. 벡터 색인도 성공했다. |
| **핵심 가치** | growing-agent Phase 4 "한 사용자의 학습이 조직 전체로 전이"를 실제 데이터로 시작할 수 있다. 초안은 draft로만 만들어지고 관리자 승인 게이트는 그대로다. |

## 1.4 성공 기준 최종 상태

| ID | 기준 | 결과 | 근거 |
|----|------|:---:|------|
| SC-1 | DI 경로 빌더가 실제 `WikiArticleRepository`를 만든다 | ✅ | `test_repo_builder_creates_real_wiki_repository` — 수정 전 원래 결함과 같은 TypeError로 Red |
| SC-2 | `repo_builder` 없이 생성하면 TypeError | ✅ | `test_repo_builder_없이_생성하면_TypeError`, `test_기본_빌더가_없다` |
| SC-3 | 예외는 error+스택, 평가 저장은 성공 | ✅ | `test_예외는_error와_스택으로_격리` + eval 유스케이스 회귀 |
| SC-4 | 로컬 실런: 👎+이유 → draft 1건 | ✅ | 메시지 925 → `draft`·`conversation`·`피드백`·`feedback:925` |
| SC-5 | 강화 재현 결과 기록 | ✅ | 같은 취지 3건 → draft 3건, 강화 0회 (원인 가설 기록) |
| SC-6 | 신규 실패 0 | ✅ | 실패 55 = 상시 55 |

**성공률: 6/6**

## 1.5 결정 기록과 결과

| 결정 | 단계 | 따랐는가 | 결과 |
|------|------|:---:|------|
| 기본 빌더 삭제·`repo_builder` 필수 | Plan | ✅ | 빌더를 빠뜨리면 기동 시점에 바로 실패. application → infrastructure 지역 import도 사라짐 |
| 예외 error+스택 | Plan | ✅ | 같은 종류의 결함이 경고 한 줄로 묻히지 않음 |
| 강화 매칭은 재현·기록만 | Plan | ✅ | 재현 성공, 원인 가설 2개를 다음 사이클로 넘김 |
| 단위+실제 DI+로컬 실런 | Plan | ✅ | DI 테스트가 원래 결함을 그대로 재현 — 가짜 빌더를 쓰는 단위 테스트가 가린 경로를 잡음 |
| A안: DI 함수 안 지역 빌더, 지연 초기화 | Design | ✅ | 다른 빌더 3곳 무변경, 기동 시 위키 클라이언트 생성 없음(T-5) |

---

## 2. 관련 문서

| 단계 | 문서 |
|------|------|
| 제안 | `docs/proposals/2026-12-05.md` §2-6 |
| Plan | `idt/docs/01-plan/features/feedback-wiki-draft-repo-fix.plan.md` v0.1 |
| Design | `idt/docs/02-design/features/feedback-wiki-draft-repo-fix.design.md` v0.1 |
| Check | `idt/docs/03-analysis/feedback-wiki-draft-repo-fix.analysis.md` v0.1 |

---

## 3. 완료 항목

### 3.1 기능 요구사항

| ID | 요구사항 | 상태 |
|----|----------|:---:|
| FR-01 | 위키 벡터 스택 기반 `repo_builder` 주입 | ✅ |
| FR-02 | `repo_builder` 필수, 기본 빌더 없음 | ✅ |
| FR-03 | 초안 예외가 평가 저장에 전파되지 않음 | ✅ |
| FR-04 | 초안 예외 error+스택 | ✅ |
| FR-05 | 플래그 off면 no-op | ✅ |

### 3.2 비기능 요구사항

| 구분 | 결과 |
|------|------|
| 레이어 | application이 infrastructure를 import하지 않음 |
| 자원 | `get_wiki_vector_stack()` 싱글턴 공유, 첫 초안 생성 때 초기화 |
| 승인 게이트 | 실런 draft가 `status=draft`로 생성됨 |

### 3.3 산출물

| 구분 | 파일 |
|------|------|
| 수정 | `src/application/wiki/feedback_service.py`, `src/api/main.py` |
| 테스트 신규 | `tests/api/test_feedback_wiki_di_wiring.py` (2건) |
| 테스트 수정 | `tests/application/wiki/test_feedback_service.py` (2건 추가, 1건 기대 변경) |

---

## 4. 미완료 항목

### 4.1 다음으로 넘김

| 항목 | 이유 |
|------|------|
| 강화 매칭 실패 수정(`feedback-wiki-reinforce-match`) | 범위 밖(Plan 결정). 원인 가설: ① distiller 시스템 프롬프트 출력 형식에 `match_id` 없음(`feedback_distiller.py:26-29`) ② `_parse_match_id`가 후보 밖 id를 무로그 폐기(`:157-164`). 원응답 기록 실런으로 확정 필요 |
| 운영 플래그 켜기 | `wiki_feedback_draft_enabled` 기본 off 유지. 켜는 결정은 별도 |
| 실런 draft 4건 정리 | `6c88d2c9`·`6ea17da8`·`57fc5d7c`·`923a73df`가 로컬 DB·Qdrant에 남음 |
| 커밋·PR | 아직 하지 않음 |

### 4.2 취소·보류

없음.

---

## 5. 품질 지표

### 5.1 최종 분석 결과

| 축 | 점수 |
|----|------|
| 구조 | 100 |
| 기능 깊이 | 100 |
| 계약 | 100 |
| 런타임 | 100 |
| **종합** | **100%** |

### 5.2 해결한 문제

| 문제 | 해결 |
|------|------|
| 👎→위키 초안 항상 0건(TypeError) | 빌더 주입 |
| 결함이 warning으로 숨음 | error+스택 |
| 같은 실수 재발 가능성 | 필수 인자 + 실제 DI 경로 테스트 |

---

## 6. 회고

### 6.1 잘된 점

- 실제 DI 함수를 부르는 테스트가 수정 전 원래 결함과 같은 오류 메시지로 실패했다. 가짜 빌더를 넘기는 기존 단위 테스트가 왜 이 결함을 못 잡았는지가 테스트 하나로 드러났다.
- worktree에 메인 `uv.lock`을 복사해 같은 버전으로 설치했다. 지난 사이클에서 worktree에서만 실패하던 anthropic 테스트 2건이 이번에는 통과했고, 회귀 결과가 상시 실패 목록과 정확히 같아졌다.
- 강화 매칭을 이번 범위에서 고치지 않고 재현만 해서, 원인이 프롬프트 형식이라는 구체적인 가설까지 얻었다.

### 6.2 문제였던 점

- 1차 실런이 OpenAI 크레딧 소진(429)으로 실패했다. 에이전트 기본 모델과 위키 임베딩이 모두 OpenAI라 우회할 수 없었고, 사용자가 충전한 뒤 다시 돌렸다.
- `_parse_match_id`가 잘못된 id를 말없이 버려서, 강화 실패 원인을 실런 한 번으로 확정할 수 없었다.

### 6.3 다음에 해볼 것

- LLM 출력을 파싱해 버리는 곳은 버린 이유를 debug 로그로 남긴다(강화 사이클에서 반영 후보).
- 실런 전에 외부 API 잔액·키를 1회 확인하는 단계를 둔다.

---

## 7. 과정 개선 제안

| 구분 | 제안 |
|------|------|
| 환경 | 새 worktree는 메인 `idt/uv.lock`을 복사한 뒤 `uv sync --extra dev --frozen` (lock이 git에 없음) |
| 테스트 | DI 함수가 만드는 객체는 가짜 주입 없이 실제 생성까지 검사하는 테스트를 하나 둔다 |

---

## 8. 다음 단계

### 8.1 바로 할 일

- [ ] 코드 커밋·PR (worktree `fix/feedback-wiki-draft-repo-fix`)
- [ ] `/pdca archive feedback-wiki-draft-repo-fix`

### 8.2 다음 사이클 후보

- `feedback-wiki-reinforce-match` — 같은 취지 👎가 기존 draft를 강화하게 (원인 가설 2개)
- 제안서 `docs/proposals/2026-12-05.md`의 다른 후보

---

## 9. 변경 이력

### v1.0.0 (2026-12-06)

- `get_feedback_wiki_service()`가 위키 벡터 스택 기반 저장소 빌더 주입
- `FeedbackWikiService` `repo_builder` 필수화, 잘못된 기본 빌더 삭제
- 초안 생성 예외 error+스택 기록
