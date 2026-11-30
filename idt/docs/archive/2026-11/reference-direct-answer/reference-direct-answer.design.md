# reference-direct-answer Design Document

> **Summary**: 내부 호출자 opt-in 플래그(`direct_answer`)가 켜진 depth 0 실행은 `compile()` 초입에서 노드 1개 그래프(`direct_answer → END`)를 돌려준다. 워커·MCP·supervisor를 만들지 않고, 근거 판정은 기존 `_generate_final_answer`를 참고 자료 기준으로 탄다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Version**: 미지정
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Planning Doc**: [reference-direct-answer.plan.md](../../01-plan/features/reference-direct-answer.plan.md)

### Pipeline References

| Phase | Document | Status |
|-------|----------|--------|
| Phase 1 | Schema Definition | N/A (DB 변경 없음) |
| Phase 2 | Coding Conventions | `idt/CLAUDE.md`, `idt/docs/rules/` |
| Phase 4 | API Spec | N/A (외부 API 변경 없음 — 내부 필드는 HTTP 미노출) |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 범용 라우팅 그래프와 "근거 다 받은 작성" 역할의 불일치 — 매 런 supervisor가 "도구 불필요"만 판단하고 답은 폴백 경로가 씀 (재무 29/30 워커 0회, 11-30 요청문 echo 사고) |
| **WHO** | P2 — 시장 분석 모듈 운영자(에이전트 소유자). 리포트 품질과 회차 비용을 본다 |
| **RISK** | 근거 판정의 재작성·문장 제거가 판단 역할의 JSON 출력을 깨뜨림 / 판정 호출 추가로 비용 절감 폭 축소 |
| **SUCCESS** | 시장 분석 실행 경로 1종(supervisor·워커 step 0), 섹션 EMPTY(echo) 0건, 런당 토큰 30% 이상 감소, 채팅·빌더 실행 회귀 0 |
| **SCOPE** | 코어 opt-in 직답 경로 → 시장 분석 어댑터 배선 → 관측(purpose) 수정 → 섹션 도구 정리 → 평일 회차 전후 실측 |

---

## 1. Overview

### 1.1 Design Goals

- 플래그 켜진 실행: `prompt_guard → direct_answer → pii_masking` 1종 경로 (SC-1)
- 플래그 꺼진 실행: 그래프 구성·프롬프트 바이트 동일 (SC-6)
- 근거 판정이 참고 자료를 근거로 실제 실행 (SC-4)
- 판단 역할 JSON 이 문장 제거로 깨지지 않음 (SC-5)
- 외부 요청으로 플래그를 켤 수 없음 (SC-7)

### 1.2 Design Principles

- **호출자 opt-in 게이팅**: 기본 False + HTTP 본문 제거 + AST 계약 테스트 (`reference_context` 선례와 같은 3종)
- **additive**: 기존 메서드 시그니처는 keyword-only optional 인자 추가만. 미전달 시 기존 호출 형태 그대로
- **재사용**: 답변 생성·근거 판정은 `_generate_final_answer`를 그대로 쓴다. 새 판정 경로를 만들지 않는다
- **코어 일반화**: 시장 분석 이름·import 가 코어에 들어가지 않는다 (`test_market_analysis_isolation` 유지)

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 진입점만 교체 | B: 별도 UseCase·컴파일러 | **C: compile 조기 분기** |
|----------|:-:|:-:|:-:|
| 새 파일 | 0 | 3+ | 1 |
| 수정 파일 | 3 | 5+ (리팩토링 동반) | 6 |
| 워커·MCP 생성 | 매번 함(낭비) | 안 함 | 안 함 |
| 기존 경로 회귀 위험 | 중(3300줄 compile 내부 분기) | 중(prompt guard·PII·기록 재배선) | 낮음(초입 return, 아래는 불변) |
| 유지보수 | 낮음 | 높음 | 중상 |
| **선택** | | | **✅ (사용자 결정 2026-11-30)** |

**Rationale**: C는 `compile()`의 LLM 생성·PII 가드·prefix 조립(메모리·날짜·위키 목차)까지 공유하고 그 뒤 워커 조립(800~1450행)을 통째로 건너뛴다. prompt guard·PII 마스킹 step·ai_run 기록은 `RunAgentUseCase`에 있어 그대로 탄다.

### 2.1 Component Diagram

```
PlatformAgentRunner (market_analysis adapter)
   │ RunAgentRequest(reference_context=…, direct_answer=True)
   ▼
RunAgentUseCase.execute
   ├ prompt_guard step (기존)
   ├ _prepare_graph ── attach_reference_context (기존)
   │                └─ compiler.compile(..., direct_answer=True)
   │                      ├ LLM 생성 · PII guard · prefix 조립 (기존 코드 공유)
   │                      └ depth==0 and direct_answer
   │                           → _compile_direct(llm, prompt, step_wrapper)
   │                                START → direct_answer → END
   ├ graph.ainvoke
   └ pii_masking step (기존)
```

### 2.1.1 v0.2 변경 (module-3 실측)

- 근거 판정: 직답은 `max_retries=0` — 생성 1회 → 판정 1회 → 근거 없는 문장 제거(코드 펜스 보호). 채팅 final_answer 는 기존 설정값 그대로.
- 관측: `GroundedGenerator._judge_safely` 가 `purpose_scope(HALLUCINATION_CHECK)` 로 판정 호출을 감싸고 끝나면 이전 purpose 로 되돌린다.
- 실측(E1~E3, 2026-11-30): 재무 11.1k(생성 5.9k + 판정 5.2k), 매수 판단 15.1k·JSON 파싱 json·펜스 안 지적 3건은 제거 안 됨, HTTP `direct_answer: true` 는 무시되고 supervisor 경로.

### 2.2 Data Flow

```
query + [참고 자료]  (user 메시지 1건, attach_reference_context)
   → direct_answer_node
       system = effective_supervisor_prompt (= prefix + 에이전트 지침)
       messages = [system, *conversation(user tail 보장)]
       sources = 대화 텍스트(참고 자료 포함) → 에이전트 지침   ← 참고 자료 우선
       _generate_final_answer(llm, messages, sources, question)
           └ GroundedGenerator: 생성 → 판정 → 재작성(≤max) → 문장 제거(펜스 밖만)
   → {"messages": [AIMessage], "last_worker_id": "direct_answer", "token_usage": …}
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `direct_answer_node` | `_generate_final_answer`(컴파일러 메서드), `message_text`, `ensure_user_tail`, `latest_user_question` | 답변 생성·근거 판정 재사용 |
| `direct_answer_node` | `_set_purpose_if_context` (`supervisor_nodes`) | `RunPurpose.FINAL_ANSWER` 기록 |
| `GroundingEditPolicy.strip_sentences` | 코드 펜스 경계 계산(신규 private) | JSON·코드 블록 보호 |

---

## 3. Data Model

### 3.1 변경 엔티티·VO

```python
# application/agent_builder/schemas.py — RunAgentRequest (additive)
direct_answer: bool = False
"""내부 호출자 전용. True 면 depth 0 그래프를 direct_answer 노드 1개로 컴파일한다.
HTTP 스키마에 노출하지 않는다 — 넘기는 곳은 시장 분석 어댑터뿐
(tests/contracts/test_direct_answer_callers)."""

# RunAgentHttpRequest — reference_context 와 같은 방식으로 제거
direct_answer: SkipJsonSchema[bool] = False
_drop_internal_fields: {"reference_context", "direct_answer"} 둘 다 버림

# domain/agent_run/value_objects.py — RunPurpose (additive)
FINAL_ANSWER = "final_answer"
```

### 3.3 Database Schema

변경 없음. `ai_llm_call.purpose`는 `VARCHAR(50)`(V021)이라 새 값 `final_answer`를 마이그레이션 없이 저장한다. V021 컬럼 COMMENT 갱신은 하지 않는다(ALTER 회피, Plan Out of Scope).

---

## 4. API Specification

외부 API 변경 없음.

| 경로 | 변경 |
|------|------|
| `POST /api/v1/agents/{id}/run` | 없음 — `direct_answer`를 보내도 버린다, OpenAPI 미노출 |
| WS `/ws/agent/{room}` | 없음 — 구독 메시지에서 `RunAgentRequest`를 만들 때 이 필드를 넘기지 않는다 |

### 4.2 내부 계약 (코어)

```python
# WorkflowCompiler.compile — keyword-only 추가
async def compile(..., direct_answer: bool = False): ...
# depth > 0 이면 무시(서브에이전트 재귀에는 넘기지 않는다)

# RunAgentUseCase._prepare_graph — request 에서 읽어 compile 에 전달
**({"direct_answer": True} if getattr(request, "direct_answer", False) else {})
# False 면 인자를 넘기지 않는다 — 기존 compile 호출 형태 보존 (pii_scope·supplemental_grant 선례)
```

---

## 5. UI/UX Design

해당 없음.

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 직답 LLM 호출 예외 | 기존과 같이 `RunAgentUseCase`가 런 실패로 기록 → 어댑터가 `AgentRunOutcome(failed=True)` (섹션 FAILED) |
| 근거 판정기 실패 | fail-open(D-06) — 원문 사용 (기존 동작) |
| 문장 제거 후 빈 답 | 원문 유지(D-07, target="answer") (기존 동작) |
| 판단 JSON 파싱 실패 | 기존 `parse_model` → 보조 재구조화(DD8) → failed (변경 없음) |
| 참고 자료가 판정 코퍼스 상한(24,000자) 초과 | 참고 자료를 앞에 두어 근거 우선 보존, `direct_answer grounding corpus truncated` info 로그(sources_chars·limit) |
| `direct_answer=True` + depth>0 | 무시(서브에이전트는 기존 그래프) |
| `direct_answer=True` 인데 참고 자료 없음 | 그대로 직답(지침 + 질문). 시장 분석은 항상 참고 자료를 넘기므로 정상 경로 아님 — 경고 로그 1회 |

---

## 7. Security Considerations

- [x] 플래그는 내부 전용 — HTTP 본문 드롭 + OpenAPI 미노출 + AST 계약(호출자 1곳) + 라우트 미사용 검사
- [x] prompt guard(query 검사)·PII 마스킹 step 은 `RunAgentUseCase` 소관이라 그대로 적용
- [x] 직답은 도구를 만들지 않으므로 도구 권한(tool_access) 판정 대상이 줄 뿐 우회는 없다
- [x] `reference_context`가 prompt guard 를 거치지 않는 기존 설계(C1)는 그대로 — 입력 통로가 늘지 않는다

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| L0 단위 | `GroundingEditPolicy` 펜스 보호, `RunPurpose` | pytest | Do |
| L0 단위 | `direct_answer_node` 프롬프트·근거·purpose·반환 | pytest (fake LLM·fake grounded) | Do |
| L0 단위 | `compile(direct_answer=True)` 노드 구성·워커 미생성, False 바이트 동일 | pytest | Do |
| 계약 | 호출자 1곳·HTTP 드롭·라우트 미사용 | pytest(AST) | Do |
| L1 인프로세스 | 시장 분석 역할 에이전트 실런 1건(TestClient·실 DB·LLM) | 스크립트 | Do 끝 |
| 실측 | 평일 회차 전후 비교 | DB 집계 스크립트 | Check |

### 8.2 단위 테스트 시나리오

| # | 대상 | 시나리오 | 기대 |
|---|------|---------|------|
| T1 | strip_sentences | span 이 ```json 펜스 안에만 있음 | 원문 그대로 |
| T2 | strip_sentences | span 이 펜스 밖 문장 + 펜스 안 각각 | 펜스 밖 문장만 제거, 펜스 블록 바이트 동일 |
| T3 | strip_sentences | 펜스 없음 | 기존 결과와 동일(회귀) |
| T4 | strip_sentences | 닫히지 않은 펜스 | 여는 펜스 이후 끝까지 보호 |
| T5 | direct_answer_node | system 메시지 = 에이전트 프롬프트, `(수집된 결과 없음)`·"종합하여" 문구 없음 | 통과 |
| T6 | direct_answer_node | sources 가 참고 자료 텍스트로 시작하고 지침을 포함 | 통과 |
| T7 | direct_answer_node | 반환 dict: messages 1건, last_worker_id="direct_answer" | 통과 |
| T8 | direct_answer_node | purpose 가 FINAL_ANSWER 로 설정됨 | 통과 |
| T9 | final_answer_node | purpose 가 FINAL_ANSWER 로 설정됨 (FR-09) | 통과 |
| T10 | compile | direct_answer=True, depth=0 → 노드 {direct_answer}, tool_factory 호출 0 | 통과 |
| T11 | compile | direct_answer=True, depth=1 → 기존 그래프 | 통과 |
| T12 | compile | 미전달/False → 기존 노드 집합 동일 | 통과 |
| T13 | RunAgentUseCase | request.direct_answer=True → compile 에 direct_answer=True, False → 인자 없음 | 통과 |
| T14 | RunAgentHttpRequest | 본문 `direct_answer: true` → False, OpenAPI 에 없음 | 통과 |
| T15 | 계약 | `direct_answer=` 키워드로 `RunAgentRequest` 만드는 곳 = 어댑터 1곳 | 통과 |
| T16 | PlatformAgentRunner | 만든 RunAgentRequest.direct_answer is True | 통과 |
| T17 | ROLE_TOOLS | 섹션 역할에 prefetch 중복 도구 없음, 판단·전략은 기존 | 통과 |

### 8.4 L1 실런 시나리오

| # | 시나리오 | 성공 기준 |
|---|---------|----------|
| E1 | 로컬 재무 에이전트를 인프로세스로 직답 실행(실제 prefetch 근거 1건) | `ai_run_step` = prompt_guard → direct_answer → pii_masking, 답이 '## 재무'로 시작, `ai_llm_call.purpose` 에 supervisor 없음 |
| E2 | 매수 판단 에이전트 직답 실행 | `parse_buy` 경로 json 또는 extracted |
| E3 | 같은 에이전트를 HTTP run 으로 호출(`direct_answer: true` 포함) | 기존 supervisor 경로(플래그 무시) |

### 8.5 Seed Data

로컬 `[시장 분석]` 역할 에이전트 11개(기존), 최근 회차의 `ma_report_evidence` 또는 prefetch 재실행 결과.

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `RunPurpose.FINAL_ANSWER` | Domain | `src/domain/agent_run/value_objects.py` |
| 펜스 보호 규칙 | Domain | `src/domain/hallucination/grounding_edit.py` |
| `RunAgentRequest.direct_answer` | Application | `src/application/agent_builder/schemas.py` |
| 플래그 전달 | Application | `src/application/agent_builder/run_agent_use_case.py` |
| 조기 분기·직답 그래프 | Application | `src/application/agent_builder/workflow_compiler.py` |
| 직답 노드 | Application | `src/application/agent_builder/direct_answer_node.py` (신규) |
| 판정 purpose 구간 | Application | `src/application/agent_run/purpose_scope.py` (신규 v0.2) |
| 플래그 켜기 | Infrastructure | `src/infrastructure/market_analysis/adapters/agent_runner.py` |
| 섹션 도구 정리 | Application | `src/application/market_analysis/default_prompts.py` |

---

## 10. Coding Convention Reference

### 10.4 This Feature's Conventions

| Item | Convention Applied |
|------|-------------------|
| 내부 전용 필드 | 기본값은 기존 동작, HTTP 서브클래스에서 `SkipJsonSchema` + before-validator 로 드롭 |
| 선택 인자 전달 | 기본값이면 인자 자체를 넘기지 않는다(`**({...} if ... else {})`) |
| 함수 길이 | 40줄 이하 — `_compile_direct`·노드 팩토리 분리 |
| 주석 | `# Design Ref: reference-direct-answer §N — 이유`, `# Plan SC: SC-N` |
| 로깅 | `LoggerInterface`, 예외는 `exception=` 포함 |
| 테스트 실행 | `uv run python -m pytest`, 상시 실패 목록 대조 |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/
├── domain/agent_run/value_objects.py            (수정: FINAL_ANSWER)
├── domain/hallucination/grounding_edit.py       (수정: 펜스 보호)
├── application/agent_builder/
│   ├── schemas.py                               (수정: direct_answer, HTTP 드롭)
│   ├── run_agent_use_case.py                    (수정: compile 전달)
│   ├── workflow_compiler.py                     (수정: compile 인자·조기 분기·_compile_direct·final_answer purpose)
│   └── direct_answer_node.py                    (신규: 노드 팩토리·sources 조립)
├── application/agent_run/purpose_scope.py       (신규 v0.2: 구간 purpose 설정·복원)
├── application/hallucination/grounded_generation.py (수정 v0.2: 판정 purpose, corpus_max_chars)
├── infrastructure/llm/usage_callback.py         (수정 v0.2: current_purpose)
├── application/market_analysis/default_prompts.py (수정: ROLE_TOOLS)
└── infrastructure/market_analysis/adapters/agent_runner.py (수정: direct_answer=True)

idt/tests/
├── domain/hallucination/test_grounding_edit_fence.py          (신규 T1~T4)
├── application/agent_run/test_purpose_scope.py                (신규 v0.2)
├── application/hallucination/test_grounded_generation.py      (추가 v0.2: 판정 purpose)
├── infrastructure/llm/test_usage_callback.py                  (추가 v0.2: current_purpose)
├── application/market_analysis/test_bootstrap_agents.py       (수정 v0.2: 새 ROLE_TOOLS)
├── application/agent_builder/test_direct_answer_node.py       (신규 T5~T8)
├── application/agent_builder/test_final_answer_node.py        (추가 T9)
├── application/agent_builder/test_workflow_compiler_direct.py (신규 T10~T12)
├── application/agent_builder/test_run_agent_direct_answer.py  (신규 T13)
├── api/test_run_agent_direct_answer_http.py                   (신규 T14)
├── contracts/test_direct_answer_callers.py                    (신규 T15)
├── infrastructure/market_analysis/test_agent_runner.py        (추가 T16)
└── application/market_analysis/test_default_prompts.py        (추가 T17)
```

### 11.2 Implementation Order

1. [ ] 도메인: `RunPurpose.FINAL_ANSWER`, 펜스 보호(T1~T4)
2. [ ] `direct_answer_node.py`(T5~T8) — 생성 함수는 주입받아 컴파일러와 분리 테스트
3. [ ] `compile(direct_answer=)` 조기 분기 + `_compile_direct` + final_answer purpose(T9~T12). 클로저 `_wrap_step`은 조기 분기에서도 쓸 수 있게 메서드(`_step_wrapper(tracker, callback, run_id)`)로 추출 — 동작 불변
4. [ ] `RunAgentRequest`·HTTP 드롭·UseCase 전달(T13·T14), 계약 테스트(T15)
5. [ ] 어댑터 플래그(T16), `ROLE_TOOLS` 정리(T17)
6. [ ] 백엔드 전체 회귀(상시 실패 목록 대조), 인프로세스 실런 E1~E3
7. [ ] (Check) 평일 회차 전후 실측 SC-2·3·5

**조기 분기 위치**: `effective_supervisor_prompt` 계산 직후(현 783행), `bind_auth_ctx`·미들웨어·카탈로그 조회보다 앞. 이 아래 코드는 건드리지 않는다.

**`ROLE_TOOLS` 정리안 (FR-10)**: prefetch 근거(`SECTION_EVIDENCE`)와 같은 데이터를 다시 가져오는 도구를 뺀다.

| 역할 | 현재 | 변경 |
|------|------|------|
| 기술적 분석 | get_price_history, compute_indicators | () — DAILY·INDICATORS prefetch |
| 수급 | get_investor_flow | () — INVESTOR prefetch |
| 재무 | get_financials, list_disclosures | () — DART_FINANCIALS·DISCLOSURES prefetch |
| 기업·산업 | find_corp, research | () — DART_CORP·RESEARCH prefetch |
| 뉴스·촉매 | tavily_search | () — NEWS prefetch |
| 시장·섹터 | get_index_history, get_rankings | () — SECTOR_INDEX·BOARD_INDEX prefetch, rankings 는 섹션이 쓰지 않음 |
| 전략·요약·매수·매도·복기 | 기존 | 변경 없음 (매수·매도의 get_quote 는 빌더 직접 시험용으로 유지) |

기존 매핑 에이전트는 바꾸지 않는다(사용자 결정). 직답에서는 도구를 만들지 않으므로 영향 없음.

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 도메인 규칙 | `module-1` | FINAL_ANSWER, 펜스 보호 (T1~T4) | 10 |
| 코어 직답 경로 | `module-2` | 노드·compile 분기·purpose·요청 필드·HTTP 드롭·계약 (T5~T15) | 30~40 |
| 시장 분석 배선 | `module-3` | 어댑터 플래그·ROLE_TOOLS (T16·T17) + 회귀 + 실런 E1~E3 | 15~20 |
| 실측 | `module-4` | 평일 회차 전후 집계 (SC-2·3·5) | 10 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 40~50 |
| Session 2 | Do | `--scope module-3` | 15~20 |
| Session 3 | Check | `module-4` + `/pdca analyze` | 20 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — C안(compile 조기 분기), 펜스 보호, 기존 매핑 도구 유지 (사용자 결정 3건) | 배상규 |
| 0.3 | 2026-11-30 | Check 반영 — G1: 직답이면 도구 권한 필터·제외 안내를 건너뜀(`compile` 의 `direct` 판정을 필터 앞으로), §11.1·§9.4 파일 목록 보완 | 배상규 |
| 0.2 | 2026-11-30 | module-3 실측 반영 — ① 직답은 근거 판정 1회·재작성 없음(`DIRECT_ANSWER_GROUNDING_RETRIES=0`, `_generate_final_answer(max_retries=)`): 재작성 루프가 E1 토큰을 14.5k→23.0k 로 늘림 → 0 적용 후 11.1k(-24%). ② 판정 호출 purpose 를 `hallucination_check` 로 기록(`purpose_scope` + `UsageCallback.current_purpose`). ③ bootstrap 테스트를 새 ROLE_TOOLS 에 맞춰 수정 (사용자 결정 2건) | 배상규 |
