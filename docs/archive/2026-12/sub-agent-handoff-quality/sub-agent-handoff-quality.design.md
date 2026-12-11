# sub-agent-handoff-quality Design Document

> **Summary**: 하위 에이전트 참고자료는 근거 예산 정책으로, 하위 결과는 상한 초과 시에만 수치 대조가 붙은 LLM 요약으로, 프롬프트 생성은 실제 담당 목록을 입력으로 받게 한다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-10
> **Status**: Draft
> **Planning Doc**: [sub-agent-handoff-quality.plan.md](../../01-plan/features/sub-agent-handoff-quality.plan.md)
> **Architecture**: Option C (요약기 1개 + 도메인 규칙 분리) — 사용자 선택 2026-12-10

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 역할 분담 시 수치 누락·비용 증가·프롬프트와 실제 구성 불일치 |
| **WHO** | P2 에이전트 소유자(위저드·Fix 탭으로 역할 분담 에이전트 생성·수정), 그 에이전트 사용자(보고서 수신) |
| **RISK** | LLM 요약이 수치를 바꾸거나 빠뜨림 / 요약 호출이 사용자 스트림에 섞임 / 요약 지연 / Fix 탭 API 계약 변경 |
| **SUCCESS** | E2E ③ 재현에서 당기순이익 포함, 부모 입력 비용이 수정 전보다 낮음, 프롬프트 속 담당 이름이 실제 하위와 일치, 수치 대조 실패 시 결정적 대체 |
| **SCOPE** | ① 참고자료 근거 예산 → ② 하위 결과 요약(조건부)+대조+대체 → ③ 위저드 프롬프트에 실제 담당 → ④ Fix 탭 하위 구성 전달(풀스택) → ⑤ 실측 |

---

## 1. Overview

### 1.1 Design Goals

- 상한 이하 입력은 참고자료·하위 결과 모두 지금과 같은 문자열(회귀 0).
- 하위 결과 요약은 한 객체(`SubAgentAnswerCondenser`)가 맡고, 실패·위반은 모두 결정적 자르기로 끝난다(실행을 멈추지 않음).
- 수치 대조는 LLM 없는 순수 도메인 규칙으로 테스트한다.
- 프롬프트 생성기(위저드)와 composer(Fix 탭)는 "실제 담당 목록"이라는 같은 입력을 받는다.

### 1.2 확인한 사실

| 사실 | 위치 | 설계 영향 |
|---|---|---|
| 참고자료 상한 4,000 고정, 안 맞는 이전 산출 통째 드롭 | `domain/agent_builder/sub_agent_context_policy.py:38,126-145` | `_pick_within_budget` 를 `EvidenceBudgetPolicy.render` 로 교체 |
| 정책은 `TaskWithOriginStrategy.build` 에서 `feedback_prefixes` 만으로 생성 | `application/agent_builder/sub_agent_context.py:84` | 전략에 상한 전달 경로 추가 |
| 하위 결과는 `collect_sub_agent_answer` 후 바로 AIMessage | `workflow_compiler.py` `_wrap_sub_agent` | 그 사이에 condenser 호출(async 노드 안이라 await 가능) |
| 컴파일러는 선택 주입을 많이 받음(`evidence_budget_policy=None` 등) | `workflow_compiler.__init__` | `sub_agent_answer_condenser=None` 추가 — None 이면 현재 동작 |
| 보조 LLM 해석 도우미 | `application/llm_model/utility_llm_resolver.py` | 요약 모델 해석 재사용 |
| 내부 LLM 태그 | `domain/hallucination/grounding.py:24` `INTERNAL_LLM_TAG` | 요약 호출 config tags 에 필수 |
| 위저드 프롬프트 생성기는 요청·도구·의도·이력만 받음 | `compose_prompt_use_case.py:83`, `infrastructure/prompt_composer/adapter.py:202` | `roles` 인자 추가 → 페이로드에 "실제 담당" 블록 |
| 역할 계획은 `ctx.role_plan` 에 있음, 부록은 `RoleSplitPolicy.render_parent_appendix` | `agent_create_pipeline/use_case.py:396-427` | 같은 계획을 생성기 입력으로도 넘김 |
| Fix 탭 폼은 `subAgents: SubAgentConfig{ref_agent_id,name,description}[]` 를 이미 가짐 | `idt_front/src/types/agentBuilder.ts:49,219` | 그대로 compose 요청에 실음 |
| `ComposeCurrentConfig` 에 하위 필드 없음 | `application/agent_composer/schemas.py:9` | 선택 필드 `sub_agents` 추가 |

---

## 2. Architecture

### 2.0 Architecture Comparison

| Criteria | A: 인라인 | B: 포트·어댑터 | C: 요약기 1개 + 도메인 규칙 |
|---|:-:|:-:|:-:|
| 새 파일 | 0 | 5+ | 2 |
| 테스트 용이성 | 낮음(컴파일러 내부) | 높음 | 높음 |
| 복잡도 | 낮음 | 높음 | 중간 |

**Selected**: C.

### 2.1 Component Diagram

```
[C-1] TaskWithOriginStrategy.build
        └ SubAgentContextPolicy(reference_max_chars=settings) 
              └ EvidenceBudgetPolicy(max_chars).render([EvidenceItem(name, body)...])

[C-2] _wrap_sub_agent
        answer = collect_sub_agent_answer(...)
        answer = await condenser.condense(answer, worker_id, request_id)  ← condenser 없으면 그대로
          SubAgentAnswerCondenser
            ├ len <= max_chars → mode=raw (원문)
            ├ UtilityLLMResolver.llm() → ainvoke(tags=[INTERNAL_LLM_TAG]) with timeout
            │    └ NumericFidelityPolicy.check(source, summary) 위반 → mode=cut
            ├ 예외/타임아웃 → mode=cut + warning
            └ cut = EvidenceBudgetPolicy(max_chars).render(per-worker items)
          로그: original_chars, result_chars, mode, reason (본문 제외)

[B 위저드] agent_create_pipeline._run_prompt
        roles = [(r.name, r.description) for r in ctx.role_plan.roles] or ()
        ComposePrompt.compose(..., roles=roles, appendix=...)
          → generator.generate(..., roles=roles) → 페이로드 "실제 담당" 블록 + 규칙

[B Fix] FixAgentPanel → current_config.sub_agents=[{name, description}]
        → ComposeCurrentConfig.sub_agents → AgentComposer/AgentPlanner 현재 설정 블록에 "연결된 하위 에이전트" + 규칙
```

### 2.2 Dependencies

| Component | Depends On |
|---|---|
| SubAgentContextPolicy | EvidenceBudgetPolicy(domain) |
| SubAgentAnswerCondenser | UtilityLLMResolver, EvidenceBudgetPolicy, NumericFidelityPolicy, LoggerInterface |
| WorkflowCompiler | SubAgentAnswerCondenser(선택) |

---

## 3. Data Model / 규칙

DB·마이그레이션 변경 없음.

### 3.1 C-1 참고자료 (SubAgentContextPolicy)

- `DEFAULT_REFERENCE_MAX_CHARS` 를 12,000 으로, 생성자 `reference_max_chars` 는 설정값을 받는다.
- `_pick_within_budget` → `EvidenceBudgetPolicy(max_chars=reference_max_chars).render(items)` (items 는 시간순 다른 워커 산출).
- 출력 형식: 상한 이하면 지금과 같은 `[참고 자료 — …]` 형식 유지(동일성 테스트). 초과 시 각 항목 앞·뒤 보존 + `…(중간 N자 생략)…`. 기존 `TRUNCATED_NOTE` 경로는 제거.
- 반환 요약(`truncated`, 실린 글자 수)은 기존 필드 유지.

### 3.2 C-2 NumericFidelityPolicy (domain, 신규 `domain/agent_builder/numeric_fidelity.py`)

```python
class NumericFidelityPolicy:
    """요약에 원문에 없는 수치가 있는지 본다 (순수 규칙)."""
    @staticmethod
    def numbers(text: str) -> set[str]: ...   # 정규화: 쉼표 제거, 끝 0 소수점 정리, % 유지
    @classmethod
    def invented(cls, source: str, summary: str) -> list[str]: ...  # summary - source
```

- 대상: 2자리 이상 숫자, 소수, 백분율, 날짜형(2026-12-10, 2026.12.10, 2026/12/10, 20261210). 1자리 숫자(목록 번호 등)는 제외.
- 정규화: `1,234` == `1234`, `3.50` == `3.5`. 단위 변환(억↔조)은 하지 않는다 → 변환한 요약은 위반으로 보고 결정적 대체(안전 쪽).
- (v0.2, Act-1 G-1) 날짜는 구분자·8자리와 상관없이 `YYYY-MM-DD` 로 통일한다. 원문 날짜의 연·월·일 조각(0 채움·안 채움 모두)은 아는 수치로 친다 — 요약이 `12-09`, `2026년 11월` 로 줄여 써도 통과. `%` 유무는 같은 값으로 본다(원문 `2.52` ↔ 요약 `2.52%`). 실측 하위 답변 2건에서 위반이 17·28 → 4·0 으로 줄고, 남은 4는 요약기가 직접 센 건수(올바른 거부)였다.

### 3.3 C-2 SubAgentAnswerCondenser (application, 신규 `application/agent_builder/sub_agent_answer_condenser.py`)

```python
@dataclass(frozen=True)
class CondensedAnswer:
    text: str
    mode: Literal["raw", "summary", "cut"]
    reason: str          # "" | "invented_numbers" | "summary_too_long" | "empty_summary" | "timeout" | "error"
    original_chars: int

class SubAgentAnswerCondenser:
    def __init__(self, resolver: UtilityLLMResolver, logger, *, max_chars: int = 12000,
                 timeout_s: float = 30.0): ...   # 예산 정책은 내부에서 max_chars 로 생성
    async def condense(self, answer: str, parts: Sequence[tuple[str, str]],
                       worker_id: str, request_id: str) -> CondensedAnswer: ...
```

- (v0.2) `parts` 는 컴파일러가 `collect_sub_agent_parts(messages)` 로 구해 넘긴다 — condenser 가 LangChain 메시지를 몰라도 된다. 컴파일러 쪽은 `_condense_sub_agent_answer(messages, worker_id, request_id)` 로 분리하고, `_wrap_sub_agent(..., request_id="")` 키워드를 추가해 `_compile_sub_agent` 가 넘긴다.
- (v0.2, Act-1 G-3) 요약 호출은 `purpose_scope(RunPurpose.SUMMARIZER)` 로 감싸 `ai_llm_call.purpose=summarizer` 로 기록한다(감싸는 노드 supervisor 로 섞이지 않게).

| 상황 | 결과 | 로그 |
|---|---|---|
| `len(answer) <= max_chars` | raw(원문 그대로) | 없음 |
| 요약 성공·수치 대조 통과·요약 길이 ≤ max_chars | summary | info `sub_agent_answer_condensed mode=summary` |
| 요약에 원문에 없는 수치 | cut | warning `reason=invented_numbers`, 위반 개수만 |
| 요약이 max_chars 초과 | cut | warning `reason=summary_too_long` |
| 예외·타임아웃 | cut | warning `reason=timeout|error` + exception |

- 요약 프롬프트(시스템): "하위 담당의 작업 결과를 부모 에이전트가 쓸 수 있게 줄인다. 숫자·날짜·종목코드·회사명·고유명사·출처(URL·문서명)는 원문 그대로 옮긴다. 원문에 없는 수치를 만들지 않는다. (v0.2 G-2) 개수·합계·비율·기간처럼 원문에 적히지 않은 값을 새로 계산해 쓰지 않는다. 담당별 머리말 `[이름]` 을 유지한다. {max_chars}자 이내."
- 호출: `await asyncio.wait_for(llm.ainvoke(messages, config={"tags": [INTERNAL_LLM_TAG], "run_name": "sub_agent_answer_condense"}), timeout_s)`.
- cut 입력: `collect_sub_agent_answer` 가 쓰는 담당별 텍스트 → `EvidenceItem(name, text)` 로 `EvidenceBudgetPolicy.render`. 담당이 1명이면 단일 항목. (담당별 분리를 위해 `collect_sub_agent_answer` 옆에 `collect_sub_agent_parts(messages) -> list[tuple[name, text]]` 추가, 기존 함수는 이를 조립)
- 요약 원문에는 PII 마스킹이 공급자 GuardedLlm 으로 적용된다(llm-routing-hardcoded-openai).

### 3.4 B 위저드 — 실제 담당 목록을 생성 입력으로

- `PromptGeneratorPort.generate(..., roles: tuple[tuple[str, str], ...] = ())` — 기본 빈 값이면 지금과 동일.
- 어댑터 `_build_payload`: roles 가 있으면 페이로드에 블록 추가:
  ```
  [실제 담당 구성]
  - {name}: {description}
  규칙: roles(역할)와 본문에 위 목록에 없는 담당·하위 에이전트를 만들거나 언급하지 않는다. 결과물 작성은 이 에이전트(부모)가 직접 한다.
  ```
  roles 가 비면(역할 분담 없음) 규칙만: "하위 담당·위임 구성을 언급하지 않는다."
- `ComposePrompt.compose(..., roles=())` 인자 추가, `agent_create_pipeline._run_prompt` 가 `ctx.role_plan` 에서 전달. 부록(`render_parent_appendix`)은 그대로 유지.
- 결정적 후처리(없는 담당 문장 삭제)는 하지 않는다 — 자연어 판별이 불안정. SC-5 실측에서 지시 준수를 확인하고, 실패하면 Act 에서 결정.

### 3.5 B Fix 탭 — 하위 구성 전달

- 백엔드 `ComposeCurrentConfig.sub_agents: list[ComposeSubAgent] = Field(default_factory=list, max_length=10)`, `ComposeSubAgent{name: str(max 200), description: str(max 500)}`.
- `AgentComposer._build_current_config_block`·`AgentPlanner` 현재 설정 블록에 "연결된 하위 에이전트" 목록 + 규칙("프롬프트의 담당·위임 설명은 이 목록과 일치시킨다. 목록에 없는 담당을 쓰지 않는다. 목록이 비면 담당·위임을 언급하지 않는다").
- 프론트: `types/agentComposer.ts` `ComposeCurrentConfig.sub_agents?: {name, description}[]`, `FixAgentPanel.sendCompose` 가 `form.subAgents.map(({name, description}) => ...)` 를 싣는다.

---

## 4. API Specification

| Endpoint | 변경 |
|---|---|
| `POST /api/v1/agents/compose` | `current_config.sub_agents` 선택 필드 추가(없으면 기존 동작). 응답 변경 없음 |

다른 API·스키마 변경 없음.

---

## 5. UI/UX

화면 변경 없음(Fix 탭 요청 본문만). 

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| condenser 미주입 | 현재 동작(원문) |
| 요약 예외·타임아웃·위반·과다 길이 | 결정적 자르기 + warning, 실행 계속 |
| 보조 LLM 해석 실패 | (v0.2) 폴백 팩토리 None — 공급자가 모델을 못 주면 바로 예외 → cut + warning (llm-routing-hardcoded-openai 와 같은 방향, main 의 ChatOpenAI 직접 생성 개수 불변) |
| Fix 탭 sub_agents 누락 | 빈 목록 = 하위 없음 규칙 |

---

## 7. Security

- 요약 원문은 공급자 GuardedLlm 경유(PII 마스킹).
- 로그에 본문을 남기지 않는다(글자 수·모드·사유·위반 개수만).
- 요약 호출 INTERNAL_LLM_TAG → 사용자 스트림 미노출(계약 테스트).

---

## 8. Test Plan

### 8.1 테스트 케이스

| ID | 파일 | 케이스 | 기대 |
|---|---|---|---|
| P-1 | `tests/domain/agent_builder/test_sub_agent_context_policy.py` | 4,000자 이후 "당기순이익" 이 있는 긴 산출 1건, 상한 12,000 | 하위 입력에 당기순이익 포함 (SC-1) |
| P-2 | 같음 | 상한 초과 산출 3건 | 3건 모두 머리말 존재, 각 앞·뒤 보존, 생략 표기 |
| P-3 | 같음 | 상한 이하 | 수정 전과 같은 문자열 |
| P-4 | 같음 | 기본 상한 12,000(기존 `test_기본_상한은_4000` 기대 변경) | |
| N-1~5 | `tests/domain/agent_builder/test_numeric_fidelity.py` | 쉼표·소수·%·날짜 정규화, 1자리 제외, 새 수치 검출, 단위 변환은 위반 | |
| D-1 | `tests/application/agent_builder/test_sub_agent_answer_condenser.py` | 상한 이하 | raw, LLM 미호출 (SC-2) |
| D-2 | 같음 | 상한 초과·정상 요약 | summary, INTERNAL_LLM_TAG 포함 config |
| D-3 | 같음 | 요약에 새 수치 | cut + warning invented_numbers (SC-3) |
| D-4 | 같음 | 예외 / 타임아웃 | cut + warning (SC-4) |
| D-5 | 같음 | 요약이 max 초과 | cut |
| D-6 | 같음 | cut 결과가 담당별 머리말·앞뒤 보존 | |
| W-1 | `tests/application/agent_builder/test_workflow_compiler_sub_agent.py` | condenser 주입 시 부모 AIMessage 가 condensed text | |
| W-2 | 같음 | condenser 미주입 | 기존과 동일 |
| G-1 | `tests/application/prompt_composer/test_use_case.py` | roles 전달 → generator 가 roles 받음 | |
| G-2 | `tests/infrastructure/prompt_composer/…adapter` | roles 있으면 페이로드에 "실제 담당 구성" 블록, 없으면 "언급하지 않는다" 규칙 | |
| G-3 | `tests/application/agent_create_pipeline/test_use_case_roles.py` | role_plan 있으면 roles 전달, 없으면 빈 튜플 | |
| F-1 | `tests/application/agent_composer/test_agent_composer.py`·`test_agent_planner.py` | sub_agents 가 현재 설정 블록에 들어감 / 비면 "언급하지 않는다" | |
| F-2 | API 스키마 테스트 | sub_agents 선택 필드, 기존 요청 호환 | |
| F-3 | `idt_front/.../FixAgentPanel.test.tsx` | compose 요청에 `current_config.sub_agents` 포함 | |
| K-1 | 내부 태그 계약(기존 `INTERNAL_LLM_TAG` 계약 테스트 방식) | condenser 의 ainvoke 에 태그 | |

### 8.2 실측 (SC-5·SC-6)

- 대상: E2E ③ "삼성전자 최신 재무·공시·주가 분석 보고서" 위저드 → 역할 분담 에이전트 생성 → 실행.
- 수정 전(master 서버) 1회, 수정 후(worktree, TestClient 인프로세스) 1회. 보조 LLM 은 프로세스 env 로 Claude.
- 기록: 보고서에 당기순이익 포함 여부, 부모 LLM 입력 토큰·실행 비용, 참고자료·하위 결과 로그(모드·글자 수), 생성 프롬프트의 담당 이름 vs 실제 하위 이름.
- Fix 탭: 생성된 에이전트에 "프롬프트 간결하게" 1회 → 담당 이름 일치 확인.

---

## 9. Clean Architecture

| Component | Layer | Location |
|---|---|---|
| NumericFidelityPolicy | Domain | `domain/agent_builder/numeric_fidelity.py` (신규) |
| SubAgentContextPolicy | Domain | 기존 |
| SubAgentAnswerCondenser | Application | `application/agent_builder/sub_agent_answer_condenser.py` (신규) |
| collect_sub_agent_parts | Application | `sub_agent_result.py` |
| prompt generator roles | Application 포트 + Infrastructure 어댑터 | 기존 |
| ComposeSubAgent | Application schema | `agent_composer/schemas.py` |
| 설정·배선 | Config/DI | `config.py`·`main.py` |
| Fix 탭 | Frontend | `types/agentComposer.ts`, `FixAgentPanel.tsx` |

---

## 10. Conventions

- 새 설정(.env 변경 불필요): `sub_agent_reference_max_chars=12000`, `sub_agent_answer_max_chars=12000`, `sub_agent_answer_summary_timeout_seconds=30.0`.
- 함수 40줄 이하, 로그 LOG-001(exception= 포함), 프론트 prettier 일괄 적용 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/agent_builder/numeric_fidelity.py                       (신규)
idt/src/domain/agent_builder/sub_agent_context_policy.py               (수정)
idt/src/application/agent_builder/sub_agent_context.py                 (수정: 상한 전달)
idt/src/application/agent_builder/sub_agent_answer_condenser.py        (신규)
idt/src/application/agent_builder/sub_agent_result.py                  (수정: parts)
idt/src/application/agent_builder/workflow_compiler.py                 (수정: condenser 주입·호출)
idt/src/application/prompt_composer/compose_prompt_use_case.py, 포트    (수정: roles)
idt/src/infrastructure/prompt_composer/adapter.py                      (수정: 페이로드)
idt/src/application/agent_create_pipeline/use_case.py                  (수정: roles 전달)
idt/src/application/agent_composer/schemas.py, composer.py, planner.py (수정)
idt/src/config.py, idt/src/api/main.py                                 (수정)
idt_front/src/types/agentComposer.ts, components/agent-builder/fix/FixAgentPanel.tsx (수정)
+ 테스트 (§8.1)
```

### 11.2 Implementation Order

1. module-1 C-1: P-1~P-4 Red → SubAgentContextPolicy + 전략 상한 전달 → Green
2. module-2 C-2: N-1~5, D-1~6, W-1·W-2, K-1 Red → NumericFidelityPolicy·Condenser·parts·컴파일러 → main 배선·설정 → Green
3. module-3 B 위저드: G-1~G-3 Red → 포트·어댑터·use case → Green
4. module-4 B Fix 탭(풀스택): F-1·F-2 Red → 스키마·composer·planner → 프론트 F-3 Red → 타입·패널 → Green, api-contract-sync
5. module-5 회귀 + 실측(수정 전 기준은 module-1 시작 전 master 서버로 먼저 측정)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 참고자료 근거 예산 | `module-1` | C-1 | 8-12 |
| 하위 결과 요약기 | `module-2` | C-2 (도메인 대조·요약기·컴파일러·배선) | 15-20 |
| 위저드 담당 입력 | `module-3` | B 위저드 | 8-12 |
| Fix 탭 하위 전달 | `module-4` | B Fix(백+프론트) | 10-15 |
| 회귀·실측 | `module-5` | 전체 회귀, E2E ③ 전·후 | 10-15 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 0 | 수정 전 실측(기준선) — master 서버 | 5 |
| 1 | `--scope module-1,module-2` | 30 |
| 2 | `--scope module-3,module-4` | 25 |
| 3 | `--scope module-5` + Check | 25 |

작업은 worktree `wt/sub-agent-handoff-quality`(브랜치 `fix/sub-agent-handoff-quality`), 프론트 node_modules junction.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-10 | 초안: Option C, NumericFidelityPolicy·SubAgentAnswerCondenser 신규, 생성기 roles·composer sub_agents, 설정 3개 | 배상규 |
| 0.2 | 2026-12-11 | Check 반영: 날짜 통일·조각 인정·% 동치(G-1), 요약 지침 '새로 계산 금지'(G-2), purpose summarizer(G-3), condense(parts)·request_id·폴백 None·reason 값 정정(G-5~G-7·G-9) | 배상규 |
