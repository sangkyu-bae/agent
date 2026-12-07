# llm-routing-hardcoded-openai Design Document

> **Summary**: 공용 해석 도우미 `UtilityLLMResolver` 하나로 composer·planner·대화 LLM·요약기가 호출 시점에 관리자 설정 모델을 쓰게 한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft
> **Planning Doc**: [llm-routing-hardcoded-openai.plan.md](../../01-plan/features/llm-routing-hardcoded-openai.plan.md)
> **Architecture**: Option C (공용 해석 도우미 1개) — 사용자 선택 2026-12-07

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

### 1.1 Design Goals

- 새로 옮기는 4개 소비자가 같은 규칙(공급자 우선 → 지연 폴백 + warning → 구조화 체인 재사용)을 한 곳에서 쓴다.
- application 레이어(composer·planner)는 `ChatOpenAI` 를 import 하지 않는다. 폴백 모델 생성은 DI(main)·infrastructure 가 맡는다.
- 공급자가 OpenAI 모델을 돌려주는 기존 배포에서는 동작·출력이 변하지 않는다.

### 1.2 확인한 사실 (Design 근거)

| 사실 | 위치 | 설계 영향 |
|---|---|---|
| `PiiGuardedLLMFactory.guard` 는 이미 `GuardedLlm` 이면 그대로 반환 | `application/pii_masking/guarded_llm_factory.py:33-40` | Plan RISK "PII 가드 이중 적용" 은 발생하지 않는다. 공급자 모델에 guard 를 다시 걸어도 무해하지만 걸지 않는다(불필요) |
| `GuardedLlm.with_structured_output` 은 `GuardedLlm` 을 돌려줌 | `guarded_llm.py:64` | 공급자 모델에 구조화 출력을 걸어도 PII 경계 유지 |
| 기존 공급자 소비자 패턴 2종 | 단순형 `wiki/folder_summary_distiller.py:38` `_resolve_llm` / 구조화형 `intent/adapter.py` `_resolve_chain`(인스턴스 identity 캐시) | 도우미가 두 형태를 모두 제공 |
| 공급자 L2 캐시는 같은 (model_id, updated_at, temperature) 에 같은 인스턴스 반환 | `utility_llm_provider.py` | identity 비교로 구조화 체인 재사용 가능 |
| 경계 계약은 main.py 의 `LangChainSummarizer`·`LangChainConversationLLM` 호출마다 `llm_guard=<x>.guard` 를 요구 | `test_boundary_contract.py:173` | 두 어댑터는 `llm_guard` 인자를 유지(폴백 모델에 적용) |
| 경계 계약 allow-list hallucination 2 ↔ 실제 3 | `test_boundary_contract.py:32` | 3 으로 정정 |

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: 각 클래스 직접 | Option B: 도우미 + 기존 10곳 전환 | Option C: 공용 도우미, 새 4곳만 |
|----------|:-:|:-:|:-:|
| 새 파일 | 0 | 1 | 1 |
| 수정 파일 | 5 | 15+ | 6 |
| 중복 | 폴백·로그·캐시 4벌 | 없음 | 없음(새 소비자 기준) |
| 회귀 위험 | 낮음 | 높음 | 낮음 |
| Plan 범위 | 맞음 | 초과 | 맞음 |

**Selected**: Option C.

### 2.1 Component Diagram

```
domain/llm/interfaces.py
  UtilityLLMProviderPort  (기존)

application/llm_model/utility_llm_resolver.py   (신규)
  UtilityLLMResolver(provider, fallback_factory, logger, purpose, temperature=0.0)
    async llm()               -> provider.get(t) or fallback (지연 생성·memo, warning)
    async structured(schema)  -> llm().with_structured_output(schema), 같은 llm 이면 재사용
    classmethod fixed(llm)    -> 공급자 없이 고정 모델 (테스트·레거시용)

application/agent_composer/composer.py, planner.py
  __init__(llm_resolver: UtilityLLMResolver, logger, max_candidates)
  compose()/plan(): chain = await self._llm_resolver.structured(_ComposeOutput)

infrastructure/conversation/langchain_summarizer.py, langchain_llm.py
  __init__(model_name, api_key, logger, llm_guard=None, llm_provider=None)
    내부에서 UtilityLLMResolver(provider, fallback=lambda: guard(ChatOpenAI(...)))
  summarize()/generate(): llm = await self._resolver.llm()

api/main.py
  composer 팩토리: UtilityLLMResolver(get_utility_llm_provider(),
                     fallback_factory=lambda: _pii_llm_factory.guard(ChatOpenAI(...)),
                     purpose="agent_composer")  → AgentComposer·AgentPlanner 공유
  LangChainSummarizer ×3, LangChainConversationLLM ×1: llm_provider=get_utility_llm_provider() 추가
  get_utility_llm_provider(): 생성 시 보조 LLM 설정 출처 info 로그 1줄
    (v0.2) 필드 configured_source(env|admin_default)·configured_model_name — 설정 출처이며,
    env 모델이 비활성이면 공급자가 기본 모델로 내려가며 별도 warning
```

### 2.2 Data Flow

```
compose 요청 → AgentComposer.compose
  → resolver.structured(_ComposeOutput)
      → provider.get(0.0)  ── 모델 있음 → (같은 인스턴스면 캐시 체인) → ainvoke
                           └─ None      → fallback_factory() 1회 생성·memo + warning → ainvoke
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| UtilityLLMResolver | UtilityLLMProviderPort, LoggerInterface | 해석·폴백 |
| AgentComposer / AgentPlanner | UtilityLLMResolver | 모델 출처 |
| LangChainSummarizer / ConversationLLM | UtilityLLMResolver(내부 생성) | 모델 출처 |

---

## 3. Data Model

변경 없음. DB·마이그레이션·설정 키 추가 없음.

### 3.1 UtilityLLMResolver 명세

```python
# idt/src/application/llm_model/utility_llm_resolver.py
class UtilityLLMResolver:
    """보조 LLM 호출 시점 해석 — 공급자 우선, 없으면 지연 폴백.

    Design Ref: llm-routing-hardcoded-openai §3.1
    """

    def __init__(
        self,
        provider: UtilityLLMProviderPort | None,
        fallback_factory: Callable[[], Any] | None,
        logger: LoggerInterface,
        purpose: str,
        temperature: float = 0.0,
        *,
        warn_on_fallback: bool = True,   # (v0.2) fixed()·공급자 없는 레거시 생성은 False
    ) -> None: ...

    @classmethod
    def fixed(cls, llm: Any, logger: LoggerInterface, purpose: str) -> "UtilityLLMResolver":
        """공급자 없이 항상 같은 모델 (fallback_factory=lambda: llm, 경고 없음)."""

    async def llm(self, request_id: str = "") -> Any:
        """provider.get(temperature) → None 이면 폴백. 폴백은 처음 1회만 만든다."""

    async def structured(self, schema: type, request_id: str = "") -> Any:
        """(v0.2) 스키마별 (모델, 체인) 캐시 — 같은 모델·스키마면 재사용, 지역 변수 체인 반환."""
```

규칙

| 상황 | 동작 | 로그 |
|---|---|---|
| provider 가 모델 반환 | 그 모델 | 없음 |
| provider None 반환 또는 provider 미주입(fixed 제외) | 폴백(지연 생성·memo) | `warning "Utility LLM unavailable — using fallback model"` (purpose, request_id) |
| fixed() | 고정 모델 | 없음 |
| 폴백 팩토리도 None | `RuntimeError` | `error` + exception (호출부가 기존 예외 처리로 받음) |
| provider.get 예외 | 구현체가 예외를 안 던짐(DR-7). 방어적으로 잡아 폴백 | warning |

warning 은 폴백할 때마다 남긴다(공급자 None 은 드물고, 매번 남겨야 관측 가능).

(v0.2) 대화 LLM·요약기는 `warn_on_fallback=llm_provider is not None` — 공급자 없이 만든 레거시·테스트 경로는 원래 OpenAI 를 쓰는 의도이므로 경고하지 않는다. main 은 계약 K-2 로 항상 공급자를 넘긴다.

(v0.2) composer·planner 는 resolver 하나를 공유한다(공급자 L2 캐시와 같은 모델). 스키마가 둘(_ComposeOutput·_PlanOutput)이라 체인 캐시를 스키마별로 둔다(Check G-1).

---

## 4. API Specification

변경 없음. `POST /api/v1/agents/compose`, `/api/v1/conversation/chat`, 일반 채팅, 에이전트 실행 응답 형식 그대로.

---

## 5. UI/UX Design

해당 없음.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 공급자 None | 폴백 + warning (FR-03) |
| 폴백 생성 실패(OpenAI 키 없음 등) | 예외 → composer·planner 는 기존대로 error 로그 후 raise, 요약기·대화 LLM 은 기존 except 경로 |
| 다른 공급자 구조화 출력 실패 | 기존 composer·planner 예외 경로(error+raise). SC-5 실측으로 확인, 실패 시 Act 에서 스키마 보정 |

---

## 7. Security Considerations

- [ ] 공급자 경로는 `_pii_llm_factory` 로 만든 `GuardedLlm` — PII 경계 유지
- [ ] composer 폴백도 `_pii_llm_factory.guard(ChatOpenAI(...))` 로 감싼다(기존에는 가드 없음 → 개선)
- [ ] 요약기·대화 LLM 폴백은 기존 `llm_guard` 그대로 적용

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | UtilityLLMResolver | pytest |
| 단위 | AgentComposer·AgentPlanner(가짜 resolver/provider) | pytest |
| 단위 | LangChainSummarizer·ConversationLLM(가짜 provider) | pytest |
| 계약 | test_boundary_contract.py, main 배선 계약 | pytest(AST) |
| 실측 | 로컬 compose·plan·요약 모델명 | 앱 로그 / TestClient |

### 8.2 테스트 케이스

| ID | 파일 | 케이스 | 기대 |
|----|------|--------|------|
| R-1 | `tests/application/llm_model/test_utility_llm_resolver.py` | provider 가 모델 반환 | 그 모델, 폴백 팩토리 미호출, warning 없음 |
| R-2 | 같음 | provider None | 폴백 반환 + warning(purpose) |
| R-3 | 같음 | provider None 2회 | 폴백 팩토리 1회만 호출 |
| R-4 | 같음 | provider 미주입 | 폴백 + warning |
| R-5 | 같음 | structured: 같은 모델 2회 | with_structured_output 1회 |
| R-6 | 같음 | structured: 모델 교체 | 새 모델로 재생성 (SC-3) |
| R-7 | 같음 | fixed() | 고정 모델, warning 없음 |
| R-8 | 같음 | 폴백 팩토리 None + provider None | RuntimeError + error 로그 |
| C-1 | `test_agent_composer.py` | resolver 경유 compose | resolver 모델로 ainvoke (SC-1) |
| C-2 | `test_agent_planner.py` | 같음 | 같음 |
| S-1 | `tests/infrastructure/conversation/test_llm_guard_injection.py` | provider 주입 요약기 | provider 모델로 ainvoke, ChatOpenAI 미생성(생성자에서 만들지 않음) (SC-1·SC-4) |
| S-2 | 같음 | provider None | guard 감싼 폴백 ChatOpenAI 사용 (SC-2·SC-4) |
| S-3 | 같음 | 대화 LLM 동일 | 동일 |
| K-1 | `test_boundary_contract.py` | allow-list hallucination 3 | 통과 (SC-6) |
| K-2 | 같음(신규) | main 의 `LangChainSummarizer`·`LangChainConversationLLM` 호출마다 `llm_provider=get_utility_llm_provider()` | 통과 |
| K-3 | 같음(신규) | main 의 `AgentComposer`·`AgentPlanner` 가 `llm_resolver` 를 받음(`llm=` 금지) | 통과 |

### 8.3 실측 (SC-5)

- 로컬 `.env UTILITY_LLM_MODEL_NAME` 을 `claude-sonnet-5-5` 로 잠시 바꾸거나 비우고 DB 기본을 Claude 로 둔 상태(사용자 확인 후, 끝나면 원복)
- TestClient 인프로세스: `POST /api/v1/agents/compose`(초안·계획), 대화 요약이 일어나는 경로 1회
- 확인: 공급자 해석 로그 `model_name=claude-sonnet-5-5`, 폴백 warning 0, compose 응답 스키마 정상

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| UtilityLLMResolver | Application | `src/application/llm_model/utility_llm_resolver.py` |
| AgentComposer / AgentPlanner | Application | 기존 (ChatOpenAI import 제거) |
| LangChainSummarizer / ConversationLLM | Infrastructure | 기존 |
| 배선·폴백 팩토리·부팅 로그 | API(DI) | `src/api/main.py` |

---

## 10. Coding Convention Reference

| Item | Convention Applied |
|------|-------------------|
| 함수 길이 | 40줄 이하 |
| 로깅 | LoggerInterface, warning/error 에 request_id·purpose, error 는 exception= |
| 테스트 실행 | worktree: 메인 `.venv/Scripts/python.exe -m pytest` + `PYTHONPATH=.` |

---

## 11. Implementation Guide

### 11.1 File Structure

```
src/application/llm_model/utility_llm_resolver.py            (신규)
src/application/agent_composer/composer.py                    (수정)
src/application/agent_composer/planner.py                     (수정)
src/infrastructure/conversation/langchain_summarizer.py       (수정)
src/infrastructure/conversation/langchain_llm.py              (수정)
src/api/main.py                                               (수정: 배선 5곳 + 부팅 로그)
tests/application/llm_model/test_utility_llm_resolver.py      (신규)
tests/application/agent_composer/test_agent_composer.py       (수정)
tests/application/agent_composer/test_agent_planner.py        (수정)
tests/infrastructure/conversation/test_llm_guard_injection.py (수정)
tests/application/pii_masking/test_boundary_contract.py       (수정)
```

### 11.2 Implementation Order

1. [ ] R-1~R-8 Red → UtilityLLMResolver → Green
2. [ ] C-1·C-2 Red → composer·planner 생성자·호출 변경, 기존 테스트 헬퍼 `_make_composer` 등을 `UtilityLLMResolver.fixed` 로 보정 → Green. (v0.2) 생성자를 바꾸면 main 이 즉시 깨지므로 main composer 팩토리 배선을 이 단계에서 함께 한다
3. [ ] S-1~S-3 Red → 요약기·대화 LLM `llm_provider` 추가, ChatOpenAI 지연 생성 → Green
4. [ ] K-1~K-3 Red → main 배선·부팅 로그·allow-list 정정 → Green
5. [ ] 회귀: agent_composer·conversation·pii_masking·general_chat·agent_builder 묶음 → 전체 회귀
6. [ ] SC-5 실측

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 해석 도우미 | `module-1` | UtilityLLMResolver + R-1~8 | 8-12 |
| composer·planner | `module-2` | 생성자·호출 변경 + C-1·2 + 기존 테스트 보정 | 8-12 |
| 대화 LLM·요약기 | `module-3` | llm_provider + 지연 폴백 + S-1~3 | 8-12 |
| 배선·계약·실측 | `module-4` | main 5곳·부팅 로그·allow-list·K-1~3·회귀·SC-5 | 12-18 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 20 |
| Session 2 | Do | `--scope module-3,module-4` | 30 |
| Session 3 | Check + Report | 전체 | 20 |

작업은 worktree `wt/llm-routing-hardcoded-openai`(브랜치 `fix/llm-routing-hardcoded-openai`). 백엔드만이라 junction 불필요.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 초안: Option C, UtilityLLMResolver, PII 가드 이중 적용 없음 확인, 계약 테스트 K-2·K-3 추가 | 배상규 |
| 0.2 | 2026-12-07 | Check 반영: warn_on_fallback, 어댑터 무공급자 무경고, composer 배선 module-2, 스키마별 체인 캐시(G-1·G-2), 부팅 로그 configured_* (G-3) | 배상규 |
