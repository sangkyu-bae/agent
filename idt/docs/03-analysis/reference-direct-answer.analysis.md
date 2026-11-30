# reference-direct-answer Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.2 ↔ 구현) + Success Criteria
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Design Doc**: [reference-direct-answer.design.md](../02-design/features/reference-direct-answer.design.md)
> **Plan Doc**: [reference-direct-answer.plan.md](../01-plan/features/reference-direct-answer.plan.md)

### Pipeline References (for verification)

| Phase | Document | Verification Target |
|-------|----------|---------------------|
| Plan | reference-direct-answer.plan.md | FR-01~11, SC-1~8 |
| Design | reference-direct-answer.design.md v0.2 | §2 구조, §4.2 내부 계약, §6 오류 처리, §8 T1~T17 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 범용 라우팅 그래프와 "근거 다 받은 작성" 역할의 불일치 — 매 런 supervisor가 "도구 불필요"만 판단하고 답은 폴백 경로가 씀 (재무 29/30 워커 0회, 11-30 요청문 echo 사고) |
| **WHO** | P2 — 시장 분석 모듈 운영자(에이전트 소유자) |
| **RISK** | 근거 판정 재작성·문장 제거가 판단 JSON 을 깨뜨림 / 판정 호출 추가로 절감 폭 축소 |
| **SUCCESS** | 실행 경로 1종, 섹션 EMPTY 0, 런당 토큰 30% 이상 감소, 채팅·빌더 회귀 0 |
| **SCOPE** | 코어 opt-in 직답 → 시장 분석 배선 → 관측(purpose) → 섹션 도구 정리 → 평일 회차 실측 |

---

## Strategic Alignment Check

### Core Problem

해결됨. 시장 분석 역할 실행이 supervisor 를 거치지 않고 `prompt_guard → direct_answer → pii_masking` 한 경로로 돈다(E1·E2 실런). 요청문이 답으로 반환되던 경로(워커 0회 + answer 빈 FINISH)는 직답 실행에서 구조적으로 사라졌다 — 직답 노드는 항상 AIMessage 1건을 반환한다.

### Success Criteria Status

| SC | 기준 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 직답 경로 1종(supervisor·워커 step 0) | ✅ | E1·E2 `ai_run_step` = prompt_guard → direct_answer → pii_masking |
| SC-2 | 회차 섹션 EMPTY 0건 | ✅ | 회차 270(수동·장마감·3종목) 섹션 18/18 done |
| SC-3 | 섹션 런 토큰 30%↓ | ❌ | 회차 270 vs 214: 섹션 6역할 합 258k → 206k(−20%), 역할별 중앙값 −12%~−27%. 판정 호출 토큰 포함 |
| SC-4 | 근거 판정 실제 실행 | ✅ | E1·E2 `ai_llm_call` 에 hallucination_check 1건씩 |
| SC-5 | 판단 파싱 실패율 전후 같거나 낮음 | ✅ | 회차 270 매수 판단 3/3 정상(JUDGE_FAILED 0), 214 와 같음 |
| SC-6 | False 경로 회귀 0 | ✅ | 전체 스위트 — §5 참조 |
| SC-7 | 플래그 호출자 1곳·HTTP·WS 미노출 | ✅ | `tests/contracts/test_direct_answer_callers.py`, `tests/api/test_run_agent_direct_answer_http.py`, E3(HTTP `direct_answer: true` → supervisor 경로) |
| SC-8 | 답변 호출이 supervisor 로 기록 안 됨 | ✅ | E1·E2 purpose = final_answer / hallucination_check |

**7/8 충족, SC-3 미달(−20% vs −30%).** 원인과 결정은 §2.9.

### Decision Record Verification

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 호출자 opt-in 플래그 | Plan | ✅ | 기본 False, HTTP 드롭, 계약 테스트 |
| 역할 11개 전부 직답 | Plan | ✅ | 어댑터 1곳에서 일괄 적용 |
| 근거 판정 유지 | Plan → Design v0.2 수정 | ✅ | 판정 1회·재작성 없음(재작성 시 +59% 실측 후 사용자 결정) |
| C안 compile 조기 분기 | Design | ⚠️ | 분기 위치가 도구 권한 필터 뒤 — G1 |
| 코드 펜스 보호 | Design | ✅ | E2 실런에서 펜스 안 지적 미제거 확인 |
| 기존 매핑 도구 유지 | Design | ✅ | ROLE_TOOLS 만 변경, bootstrap 멱등 |

---

## 1. Analysis Overview

- 정적 분석: gap-detector 에이전트(구조·기능·계약) + 직접 확인(G1 코드 대조)
- 실행 검증: 단위·계약 테스트, 백엔드 전체 스위트, 인프로세스 실런 E1~E3(실 DB·LLM)
- 범위 밖: 평일 회차 실측(module-4)

---

## 2. Gap Analysis (Design vs Implementation)

### 2.1 Internal Contract (`direct_answer`)

| 항목 | 상태 |
|------|:----:|
| `RunAgentRequest.direct_answer: bool = False` | ✅ |
| `RunAgentHttpRequest` 본문 드롭·OpenAPI 미노출 | ✅ |
| WS 구독 경로 미설정 | ✅ |
| 호출자 = `infrastructure/market_analysis/adapters/agent_runner.py` 1곳 | ✅ |
| `_prepare_graph` → `compile(direct_answer=True)` (False 면 미전달) | ✅ |
| depth>0 무시 | ✅ |

### 2.2 Component Structure

Design §11.1·§9.4 구성요소 8개 모두 존재. T1~T17 테스트 함수 17개 모두 존재. v0.2 추가 파일(`purpose_scope.py`, `grounded_generation.py`, `usage_callback.py` 수정과 테스트 4개)은 Design §11.1 목록에 빠져 있음(G8).

### 2.3 Gap List

| ID | 심각도 | 위치 | 내용 | 신뢰도 |
|----|:------:|------|------|:------:|
| G1 | Important | `workflow_compiler.py:734-749, 791-797` | 도구 권한 필터가 직답 분기보다 먼저 돈다. 실행자에게 권한 없는 도구가 있으면 직답 프롬프트에 "권한 없어 뺀 도구" 안내가 붙고 `excluded_tools` 가 응답에 실린다. 직답은 도구를 만들지 않는데도. 기존 매핑 에이전트는 섹션 도구를 그대로 갖고 있어 실제로 발생 가능 | 85% (직접 확인) |
| G2 | Minor | FR-11 | 직답 그래프에 에이전트 `token_limit` 검사 지점이 없다(호출 1~2회라 실질 영향 작음) | 80% |
| G3 | Minor | `run_agent_use_case.py:253-258` | `_collect_node_names` 에 `direct_answer` 가 없어 스트림 NODE 이벤트가 나가지 않는다(ai_run_step 기록은 정상, 어댑터는 이벤트를 쓰지 않음) | 85% |
| G4 | Minor | `grounding_edit.py` | 펜스 보호가 공용 정책 — 채팅·초안 경로도 펜스가 있으면 결과가 달라진다(의도된 일반 규칙이나 Plan 영향 분석에 없음) | 90% |
| G5 | Minor | `grounded_generation.py` | 모든 판정 호출이 hallucination_check 로 기록돼 기존 경로 purpose 분포도 바뀐다(의도, Plan 영향 분석에 없음) | 90% |
| G6 | Minor | `purpose_scope.py` | 한 런 안 판정 병렬 실행 시 복원 순서 경합 가능. 현재 한 런 안 판정은 직렬이라 실발생 경로 없음 | 50% |
| G7 | Minor | Plan FR-05 | v0.1 문구(재작성 루프) 그대로 — v0.2 결정(판정 1회) 미반영 | 95% |
| G8 | Minor | Design §11.1·§9.4 | v0.2 추가 파일 목록 누락 | 90% |
| G9 | Minor | T12 | 노드 집합만 비교, 프롬프트 바이트 동일은 구조로만 보장 | 80% |
| G10 | Minor | 계약 테스트 | `direct_answer=` 키워드만 탐지 — `model_copy(update=)`·`**kwargs` 우회 미탐지(기존 reference_context 계약과 같은 수준) | 70% |

### 2.4 Undocumented Additions

`_generate_final_answer(max_retries=)` 인자, `GroundedGenerator.corpus_max_chars`, `UsageCallback.current_purpose`, `direct_question()`(판정 질문에서 참고 자료 분리), `_TAIL_INSTRUCTION`, 토큰 추정 `len // 4`(final_answer 와 같은 방식), `test_final_answer_purpose`.

### 2.7 Runtime Verification Results

| # | 시나리오 | 결과 |
|---|---------|:----:|
| E1 | 재무 에이전트 직답(리포트 48 DART 근거) | ✅ steps 3종, 11.1k(생성 5.9k + 판정 5.2k), '## 재무'로 시작 |
| E2 | 매수 판단 직답 | ✅ parse_mode=json, decision=skip, 15.1k |
| E3 | HTTP run + `direct_answer: true` | ✅ 200, supervisor 경로(플래그 무시) |

### 2.8 Match Rate Summary

| 축 | 점수 |
|----|:----:|
| Structural | 100% |
| Functional | 93% (감점 사유 FR-11 부분 충족 G2 — 남아 있음) |
| Contract | 97% |
| **Overall (static 공식 0.2/0.4/0.4)** | **96.0%** |

실런 E1~E3 은 Design §8.4 시나리오 3/3 통과(가중 공식 밖 참고치).

---

### 2.9 회차 실측 (2026-11-30, 회차 270 vs 214)

기준선 214: 수동·장중·3종목, 11-30 03:13 UTC — final_answer 보정 직후 supervisor 경로. 비교 270: 수동·장마감·3종목, 이 브랜치 코드.

| 항목 | 214 (기준) | 270 (직답) | 변화 |
|------|-----------|-----------|------|
| 실행 경로 | supervisor(+final_answer) 혼재 3종 | direct_answer 1종 27/27 | 고정 |
| 섹션 6역할 토큰 합 | 258,367 | 206,123 | −20% |
| 매수 판단 중앙값 | 13,841 (supervisor 1회가 JSON 작성) | 19,308 | +40% |
| 투자 시나리오 중앙값 | 13,106 | 17,784 | +36% |
| 회차 총 토큰 | 374,595 | 358,803 | −4% |
| 회차 비용 | $1.12 (LLM) | $1.61 (LLM) | **+43%** |

270 호출 목적별: 답변 생성(Claude) 27회·196k·$0.75, **근거 판정(gpt-4o) 27회·162k·$0.86** — 판정이 회차 비용의 53%.

**해석**: supervisor 제거로 생성 비용은 −34%($1.12→$0.75)이나, 기존 경로에서 근거 0건이라 돌지 않던 근거 판정이 직답에서 처음 켜지며(Plan 사용자 결정 "유지") 판정 모델(gpt-4o) 비용이 그 이상 들었다. 판정이 실제로 문장을 지운 횟수는 DB에 남지 않는다(서버 로그 `grounding sentences stripped`).

**결정 (사용자, 2026-11-30)**: 기록만 남기고 이번 사이클은 그대로 마감. 후속 후보:
1. 직답 판정 끄기 — 예상 회차 $0.75(−34%), 섹션 토큰 약 −45%
2. 판단 역할(매수·매도)만 판정 — 돈이 걸린 출력만 검사
3. 판정 효용 측정 — 문장 제거 횟수를 ai_run_step 또는 로그 집계로 남긴 뒤 1·2 판단

## 5. Test Coverage

| 범위 | 결과 |
|------|------|
| 신규·수정 단위·계약 테스트 | 통과 (gap-detector 재실행 14파일 132개 통과) |
| 관련 묶음(agent_builder·hallucination·domain·contracts·market_analysis·llm·agent_run) | 6,967 passed |
| 백엔드 전체 (module-3 반영 후) | 14,579 passed / 61 failed — 실패 목록이 module-1·2 시점 실행과 동일(신규 0). 53건 master 상시 실패, 6건 worktree `samples/` 부재(blueprint), 2건 master 신규 상시 실패(pii `test_boundary_contract`, tool_selection `test_module_boundaries` — 이 변경이 건드리지 않은 파일) |

---

## 6. Clean Architecture Compliance

- 코어(agent_builder) → market_analysis import 0 — `test_market_analysis_isolation` 통과
- `purpose_scope`(application/agent_run) ← `grounded_generation`(application/hallucination): application 간 의존, 도메인·인프라 역참조 없음
- 함수 40줄·if 중첩 2단계 준수 (신규 함수 최대 `_compile_direct` 약 25줄)

---

## 8. Overall Score

**Match Rate 96.0%** (≥ 90%) — Critical 0, Important 0(G1 수정됨), Minor 5 남음(G2·G3·G6·G9·G10, 기록만). 점수는 gap-detector 산정값 그대로 두었다(G1 은 점수 감점 항목이 아니었다).

### 권장 조치

| 우선 | 조치 |
|------|------|
| G1 | 직답 분기에서 도구 권한 필터·제외 안내를 건너뛴다(`if tool_access is not None and not (direct_answer and depth == 0)`) + 테스트 |
| G7·G8 | Plan FR-05 문구·Design §11.1 파일 목록을 v0.2 에 맞춘다 |
| G4·G5 | Plan §6 영향 분석에 공용 동작 변경 2건을 적는다 |
| G3 | (선택) `_collect_node_names` 에 `direct_answer` 추가 |
| SC-2·3·5 | 머지 후 평일 회차 실측 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — gap-detector 정적 분석 + E1~E3 실런 + SC 판정 | 배상규 |
| 0.3 | 2026-11-30 | 회차 270 실측 — SC-2·5 충족, SC-3 미달(−20%), 비용 +43%(판정 gpt-4o). 사용자 결정: 기록만, 후속 후보 3건 | 배상규 |
| 0.2 | 2026-11-30 | 사용자 결정 "G1 + 문서 수정" 반영 — G1 수정(테스트 `test_direct_answer_skips_tool_permission_filter`), G4·G5·G7·G8 문서 반영. 남은 Minor: G2·G3·G6·G9·G10(기록만). 점수 재산정 없음(96.0% 유지) | 배상규 |
