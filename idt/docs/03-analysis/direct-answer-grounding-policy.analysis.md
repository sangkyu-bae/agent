# direct-answer-grounding-policy Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.1 ↔ 구현, 정적) + Success Criteria
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Design Doc**: [direct-answer-grounding-policy.design.md](../02-design/features/direct-answer-grounding-policy.design.md)
> **Plan Doc**: [direct-answer-grounding-policy.plan.md](../01-plan/features/direct-answer-grounding-policy.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 처음 켜진 근거 판정(gpt-4o)이 회차 비용의 53%, 회차 비용 +43% — 효용은 측정되지 않음 |
| **WHO** | P2 — 시장 분석 모듈 운영자 |
| **RISK** | 섹션에서 판정을 끄면 근거 없는 수치가 섹션에 남아 매수 판단 입력으로 흘러간다 |
| **SUCCESS** | 판정 호출이 매수·매도 판단 실행에만 존재, 3종목 회차 LLM 비용 ≤ $0.95, 판정 결과가 실행 기록에 남음, 채팅·빌더 회귀 0 |
| **SCOPE** | 코어 실행 단위 판정 옵션 → 판정 결과 기록 → 시장 분석 역할별 적용 → 회차 실측 |

---

## Strategic Alignment Check

코드 수준에서는 문제를 해결한다: 시장 분석 역할 중 매수·매도 판단만 `grounding=True`로 실행되고, 나머지 10개 역할은 판정 LLM 호출 없이 생성 1회로 끝난다(단위·계약 테스트). 비용 효과는 회차 실측 전이다.

### Success Criteria Status

| SC | 기준 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 호출이 매수·매도 실행에만 | ✅ | 회차 272: hallucination_check 3회 = 매수 판단 3건, 나머지 25건 `reason=off` |
| SC-2 | 3종목 회차 LLM 비용 ≤ $0.95 | ✅ | 회차 272 **$0.904** (271 $1.66 대비 −45%, 직답 이전 214 $1.12 대비 −19%) |
| SC-3 | 판정 결과가 step 요약에 | ✅ | 28/28 실행의 direct_answer step 요약이 `grounding=` 으로 시작 |
| SC-4 | 매수 판단 파싱 실패 0 | ✅ | 매수 판단 3/3 정상(skip 사유 기록), JUDGE_FAILED 0 |
| SC-5 | 판정 옵션 외부 차단 | ✅ | T11(HTTP 드롭·OpenAPI), T12(호출자 = 어댑터 1곳) |
| SC-6 | 플래그 미사용 경로 회귀 0 | ✅ | 전체 스위트 14,723 passed / 61 failed = 기준 목록과 동일(신규 0). 채팅 final_answer 의미 동일(§2.3) |

### 실측 기준선 (회차 271, 2026-11-30 08:06 UTC, master = #167 머지 코드)

| 항목 | 값 |
|------|----|
| 역할 실행 | 28건(섹션 18·시나리오 3·요약 3·매수 3·시장 브리프 1), 전부 판정 |
| 판정(gpt-4o) | 28회·166k 토큰·**$0.88** |
| 생성 | Claude 27회 $0.75 + 시장 브리프(gpt-5.1) $0.03 |
| 회차 LLM 비용 | **$1.66** |

이 브랜치 코드로 같은 회차를 돌리면 판정은 매수 판단 3회(+보유 종목 있으면 매도)만 남아 예상 $0.85~0.95.

---

### 회차 272 실측 (2026-12-01 00:05 UTC, 이 브랜치 코드, 장중·3종목)

| 항목 | 272 | 271(기준) |
|------|-----|-----------|
| 판정(gpt-4o) | 3회·26k 토큰·$0.13 | 28회·166k·$0.88 |
| 생성 | Claude 27회 $0.75 + 브리프 $0.02 | $0.75 + $0.03 |
| 회차 LLM 비용 | **$0.904** | $1.66 |
| 섹션 중앙값 토큰 | 5.4k~8.0k | 9.6k~12.6k |

**판정 효용 관찰**: 매수 판단 3건 모두 `grounding=judged high=1 stripped=0` — 판정이 근거 없는 주장을 1건씩 찾았지만 전부 ```json 판단 블록 안이라 문장 제거가 일어나지 않았다(코드 펜스 보호). 즉 지금 매수 판단에서 판정은 **비용만 들고 출력은 바꾸지 않는다**($0.13/회차). 후속 후보: 판단 JSON 의 근거 문장(reason·rationale)에 대한 지적을 기록·활용하거나, 판정도 끄는 결정은 표본을 더 쌓은 뒤.

## 2. Gap Analysis

### 2.1 Scores (gap-detector, 정적)

| 축 | 점수 |
|----|:----:|
| Structural | 100% — §9·§11.1 구성요소 전부, T1~T14 테스트 함수 전부 |
| Functional | 96% — FR-01~08 전부 구현, Minor 갭만 |
| Contract | 97% — 기본값·HTTP 드롭·호출자 1곳·필수 키워드·역할 표 전부 OK |
| **Overall (0.2/0.4/0.4)** | **97.2%** |

### 2.2 Specific Checks

- 기록 문구가 Design §2.2 표와 정확히 일치(off/disabled/no_sources/judge_failed/judged)
- `stripped` 는 `GroundedResult.stripped` 일 때만 high 수 — 로그 `removed_count` 와 같은 값
- grounding 줄이 요약 맨 앞, 1024자 이하
- `grounding_check_enabled` off ⇒ 옵션과 무관하게 판정 없음, 사유 우선순위 off > disabled
- 판정기 예외 ⇒ judge_failed

### 2.3 채팅 final_answer 전후 비교

인용 분기·무판정 분기·판정 분기(max_retries = `answer_grounding_max_retries`)·generate/태그/본문 교체 모두 동일. 차이는 #167 이 직답용으로 넣었던 `max_retries` 키워드가 사라지고 공용 `_run_grounded` 로 추출된 것뿐.

### 2.4 Gap List

| # | Severity | 위치 | 내용 | 신뢰도 |
|---|:--------:|------|------|:------:|
| G1 | Minor | `run_agent_use_case.py:1143-1147` | Design §4.2 는 "직답이고 판정 끔일 때만 전달", 코드는 판정 끔이면 전달. compile 이 직답 아닐 때 무시하므로 영향 없음 | 90% |
| G2 | Minor | `workflow_compiler.py` `_direct_grounding_skip` | `not sources` vs 판정기의 `.strip()` — 공백뿐인 근거는 judge_failed 로 기록됨(실제로는 지침이 항상 들어가 도달 불가) | 70% |
| G3 | Minor(문서) | `workflow_compiler.py` | Design 은 `_generate_final_answer` 를 그대로 둔다고 했으나 `_run_grounded` 로 추출·`max_retries` 제거(동작 동일) | 85% |
| G4 | Minor(관찰) | `workflow_compiler.py` 생략 경로 | 판정 생략 시 생성 호출에 INTERNAL_LLM_TAG 없음 — 기존 disabled 경로와 같고 시장 분석 러너는 스트림 소비자 없음 | 50% |
| G5 | Minor(테스트) | T8·T9 | 추적기 경유 끝까지(ai_run_step.output_summary) 테스트 없음 — SC-3 실측이 덮음 | 60% |

### 2.5 Undocumented Additions

`_grounding_outcome` 헬퍼, `_direct_grounding_skip`, `_run_grounded`(공용 추출), `_compile_direct(*, grounding)`, `GenerateAnswer` 반환 튜플, `_step_summary`·`_STEP_SUMMARY_MAX`(step_tracking 상수와 중복 — import 권장), 추가 테스트(펜스 안 미제거, skipped 카운트, HTTP 라우트 미사용).

---

## 8. Overall

**Static Match 97.2%** — Critical 0, Important 0, Minor 5(G1·G2 수정). **SC 6/6 충족**(회차 272).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 정적 Gap(gap-detector) + 전체 회귀 + 회차 271 기준선. SC-1~4 실측 대기 | 배상규 |
| 0.3 | 2026-12-01 | 회차 272 실측 — SC-1~4 충족, 회차 $0.904, 판정 효용 관찰(매수 3건 high=1·stripped=0) | 배상규 |
| 0.2 | 2026-12-01 | 사용자 결정 "Minor 정리 후 실측" — G1(직답일 때만 전달)·G2(`sources.strip()`) 수정 + 테스트 2, 요약 상한은 step_tracking 상수 import, G3 Design v0.2 기록. G4·G5 는 기록만(G5 는 SC-3 실측이 덮음). 관련 묶음 6,684 passed | 배상규 |
