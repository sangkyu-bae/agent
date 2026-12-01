# direct-answer-grounding-policy Design Document

> **Summary**: 내부 전용 `RunAgentRequest.direct_answer_grounding`(기본 True)로 직답 실행의 근거 판정을 끄고 켠다. 시장 분석은 `AgentRole.grounding_roles()`(매수·매도 판단)만 켠다. 판정 결과는 `direct_answer` step 의 output_summary 앞에 `grounding=…` 한 줄로 남긴다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Planning Doc**: [direct-answer-grounding-policy.plan.md](../../01-plan/features/direct-answer-grounding-policy.plan.md)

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

### 1.1 Design Goals

- 직답 실행 단위로 판정 on/off (기본 on = 현재 동작)
- 시장 분석 역할별 판정 여부의 단일 출처 = 도메인 `AgentRole.grounding_roles()`
- 호출 지점이 판정 여부를 빠뜨릴 수 없게(포트 필수 키워드)
- 판정 효용을 DB 변경 없이 실행 기록에 남김

### 1.2 Design Principles

- 호출자 opt-in 게이팅 3종(호출자 AST·HTTP 드롭·라우트 미사용) — `reference_context`·`direct_answer` 선례
- additive: 기본값이면 compile 에 인자를 넘기지 않는다(기존 호출 형태 보존)
- 채팅 final_answer 경로 무변경(`_generate_final_answer` 시그니처·동작 그대로)
- 코어에 시장 분석 이름 0

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 구조 정리 | **C: 실용 균형** |
|----------|:-:|:-:|:-:|
| 코어 필드 | bool 1개 추가 | `direct_answer` → `DirectAnswerMode` 교체 | bool 1개 추가 |
| 역할 판정 출처 | 호출 지점마다 True/False | 도메인 정책 | 도메인 `AgentRole.grounding_roles()` |
| 포트 인자 | `grounding: bool = False` | 모드 인자 | `grounding: bool` 필수 키워드 |
| 새 역할 추가 시 | 조용히 꺼짐 | 명시 | 명시(필수 인자 + 역할 표) |
| 기존 계약 변경 | 없음 | #167 필드·계약 테스트 교체 | 없음 |
| **선택** | | | **✅ (사용자 결정 2026-11-30)** |

### 2.1 Component Diagram

```
market_analysis (application)
  pipeline / judgement / positions / journal / macro_brief
     │ runner.run(..., grounding=role in AgentRole.grounding_roles())
     ▼
PlatformAgentRunner (infrastructure)
     │ RunAgentRequest(direct_answer=True, direct_answer_grounding=grounding)
     ▼
RunAgentUseCase._prepare_graph
     │ compile(direct_answer=True, **({"direct_answer_grounding": False} if off))
     ▼
WorkflowCompiler._compile_direct(..., grounding)
     └ direct_answer_node
          generate_answer(llm, msgs, sources, question)
             → _generate_direct_answer(..., grounding) → (AIMessage, GroundingOutcome)
          return {messages, last_worker_id, token_usage,
                  _step_output_summary: outcome.render() + " | " + 기존 요약}
```

### 2.2 Data Flow (판정 결과)

| 경우 | 판정 LLM | outcome.render() |
|------|:-------:|------------------|
| `grounding=False` | 0회 | `grounding=skipped reason=off` |
| 앱 설정 `grounding_check_enabled=False` 또는 판정기 없음 | 0회 | `grounding=skipped reason=disabled` |
| sources 비어 있음 | 0회 | `grounding=skipped reason=no_sources` |
| 판정 실패(fail-open) | 1회 | `grounding=skipped reason=judge_failed` |
| 판정 성공·지적 0 | 1회 | `grounding=judged high=0 stripped=0` |
| 판정 성공·지적 n·문장 제거 | 1회 | `grounding=judged high=n stripped=n` |
| 판정 성공·지적 n·펜스 안이라 제거 없음 | 1회 | `grounding=judged high=n stripped=0` |

`stripped` 는 `GroundedResult.stripped` 가 참일 때 지운 대상 지적 수(`len(verdict.high_claims)`) — 서버 로그 `grounding sentences stripped removed_count` 와 같은 값.

---

## 3. Data Model

```python
# domain/hallucination/grounding_outcome.py (신규)
@dataclass(frozen=True)
class GroundingOutcome:
    judged: bool
    reason: str = ""      # skipped 일 때: off | disabled | no_sources | judge_failed
    high: int = 0
    stripped: int = 0

    @classmethod
    def skipped(cls, reason: str) -> "GroundingOutcome": ...
    def render(self) -> str: ...  # "grounding=judged high=1 stripped=1"

# application/agent_builder/schemas.py — RunAgentRequest (additive)
direct_answer_grounding: bool = True
_INTERNAL_ONLY_FIELDS = ("reference_context", "direct_answer", "direct_answer_grounding")
# RunAgentHttpRequest: direct_answer_grounding: SkipJsonSchema[bool] = True

# domain/market_analysis/value_objects.py — AgentRole
@classmethod
def grounding_roles(cls) -> frozenset[AgentRole]:
    return frozenset({cls.BUY_JUDGE, cls.SELL_JUDGE})
```

DB 변경 없음. `ai_run_step.output_summary`(기존 컬럼, 1024자 절단) 앞부분에 기록.

---

## 4. API Specification

외부 API 변경 없음 — `direct_answer_grounding` 은 HTTP 본문에서 버리고 OpenAPI 미노출.

### 4.2 내부 계약

```python
# application/market_analysis/ports.py
class AgentRunner(Protocol):
    async def run(self, *, agent_id, query, reference_context, run_as_user_id,
                  request_id, grounding: bool) -> AgentRunOutcome: ...   # 필수 키워드

# WorkflowCompiler.compile(..., direct_answer_grounding: bool = True)
# _prepare_graph: direct_answer True 이고 direct_answer_grounding 가 False 일 때만 인자 전달
```

`_generate_final_answer` 의 동작은 그대로 두되 판정 루프를 `_run_grounded` 로 추출해 함께 쓰고(v0.2), 직답 전용 `_generate_direct_answer(llm, msgs, sources, question, request_id, *, grounding) -> tuple[AIMessage, GroundingOutcome]` 를 둔다(판정 1회 — `DIRECT_ANSWER_GROUNDING_RETRIES` 재사용).

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 판정기 예외 | 기존 fail-open(원문 사용) + `reason=judge_failed` |
| output_summary 1024자 초과 | grounding 줄을 앞에 두고 기존 요약을 뒤에 — 절단돼도 grounding 줄은 남는다 |
| `grounding=False` 인데 앱 설정 off | `reason=off` 우선(호출자 의도) |

---

## 7. Security Considerations

- [x] 새 필드도 HTTP 드롭·OpenAPI 미노출·호출자 AST 계약(어댑터 1곳)
- [x] 판정을 끄는 쪽만 열린다 — 외부에서 켜고 끌 통로 없음

---

## 8. Test Plan

| # | 대상 | 시나리오 | 기대 |
|---|------|---------|------|
| T1 | GroundingOutcome | judged/skipped render 형식 | `grounding=judged high=1 stripped=1`, `grounding=skipped reason=off` |
| T2 | AgentRole.grounding_roles | 매수·매도만 | 2개, 섹션·전략·요약·복기·브리프 미포함 |
| T3 | _generate_direct_answer | grounding=False → 판정 호출 0, reason=off | 통과 |
| T4 | _generate_direct_answer | grounded 비활성 → reason=disabled | 통과 |
| T5 | _generate_direct_answer | sources 빈 값 → reason=no_sources | 통과 |
| T6 | _generate_direct_answer | 판정 성공·지적 1·제거 → high=1 stripped=1, max_retries=0 | 통과 |
| T7 | _generate_direct_answer | 판정 실패(verdict None, judged False) → judge_failed | 통과 |
| T8 | direct_answer_node | `_step_output_summary` 가 grounding 줄로 시작 | 통과 |
| T9 | compile | direct_answer_grounding=False → 그래프 실행 시 판정 run 미호출 | 통과 |
| T10 | RunAgentUseCase | 필드 False → compile 인자 False, True(기본) → 인자 없음 | 통과 |
| T11 | HTTP | 본문 `direct_answer_grounding: false` → True 로 남음, OpenAPI 미노출 | 통과 |
| T12 | 계약 | `direct_answer_grounding=` 로 RunAgentRequest 만드는 곳 = 어댑터 1곳 | 통과 |
| T13 | PlatformAgentRunner | grounding 인자를 요청 필드로 옮긴다 | 통과 |
| T14 | market_analysis 호출 지점 | pipeline(섹션·전략·요약)=False, judgement=True, positions=True, journal=False, macro_brief=False | FakeRunner 기록으로 확인 |
| E1 | 실런 | 3종목 수동 회차 | 판정 호출이 매수·매도 실행에만, LLM 비용 ≤ $0.95, step 요약에 grounding 줄 |

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| `GroundingOutcome` | Domain | `src/domain/hallucination/grounding_outcome.py` (신규) |
| `AgentRole.grounding_roles` | Domain | `src/domain/market_analysis/value_objects.py` |
| 요청 필드·HTTP 드롭 | Application | `src/application/agent_builder/schemas.py` |
| 전달 | Application | `run_agent_use_case.py` |
| `_generate_direct_answer`·compile 인자 | Application | `workflow_compiler.py` |
| 노드 요약 | Application | `direct_answer_node.py` |
| 포트 | Application | `src/application/market_analysis/ports.py` |
| 호출 지점 5곳 | Application | pipeline·judgement·positions·journal·macro_brief |
| 어댑터 | Infrastructure | `src/infrastructure/market_analysis/adapters/agent_runner.py` |

---

## 11. Implementation Guide

### 11.1 File Structure

```
src/domain/hallucination/grounding_outcome.py              (신규)
src/domain/market_analysis/value_objects.py                (grounding_roles)
src/application/agent_builder/{schemas,run_agent_use_case,workflow_compiler,direct_answer_node}.py
src/application/market_analysis/{ports,pipeline,judgement,positions,journal,macro_brief}.py
src/infrastructure/market_analysis/adapters/agent_runner.py
tests/domain/hallucination/test_grounding_outcome.py       (신규 T1)
tests/domain/market_analysis/… (T2)
tests/application/agent_builder/test_direct_answer_grounding.py (신규 T3~T9)
tests/application/agent_builder/test_run_agent_direct_answer.py (T10 추가)
tests/api/test_run_agent_direct_answer_http.py             (T11 추가)
tests/contracts/test_direct_answer_callers.py              (T12 추가)
tests/infrastructure/market_analysis/test_agent_runner.py  (T13)
tests/application/market_analysis/fakes.py + 호출 지점 테스트 (T14)
```

### 11.2 Implementation Order

1. 도메인: `GroundingOutcome`, `AgentRole.grounding_roles` (T1·T2)
2. 코어: `_generate_direct_answer` + 노드 요약 + compile 인자 (T3~T9)
3. 코어: 요청 필드·HTTP 드롭·UseCase 전달·계약 (T10~T12)
4. 시장 분석: 포트 필수 키워드, FakeRunner, 호출 지점 5곳, 어댑터 (T13·T14)
5. 회귀(전체 스위트, 상시 실패 55건 대조) → 3종목 수동 회차 실측(E1)

### 11.3 Session Guide

| Module | Scope Key | Description | Turns |
|--------|-----------|-------------|:-----:|
| 도메인 | `module-1` | GroundingOutcome·grounding_roles (T1·T2) | 5 |
| 코어 | `module-2` | 직답 판정 분기·결과 기록·요청 필드·계약 (T3~T12) | 25 |
| 시장 분석 | `module-3` | 포트·호출 지점·어댑터 (T13·T14) + 회귀 | 15 |
| 실측 | `module-4` | 3종목 수동 회차 (E1) | 5 |

권장: Session 1 = module-1,2 / Session 2 = module-3,4.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — C안(bool 필드 + 도메인 역할 표 + 필수 포트 키워드 + step 요약 기록) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — 판정 루프를 `_run_grounded` 로 추출해 final_answer·직답이 공용(채팅 동작 동일, #167 의 `_generate_final_answer(max_retries=)` 제거), 생략 사유 판정은 `sources.strip()`, 요약 상한은 step_tracking 상수 import | 배상규 |
