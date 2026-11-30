# reference-direct-answer Planning Document

> **Summary**: 근거를 참고 자료로 모두 받은 내부 호출(시장 분석 역할 11개)은 supervisor 라우팅을 건너뛰고 에이전트 지침으로 바로 답을 쓰게 한다.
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
| **Problem** | 시장 분석 역할 에이전트는 근거를 prefetch로 다 받는데도 채팅용 supervisor 그래프로 실행된다. 최근 30런 기준 섹션·요약·매수 판단의 90~100%가 워커 0회 FINISH이고, 답은 범용 final_answer가 폴백 블록(`(수집된 결과 없음)…`)을 보고 쓴다. 11-30 수정 전에는 아무도 답을 쓰지 않아 요청문이 답으로 저장됐다. supervisor 호출이 런 토큰의 40%대를 쓰고, 기술적 분석은 10/30런이 prefetch된 일봉을 다시 불렀다. |
| **Solution** | `RunAgentRequest`에 내부 전용 opt-in 플래그를 추가해(기본 False, HTTP 본문에서 버림, AST 계약 테스트), 켜진 실행은 supervisor·워커를 건너뛰고 답변 노드로 직행한다. 답변 노드는 에이전트 지침을 그대로 쓰고, 참고 자료를 근거 판정의 근거로 넣는다. |
| **Function/UX Effect** | 리포트 섹션·시나리오·요약·판단·복기가 매번 같은 경로로 작성돼 결과가 일정해진다. 섹션당 LLM 호출 1회, 토큰 약 40% 절감, 중복 도구 호출 0. 지금은 꺼져 있는 근거 판정이 실제로 돈다. |
| **Core Value** | "자료를 다 받은 작성자"와 "무엇을 조회할지 고르는 에이전트"를 구분한다. 같은 에이전트를 채팅·빌더에서 부르면 기존처럼 도구를 쓴다. |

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

### 1.1 Purpose

참고 자료(`reference_context`)로 근거를 전부 받은 내부 호출은 supervisor 라우팅 없이 에이전트 지침으로 한 번에 답을 쓰게 한다. 경로를 하나로 고정해 결과 편차·중복 조회·라우팅 비용을 없앤다.

### 1.2 Background

2026-11-30 로컬 DB 실측(역할별 최근 30런, `ai_run_step` 경로 집계):

| 역할 | 워커 0회 FINISH | 도구 재호출 |
|---|---|---|
| 재무 | 29/30 | 1 |
| 뉴스·기업·요약·매수 판단 | 28~30/30 | 0 |
| 기술적 분석 | 20/30 | 10 (`get_price_history` 1~2회) |
| 시장·섹터 / 수급 | 26/30 · 28/30 | 4 · 2 |

- supervisor 판단 사유는 매번 "참고 자료에 이미 있어 워커 불필요, 최종 답변은 시스템이 작성" — 판단은 맞지만 그 뒤 답을 쓸 주체가 설계돼 있지 않았다.
- 11-30 03:14 이전: FINISH(answer 빈칸) → final_answer 미경유 → 요청문이 답(섹션 24% EMPTY). 이후: `route_to_worker_or_final`(`supervisor_nodes.py:776`) 보정으로 final_answer가 `_no_worker_block`(`workflow_compiler.py:522`)을 보고 작성.
- 재무 런 토큰: supervisor만 8.1k → supervisor+final_answer 14.5k. supervisor 호출이 40%대.
- `_answer_grounding_sources`는 워커 산출이 없으면 ""를 돌려줘 **이 런들은 근거 판정이 돌지 않는다**(`workflow_compiler.py:1962`).
- final_answer의 LLM 호출이 `ai_llm_call.purpose='supervisor'`로 기록된다.

### 1.3 Related Documents

- 위키: `docs/wiki/backend/market-analysis/overview.md` §4(`reference_context` opt-in 방식), `docs/wiki/backend/patterns/supervisor-graph-contracts.md`, `docs/wiki/backend/patterns/grounding-rewrite-loop.md`, `docs/wiki/conventions/additive-contract-extension.md`
- 선례: `tests/contracts/test_reference_context_callers.py`(호출자 opt-in 계약), supervisor-early-finish-fix, stock-analysis-agents DD5
- 메모리: run-agent-caller-optin-gating(기본 False + AST 계약 테스트)

---

## 2. Scope

### 2.1 In Scope

- [ ] **코어 직답 경로**: `RunAgentRequest`에 내부 전용 opt-in 플래그(가칭 `direct_answer: bool = False`). HTTP 요청 스키마에서는 버린다. 켜지면 그래프가 supervisor·워커를 거치지 않고 답변 노드로 직행한다
- [ ] **답변 노드 프롬프트**: 직답일 때 범용 "수집 결과 종합" 지시와 `(수집된 결과 없음)` 폴백 블록 대신 에이전트 지침 + 사용자 요청(참고 자료 포함)으로 작성
- [ ] **근거 판정 유지·활성화**: 직답일 때 참고 자료를 근거 코퍼스로 넣어 근거 판정·재작성 루프가 실제로 돈다. prompt guard·PII 마스킹은 기존 그대로
- [ ] **시장 분석 배선**: `PlatformAgentRunner`가 역할 11개 전부(섹션 6·전략·요약·매수·매도·복기)에 플래그를 켠다
- [ ] **계약 테스트**: 플래그를 넘기는 곳은 시장 분석 어댑터 하나, HTTP·WS 라우트는 만들지 않음 (`reference_context` 계약 테스트와 같은 방식)
- [ ] **관측 수정**: final_answer(및 직답) LLM 호출의 purpose를 올바르게 기록
- [ ] **섹션 도구 정리**: `ROLE_TOOLS`에서 prefetch와 겹치는 도구 제거(새 bootstrap 대상). 이미 매핑된 로컬 에이전트 처리 방법은 Design에서 정한다
- [ ] **전후 실측**: 평일 회차 1회로 경로·토큰·지연·섹션 EMPTY 비율·판단 파싱 실패율 비교

### 2.2 Out of Scope

- prefetch 대상 확장(부족한 근거 보강) — 필요하면 별도 사이클
- 채팅·빌더·웹훅·스케줄 실행 경로의 동작 변경
- supervisor 그래프 자체의 라우팅 개선
- 판단 역할 출력 형식(JSON 스키마) 변경
- DB 스키마 변경 (마이그레이션 없음)
- 프론트엔드 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | `RunAgentRequest`에 내부 전용 직답 플래그를 추가한다. 기본 False이며, False면 그래프·프롬프트가 기존과 바이트 동일하다 | High | Pending |
| FR-02 | HTTP `POST /agents/{id}/run` 본문과 WS 구독 메시지로는 플래그를 켤 수 없다(보내도 버림, OpenAPI 미노출) | High | Pending |
| FR-03 | 플래그가 켜진 실행은 supervisor·도구 워커·quality_gate step 없이 답변 노드에서 끝난다(`prompt_guard → 답변 → pii_masking`) | High | Pending |
| FR-04 | 직답 답변 프롬프트는 에이전트 지침(system) + 사용자 요청과 참고 자료로 구성하고, `(수집된 결과 없음)` 폴백 블록을 넣지 않는다 | High | Pending |
| FR-05 | 직답 실행은 참고 자료를 근거 코퍼스로 근거 판정을 1회 한다(`grounding_check_enabled` 설정을 따름). 재작성은 하지 않고 근거 없는 문장만 지운다 — v0.2, module-3 실측(재작성 시 토큰 +59%) 후 사용자 결정 | High | Done |
| FR-06 | 판단 역할(매수·매도·복기)의 JSON 출력이 근거 재작성 후에도 기존 파서(`verdict_parser` 등)로 읽힌다. 깨지면 기존 보조 재구조화 폴백(DD8)으로 내려간다 | High | Pending |
| FR-07 | 플래그를 넘기는 코드는 `infrastructure/market_analysis/adapters/agent_runner.py` 하나뿐임을 AST 계약 테스트로 고정한다 | High | Pending |
| FR-08 | 시장 분석 역할 11개 실행이 모두 직답 플래그를 켠다 | High | Pending |
| FR-09 | final_answer·직답 LLM 호출이 `ai_llm_call.purpose`에 supervisor가 아닌 답변 목적으로 기록된다 | Medium | Pending |
| FR-10 | `ROLE_TOOLS`에서 prefetch와 겹치는 섹션 도구를 뺀다. 기존 매핑 에이전트는 운영자 확인 후에만 바꾼다(자동 덮어쓰기 금지) | Low | Pending |
| FR-11 | 토큰 상한·reasoning effort·모델 선택은 직답에서도 에이전트 설정을 그대로 따른다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 섹션 런당 총 토큰 30% 이상 감소(근거 판정 호출 포함) | 평일 회차 전후 `ai_run.total_tokens` 역할별 중앙값 |
| 지연 | 섹션 런 지연 감소(라우팅 호출 1회 제거) | `ai_run.latency_ms` 전후 비교 |
| 회귀 | 플래그 False 경로 결과 바이트 동일, 기존 백엔드 테스트 신규 실패 0 | pytest 전체(상시 실패 목록 대조) |
| 보안 | 외부 요청으로 플래그를 켤 수 없음 | 계약 테스트 + HTTP 본문 테스트 |
| 아키텍처 | 코어에 시장 분석 import 0 (격리 계약 유지) | `test_market_analysis_isolation.py` |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 직답 실행의 `ai_run_step` 경로가 `prompt_guard → (답변) → pii_masking` 1종이다 (supervisor·워커 step 0)
- [ ] SC-2: 평일 회차 1회에서 섹션 EMPTY(`ANSWER_ECHOED_INPUT`·빈 답) 0건
- [ ] SC-3: 섹션 역할 런당 토큰 중앙값 30% 이상 감소 (기준: 11-30 03:14 이후 supervisor+final_answer 런)
- [ ] SC-4: 직답 런에서 근거 판정이 실제로 실행된다(판정 LLM 호출 기록 존재)
- [ ] SC-5: 매수·매도 판단 파싱 실패율이 전후 같거나 낮다
- [ ] SC-6: 플래그 False 경로 회귀 0 (채팅·빌더·웹훅 실행 테스트 통과, 상시 실패 목록 외 신규 실패 0)
- [ ] SC-7: 계약 테스트 — 플래그 호출자 1곳, HTTP·WS 미노출
- [ ] SC-8: `ai_llm_call.purpose`가 답변 호출을 supervisor로 기록하지 않는다

### 4.2 Quality Criteria

- [ ] TDD(Red → Green → Refactor), 신규 코드 테스트 동반
- [ ] 함수 40줄·if 중첩 2단계 규칙 준수
- [ ] ruff 신규 오류 0

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 근거 재작성·문장 제거가 판단 역할 JSON을 깨뜨림 | High | Medium | Design에서 판단 역할의 판정 적용 방식 결정(예: 판정은 하되 문장 제거 생략, 또는 JSON 블록 보존). 파싱 실패 시 기존 DD8 보조 재구조화 폴백. SC-5로 실측 |
| 근거 판정 호출 추가로 절감 폭이 기대보다 작음 | Medium | Medium | 판정 비용을 실측에 포함해 SC-3 판정. 미달 시 역할별 판정 on/off는 별도 사이클 후보로 보고 |
| 참고 자료(최대 40k)를 근거 코퍼스로 넣어 판정 입력이 커짐 | Medium | Medium | 기존 판정기 입력 상한·절단 규칙 확인 후 Design에서 결정 |
| 직답 분기가 그래프 컴파일에 섞여 기존 경로가 바뀜 | High | Low | 플래그 False 바이트 동일 테스트(FR-01), 상시 실패 목록 대조 |
| 도구가 없어 보충 조회가 필요한 드문 경우 '데이터 없음' 증가 | Low | Low | 실측 30런 중 재호출은 대부분 중복 조회였음. 근거 부족은 prefetch 확장(범위 밖)으로 대응 |
| 기존 매핑 에이전트의 도구 정리가 운영자 수정 내용을 덮음 | Medium | Low | bootstrap 멱등 유지, 자동 덮어쓰기 금지. 로컬은 사용자 확인 후 수동 정리 |
| `reference_context`가 prompt guard를 거치지 않는 기존 설계와의 상호작용 | Medium | Low | 직답도 같은 경로(내부 전용)를 따르고 HTTP 노출 금지 계약 유지 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `RunAgentRequest` (`application/agent_builder/schemas.py`) | Schema | 내부 전용 optional 필드 추가(기본 False), HTTP 요청 스키마에서 제거 |
| `RunAgentUseCase` (`run_agent_use_case.py`) | UseCase | 플래그를 그래프 준비·컴파일에 전달 |
| `WorkflowCompiler` (`workflow_compiler.py`) | Graph | 직답 그래프(또는 진입 라우팅) 분기, final_answer 프롬프트·근거 코퍼스 분기 |
| 실행 관측(purpose 기록) | Observability | final_answer·직답 노드 purpose 설정 |
| `PlatformAgentRunner` (`infrastructure/market_analysis/adapters/agent_runner.py`) | Adapter | 플래그 켜서 호출 |
| `ROLE_TOOLS` (`application/market_analysis/default_prompts.py`) | Config | 섹션 중복 도구 제거 |
| `GroundingEditPolicy.strip_sentences` (`domain/hallucination/grounding_edit.py`) | Policy (공용) | 코드 펜스 안 매치는 지우지 않는다 — 채팅·초안 경로에도 적용되는 일반 규칙 (Analysis G4) |
| `GroundedGenerator._judge_safely` (`application/hallucination/grounded_generation.py`) | Observability (공용) | 모든 판정 호출을 `purpose=hallucination_check` 로 기록 — 채팅 final_answer·초안 판정도 purpose 분포가 바뀐다 (Analysis G5) |
| `tests/contracts/` | Test | 직답 플래그 호출자 계약 추가 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `RunAgentRequest` | CREATE | `api/routes/agent_builder_router.py`(REST run) | None — 필드 미노출, 기본 False |
| `RunAgentRequest` | CREATE | `api/routes/ws_router.py`(WS 실행) | None |
| `RunAgentRequest` | CREATE | 백그라운드 잡·스케줄·웹훅 `_run_agent` | None — 기본 False |
| `RunAgentRequest` | CREATE | `PlatformAgentRunner.run` | 변경 — 플래그 True |
| `RunAgentUseCase.execute` | CALL | 채팅·빌더·잡·시장 분석 | Needs verification — False 경로 바이트 동일 |
| `WorkflowCompiler.compile` | CALL | 모든 에이전트 실행(depth 0 + 서브에이전트 재귀) | Needs verification — 서브에이전트는 플래그 미전달 |
| `final_answer_node` | RUN | 워커 실행 런·한도 도달·워커 0회 user tail 런 | Needs verification — 직답 아닐 때 프롬프트 동일 |
| `AgentRunner.run` 포트 | CALL | `pipeline.py:371`, `judgement.py:235`, `positions.py:322`, `journal.py:128` | None — 포트 시그니처 불변, 어댑터 내부에서 켬 |
| `ROLE_TOOLS` | READ | `bootstrap_agents.tool_ids_for` | 신규 생성 에이전트만 영향, 기존 매핑 KEPT |
| `strip_sentences` | CALL | 채팅 final_answer·초안 근거 루프 | 펜스가 있는 답에서만 결과가 달라짐(펜스 안 문장 보존) |
| `ai_llm_call.purpose` | WRITE | 근거 판정이 켜진 모든 실행 | 판정 행이 hallucination_check 로 기록(이전: 감싼 노드 purpose) — 대시보드·집계 해석 변경 |

### 6.3 Verification

- [ ] 플래그 False 경로 결과 동일(그래프 노드 구성·프롬프트 문자열)
- [ ] HTTP·WS로 플래그를 켤 수 없음
- [ ] 판단 파서가 직답 출력을 읽음(실측)

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps | ☐ |
| **Enterprise** | Strict layer separation, DI | Complex architectures | ☑ (Thin DDD) |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 켜는 방식 | 호출자 opt-in 플래그 / `reference_context` 존재 시 자동 | 호출자 opt-in 플래그 | 사용자 결정. 참고 자료+도구를 함께 쓰려는 미래 호출자를 막지 않음. 기존 opt-in 게이팅 규칙과 같음 |
| 적용 범위 | 역할 11개 / 섹션만 / 섹션+전략+요약 | 역할 11개 전부 | 사용자 결정. 근거는 전부 prefetch, 판단 시세는 코드가 재계산 |
| 근거 판정 | 유지 / 끄기 | 유지(참고 자료를 근거로 활성화) | 사용자 결정. 현재는 워커 산출 0이라 판정이 꺼져 있음 — 직답에서 실제로 켬 |
| 직답 구현 위치 | 별도 그래프 / 진입 라우팅으로 답변 노드 직행 / 시장 분석 모듈이 LLM 직접 호출 | Design에서 3안 비교 | 모듈 직접 호출은 PII·근거 판정·실행 기록을 잃어 비권장 |
| 도구 정리 | `ROLE_TOOLS` 변경 + 기존 매핑 처리 | 신규는 코드, 기존은 확인 후 수동 | bootstrap 멱등·운영자 수정 보존 |

### 7.3 Clean Architecture Approach

```
Selected Level: Thin DDD (domain → application → infrastructure → interfaces)

변경 레이어:
  application/agent_builder/   ← 플래그(schemas), UseCase 전달, 컴파일 분기, 답변 노드
  infrastructure/market_analysis/adapters/agent_runner.py ← 플래그 켜기(유일 호출자)
  application/market_analysis/default_prompts.py ← ROLE_TOOLS
  api/routes/                  ← 변경 없음(미노출 확인만)
코어 → market_analysis import 0 (격리 계약 유지)
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종(루트·idt·idt_front) 코딩 규칙
- [x] `idt/docs/rules/` 세부 규칙(testing·logging·tool-and-mcp)
- [x] 위키 `conventions/additive-contract-extension.md` — 공용 스키마는 additive optional 필드
- [x] 호출자 opt-in 게이팅 선례(`reference_context`, `inject_memory`, `supplemental_grant`)

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 내부 전용 필드 | exists | `reference_context`와 같은 3종 테스트(호출자·HTTP 본문·라우트) | High |
| 노드 purpose | exists(`RunPurpose`) | 답변 노드 purpose 값 확인·지정 | Medium |
| 테스트 실행 | exists | `uv run python -m pytest`, 상시 실패 목록 대조 | Medium |

### 8.3 Environment Variables Needed

없음 (설정 변경 없음).

---

## 9. Next Steps

1. [ ] `/pdca design reference-direct-answer` — 직답 구현 위치 3안 비교, 판단 역할 근거 판정 처리, purpose 값, 기존 매핑 도구 정리 절차
2. [ ] git-workflow로 worktree 준비
3. [ ] TDD 구현 → 평일 회차 전후 실측(SC-2·3·5)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — 11-30 로컬 30런 경로 실측 기반, 사용자 결정 4건 반영(역할 11개·근거 판정 유지·opt-in 플래그·부수 3건) | 배상규 |
| 0.2 | 2026-11-30 | Check 반영 — FR-05 판정 1회(재작성 없음), §6 공용 동작 변경 2건(펜스 보호·판정 purpose) 추가 | 배상규 |
