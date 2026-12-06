# feedback-wiki-draft-repo-fix 계획 문서

> **요약**: 👎+이유 → 위키 초안 생성이 저장소 생성 오류로 항상 0건인 결함을 고친다. 저장소 빌더를 실제 위키 벡터 스택으로 주입하고, 같은 실수가 조용히 숨지 않게 한다.
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-06
> **상태**: Draft v0.1
> **출처**: `docs/proposals/2026-12-05.md` §2-6 (기준 커밋 `161edd81`), 최초 발견 2026-11-08 팀장 보고 시연

---

## Executive Summary

| 관점 | 내용 |
|------|------|
| **문제** | 플래그(`wiki_feedback_draft_enabled`)를 켜도 👎+이유에서 위키 초안이 한 건도 만들어지지 않는다. `FeedbackWikiService`의 기본 저장소 빌더가 `WikiArticleRepository`를 인자 2개로 만들어 TypeError가 나고, 이 예외가 warning으로 삼켜진다. |
| **해결** | `get_feedback_wiki_service()`가 다른 위키 서비스와 같은 방식(`get_wiki_vector_stack()`)으로 `repo_builder`를 주입한다. 기본 빌더는 지우고 `repo_builder`를 필수 인자로 바꾼다. 예상 못한 예외는 error 수준과 스택 트레이스로 남긴다. |
| **기능·사용자 효과** | 사용자가 👎와 이유를 남기면 해당 에이전트 위키의 "피드백" 경로에 draft가 생기고, 관리자가 승인 큐에서 검토할 수 있다. 평가 저장은 지금처럼 초안 생성 실패와 무관하다. |
| **핵심 가치** | growing-agent Phase 4 "한 사용자의 학습이 조직 전체로 전이"를 실제 데이터로 시작할 수 있게 된다. 초안은 draft로만 만들어지고 승인 게이트는 그대로다. |

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 👎+이유 → 위키 draft 환류가 저장소 생성 TypeError로 항상 0건이고, warning으로 삼켜져 드러나지 않았다 |
| **WHO** | P1(현업 사용자: 👎와 이유를 남김) · P3(관리자: draft 승인 큐 검토) · P2(에이전트 소유자: 위키가 쌓임) |
| **RISK** | 같은 종류의 배선 누락이 다시 조용히 숨는 것 → `repo_builder` 필수화 + 실제 DI 경로 테스트 + error 로그 |
| **SUCCESS** | 로컬에서 플래그를 켜고 👎+이유를 남기면 draft 1건이 "피드백" 경로에 생긴다. `get_feedback_wiki_service()`의 빌더로 실제 저장소가 만들어진다 |
| **SCOPE** | 백엔드만: DI 1곳, 서비스 생성자·기본 빌더 삭제, 예외 로그 수준, 테스트. 강화 매칭 실패는 재현·기록만. 마이그레이션 0, 화면 0 |

---

## 1. 개요

### 1.1 목적

이유가 달린 👎가 위키 draft로 저장되게 한다.

### 1.2 배경

- `src/application/wiki/feedback_service.py:230-233` `_default_repo_builder`가 `WikiArticleRepository(session, self._logger)`로 만든다.
- `src/infrastructure/wiki/wiki_repository.py:106-113` 생성자는 `session, logger, embedding, vector_store, collection_name` 5개를 요구한다 → TypeError.
- `src/api/main.py:2877-2883` `get_feedback_wiki_service()`가 `repo_builder`를 넘기지 않아 위 기본값을 쓴다.
- `_run_guarded`가 모든 예외를 `warning`으로 격리한다(FR-06: 평가 저장 보호). 결함이 경고 한 줄로만 남았다.
- 기본 플래그 off(`config.py:380` `wiki_feedback_draft_enabled=False`, `:371` `wiki_feedback_reinforce_enabled=False`)라 운영에서는 드러나지 않았다.
- `WikiArticleRepository`를 인자 2개로 만드는 곳은 이 한 곳뿐이다. 나머지(`main.py` 3252·6078·6109)는 모두 위키 벡터 스택을 쓴다.
- 초안 생성은 👎와 이유가 함께 있을 때만 시작된다(`src/application/eval/use_cases.py:90` `_is_actionable_negative`).

### 1.3 관련 문서

- 제안: `docs/proposals/2026-12-05.md` §2-6
- 원설계: wiki-feedback-loop, recurring-feedback-promotion (아카이브)
- 비전: `idt/docs/architecture/growing-agent-vision.md` §5 Phase 4

---

## 2. 범위

### 2.1 포함

- [ ] `get_feedback_wiki_service()`가 `get_wiki_vector_stack()` 기반 `repo_builder`를 주입
- [ ] `FeedbackWikiService`의 `_default_repo_builder` 삭제, `repo_builder`를 필수 인자로
- [ ] `_run_guarded`의 예외 로그를 error 수준 + 스택 트레이스로 (평가 저장 격리는 유지)
- [ ] 실제 DI 경로 테스트: `get_feedback_wiki_service()`가 만든 서비스의 빌더로 `WikiArticleRepository` 인스턴스가 만들어진다
- [ ] 로컬 실런: 플래그 on → 👎+이유 → draft 1건 확인
- [ ] 강화 매칭 재현: reinforce on, 같은 취지 👎 3건 → 결과(초안 수, 강화 여부)를 기록만

### 2.2 제외

- 강화(reinforce) 매칭 로직·프롬프트 수정 (재현 결과를 보고 다음 사이클 후보로)
- 플래그 기본값 변경 (운영에서 켜는 결정은 별도)
- 👍 평가 → 위키 승격 (제안서 §3 보류 항목)
- 화면, 마이그레이션, API 변경

---

## 3. 요구사항

### 3.1 기능 요구사항

| ID | 요구사항 | 우선순위 | 상태 |
|----|----------|----------|------|
| FR-01 | `get_feedback_wiki_service()`가 위키 벡터 스택(임베딩·벡터 스토어·컬렉션)으로 `WikiArticleRepository`를 만드는 `repo_builder`를 주입한다 | High | Pending |
| FR-02 | `FeedbackWikiService`는 `repo_builder` 없이 만들 수 없다(필수 인자). 기본 빌더는 없다 | High | Pending |
| FR-03 | 초안 생성 중 예외는 평가 저장에 전파되지 않는다(기존 FR-06 유지) | High | Pending |
| FR-04 | 초안 생성 중 예외는 error 수준으로, 스택 트레이스와 함께 기록한다 | Medium | Pending |
| FR-05 | 플래그 off면 지금과 동일하게 아무 일도 하지 않는다(조회 0회) | High | Pending |

### 3.2 비기능 요구사항

| 구분 | 기준 | 확인 방법 |
|------|------|-----------|
| 레이어 | application(`feedback_service.py`)은 infrastructure를 import하지 않는다(기본 빌더 삭제로 지역 import도 사라짐) | 코드 확인 |
| 자원 | 무거운 클라이언트(임베딩·Qdrant)는 `get_wiki_vector_stack()` 앱 전역 싱글턴을 공유한다 | 코드 확인 |
| 승인 게이트 | 초안은 `DRAFT`로만 생성 — 자동 승인 없음(기존 불변식) | 기존 테스트 + 실런 DB 확인 |

---

## 4. 성공 기준

| ID | 기준 | 확인 방법 |
|----|------|-----------|
| SC-1 | `get_feedback_wiki_service()`가 만든 서비스의 `repo_builder(session)`이 `WikiArticleRepository` 인스턴스를 돌려준다(TypeError 없음) | 실제 DI 경로 단위 테스트 |
| SC-2 | `FeedbackWikiService(...)`를 `repo_builder` 없이 만들면 즉시 TypeError | 단위 테스트 |
| SC-3 | 초안 생성 예외가 error 수준으로 기록되고 평가 저장은 성공한다 | 단위 테스트 |
| SC-4 | 로컬 실런: 플래그 on, 👎+이유 → 해당 에이전트 위키에 `source_type=conversation`·`status=draft`·`path=피드백` 1건 | 인프로세스 실런 + DB 조회 |
| SC-5 | 강화 재현 결과(같은 취지 👎 3건 → 초안 몇 건, 강화 몇 번)가 분석 문서에 기록된다 | 실런 + 기록 |
| SC-6 | 기존 테스트 신규 실패 0 (상시 실패 목록 제외) | 전체 회귀 |

### 4.1 완료 조건

- [ ] FR-01~05 구현, 테스트 먼저 작성(TDD)
- [ ] SC-1~6 충족
- [ ] 변경 파일만 ruff 통과

---

## 5. 위험과 대응

| 위험 | 영향 | 가능성 | 대응 |
|------|------|--------|------|
| 같은 종류의 배선 누락이 다시 조용히 숨음 | High | 중간 | 필수 인자(SC-2) + 실제 DI 경로 테스트(SC-1) + error 로그(SC-3) |
| `get_wiki_vector_stack()` 초기화가 `get_feedback_wiki_service()` 시점에 앞당겨져 기동이 느려짐 | Low | 중간 | 빌더 안에서 호출해 첫 초안 생성 시점까지 지연(폴더 요약 서비스와 같은 방식) |
| 실런 시 실제 LLM 판정이 "승격 가치 없음"(None)으로 초안을 만들지 않음 | Medium | 중간 | 업무 기준이 담긴 구체적 이유를 쓴다. 그래도 None이면 판정 로그로 원인 구분(배선 결함과 별개) |
| 실런 데이터가 로컬 DB에 남음 | Low | 높음 | 실런용 `[L3]` 에이전트·draft를 끝나고 정리 |

---

## 6. 영향 분석

### 6.1 바뀌는 자원

| 자원 | 종류 | 변경 |
|------|------|------|
| `FeedbackWikiService.__init__` | 애플리케이션 | `repo_builder` 필수(기본값 제거), `_default_repo_builder` 삭제 |
| `FeedbackWikiService._run_guarded` | 애플리케이션 | 예외 로그 warning → error(+스택) |
| `get_feedback_wiki_service()` | DI | `repo_builder` 주입 |

### 6.2 현재 사용처

| 자원 | 코드 경로 | 영향 |
|------|-----------|------|
| `FeedbackWikiService(...)` | `main.py:2877` | 이번에 `repo_builder` 전달 |
| `FeedbackWikiService(...)` | `tests/application/wiki/test_feedback_service.py:82` | 이미 `repo_builder` 전달 — 영향 없음 |
| `get_feedback_wiki_service()` | `main.py:7160` (평가 유스케이스 DI) | 동작 변경 없음 |
| `kickoff_draft` | `src/application/eval/use_cases.py:133` | 변경 없음 |

---

## 7. 아키텍처 고려사항

- 저장소 빌더는 DI(main.py)에서만 만든다. application 서비스는 빌더를 주입받기만 한다 — 폴더 요약 서비스(`get_wiki_folder_summary_service`)의 `_article_repo_builder`와 같은 형태.
- 구체 방식(빌더 함수를 공용 헬퍼로 뽑을지, 기존 `_article_repo_builder`와 합칠지)은 Design에서 정한다.

---

## 8. 규칙 전제

- `idt/CLAUDE.md` TDD, 로깅 규칙(`docs/rules/logging.md`: 스택 트레이스 없는 에러 처리 금지)
- 테스트는 `uv run python -m pytest` (worktree 는 `.venv/Scripts/python -m pytest`)
- ruff는 변경 파일에만
- 작업은 worktree `wt/feedback-wiki-draft-repo-fix`

---

## 9. 다음 단계

1. [ ] `/pdca design feedback-wiki-draft-repo-fix`
2. [ ] `/pdca do feedback-wiki-draft-repo-fix`
3. [ ] `/pdca analyze feedback-wiki-draft-repo-fix`

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-06 | 첫 작성. 결정: 기본 빌더 삭제·필수화, 예외 error+스택, 강화 매칭은 재현·기록만, 단위+DI+실런 | 배상규 |
