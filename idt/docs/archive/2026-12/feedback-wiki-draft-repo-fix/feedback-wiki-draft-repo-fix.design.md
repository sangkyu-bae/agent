# feedback-wiki-draft-repo-fix 설계 문서

> **요약**: `get_feedback_wiki_service()` 안에 위키 벡터 스택 기반 저장소 빌더를 두어 주입하고(A안), 서비스의 기본 빌더를 지워 `repo_builder`를 필수로 만든다. 초안 생성 예외는 error+스택으로 남긴다.
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-06
> **상태**: Draft v0.1
> **Plan**: `docs/01-plan/features/feedback-wiki-draft-repo-fix.plan.md` (v0.1)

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

### 1.1 설계 목표

- 피드백 초안 서비스가 다른 위키 서비스와 같은 저장소(임베딩·벡터 스토어·컬렉션 포함)를 쓴다.
- 저장소 빌더를 빠뜨리면 서비스 생성 시점에 바로 실패한다.
- 초안 생성이 실패하면 error 로그와 스택이 남는다. 평가 저장은 계속 막지 않는다.

### 1.2 설계 원칙

- 저장소 생성은 DI(main.py)에서만 한다. application 서비스는 빌더를 주입받기만 한다.
- 무거운 클라이언트는 `get_wiki_vector_stack()` 싱글턴을 공유하고, 빌더가 처음 불릴 때 초기화한다(기동 지연 없음).
- 결함 수정 범위를 넘는 리팩터링(다른 빌더 3곳 통합)은 하지 않는다.

---

## 2. 설계안

### 2.0 비교

| 기준 | **A안 최소 (선택)** | B안 클린 | C안 공용 헬퍼 |
|------|---------------------|----------|---------------|
| 방식 | `get_feedback_wiki_service()` 안에 빌더 함수 | infrastructure 저장소 팩토리 + main.py 빌더 4곳 교체 | main.py 모듈 수준 헬퍼, 피드백·폴더 요약이 공유 |
| 수정 파일 | 2 | 3+ | 2 (+폴더 요약 DI) |
| 다른 경로 영향 | 없음 | 에이전트 실행 경로(3252)까지 | 폴더 요약 서비스 |
| 중복 제거 | 없음(+1) | 4곳 → 1 | 2곳 → 1 |
| 위험 | 낮음 | 중간(넓은 회귀) | 낮음 |

**선택: A안** (2026-12-06 사용자 선택). 결함 수정 크기에 맞고 다른 경로를 건드리지 않는다. 재발 방지는 필수 인자와 실제 DI 경로 테스트가 맡는다.

### 2.1 구성

```
main.py get_feedback_wiki_service()
  ├─ _feedback_repo_builder(session)               ← 신규 (지역 함수)
  │     embedding, vector_store, collection = get_wiki_vector_stack()
  │     return WikiArticleRepository(session=…, logger=…, embedding=…,
  │                                  vector_store=…, collection_name=…)
  └─ FeedbackWikiService(..., repo_builder=_feedback_repo_builder)

feedback_service.py FeedbackWikiService
  ├─ __init__(..., *, enabled, repo_builder: Callable, reinforce_enabled=False)
  │     repo_builder 기본값 없음 → 빠뜨리면 TypeError
  ├─ _default_repo_builder                         ← 삭제
  └─ _run_guarded: except → logger.error(..., exception=e)   ← warning에서 변경
```

### 2.2 데이터 흐름 (변경 없음)

👎+이유 저장(`SubmitFeedbackUseCase`) → `_kickoff_feedback_fanout` → `kickoff_draft`(fire-and-forget) → `_distill_and_save`: dedup 조회 → LLM 판정 → (강화 또는) draft 저장. 이번 변경은 이 경로 안의 `self._repo_builder(session)`이 실제 저장소를 돌려주게 하는 것뿐이다.

---

## 3. 데이터 모델

변경 없음. 마이그레이션 0. draft는 기존처럼 `source_type=conversation`, `status=draft`, `path=피드백`, `source_refs=["feedback:{message_id}"]`.

---

## 4. 인터페이스 변경

API 변경 없음.

| 대상 | 변경 전 | 변경 후 |
|------|---------|---------|
| `FeedbackWikiService.__init__` | `repo_builder: Callable \| None = None` | `repo_builder: Callable` (키워드 전용, 기본값 없음). 위치는 `enabled` 다음 |
| `FeedbackWikiService._default_repo_builder` | 있음(잘못된 2인자 생성) | 삭제 |
| `_run_guarded` 예외 로그 | `logger.warning("feedback wiki draft failed (feedback unaffected)", exception=e)` | `logger.error("feedback wiki draft failed (feedback unaffected)", exception=e, request_id=…, message_id=…)` |
| `get_feedback_wiki_service()` | `repo_builder` 미전달 | 지역 빌더 `_feedback_repo_builder` 전달 |

`logger.error(message, exception=e)`는 `structured_logger.py:148`에서 `exc_info`로 스택을 남긴다.

`feedback_service.py`의 `Callable | None` 타입과 infrastructure 지역 import가 사라진다(application → infrastructure 참조 제거).

---

## 5. UI/UX

해당 없음.

---

## 6. 오류 처리

| 상황 | 처리 |
|------|------|
| `repo_builder` 누락 | 생성자 TypeError (기동 시 `get_feedback_wiki_service()` 호출에서 바로 드러남) |
| 위키 벡터 스택 초기화 실패(Qdrant 등) | 빌더 호출 시 예외 → `_run_guarded`가 error+스택으로 기록, 평가 저장은 성공 |
| LLM 판정 None | 기존처럼 저장 0건, 정상 경로 |
| 불변식 위반 | 기존처럼 warning 후 스킵(예상된 거부라 warning 유지) |

---

## 7. 보안

변경 없음. 초안은 DRAFT로만 만들어지고 관리자 승인 전에는 검색·목차에 나오지 않는다(`list_searchable_tree_items`는 승인 문서만).

---

## 8. 테스트 계획

### 8.1 단위 테스트

| ID | 파일 | 내용 | 관련 |
|----|------|------|------|
| T-1 | `tests/application/wiki/test_feedback_service.py` | `repo_builder` 없이 `FeedbackWikiService(...)` → TypeError | SC-2, FR-02 |
| T-2 | 같음 | `_default_repo_builder` 속성이 없다 | FR-02 |
| T-3 | 같음 | 기존 `test_예외는_warning으로_격리` → 예외 시 `logger.error`가 `exception=`과 함께 1회 호출되고 `warning`은 호출되지 않는다(이름도 변경) | SC-3, FR-04 |
| T-4 | `tests/api/test_feedback_wiki_di_wiring.py` (신규) | `get_feedback_wiki_service()`(싱글턴 초기화) → `service._repo_builder(session)`이 `WikiArticleRepository` 인스턴스이고 임베딩·벡터 스토어·컬렉션이 `get_wiki_vector_stack()` 값과 같다. `get_wiki_vector_stack`은 가짜 스택으로 교체, 싱글턴은 테스트 전후 초기화 | SC-1, FR-01 |
| T-5 | 같음 | 빌더를 만들기만 하고 부르지 않으면 `get_wiki_vector_stack`이 호출되지 않는다(지연 초기화) | 위험 2 |

기존 평가 유스케이스 테스트(`tests/application/eval/`)는 평가 저장이 초안 실패와 무관함(FR-03)을 이미 확인한다 — 회귀로 확인.

### 8.2 회귀

- `tests/application/wiki/`, `tests/application/eval/`, `tests/api/` 중 eval·wiki 관련, 이후 전체 회귀(상시 실패 목록과 대조).

### 8.3 로컬 실런 (SC-4·SC-5)

인프로세스 `TestClient(app)`, 실제 DB·LLM·Qdrant. 환경 변수로 플래그를 켠 뒤 앱을 import한다.

**SC-4 (초안 생성)** — `WIKI_FEEDBACK_DRAFT_ENABLED=true`
1. `[L3]` 에이전트 1개 생성(지침에 업무 맥락).
2. `POST /api/v1/agents/{id}/run`으로 질문 1회 → `assistant_message_id`.
3. `POST /api/v1/conversations/messages/{message_id}/feedback` `{"rating": "down", "comment": "<구체적 업무 기준을 담은 이유>"}`.
4. 서비스 `drain()`으로 백그라운드 태스크를 기다린 뒤 DB에서 `wiki_article`(agent_id, source_refs=`feedback:{message_id}`) 조회.
5. 기대: 1건, `status=draft`, `source_type=conversation`, `path=피드백`. LLM 판정이 None이면 로그로 구분해 기록하고 이유를 바꿔 1회 재시도.

**SC-5 (강화 재현, 기록만)** — 추가로 `WIKI_FEEDBACK_REINFORCE_ENABLED=true`
1. 같은 에이전트에서 같은 취지의 질문·답변 3건을 만들고, 각각 같은 취지 이유로 👎.
2. 각 👎 뒤 `drain()`.
3. 기록: 생성된 draft 수, 강화된 draft의 `source_refs` 개수, distiller가 돌려준 `match_id`(로그 `reinforced=True` 여부).

끝나면 `[L3]` 에이전트 soft delete. draft는 기록 후 남길지 정리할지 사용자에게 묻는다.

---

## 9. 레이어 배치

| 구성 | 레이어 | 위치 |
|------|--------|------|
| 저장소 빌더 | DI | `src/api/main.py` `get_feedback_wiki_service()` 안 |
| 서비스 | application | `src/application/wiki/feedback_service.py` |

application → infrastructure 지역 import가 사라진다(개선).

---

## 10. 코딩 규칙

- 설계 참조 주석: `# Design Ref: feedback-wiki-draft-repo-fix §2.1 — …`
- 로깅 규칙: 예상 못한 예외는 `logger.error(..., exception=e)`.
- 변경 파일만 ruff.

---

## 11. 구현 가이드

### 11.1 파일

| 구분 | 파일 |
|------|------|
| 수정 | `src/application/wiki/feedback_service.py`, `src/api/main.py` |
| 테스트 수정 | `tests/application/wiki/test_feedback_service.py` (T-1~T-3) |
| 테스트 신규 | `tests/api/test_feedback_wiki_di_wiring.py` (T-4·T-5) |

예상 변경: 소스 약 20줄, 테스트 약 90줄.

### 11.2 구현 순서 (TDD)

1. T-1~T-3 작성 → 실패 확인 → `feedback_service.py` 수정 → 통과
2. T-4·T-5 작성 → 실패 확인(T-4는 지금 TypeError 또는 빌더 없음) → `main.py` 수정 → 통과
3. 회귀 → 로컬 실런(SC-4, SC-5)

### 11.3 세션 가이드

#### 모듈 지도

| 모듈 | 범위 | 테스트 | 의존 |
|------|------|--------|------|
| module-1 | 서비스: 필수 인자·기본 빌더 삭제·error 로그 | T-1~T-3 | 없음 |
| module-2 | DI: `get_feedback_wiki_service()` 빌더 주입 | T-4·T-5 | module-1 |
| module-3 | 회귀 + 로컬 실런(SC-4·SC-5) | §8.2·8.3 | module-1·2 |

#### 권장 세션

- 세션 1: `/pdca do feedback-wiki-draft-repo-fix` (module-1~3 한 번에, 작은 변경)

작업 위치: worktree `wt/feedback-wiki-draft-repo-fix` (base: master 최신).

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-06 | 첫 작성. A안(서비스 안 지역 빌더) 선택 | 배상규 |
