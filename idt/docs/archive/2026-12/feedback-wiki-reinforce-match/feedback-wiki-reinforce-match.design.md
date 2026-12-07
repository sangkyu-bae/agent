# feedback-wiki-reinforce-match 설계 문서

> **요약**: 디스틸러 시스템 프롬프트 출력 형식에 `match_id`를 넣고(C안), `_parse_match_id`를 인스턴스 메서드로 바꿔 후보 밖 id를 버릴 때 그 자리에서 로그를 남긴다. 시스템 프롬프트 형식을 검사하는 계약 테스트를 둔다.
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-06
> **상태**: Draft v0.1
> **Plan**: `docs/01-plan/features/feedback-wiki-reinforce-match.plan.md` (v0.1)

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 같은 취지 👎가 기존 draft를 강화하지 않고 매번 새 draft가 된다 — 디스틸러 출력 형식에 `match_id`가 없어 모델이 내지 않음 |
| **WHO** | P3(관리자: 승인 큐에서 중복 draft 검토) · P1(현업 사용자: 👎+이유) |
| **RISK** | 형식에 `match_id`를 넣으면 다른 주제까지 병합(오병합)할 수 있음 → 다른 주제 👎는 별도 draft가 되는지 실런으로 확인 |
| **SUCCESS** | 같은 재현(같은 취지 👎 3건)을 3회 반복해 매번 draft 1건·근거 3개, 다른 주제 👎 1건은 별도 draft |
| **SCOPE** | 백엔드만: `feedback_distiller.py` 프롬프트 출력 형식 + 버린 id 로그, 테스트. 마이그레이션 0, 화면 0, 플래그 기본값 그대로 |

---

## 1. 개요

### 1.1 설계 목표

- 모델이 후보 중 같은 주제를 고르면 `match_id`로 돌려준다(진단: 형식 추가 시 6/6).
- 후보 밖 id가 나오면 운영 로그로 보인다.
- 시스템 프롬프트와 파서가 다시 어긋나면 테스트가 잡는다.

### 1.2 설계 원칙

- 변경은 `src/infrastructure/wiki/feedback_distiller.py` 한 파일.
- 강화 로직(`FeedbackWikiService._reinforce` 이하)은 건드리지 않는다.
- 사용자 메시지의 병합 지시("확실하지 않으면 null — 잘못된 병합보다 새 초안이 낫다")는 유지해 오병합을 억제한다.

---

## 2. 설계안

### 2.0 비교

| 기준 | A안 최소 | B안 클린 | **C안 실용 (선택)** |
|------|----------|----------|---------------------|
| 로그 위치 | `_parse`에서 결과로 추정 | 스키마 상수 순회 파서 | `_parse_match_id` 안 |
| "null" 문자열 | 로그 남음(소음) | 처리 | 매칭 없음으로 처리, 로그 없음 |
| 프롬프트·파서 어긋남 방지 | 계약 테스트 | 구조(공유 상수) | 계약 테스트 |
| 수정 범위 | 1파일 | 1~2파일 + 구조 | 1파일 |

**선택: C안** (2026-12-06 사용자 선택).

### 2.1 변경 내용

```python
_SYSTEM_PROMPT = (
    ...
    "- 있으면 다음 JSON만 출력 (설명 금지):\n"
    '{"worthy": true, "title": "간결한 제목", "content": "위키 본문(사실 중심)", '
    '"confidence": 0~100, "match_id": "같은 주제인 기존 초안 후보 id 또는 null"}\n'
    "- 기존 초안 후보가 주어지지 않았거나 같은 주제가 확실하지 않으면 match_id는 null"
)

_NO_MATCH = {"", "null", "none"}

def _parse_match_id(self, raw, candidates, request_id) -> str | None:
    if not candidates or raw is None:
        return None
    value = str(raw).strip()
    if value.lower() in _NO_MATCH:
        return None
    if value in {cid for cid, _ in candidates}:
        return value
    self._logger.warning(
        "feedback wiki distill match_id not in candidates — dropped",
        request_id=request_id, match_id=value[:80], candidates=len(candidates),
    )
    return None
```

`_parse`는 `self._parse_match_id(parsed.get("match_id"), candidates, request_id)`로 부른다.

### 2.2 데이터 흐름 (변경 없음)

👎+이유 → `FeedbackWikiService._distill_and_save` → (reinforce on이면 후보 동봉) `distill_feedback` → `FeedbackWikiDraft.match_id` → `_reinforce`(DRAFT 대상만) 또는 신규 draft.

---

## 3. 데이터 모델

변경 없음.

---

## 4. 인터페이스 변경

| 대상 | 변경 전 | 변경 후 |
|------|---------|---------|
| `_SYSTEM_PROMPT` 출력 형식 | `worthy·title·content·confidence` | + `match_id`(후보 id 또는 null), null 조건 한 줄 |
| `_parse_match_id` | `@staticmethod (raw, candidates)` | 인스턴스 메서드 `(raw, candidates, request_id)` |
| 후보 밖 id | 무로그 None | None + warning 1회 |
| `"null"`·`"none"`·빈 문자열 | 후보 밖 → None | 매칭 없음 → None (로그 없음) |
| `distill_feedback` 반환 | — | 동일 |

---

## 5. UI/UX

해당 없음.

---

## 6. 오류 처리

| 상황 | 처리 |
|------|------|
| 후보 없음 + 모델이 id 냄 | None, 로그 없음(후보 없는 호출은 판단 대상 아님) |
| 후보 있음 + null 계열 | None, 로그 없음 |
| 후보 있음 + 후보 밖 id | None + warning |
| match_id가 문자열이 아님(숫자 등) | `str()` 후 같은 규칙 |

---

## 7. 보안

변경 없음. 강화는 DRAFT만 대상(기존 가드), 관리자 승인 전에는 검색·목차에 나오지 않는다.

---

## 8. 테스트 계획

### 8.1 단위 테스트 (`tests/infrastructure/wiki/test_feedback_distiller.py`)

| ID | 내용 | 관련 |
|----|------|------|
| T-1 | 시스템 메시지(`ainvoke` 첫 메시지)에 `"match_id"` 필드가 출력 형식으로 들어 있다 — **프롬프트 계약** | SC-1, FR-01 |
| T-2 | 후보 밖 id → None + `logger.warning` 1회(match_id·후보 수 포함) | SC-2, FR-03 |
| T-3 | 후보 있음 + `"null"`·`"None"`·`""` → None, warning 없음 | FR-03 |
| T-4 | 기존 `test_후보에_없는_match_id는_None_강등`, `test_candidates_없이_match_id_응답은_None`, `test_match_id_파싱` 유지 | SC-3, FR-02·04 |

기존 테스트가 결함을 못 잡은 이유(가짜 LLM이 프롬프트와 무관하게 `match_id`를 돌려줌)를 T-1 docstring에 적는다.

### 8.2 회귀

`tests/infrastructure/wiki/`, `tests/application/wiki/`, `tests/application/eval/`, 이후 전체 회귀(상시 실패 55와 대조).

### 8.3 로컬 실런 (SC-4·SC-5)

지난 사이클 스크립트(`fwdr_live.py`)를 확장한다. 플래그 `WIKI_FEEDBACK_DRAFT_ENABLED`·`WIKI_FEEDBACK_REINFORCE_ENABLED` on, 실행 전 OpenAI 잔액 확인.

- **SC-4**: 새 `[L3]` 에이전트마다 같은 취지 질문 3개 + 같은 이유 👎(지난 사이클 입력 그대로) → `drain` 후 DB 조회. 이를 에이전트 3개로 3회 반복. 기대: 매 회 draft 1건, `source_refs` 3개, 로그 `reinforced=True` 2회.
- **SC-5**: 3회 중 마지막 에이전트에 다른 주제 질문 1개("주택담보대출 LTV 한도는?") + 다른 주제 이유 👎 → draft 2건(기존 1 + 신규 1), 기존 draft의 `source_refs`는 3개 그대로.

끝나면 `[L3]` 에이전트 soft delete, draft 정리 여부는 사용자에게 묻는다.

---

## 9. 레이어 배치

| 구성 | 레이어 | 위치 |
|------|--------|------|
| 프롬프트·파서 | infrastructure | `src/infrastructure/wiki/feedback_distiller.py` |

---

## 10. 코딩 규칙

- 설계 참조 주석 `# Design Ref: feedback-wiki-reinforce-match §2.1 — …`
- 변경 파일만 ruff, 한글 테스트 이름은 파일 기존 방식 따름.

---

## 11. 구현 가이드

### 11.1 파일

| 구분 | 파일 |
|------|------|
| 수정 | `src/infrastructure/wiki/feedback_distiller.py` |
| 테스트 수정 | `tests/infrastructure/wiki/test_feedback_distiller.py` (T-1~T-3 추가) |

예상 변경: 소스 약 20줄, 테스트 약 50줄.

### 11.2 구현 순서 (TDD)

1. T-1~T-3 작성 → 실패 확인 → 프롬프트·파서 수정 → 통과
2. 회귀
3. 로컬 실런(SC-4·SC-5)

### 11.3 세션 가이드

#### 모듈 지도

| 모듈 | 범위 | 테스트 | 의존 |
|------|------|--------|------|
| module-1 | 프롬프트 형식 + `_parse_match_id` 로그 | T-1~T-4 | 없음 |
| module-2 | 회귀 + 로컬 실런 | §8.2·8.3 | module-1 |

#### 권장 세션

- 세션 1: `/pdca do feedback-wiki-reinforce-match` (module-1·2 한 번에)

작업 위치: worktree `wt/feedback-wiki-reinforce-match`(메인 `uv.lock` 복사 후 `uv sync --extra dev --frozen`).

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-06 | 첫 작성. C안 선택 | 배상규 |
