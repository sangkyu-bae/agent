# llm-routing-hardcoded-openai Planning Document

> **Summary**: 에이전트 초안(composer)·계획(planner)과 대화 LLM·요약기가 ChatOpenAI 로 고정돼 관리자 모델 설정을 따르지 않는 문제를 고친다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 에이전트 자연어 초안·Fix 탭 계획(`main.py:5944`)과 대화 LLM·요약기(일반 채팅·에이전트 실행 요약 포함)는 `ChatOpenAI(settings.openai_llm_model)` 로 고정돼 있다. OpenAI 크레딧 소진(429) 때 관리자가 기본 모델을 Claude 로 바꿔도 이 경로는 계속 OpenAI 를 호출해 실패한다. |
| **Solution** | 이 두 묶음을 이미 10곳에서 쓰는 방식대로 `UtilityLLMProvider` 를 호출 시점에 거치게 바꾼다. 공급자가 None 이면 기존 ChatOpenAI 로 내려가고 warning 을 남긴다. |
| **Function/UX Effect** | 관리자 기본 모델(또는 `.env UTILITY_LLM_MODEL_NAME`) 하나로 초안·계획·대화·요약 모델이 함께 바뀐다. 재시작 없이 반영된다. |
| **Core Value** | 공급자 장애·크레딧 소진 때 설정 한 곳으로 전환할 수 있고, 보조 LLM 이 모두 같은 PII 보호 경계(공급자 경유)를 지난다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 관리자 모델 설정을 바꿔도 초안·계획·대화·요약은 OpenAI 고정이라 크레딧 소진·장애 때 전환되지 않는다 |
| **WHO** | P2 에이전트 소유자(빌더 초안·Fix 탭), 관리자(모델 설정), 대화·에이전트 실행 사용자(요약) |
| **RISK** | Claude 등 다른 공급자에서 `with_structured_output` 스키마 동작 차이 / PII 가드 이중 적용 / 요약 실패가 실행을 막음 |
| **SUCCESS** | 관리자 기본 모델을 Claude 로 바꾸면 compose·plan·요약이 Claude 로 호출됨, 공급자 None 시 OpenAI 폴백+warning, 경계 계약 테스트 통과 |
| **SCOPE** | composer·planner → 대화 LLM·요약기(3개 생성 지점) → 경계 계약 allow-list 정리 → 부팅 로그 |

---

## 1. Overview

### 1.1 Purpose

관리자 설정이 보조 LLM 전부에 적용되게 해, 모델·공급자 전환을 설정 한 곳에서 끝낸다.

### 1.2 Background

- 계기(2026-12-06): OpenAI 크레딧 소진 때 Claude 로 바꿔 builder-doc-type-guard 를 실측하려 했으나 일부만 전환됐다. 에이전트 실행 자체는 에이전트별 저장 모델이라 Claude 로 돌았다.
- 2026-12-07 인벤토리(master `1707dcbd`): `ChatOpenAI(` 직접 생성 22곳.

| 분류 | 개수 | 내용 |
|---|:-:|---|
| A. 운영 경로에서 항상 OpenAI | 2묶음 | composer·planner(`main.py:5944`), 대화 LLM(`langchain_llm.py:34`)·요약기(`langchain_summarizer.py:35`, 생성 지점 `main.py:1572·2969·3741`) |
| C. 공급자 우선, None 일 때만 OpenAI | 10 | intent·hallucination 3·search_decision·prompt_composer·memory·wiki 3·eval_testset |
| D. 팩토리·평가 도구·죽은 코드 | 9 | llm_factory, ragas 2, multi_query·query_rewrite·research 3(미생성), llm_adapter(미마운트, 부팅 시 생성) |

- composer·planner 는 `with_structured_output` 을 생성자에서 한 번 만들고 앱 수명 동안 공유한다. 호출 시점 해석으로 바꾸려면 구조화 체인을 호출마다(또는 모델 인스턴스가 바뀔 때) 다시 만들어야 한다(intent 어댑터 `_resolve_chain` 선례).
- 대화 LLM·요약기는 `llm_guard`(PII 프록시)를 주입받는다. 공급자는 이미 `_pii_llm_factory` 로 감싼 모델을 돌려주므로 가드가 이중으로 걸리지 않게 해야 한다.
- 로컬 `.env` 에 `UTILITY_LLM_MODEL_NAME=gpt-4o-mini` 가 있어 공급자가 DB 기본(`gpt-5.1`)보다 이 값을 먼저 쓴다. 의도된 규칙이라 유지한다(사용자 결정).
- PII 경계 계약 테스트 `test_direct_chat_model_construction_matches_allowlist` 는 master 에서 이미 실패한다(allow-list hallucination 2 ↔ 실제 3, 인용 검증 폴백 추가분).

### 1.3 Related Documents

- `idt/docs/archive/**/admin-default-llm-routing*` (UtilityLLMProvider 도입)
- pii-masking-integration (`tests/application/pii_masking/test_boundary_contract.py`)
- 메모: llm-routing-hardcoded-openai-candidate

---

## 2. Scope

### 2.1 In Scope

- [ ] composer·planner 가 `UtilityLLMProviderPort` 를 받아 호출 시점에 모델을 해석하고 구조화 체인을 만든다(모델 인스턴스가 바뀔 때만 재생성)
- [ ] 대화 LLM·요약기가 공급자를 받아 호출 시점에 해석한다. 생성 지점 3곳(+대화 LLM 1곳) 배선
- [ ] 공급자 None → 기존 ChatOpenAI 폴백(지연 생성) + warning 로그
- [ ] PII 가드: 공급자 경로는 공급자가 감싼 모델 그대로, 폴백 경로만 `llm_guard` 적용
- [ ] 경계 계약 allow-list 갱신(바뀐 파일 수 반영 + hallucination 3 정정) → 테스트 통과
- [ ] 부팅 시 보조 LLM 해석 출처 로그(`.env UTILITY_LLM_MODEL_NAME` 사용 여부)

### 2.2 Out of Scope

- C 분류 10곳의 폴백 제거
- 평가 도구(RAGAS judge·target executor)와 죽은 코드 5개
- `.env UTILITY_LLM_MODEL_NAME` 우선순위 변경
- 도구 추천(`TOOL_SELECTOR_*`)·근거 판정 env 모델 경로
- 관리자 화면 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | composer·planner 는 compose/plan 호출마다 공급자에서 모델을 얻고, 그 모델로 구조화 출력 체인을 만든다(같은 인스턴스면 재사용) | High | Pending |
| FR-02 | 대화 LLM·요약기는 호출마다 공급자에서 모델을 얻는다 | High | Pending |
| FR-03 | 공급자가 None 이면 기존 설정(`openai_llm_model`)의 ChatOpenAI 로 내려가고 warning 을 남긴다. ChatOpenAI 는 폴백 때만 만든다(OpenAI 키 없는 배포에서 부팅 실패 방지) | High | Pending |
| FR-04 | 공급자 경로의 모델에는 `llm_guard` 를 다시 감싸지 않는다. 폴백 모델에만 감싼다 | High | Pending |
| FR-05 | 경계 계약 테스트 allow-list 를 실제 개수에 맞추고 통과시킨다 | Medium | Pending |
| FR-06 | 부팅 시 보조 LLM 이 `.env` 값을 쓰는지 DB 기본을 쓰는지 info 로그 1줄 | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호환성 | 공급자가 OpenAI 모델을 돌려주면 기존과 같은 출력 스키마·동작 | 기존 composer·planner·summarizer 테스트 |
| 성능 | 호출당 공급자 해석은 캐시(L1 60초·L2 인스턴스) 적중, 추가 DB 조회 없음 | 단위 테스트(가짜 공급자 호출 횟수) |
| 안정성 | 요약 실패가 대화·실행을 막지 않음(기존 예외 처리 유지) | 기존 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 가짜 공급자가 돌려준 모델로 compose·plan 이 호출된다(ChatOpenAI 미생성) — 단위 테스트
- [ ] SC-2: 공급자 None → ChatOpenAI 폴백 + warning — 단위 테스트
- [ ] SC-3: 공급자 모델이 바뀌면 다음 호출에서 새 모델로 구조화 체인을 다시 만든다 — 단위 테스트
- [ ] SC-4: 요약기·대화 LLM 의 공급자 경로에 PII 가드가 한 번만 걸린다 — 단위 테스트
- [ ] SC-5: 로컬 실측 — `UTILITY_LLM_MODEL_NAME` 을 Claude 모델로 두고(또는 비우고 DB 기본을 Claude 로) 자연어 초안·Fix 탭 계획·에이전트 실행 요약이 Claude 로 호출됨(LLM 호출 로그·LangSmith 아님, 앱 로그의 모델명)
- [ ] SC-6: `test_boundary_contract.py` 전체 통과
- [ ] SC-7: 전체 회귀 신규 실패 0 (master 상시 실패 제외)

### 4.2 Quality Criteria

- [ ] TDD(Red → Green)
- [ ] 변경 파일 ruff 신규 경고 0

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| Claude 에서 `_ComposeOutput`·`_PlanOutput` 구조화 출력이 다르게 동작(필드 누락·enum) | High | Medium | LLMFactory 는 Claude 에 `JsonSchemaStructuredChatAnthropic` 을 쓴다. SC-5 실측에서 초안·계획 결과를 확인하고, 실패 시 스키마 보정은 Design 에서 다룸 |
| PII 가드 이중 적용(공급자 모델 + llm_guard) | Medium | Medium | FR-04, SC-4 테스트 |
| 요약기 생성 지점 3곳 중 하나 누락 | Medium | Low | 경계 계약 테스트 `test_main_guards_conversation_llm_adapters` 와 같은 방식으로 main.py 생성 지점 계약 추가 검토 |
| 공급자 None 이 잦으면 조용히 OpenAI 비용 발생 | Low | Low | warning 로그로 관측 |
| 로컬 `.env UTILITY_LLM_MODEL_NAME=gpt-4o-mini` 때문에 SC-5 에서 전환이 안 보임 | Low | High | 실측 때 해당 값을 Claude 모델명으로 바꿔 확인(사용자 확인 후), FR-06 로그 |
| 다른 세션이 같은 파일 작업 | Medium | Low | 시작 전 브랜치·worktree 확인 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `application/agent_composer/composer.py`, `planner.py` | Application | 생성자 인자 `llm` → 공급자(+폴백 팩토리), 호출 시점 체인 해석 |
| `infrastructure/conversation/langchain_llm.py`, `langchain_summarizer.py` | Infra | 공급자 선택 주입, 호출 시점 해석 |
| `api/main.py` | DI | composer 팩토리 ChatOpenAI 제거, 요약기 3곳·대화 LLM 1곳에 공급자 전달, 부팅 로그 |
| `tests/application/pii_masking/test_boundary_contract.py` | Test | allow-list 갱신 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| AgentComposer / AgentPlanner | compose·plan | `POST /api/v1/agents/compose` (`ComposeAgentUseCase`) | 모델 출처 변경 |
| LangChainSummarizer | 요약 | 대화 chat(`main.py:1572`), 일반 채팅·WS(`:2969`), 에이전트 실행·스케줄·승인 재개·헤드리스 평가(`:3741`) | 모델 출처 변경 |
| LangChainConversationLLM | 응답 | `POST /api/v1/conversation/chat` (`main.py:1579`) | 모델 출처 변경 |
| 테스트 | 생성자 | `test_agent_composer.py:67`, `test_agent_planner.py:62`, use case 스텁 3곳 | 생성자 시그니처 변경 시 보정 |

### 6.3 Verification

- [ ] 위 소비자 경로 테스트 통과
- [ ] 권한·API·스키마 변경 없음, 마이그레이션 없음

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise(기존 구조): 포트 `UtilityLLMProviderPort`(domain) 를 application·infrastructure 가 주입받는다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 해석 시점 | 앱 시작 / 호출 시점 | 호출 시점 | 재시작 없는 교체(admin-default-llm-routing AD-2) |
| 구조화 체인 | 매 호출 / 인스턴스 바뀔 때 | 인스턴스 바뀔 때(Design 확정) | intent 어댑터 선례, 캐시 L2 가 같은 인스턴스를 돌려줌 |
| 폴백 | 실패 / OpenAI | OpenAI + warning | 사용자 결정, 기존 10곳과 같은 방식 |
| `.env` 우선순위 | 유지 / DB 우선 | 유지 + 로그 | 사용자 결정 |

---

## 8. Convention Prerequisites

- `idt/CLAUDE.md` 레이어 규칙: application 은 infrastructure(ChatOpenAI) 를 직접 import 하지 않는 방향 — composer·planner 의 `ChatOpenAI` 타입 힌트 제거, 폴백 생성은 DI(main) 쪽 팩토리로
- 테스트 실행 `uv run python -m pytest`(worktree 는 메인 `.venv` + `PYTHONPATH=.`)
- 환경 변수 추가 없음, 마이그레이션 없음

---

## 9. Next Steps

1. [ ] `/pdca design llm-routing-hardcoded-openai`
2. [ ] Do → Check(SC-5 로컬 실측 포함)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 초안: 인벤토리 22곳 분류, 범위 A 2묶음, 폴백 OpenAI+warning, `.env` 우선 유지, 경계 계약 정정 포함 | 배상규 |
