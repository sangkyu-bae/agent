# feedback-wiki-draft-repo-fix 분석 보고서 (Check)

> **분석 대상**: worktree `wt/feedback-wiki-draft-repo-fix` (브랜치 `fix/feedback-wiki-draft-repo-fix`, base `1befe9ca`, 미커밋)
> **Plan**: `docs/01-plan/features/feedback-wiki-draft-repo-fix.plan.md` v0.1
> **Design**: `docs/02-design/features/feedback-wiki-draft-repo-fix.design.md` v0.1 (A안)
> **작성일**: 2026-12-06
> **일치율**: **100%** (런타임 포함 공식)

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

## 전략 정합성

- **푼 문제가 맞는가**: 맞다. 수정 전 DI 테스트(T-4)가 실제 결함과 같은 `TypeError: WikiArticleRepository.__init__() missing 3 required positional arguments: 'embedding', 'vector_store', and 'collection_name'`로 실패했고, 수정 후 통과했다. 로컬 실런에서 👎+이유 1건으로 draft 1건이 생겼다.
- **설계 결정 준수**: A안 그대로 — `get_feedback_wiki_service()` 안 지역 빌더, 다른 빌더 3곳 무변경.
- **Plan 범위 밖 구현 없음**: 강화 매칭은 재현·기록만 했다.

### 성공 기준

| ID | 기준 | 결과 | 근거 |
|----|------|:---:|------|
| SC-1 | DI 경로 빌더가 실제 `WikiArticleRepository`를 만든다 | ✅ | `tests/api/test_feedback_wiki_di_wiring.py::test_repo_builder_creates_real_wiki_repository` (수정 전 위 TypeError로 Red) |
| SC-2 | `repo_builder` 없이 생성하면 TypeError | ✅ | `test_repo_builder_없이_생성하면_TypeError`, `test_기본_빌더가_없다` |
| SC-3 | 예외는 error+스택, 평가 저장은 성공 | ✅ | `test_예외는_error와_스택으로_격리`(`exception=` 전달, warning 미호출) + 기존 eval 유스케이스 테스트 회귀 통과 |
| SC-4 | 로컬 실런: 👎+이유 → draft 1건 | ✅ | 에이전트 `e7564538`, 메시지 925: `status=draft`·`source_type=conversation`·`path=피드백`·`source_refs=["feedback:925"]`·confidence 0.80, 로그 `feedback wiki draft created`(article `6c88d2c9`). 저장 시 벡터 색인도 성공(실패 시 예외) |
| SC-5 | 강화 재현 결과 기록 | ✅ (기록) | 아래 §2.4 — 같은 취지 3건 → draft 3건, 강화 0회 |
| SC-6 | 신규 실패 0 | ✅ | 전체 15,994건 중 실패 55 = master 상시 실패 55와 동일 목록 |

**성공률: 6/6**

### 결정 기록 확인

| 결정 | 출처 | 지켜졌는가 |
|------|------|:---:|
| 기본 빌더 삭제·`repo_builder` 필수 | Plan | ✅ |
| 예외 error+스택 | Plan | ✅ |
| 강화 매칭은 재현·기록만 | Plan | ✅ |
| 단위+실제 DI+로컬 실런 | Plan | ✅ |
| A안: DI 함수 안 지역 빌더, 지연 초기화 | Design | ✅ (T-5로 지연 확인) |

---

## 1. 분석 범위

| 구분 | 파일 |
|------|------|
| 수정 | `src/application/wiki/feedback_service.py`(생성자 필수화·기본 빌더 삭제·error 로그), `src/api/main.py`(`get_feedback_wiki_service()` 빌더 주입) |
| 테스트 수정 | `tests/application/wiki/test_feedback_service.py`(T-1~T-3) |
| 테스트 신규 | `tests/api/test_feedback_wiki_di_wiring.py`(T-4·T-5) |

---

## 2. 설계 대비 구현

### 2.1 구조

| 항목 | 설계 | 구현 | 일치 |
|------|------|------|:---:|
| `repo_builder: Callable` 기본값 없음 | §4 | 그대로 | ✅ |
| `_default_repo_builder` 삭제 | §4 | 삭제(application→infrastructure 지역 import도 사라짐) | ✅ |
| `_run_guarded` → `logger.error(..., exception=e)` | §4 | 그대로 | ✅ |
| `_feedback_repo_builder`(호출 시 `get_wiki_vector_stack()`) | §2.1 | 그대로 | ✅ |
| 다른 빌더 3곳 무변경 | §1.2 | 무변경 | ✅ |

### 2.2 기능 깊이

- 플래그 off 경로는 변경 없음(기존 `test_enabled_False면_no_op` 통과).
- 불변식 위반은 예상된 거부라 warning 유지(Design §6) — 기존 테스트 통과.

### 2.3 계약

외부 API 변경 없음.

### 2.4 런타임 검증

| 종류 | 결과 |
|------|------|
| 단위·DI 테스트(관련 파일) | 18 passed |
| 전체 회귀 | 15,939 passed / 55 failed(상시 목록과 동일) |
| SC-4 실런 | 통과 |
| SC-5 실런(강화 재현) | 기록 |

**SC-5 재현 결과** (에이전트 `39fe6188`, `WIKI_FEEDBACK_REINFORCE_ENABLED=true`):

| 차례 | 질문 | 메시지 | 결과 draft |
|------|------|--------|-----------|
| 1 | 개인 신용대출 지점장 전결 한도가 얼마야? | 927 | 신규 `6ea17da8` "개인 신용대출 지점장 전결 한도" (0.80) |
| 2 | 지점장이 혼자 승인할 수 있는 개인 신용대출 금액 한도는? | 929 | 신규 `57fc5d7c` 같은 제목 (0.90) |
| 3 | 신용대출을 지점에서 바로 승인받을 수 있는 최대 금액 알려줘 | 931 | 신규 `923a73df` 같은 제목 (0.90) |

세 이유는 같은 문장이었고, 2·3차에는 기존 draft가 후보로 전달됐다(reinforce on, CONVERSATION+DRAFT). 그런데도 강화 로그(`reinforced=True`)는 0건이고 제목이 똑같은 draft가 3건 생겼다.

**원인 가설 (확정 아님)**:

1. `src/infrastructure/wiki/feedback_distiller.py:26-29` 시스템 프롬프트의 출력 형식이 `{"worthy", "title", "content", "confidence"}`뿐이고 "다음 JSON만 출력"이라고 지시한다. `match_id`는 사용자 메시지(`:109-115`)에서만 요청한다. 모델이 시스템 형식을 따르면 `match_id`가 빠진다.
2. `_parse_match_id`(`:157-164`)는 후보에 없는 id를 로그 없이 버린다. 모델이 null을 냈는지 잘못된 id를 냈는지 지금 기록으로는 구분할 수 없다.

확정하려면 distiller 원응답을 기록한 실런이 필요하다. 다음 사이클 후보로 넘긴다.

### 2.5 일치율

| 축 | 점수 |
|----|------|
| 구조 | 100 |
| 기능 깊이 | 100 |
| 계약 | 100 |
| 런타임 | 100 |
| **종합** | **100%** |

---

## 3. 코드 품질

- ruff: 변경한 줄에서 새 오류는 한글 테스트 함수명 N802 3건뿐이다. 같은 파일의 기존 테스트가 모두 같은 한글 이름 방식이라 따랐다. 신규 DI 테스트 파일은 통과.
- 레이어: application이 infrastructure를 import하던 지역 import가 사라졌다.
- 로깅 규칙: 예상 못한 예외를 스택과 함께 error로 남긴다.

---

## 4. 차이 목록

| ID | 심각도 | 내용 | 조치 제안 |
|----|--------|------|-----------|
| G-1 | Info | 테스트 함수명 N802(한글) 3건 — 파일 기존 방식과 같음 | 없음 |
| G-2 | Info (범위 밖) | 강화 매칭 실패 — 같은 취지 3건 → draft 3건. 원인 가설 §2.4 | 다음 사이클 후보 `feedback-wiki-reinforce-match` |

Critical·Important·Minor 없음.

---

## 5. 실런 데이터

- `[L3]` 에이전트 3개(`34ebc29a` 크레딧 소진으로 실패한 1차, `e7564538`, `39fe6188`)는 soft delete 했다.
- draft 4건(`6c88d2c9`, `6ea17da8`, `57fc5d7c`, `923a73df`)이 로컬 DB와 Qdrant `wiki_knowledge`에 남아 있다(정리 여부는 사용자 결정).
- 1차 실런은 OpenAI 크레딧 소진(429 `insufficient_quota`)으로 실패했고, 사용자가 충전한 뒤 다시 돌렸다.

---

## 6. 다음 단계

- `/pdca report feedback-wiki-draft-repo-fix`

## 버전 이력

| 버전 | 날짜 | 변경 |
|------|------|------|
| 0.1 | 2026-12-06 | 첫 분석 (100%) |
