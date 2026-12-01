# direct-answer-grounding-policy Planning Document

> **Summary**: 시장 분석 직답 실행의 근거 판정(gpt-4o)을 매수·매도 판단에만 남기고, 판정이 실제로 지운 문장 수를 실행 기록에 남긴다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Version**: 미지정
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | reference-direct-answer(#167) 이후 시장 분석 역할 실행이 전부 근거 판정(gpt-4o)을 탄다. 회차 270 실측에서 판정이 27회·$0.86으로 회차 비용의 53%였고, 회차 비용은 이전보다 43% 늘었다($1.12→$1.61). 판정이 실제로 문장을 몇 개 지웠는지는 기록되지 않아 효용을 판단할 수 없다. |
| **Solution** | 근거 판정을 실행 단위로 켜고 끌 수 있게 한다(직답 전용 내부 옵션). 시장 분석은 매수·매도 판단에만 판정을 켜고, 섹션·시나리오·요약·복기·시장 브리프는 끈다. 판정 결과(판정 여부, 지적 수, 지운 문장 수)는 `ai_run_step.output_summary`에 남긴다. |
| **Function/UX Effect** | 회차 LLM 비용이 판정 도입 전보다 낮아진다(예상 약 $0.85~0.95). 매수·매도 판단의 근거 검사는 유지된다. 운영자는 판정 효용을 실행 기록으로 확인할 수 있다. |
| **Core Value** | 검사를 "가장 비싼 곳"이 아니라 "결과가 돈으로 이어지는 곳"에만 쓴다. 다음 결정(더 끄거나 넓히기)을 실측으로 내린다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 처음 켜진 근거 판정(gpt-4o)이 회차 비용의 53%, 회차 비용 +43% — 효용은 측정되지 않음 |
| **WHO** | P2 — 시장 분석 모듈 운영자(회차 비용·판단 품질을 본다) |
| **RISK** | 섹션에서 판정을 끄면 근거 없는 수치가 섹션에 남아 매수 판단 입력으로 흘러간다 |
| **SUCCESS** | 판정 호출이 매수·매도 판단 실행에만 존재, 3종목 회차 LLM 비용 ≤ $0.95, 판정 결과가 실행 기록에 남음, 채팅·빌더 회귀 0 |
| **SCOPE** | 코어 실행 단위 판정 옵션 → 판정 결과 기록 → 시장 분석 역할별 적용 → 회차 실측 |

---

## 1. Overview

### 1.1 Purpose

직답 실행의 근거 판정을 역할별로 켜고 끄며, 판정 효용을 측정할 수 있게 한다.

### 1.2 Background

- reference-direct-answer 회차 실측(270 vs 214, 3종목, 장마감): 생성(Claude) 27회·$0.75, **판정(gpt-4o) 27회·162k 토큰·$0.86**. 기존 경로에서는 근거가 비어 판정이 한 번도 돌지 않았다(`no_sources`) — "유지"가 실제로는 "새로 켬"이었다.
- 판정 모델은 낮출 수 없다: 위키 실측에서 gpt-4o-mini 7/7 오판, gpt-4.1-mini 미검출 → `grounding_judge_model="gpt-4o"`.
- 판정 on/off 는 앱 전체 설정(`grounding_check_enabled`) 하나뿐이라 역할별로 끌 수 없다.
- 판정이 지운 문장 수는 서버 로그(`grounding sentences stripped`)에만 남는다.
- 사용자 결정(2026-11-30): 판단 역할만 판정 + 효용 기록, 대상은 매수·매도 판단, 역할 목록은 코드 기본값.

### 1.3 Related Documents

- `idt/docs/archive/2026-11/reference-direct-answer/` (Plan·Design·Analysis·Report — 회차 실측 §2.9)
- 위키: `backend/patterns/grounding-rewrite-loop.md`(판정 모델 벤치·비용), `backend/market-analysis/overview.md`, `conventions/measure-before-keep.md`, `conventions/additive-contract-extension.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] 코어: 직답 실행 단위 근거 판정 옵션(내부 전용, 기본은 현재 동작 = 판정 켬). `grounding_check_enabled`가 꺼져 있으면 옵션과 무관하게 꺼짐
- [ ] 코어: 직답 실행의 판정 결과(판정함/건너뜀 사유, 지적 수, 지운 문장 수)를 `direct_answer` step 의 `output_summary`에 기록
- [ ] 시장 분석: 역할별 판정 여부 코드 기본값 — 매수·매도 판단만 켬, 나머지(섹션 6·시나리오·요약·복기·시장 브리프) 끔
- [ ] 시장 분석: `AgentRunner` 포트로 판정 여부 전달(어댑터 → 코어 내부 옵션)
- [ ] 계약 테스트: 판정 옵션을 넘기는 곳은 시장 분석 어댑터 1곳, HTTP·WS 미노출
- [ ] 회차 실측(3종목 수동 회차)으로 비용·판정 호출 분포 확인

### 2.2 Out of Scope

- 판정 모델 교체(벤치 결과로 gpt-4o 유지)
- 채팅·빌더 final_answer 의 판정 정책 변경
- 역할별 판정 설정 화면·DB 컬럼(코드 기본값으로 결정)
- 판정 효용 대시보드(기록만 남기고 집계는 DB 조회로)
- G2(직답 token_limit), G3(직답 NODE 스트림 이벤트)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 직답 실행에 근거 판정 여부를 정하는 내부 전용 옵션을 둔다. 기본값은 판정 켬(현재 동작과 동일) | High | Pending |
| FR-02 | 옵션이 꺼지면 직답 노드는 생성 1회로 끝나고 판정 LLM 호출이 없다 | High | Pending |
| FR-03 | 앱 설정 `grounding_check_enabled=False`면 옵션과 무관하게 판정하지 않는다 | High | Pending |
| FR-04 | 옵션은 HTTP 본문·OpenAPI·WS 로 들어올 수 없고, 넘기는 곳은 시장 분석 어댑터 1곳(AST 계약) | High | Pending |
| FR-05 | 직답 step `output_summary`에 판정 결과를 남긴다: 판정함/건너뜀(사유: disabled·no_sources·off), high 지적 수, 지운 문장 수 | High | Pending |
| FR-06 | 시장 분석 역할별 판정 여부는 코드 기본값 — 매수·매도 판단 True, 나머지 False | High | Pending |
| FR-07 | `AgentRunner.run`에 판정 여부 인자를 추가한다(키워드, 기본값은 판정 끔 또는 역할 표에서 결정 — Design 확정). 호출 지점 5곳(pipeline·judgement·positions·journal·macro_brief) 모두 명시 | Medium | Pending |
| FR-08 | 판정 결과 기록은 판정을 끈 실행에도 "건너뜀(off)"으로 남는다 | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement |
|----------|----------|-------------|
| 비용 | 3종목 수동 회차 LLM 비용 ≤ $0.95 (회차 270 $1.61, 판정 전 214 $1.12) | `ai_llm_call` 회차 창 합계 |
| 회귀 | 채팅·빌더·HTTP 실행 동작 불변, 전체 스위트 신규 실패 0 | pytest 전체(상시 실패 목록 대조) |
| 관측 | 매수·매도 판단 실행 100%에 판정 결과 기록 | `ai_run_step.output_summary` |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 회차의 `hallucination_check` 호출이 매수·매도 판단 실행에만 있다(섹션·시나리오·요약·복기·브리프 0건)
- [ ] SC-2: 3종목 수동 회차 LLM 비용 ≤ $0.95
- [ ] SC-3: 매수·매도 판단 실행의 `direct_answer` step 에 판정 결과(지적 수·지운 문장 수)가 남는다
- [ ] SC-4: 매수 판단 파싱 실패 0(회차 270과 같음)
- [ ] SC-5: 판정 옵션 외부 차단 — 계약 테스트·HTTP 드롭 테스트 통과
- [ ] SC-6: 플래그 미사용 경로(채팅·빌더·웹훅) 회귀 0

### 4.2 Quality Criteria

- [ ] TDD(Red → Green → Refactor)
- [ ] 함수 40줄·if 중첩 2단계
- [ ] ruff 신규 오류 0

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 섹션 판정을 끄면 근거 없는 수치가 섹션 → 매수 판단 입력으로 흐름 | Medium | Medium | 매수 판단 판정의 근거(sources)는 매수 판단 참고 자료(섹션 본문 포함)라 섹션 오류를 직접 잡지 못한다. 섹션 지침의 "자료에 없으면 데이터 없음" 규칙 유지 + SC-3 기록으로 매수 판단 지적 빈도 관측. 필요 시 다음 사이클에서 섹션 표본 판정 검토 |
| 판정 결과 기록이 output_summary 길이 상한(1024자)과 기존 요약을 밀어냄 | Low | Low | 짧은 고정 형식(예: `grounding=judged high=1 stripped=1`)을 앞에 붙이고 기존 요약은 뒤로 |
| 포트 시그니처 변경이 테스트 fake·호출 지점 다수를 건드림 | Low | Medium | 키워드 인자 + 기본값, fake 일괄 보정 |
| 판정 효용 판단에 표본 부족 | Low | High | 이번 사이클은 기록까지. 효용 결론은 수 회차 누적 후 별도 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| `RunAgentRequest` | Schema | 내부 전용 판정 옵션 필드 추가(HTTP 드롭) |
| `WorkflowCompiler._compile_direct` / `direct_answer_node` | Graph | 판정 여부 반영, 판정 결과를 step 요약에 기록 |
| `GroundedGenerator.run` 결과(`GroundedResult`) | Application | 지운 문장 수 노출(기존 필드 재사용 여부 Design 확인) |
| `AgentRunner` 포트 / `PlatformAgentRunner` | Port/Adapter | 판정 여부 인자 |
| `market_analysis` 호출 지점 5곳 | Application | 역할별 판정 여부 전달 |
| `default_prompts` 또는 역할 정책 | Config | 역할별 판정 기본값 표 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `RunAgentRequest` | HTTP run·WS·잡·스케줄·웹훅 | None — 기본값, 미노출 |
| `compile(direct_answer=True)` | 시장 분석 어댑터만 | 판정 여부 분기 추가 |
| `_generate_final_answer` | 채팅 final_answer·직답 | 채팅 경로 불변(Design 에서 바이트 동일 확인) |
| `AgentRunner.run` | pipeline·judgement·positions·journal·macro_brief + 테스트 fake | 인자 추가 |

---

## 7. Architecture Considerations

### 7.2 Key Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 판정 대상 역할 | 매수·매도 / +시나리오 / +복기·브리프 | 매수·매도 | 사용자 결정 — 가상 계좌 주문으로 이어지는 출력 |
| 역할별 설정 위치 | 코드 기본값 / ma_setting 화면 | 코드 기본값 | 사용자 결정 — 범위 최소, DB 변경 없음 |
| 효용 기록 위치 | output_summary / 새 컬럼 / 로그만 | `ai_run_step.output_summary` | DB 변경 없이 실행 기록과 함께 조회 가능 |
| 코어 옵션 형태 | 직답 전용 필드 / 일반 판정 필드 | Design 에서 비교 | 일반화 원칙 — 시장 분석 이름이 코어에 들어가지 않게 |

---

## 8. Convention Prerequisites

- 내부 전용 필드 3종 테스트(호출자 AST·HTTP 드롭·라우트 미사용) — reference_context·direct_answer 선례
- `_INTERNAL_ONLY_FIELDS` 에 추가
- 테스트 실행: `uv run python -m pytest`(또는 메인 venv `python -m pytest`), 상시 실패 목록 대조(53건 + 2건)

---

## 9. Next Steps

1. [ ] `/pdca design direct-answer-grounding-policy` — 코어 옵션 형태, 포트 기본값, output_summary 형식
2. [ ] worktree 준비 → TDD 구현
3. [ ] 3종목 수동 회차 실측(SC-1·2·3·4)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — reference-direct-answer 회차 실측 이월 항목, 사용자 결정 3건(판단 역할만+효용 기록, 매수·매도, 코드 기본값) | 배상규 |
