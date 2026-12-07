# feedback-wiki-reinforce-match 분석 보고서 (Check)

> **분석 대상**: worktree `wt/feedback-wiki-reinforce-match` (브랜치 `fix/feedback-wiki-reinforce-match`, base `456900ae`, 미커밋)
> **Plan**: `docs/01-plan/features/feedback-wiki-reinforce-match.plan.md` v0.1
> **Design**: `docs/02-design/features/feedback-wiki-reinforce-match.design.md` v0.1 (C안)
> **작성일**: 2026-12-07
> **일치율**: **100%** (런타임 포함 공식)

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

## 전략 정합성

- **푼 문제가 맞는가**: 맞다. 수정 전 재현(지난 사이클 SC-5)은 같은 취지 3건 → draft 3건·강화 0회였다. 수정 후 같은 재현 3회 모두 draft 1건·근거 3개·강화 2회씩이다.
- **원인 확정 순서**: Plan 단계에서 디스틸러 원응답을 기록해 원인(출력 형식에 `match_id` 없음, 0/6)을 확정하고, 형식만 바꾼 진단(6/6)으로 수정 방향을 확인한 뒤 설계했다.
- **범위 밖 구현 없음**: 후보 본문 요약·제목 결정적 병합은 하지 않았다. 강화 로직은 그대로다.

### 성공 기준

| ID | 기준 | 결과 | 근거 |
|----|------|:---:|------|
| SC-1 | 시스템 프롬프트 출력 형식에 `match_id` | ✅ | `TestMatchIdContract::test_시스템_프롬프트_출력_형식에_match_id가_있다` (수정 전 Red) |
| SC-2 | 후보 밖 id → None + warning 1회 | ✅ | `test_후보_밖_match_id는_warning과_함께_버린다` (수정 전 Red), warning kwargs에 `match_id`·`candidates` |
| SC-3 | 후보 없는 호출은 `match_id=None` | ✅ | 기존 `test_candidates_없이_match_id_응답은_None` 통과 + `test_null_계열_match_id는_로그_없이_None` |
| SC-4 | 같은 재현 3회 반복, 매번 draft 1건·근거 3개 | ✅ | 실런 3회: draft `09ff9ca3`·`a5c56d47`·`be982c1f` 각각 `source_refs` 3개, confidence 0.95, `reinforced` 로그 6회(회차당 2) |
| SC-5 | 다른 주제 👎 1건은 별도 draft | ✅ | 3회차 에이전트에 "주택담보대출 LTV 한도" 👎 → 신규 draft `910f25ec`(refs 1), 기존 `be982c1f` refs 3 그대로 |
| SC-6 | 신규 실패 0 | ✅ | 전체 16,055 passed / 55 failed — 이전 사이클 상시 실패 55와 동일 목록(`comm` 차이 0) |

**성공률: 6/6**

### 결정 기록 확인

| 결정 | 출처 | 지켜졌는가 |
|------|------|:---:|
| 설계 전 진단 실런으로 원인 확정 | Plan | ✅ (0/6 → 6/6) |
| 수정은 형식 추가 + 버린 id 로그만 | Plan | ✅ |
| 성공 기준 3회 반복 + 다른 주제 1건 | Plan | ✅ |
| C안: `_parse_match_id` 인스턴스 메서드, null 계열 무로그, 프롬프트 계약 테스트 | Design | ✅ |

---

## 1. 분석 범위

| 구분 | 파일 |
|------|------|
| 수정 | `src/infrastructure/wiki/feedback_distiller.py` |
| 테스트 추가 | `tests/infrastructure/wiki/test_feedback_distiller.py` (`TestMatchIdContract` 3건) |

---

## 2. 설계 대비 구현

### 2.1 구조 (Design §4)

| 항목 | 설계 | 구현 | 일치 |
|------|------|------|:---:|
| 출력 형식 `match_id` + null 조건 한 줄 | §2.1 | 그대로 | ✅ |
| `_NO_MATCH = {"", "null", "none"}` | §2.1 | 그대로 | ✅ |
| `_parse_match_id(self, raw, candidates, request_id)` | §4 | 그대로 | ✅ |
| 후보 없음 → None, 로그 없음 | §6 | `if not candidates or raw is None: return None` | ✅ |
| 후보 밖 → None + warning(`match_id[:80]`, `candidates`, `request_id`) | §2.1 | 그대로 | ✅ |
| 비문자열 `str()` 처리 | §6 | `str(raw).strip()` | ✅ |
| `distill_feedback` 반환 형식 | 동일 | 동일 | ✅ |

### 2.2 기능 깊이

- 기존 디스틸러 테스트 15건이 그대로 통과(후보 매칭·환각 id 차단·후보 없음).
- 이 결함을 기존 테스트가 못 잡은 이유(가짜 LLM이 프롬프트와 무관하게 `match_id`를 돌려줌)를 테스트 클래스 docstring에 남겼다.

### 2.3 계약

외부 API 변경 없음. `FeedbackWikiDraft` 형식 동일.

### 2.4 런타임 검증

| 종류 | 결과 |
|------|------|
| 디스틸러 테스트 | 17 passed (신규 3 중 2건 수정 전 Red) |
| 관련 회귀(wiki·eval·DI) | 235 passed |
| 전체 회귀 | 16,055 passed / 55 failed (상시 목록 동일) |
| 진단 실런(Plan) | 현재 0/6 → 형식 추가 6/6 |
| 로컬 실런(SC-4·SC-5) | 통과 |

실런 요약:

```
round 1 (8cf9549d): 👎 943·945·947 → draft 09ff9ca3 refs 3 conf 0.95
round 2 (d6e13858): 👎 949·951·953 → draft a5c56d47 refs 3 conf 0.95
round 3 (523263f3): 👎 955·957·959 → draft be982c1f refs 3 conf 0.95
                    + 다른 주제 👎 961 → draft 910f25ec refs 1 (병합 안 됨)
로그: draft created 4, draft reinforced 6, match_id dropped 0
```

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

- ruff: 변경 파일의 유일한 지적은 1행 docstring E501로 master와 같은 기존 항목이다.
- 변경은 infrastructure 한 파일. application·domain 무변경.

---

## 4. 차이 목록

| ID | 심각도 | 내용 | 조치 |
|----|--------|------|------|
| G-1 | Info (환경) | 1차 실런이 DNS 실패(`getaddrinfo failed`)로 전부 500, 1차 전체 회귀는 2시간 출력 0바이트로 시간 제한 중단 — 같은 시간대 네트워크 끊김. 재실행으로 통과 | 없음(코드 무관) |
| G-2 | Info (이월) | 이미 나뉘어 저장된 기존 draft(지난 사이클 3건 등)는 합쳐지지 않는다 | 범위 밖(Plan 제외) |

Critical·Important·Minor 없음.

---

## 5. 실런 데이터

- `[L3]` 에이전트 6개(1차 실패 회차 3 + 성공 회차 3) soft delete 완료.
- 이번 draft 4건(`09ff9ca3`, `a5c56d47`, `be982c1f`, `910f25ec`)이 로컬 DB·Qdrant에 남아 있다. 앞 사이클 잔여(draft 4건, 위키 문서 2건)와 함께 정리 여부는 사용자 결정.

---

## 6. 다음 단계

- `/pdca report feedback-wiki-reinforce-match`

## 버전 이력

| 버전 | 날짜 | 변경 |
|------|------|------|
| 0.1 | 2026-12-07 | 첫 분석 (100%) |
