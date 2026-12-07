# feedback-wiki-reinforce-match 계획 문서

> **요약**: 같은 취지의 👎가 기존 위키 draft를 강화하지 못하고 매번 새 draft로 나뉘는 문제를 고친다. 원인은 디스틸러 시스템 프롬프트 출력 형식에 `match_id`가 없는 것이다(진단 실런으로 확정).
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-06
> **상태**: Draft v0.1
> **출처**: `docs/archive/2026-12/feedback-wiki-draft-repo-fix/` 분석 §2.4 (SC-5 재현), 이월 항목

---

## Executive Summary

| 관점 | 내용 |
|------|------|
| **문제** | 강화(reinforce)를 켜도 같은 취지의 👎 3건이 같은 제목의 draft 3건으로 나뉜다. 디스틸러가 `match_id`를 한 번도 돌려주지 않아 기존 draft 강화 경로가 실행되지 않는다. |
| **해결** | 디스틸러 시스템 프롬프트의 출력 JSON 형식에 `match_id`를 넣는다. 후보에 없는 id를 버릴 때는 로그를 남긴다. |
| **기능·사용자 효과** | 같은 지식을 가리키는 👎가 하나의 draft에 근거(`source_refs`)로 쌓이고 신뢰도가 올라간다. 관리자 승인 큐에 같은 내용의 draft가 여러 건 쌓이지 않는다. |
| **핵심 가치** | S4 "반복 👎 → draft 승격 대기 → 관리자 검증"이 설계대로 동작한다. 여러 사용자가 같은 문제를 지적하면 하나의 강한 근거로 모인다. |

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

### 1.1 목적

reinforce가 켜져 있을 때 같은 주제의 👎가 기존 draft를 강화하게 한다.

### 1.2 배경과 진단 결과

- 지난 사이클(feedback-wiki-draft-repo-fix) SC-5 재현: reinforce on, 같은 취지 👎 3건 → draft 3건(제목 모두 "개인 신용대출 지점장 전결 한도"), 강화 0회.
- 원인 가설은 두 가지였다. ① 시스템 프롬프트(`src/infrastructure/wiki/feedback_distiller.py:16-30`)의 출력 JSON 형식에 `match_id`가 없음 ② `_parse_match_id`(`:157-164`)가 후보 밖 id를 무로그 폐기.
- **진단 실런(2026-12-06, 디스틸러 직접 호출, 같은 입력 2건 × 3회)**:
  - 현재 프롬프트: 6회 모두 원응답에 `match_id` 키 자체가 없음 → **가설 ① 확정**, ②는 원인 아님.
  - 출력 형식에만 `"match_id": "같은 주제 기존 초안 후보 id 또는 null"`을 추가: 6회 모두 기존 draft id(`6ea17da8…`)를 정확히 반환.
- 사용자 메시지 쪽에는 이미 "같은 주제면 match_id에 그 id를 넣으세요"(`:109-115`)가 있다. 시스템 프롬프트의 "다음 JSON만 출력" 지시가 이를 덮었다.
- 강화 경로(`FeedbackWikiService._reinforce`, `WikiArticle.add_support`, `WikiPolicy.reinforce_confidence`)는 이미 구현·테스트돼 있다. 이번에는 입력(match_id)만 살린다.

### 1.3 관련 문서

- `docs/archive/2026-12/feedback-wiki-draft-repo-fix/feedback-wiki-draft-repo-fix.analysis.md` §2.4
- 원설계: recurring-feedback-promotion (아카이브)
- 진단 스크립트: scratchpad `fwrm_diag.py`(현재 프롬프트)·`fwrm_diag_fix.py`(형식 추가)

---

## 2. 범위

### 2.1 포함

- [ ] 시스템 프롬프트 출력 JSON 형식에 `match_id` 추가(후보가 없거나 확실하지 않으면 null)
- [ ] `_parse_match_id`가 후보에 없는 id를 버릴 때 로그(warning) — 원응답 id와 후보 수 기록
- [ ] 단위 테스트: 프롬프트 형식에 `match_id` 포함, 후보 밖 id 폐기 시 로그, 기존 동작(후보 없음 → None) 유지
- [ ] 로컬 실런: 같은 재현 3회 반복 + 다른 주제 1건

### 2.2 제외

- 후보에 본문 요약 추가, 제목 일치 결정적 병합 (이번 진단으로 불필요 확인)
- reinforce·draft 플래그 기본값 변경
- 강화 로직(`_reinforce`·`add_support`·신뢰도 계산) 변경
- 기존에 나뉜 draft 정리(병합 마이그레이션)

---

## 3. 요구사항

### 3.1 기능 요구사항

| ID | 요구사항 | 우선순위 | 상태 |
|----|----------|----------|------|
| FR-01 | 시스템 프롬프트 출력 JSON 형식에 `match_id`가 있고, 후보가 없거나 확실하지 않으면 null이라고 명시한다 | High | Pending |
| FR-02 | 후보에 실재하는 id만 인정하는 기존 규칙은 유지한다 | High | Pending |
| FR-03 | 후보에 없는 `match_id`를 버릴 때 warning 로그를 남긴다(원응답 id, 후보 수, request_id) | Medium | Pending |
| FR-04 | 후보가 없는 호출(reinforce off·첫 draft)은 결과가 지금과 같다(`match_id=None`) | High | Pending |

### 3.2 비기능 요구사항

| 구분 | 기준 | 확인 방법 |
|------|------|-----------|
| 승인 게이트 | 강화도 DRAFT 대상만(기존 `_reinforce` 가드) — 자동 승인 없음 | 기존 테스트 |
| 비용 | 프롬프트 길이 +1줄, LLM 호출 수 변화 없음 | 코드 확인 |

---

## 4. 성공 기준

| ID | 기준 | 확인 방법 |
|----|------|-----------|
| SC-1 | 시스템 프롬프트 출력 형식에 `match_id`가 있다 | 단위 테스트(프롬프트 문자열 계약) |
| SC-2 | 후보 밖 id는 None이 되고 warning 로그가 1회 남는다 | 단위 테스트 |
| SC-3 | 후보 없는 호출은 `match_id=None`(기존 동작) | 단위 테스트 |
| SC-4 | 로컬 실런: 같은 취지 👎 3건을 새 에이전트로 **3회 반복**, 3회 모두 draft 1건·`source_refs` 3개 | 인프로세스 실런 + DB 조회 |
| SC-5 | 로컬 실런: 같은 에이전트에 다른 주제 👎 1건 → 기존 draft에 병합되지 않고 별도 draft | 실런 + DB 조회 |
| SC-6 | 기존 테스트 신규 실패 0 | 전체 회귀 |

### 4.1 완료 조건

- [ ] FR-01~04 구현, 테스트 먼저(TDD)
- [ ] SC-1~6 충족
- [ ] 변경 파일만 ruff

---

## 5. 위험과 대응

| 위험 | 영향 | 가능성 | 대응 |
|------|------|--------|------|
| 다른 주제를 같은 주제로 병합(오병합) | High | 중간 | 사용자 메시지의 "확실하지 않으면 null — 잘못된 병합보다 새 초안이 낫다" 유지, SC-5로 확인. 강화도 DRAFT에만 적용돼 관리자 검토를 거친다 |
| 후보가 없는데 모델이 임의 id를 냄 | Low | 낮음 | `_parse_match_id`가 후보 없으면 None(기존), 후보 밖이면 None+로그(FR-03) |
| LLM 응답이 매번 다름 | Medium | 중간 | SC-4를 3회 반복으로 판정 |
| 실런 비용·크레딧 | Low | 낮음 | 실런 전 OpenAI 잔액 확인(지난 사이클 429 교훈) |

---

## 6. 영향 분석

### 6.1 바뀌는 자원

| 자원 | 종류 | 변경 |
|------|------|------|
| `_SYSTEM_PROMPT` | 인프라(프롬프트) | 출력 JSON 형식에 `match_id` 추가 |
| `FeedbackWikiDistiller._parse_match_id` | 인프라 | 후보 밖 id 폐기 시 로그 (staticmethod → 로거 접근 필요) |

### 6.2 현재 사용처

| 자원 | 코드 경로 | 영향 |
|------|-----------|------|
| `distill_feedback` | `FeedbackWikiService._distill_and_save` | 반환 형식 동일(`FeedbackWikiDraft.match_id`) |
| `_SYSTEM_PROMPT` | 디스틸러 1곳 | 후보 없는 호출에도 형식 문구가 보이지만 파서가 후보 없으면 무시 |
| `_parse_match_id` | `_parse` 1곳 | 반환값 동일, 로그만 추가 |

---

## 7. 아키텍처 고려사항

- 변경은 infrastructure(`feedback_distiller.py`) 한 파일. application·domain 변경 없음.
- `_parse_match_id`가 `@staticmethod`라 로그를 남기려면 인스턴스 메서드로 바꾸거나 `_parse`에서 로그를 남긴다 — Design에서 정한다.

---

## 8. 규칙 전제

- TDD, 로깅 규칙
- worktree `wt/feedback-wiki-reinforce-match`, 메인 `uv.lock` 복사 후 `uv sync --extra dev --frozen`
- 실런 전 OpenAI 잔액 확인

---

## 9. 다음 단계

1. [ ] `/pdca design feedback-wiki-reinforce-match`
2. [ ] `/pdca do feedback-wiki-reinforce-match`

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-06 | 첫 작성. 진단 실런으로 원인 확정(현재 0/6 → 형식 추가 6/6). 결정: 형식에 match_id + 버린 id 로그, 성공 기준 3회 반복 + 다른 주제 1건 | 배상규 |
