# wizard-role-subagents Design Document

> **Summary**: 위저드 파이프라인에 `roles` 단계를 넣어 담당별 하위 에이전트 계획을 만들고(명시 요청 또는 기준 충족 시 제안), 확정된 계획을 스튜디오 저장 요청 `new_sub_agents` 로 보내 생성 UseCase 가 같은 트랜잭션에서 하위 에이전트를 먼저 만든 뒤 부모가 참조하게 한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **Planning Doc**: [wizard-role-subagents.plan.md](wizard-role-subagents.plan.md)
> **Base**: master `7477f268`

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 담당을 나눠 달라는 요청이 서브에이전트로 만들어지지 않아 요청대로의 에이전트가 나오지 않음 |
| **WHO** | P2 에이전트 소유자(위저드로 복잡한 업무 에이전트를 만드는 사람) |
| **RISK** | ① 하위 에이전트 일부만 저장되고 부모 실패(고아) ② 역할 계획이 도구를 잘못 배분 ③ 명시 없는 단순 요청까지 쪼개 예측성 저하 ④ 하위 에이전트 실행으로 실행 비용·지연 증가 ⑤ 서브에이전트 정책(최대 3·순환·깊이·권한) 우회 |
| **SUCCESS** | 삼성전자 요청에서 역할 카드(하위 2 + 부모 보고서) → 저장 1회로 하위 2개·부모 생성·참조, 실패 시 전부 롤백, 실행 시 부모가 하위에 위임해 보고서에 재무·시세 수치, 단순 요청 결과 불변, 회귀 0 |
| **SCOPE** | 위저드 파이프라인 `roles` 단계(백엔드) + 생성 요청 `new_sub_agents`·같은 트랜잭션 생성 + 위저드 역할 카드·스튜디오 서브에이전트 섹션 초안 표시(프론트). Fix 탭·사이드바 묶음·P1-3·P1-4 제외 |

---

## 1. Overview

### 1.1 Design Goals

- 담당 분담이 명시되면 위저드가 역할 계획을 보여 주고, 저장 한 번으로 하위 에이전트들과 부모가 함께 생긴다.
- 명시가 없으면 기준을 넘을 때만 제안하고, 그 외에는 지금과 똑같다(LLM 호출 수 불변).
- 하위 에이전트도 기존 생성 경로(권한·도구·서브에이전트 정책 검증)를 그대로 지난다.
- 생성은 요청 세션 한 트랜잭션 — 부분 저장 없음.

### 1.2 Design Principles

- 위저드 왕복은 기존 규약(정지 + 확정값 에코백)을 따른다: `tools_confirmed`/`intent_echo` 와 같은 방식으로 `roles_decided`/`roles`.
- 분할 판단·계획 검증·이름·부모 지침 부록은 domain 순수 정책, LLM 은 infrastructure 어댑터(실패 시 Null 로 강하 = 단계 degraded, 파이프라인은 분할 없이 진행).
- 모든 API 필드는 additive(기본값이면 기존 동작).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 프론트 순차 저장 | B: 전용 팀 생성 API | **C: 파이프라인 roles 단계 + 기존 생성 확장** |
|---|:-:|:-:|:-:|
| 트랜잭션 | ❌ 고아 가능 | ✅ | ✅ |
| 기존 검증 재사용 | ✅ | 부분 중복 | ✅ (하위도 `CreateAgentUseCase.execute`) |
| 변경 규모 | 프론트 위주 | 최대 | 중간(wizard-template-request 선례) |
| 위저드 규약 일관성 | — | 새 흐름 | 기존 정지·에코백 규약 그대로 |

**Selected**: C — 사용자 선택(2026-12-05).

### 2.1 Component Diagram

```
[위저드 프론트]
 description → intent → tools(확정) → documents → [roles 카드] → prompt → 스튜디오
                                              │ roles_proposed      │ prompt_ready(role_plan 에코)
[AgentCreatePipelineUseCase]                  │
 INTENT → TOOLS → ROLES(신규) → PROMPT → (CREATE → BIND: 논스톱 경로만)
                   │
                   ├─ RoleSplitPolicy.decide(request, confirmed tools)   (domain)
                   │     explicit | suggested | skip
                   ├─ RolePlannerPort.plan(...)  → LLMRolePlanner / NullRolePlanner (infra)
                   └─ RoleSplitPolicy.validate(plan, confirmed tools) → RolePlan (domain)
 PROMPT: compose(tool_ids = 부모 도구, appendix = RoleSplitPolicy.render_parent_appendix(plan))

[스튜디오 저장]  POST /api/v1/agents  { ..., tool_ids: 부모 도구, new_sub_agents: [...] }
[CreateAgentUseCase.execute]
 new_sub_agents → (각각) execute(child CreateAgentRequest) → child.agent_id
               → sub_agent_configs += SubAgentConfigRequest(ref_agent_id=child.agent_id, description)
               → 기존 부모 생성(SubAgentWorkerBuilder 검증) → save
 (같은 요청 세션 — 어느 단계든 예외면 전부 rollback)
```

### 2.2 Data Flow (위저드 왕복)

| 요청 | 입력 | 서버 | 응답 status |
|---|---|---|---|
| R1 | user_request, stop_after=tools | INTENT→TOOLS | `tools_proposed` (기존) |
| R2 | tools_confirmed, tool_ids, stop_after=prompt | TOOLS(확정)→**ROLES** | 분할/제안이면 **`roles_proposed`**(PROMPT 미실행), skip 이면 그대로 PROMPT → `prompt_ready` |
| R3 (roles_proposed 뒤) | R2 + `roles_decided=true`, `roles=[…]`(빈 배열 = 나누지 않기) | ROLES(에코 검증, LLM 0회)→PROMPT | `prompt_ready` + `role_plan` 에코 |

skip 경로는 R2 한 번으로 끝나 기존과 왕복 수·LLM 호출 수가 같다(SC-4·SC-7).

### 2.3 Dependencies

| Component | Depends On |
|---|---|
| `RoleSplitPolicy` (domain) | 없음(순수) |
| `LLMRolePlanner` (infra) | `LLMFactoryInterface`, 모델(프롬프트 생성기와 같은 설정), logger |
| 파이프라인 ROLES | `RoleSplitPolicy`, `RolePlannerPort`, 후보 리더(도구 이름·설명) |
| PROMPT | `ComposePromptUseCase.compose(appendix=…)` (신규 선택 인자) |
| `CreateAgentUseCase` | 자기 자신(하위 생성 재귀 1단) |

---

## 3. Data Model

### 3.1 domain (`src/domain/agent_create_pipeline/roles.py`, 신규)

```python
class RoleSplitMode(StrEnum):
    EXPLICIT = "explicit"     # 사용자가 담당 분담을 명시
    SUGGESTED = "suggested"   # 기준 충족 — 제안
    SKIP = "skip"

@dataclass(frozen=True)
class RoleDraft:
    name: str               # 담당 이름(≤ 40자), 예: "공시·재무 담당"
    description: str        # 역할 설명(≤ 500자) — 부모가 위임 판단에 쓰는 설명
    tool_ids: tuple[str, ...]   # 확정 도구의 부분집합, 1개 이상
    instruction: str        # 하위 에이전트 지침(≤ 4000자, 비어 있으면 안 됨)

@dataclass(frozen=True)
class RolePlan:
    mode: RoleSplitMode
    roles: tuple[RoleDraft, ...]        # 0~3
    parent_tool_ids: tuple[str, ...]    # 확정 도구 − 하위 배정 도구(결과물 도구 포함)
    note: str = ""                      # 합친 이유 등 화면 안내(FR-04)
```

### 3.2 RoleSplitPolicy 규칙

| 규칙 | 내용 |
|---|---|
| D1 명시 판단 | 요청 문장에 (담당·역할·분담·서브에이전트·하위 에이전트) 중 하나 **와** (나누·나눠·분담·맡기·맡겨·나눔) 중 하나가 있으면 EXPLICIT. 정규식 상수는 정책 클래스에 둔다 |
| D2 제안 기준 | EXPLICIT 가 아니고, 결과물 도구를 뺀 확정 도구 ≥ 3 **이고** 출처 ≥ 2 → SUGGESTED. 출처 = MCP 는 서버 id(`mcp:{server}:…`/`mcp_{server}…`), 내부 도구는 `"internal"` 하나 |
| D3 그 외 | SKIP (LLM 호출 0) |
| D4 결과물 도구 | `document_generator`·`document_extractor`·`excel_export`·`presentation_generator`·`image_generate` + 빌트인(위키) — 하위 배정 금지, 항상 부모 |
| D5 계획 검증 | 각 담당 도구는 (확정 도구 − 결과물 도구) 안에서만, 담당 간 중복 도구는 첫 담당만 유지, 도구 0개·지침 빈 담당은 제거, 3개 초과면 앞 3개 + note("요청한 담당 N개 중 3개로 합쳤습니다 — 서브에이전트는 최대 3개") |
| D6 담당 1개 이하 | 검증 후 담당이 1개 이하면 분할 의미 없음 → 계획 폐기(SKIP 처리, 단계 기록 reason 에 사유) |
| D7 부모 도구 | `parent_tool_ids` = 확정 도구 순서를 유지하며 하위 배정 도구 제외 |
| D8 하위 이름 | `f"{parent_name} · {role.name}"` 를 200자로 자름(저장 시 적용 — 부모 이름은 스튜디오에서 바뀔 수 있으므로 서버 생성 시 계산) |
| D9 부모 부록 | `render_parent_appendix(plan)` → `"## 담당 위임\n- {role.name}: {role.description}\n…\n각 담당의 결과를 모아 최종 결과물을 만든다."` (결정적 문자열) |
| D10 에코 신뢰 경계 | R3 에코 `roles` 도 D5 로 재검증(클라이언트 값을 그대로 믿지 않음). 빈 배열 = 나누지 않기 → mode 유지, roles=() |

### 3.3 API 스키마 (additive)

**요청 `AgentPipelineRequest`**
```python
roles_decided: bool = False      # true 면 roles 가 사용자 확정 값 — LLM 재계획 안 함
roles: list[RoleIn] = Field(default_factory=list, max_length=5)
class RoleIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    description: str = Field("", max_length=500)
    tool_ids: list[str] = Field(..., min_length=1, max_length=10)
    instruction: str = Field(..., min_length=1, max_length=4000)
```
**응답 `AgentPipelineResponse`**
```python
status: Literal["need_input", "tools_proposed", "roles_proposed", "prompt_ready", "created"]
role_plan: RolePlanOut | None = None   # roles_proposed: 제안 계획 / prompt_ready: 확정 계획 에코
class RolePlanOut(BaseModel):
    mode: Literal["explicit", "suggested"]
    roles: list[RoleIn]
    parent_tool_ids: list[str]
    note: str = ""
```
- `prompt_ready` 의 `final_tool_ids` 는 **부모 도구**(분할 시)로 내려간다.
- `PipelineStage.ROLES = "roles"` 추가, `STAGE_ORDER` 에 TOOLS 다음. skip 시 `StageRecord(ROLES, SKIPPED, reason)`.

**생성 요청 `CreateAgentRequest`**
```python
new_sub_agents: list[NewSubAgentRequest] | None = Field(None, max_length=3)
class NewSubAgentRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)        # 담당 이름(D8 로 접두)
    description: str = Field("", max_length=500)
    system_prompt: str = Field(..., min_length=1, max_length=4000)
    tool_ids: list[str] = Field(..., min_length=1, max_length=10)
```

### 3.4 CreateAgentUseCase 변경

```python
async def execute(self, request, request_id):
    if request.new_sub_agents:
        request = await self._create_new_sub_agents(request, request_id)
    ... (기존 그대로)

async def _create_new_sub_agents(self, request, request_id) -> CreateAgentRequest:
    existing = len(request.sub_agent_configs or [])
    if existing + len(request.new_sub_agents) > AgentBuilderPolicy.MAX_SUB_AGENTS:
        raise ValueError("서브 에이전트는 최대 3개까지 …")   # 하위 생성 전에 차단
    configs = list(request.sub_agent_configs or [])
    for spec in request.new_sub_agents:
        child = await self.execute(CreateAgentRequest(
            user_request=spec.description or spec.name,
            name=RoleSplitPolicy.child_name(request.name, spec.name),
            user_id=request.user_id, llm_model_id=request.llm_model_id,
            temperature=request.temperature, tool_ids=spec.tool_ids,
            system_prompt=spec.system_prompt, visibility="private",
        ), request_id)                      # new_sub_agents=None → 재귀 1단
        configs.append(SubAgentConfigRequest(ref_agent_id=child.agent_id,
                                             description=spec.description))
    return request.model_copy(update={"sub_agent_configs": configs, "new_sub_agents": None})
```
- 같은 리포지토리·세션 → 부모 실패 시 하위까지 롤백(`get_session` 의 `session.begin()`; 라우터는 모두 `HTTPException` 재던짐).
- 하위도 도구 권한(`ToolAccessDeniedError`)·이름·지침 검증을 받는다. 부모의 `SubAgentWorkerBuilder` 가 소유자=본인이라 가시성 통과.
- 파이프라인 논스톱 경로(`_run_create`)도 확정 계획이 있으면 `new_sub_agents` 를 채운다(위저드는 미사용이지만 계약 일관성).

### 3.5 ComposePromptUseCase 변경

`compose(..., appendix: str = "")` — 조립된 프롬프트 끝에 `\n\n{appendix}` 를 붙인 **뒤** 버전을 저장(화면·저장 버전 일치). 빈 문자열이면 기존과 동일.

---

## 4. API Specification

| Method | Path | 변경 |
|---|---|---|
| POST | `/api/v1/agents/pipeline` (+ `/stream`) | 요청 `roles_decided`·`roles`, 응답 status `roles_proposed`·`role_plan`, 단계 `roles` |
| POST | `/api/v1/agents` | 요청 `new_sub_agents` |

에러: `new_sub_agents` 수 초과·하위 도구 권한 없음·지침 빈 값 → 기존 422/403 경로(전부 롤백).

---

## 5. UI/UX Design (idt_front)

### 5.1 위저드 — RolesStep (신규 `pages/AgentCreateEntryPage/components/RolesStep.tsx`)

```
┌ 역할 분담 ───────────────────────────────────────────┐
│ (explicit) 요청하신 담당으로 나눴어요                    │
│ (suggested) 도구가 여러 곳에 걸쳐 있어요. 역할로 나눌까요? │
│ ┌ 공시·재무 담당 ──────────────────── [빼기] ┐           │
│ │ 최근 공시와 재무를 조사합니다                 │           │
│ │ [find_corp] [list_disclosures] [get_financials] │       │
│ └─────────────────────────────────────────┘           │
│ ┌ 시세 담당 ... ┐                                        │
│ ┌ 이 에이전트(결과 정리) ─ [문서생성기] ┐  ← parent_tool_ids │
│ note(합친 이유)                                         │
│            [나누지 않기]   [이대로 진행]                   │
└──────────────────────────────────────────────────────┘
```
- `WizardStep` 에 `'roles'` 추가. `applyResult`: `roles_proposed` → `roleProposal` 저장·`setStep('roles')`. `prompt_ready` 의 `role_plan` → `roleDrafts` 저장.
- [이대로 진행]: 남은 담당으로 R3(`roles_decided: true, roles`). 담당을 모두 빼거나 [나누지 않기] → `roles: []`.
- 진행 표시(`WizardProgress`): `roles` 단계는 status 가 skipped 가 아닐 때만 표시.
- 도구 칩 이름은 기존 ToolsStep 과 같은 카탈로그 표기를 재사용.

### 5.2 WizardResult → 스튜디오

- `WizardResult.roleDrafts?: RoleDraft[]` (`name, description, toolIds, instruction`).
- `wizardResultToForm`: `toolIds` 는 부모 도구(prompt_ready.final_tool_ids), `form.newSubAgents = roleDrafts`.
- `LeftConfigPanel` 서브에이전트 섹션: 기존 참조 목록 아래 `newSubAgents` 를 "저장 시 생성" 배지·도구 칩·[빼기]로 표시(편집 없음, FR-07). 개수 표시는 참조+초안 합계.
- 저장(`AgentBuilderPage` 생성 분기만): `new_sub_agents: form.newSubAgents.map(...)`. 편집(update) 경로는 초안 없음.
- 타입: `src/types/agentPipeline.ts`(RoleIn·RolePlanOut·status 확장), `src/types/agentBuilder.ts`(NewSubAgentDraft·폼 필드). `as const` 상수는 types 파일에(컴포넌트 export 금지 규칙).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 계획 LLM 실패·시간 초과·JSON 오류 | NullRolePlanner 처럼 빈 계획 → ROLES `degraded`("역할 계획 실패 — 나누지 않고 진행"), PROMPT 진행 |
| 검증 후 담당 ≤ 1 | 계획 폐기, ROLES `skipped`(reason), PROMPT 진행 |
| 에코 roles 검증 실패 항목 | 해당 담당 제거(D10), 남은 게 ≤ 1 이면 분할 없음 |
| 생성 중 하위 실패 | 예외 그대로 전파 → 422/403, 트랜잭션 롤백(부모·다른 하위 모두 없음) |
| 서브에이전트 수 초과 | 하위 생성 전 `ValueError` |

---

## 7. Security Considerations

- 하위 에이전트 도구도 생성 시 도구 권한 검증(`tool_access`)을 받는다 — 위저드 후보도 이미 허용 도구로 한정.
- 에코 `roles` 는 신뢰하지 않고 서버가 재검증(D10).
- 하위는 항상 `private`, 소유자 = 요청 사용자.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|---|---|---|
| Unit | `RoleSplitPolicy` | pytest |
| Unit | `LLMRolePlanner`(fake LLM, JSON 파싱·실패 강하) | pytest |
| Application | 파이프라인 ROLES(skip/explicit/suggested/echo/degraded) | pytest + fake 포트 |
| Application | `CreateAgentUseCase` new_sub_agents(성공·초과·하위 실패) | pytest |
| API | `POST /agents` 트랜잭션 롤백(하위 생성 후 부모 실패 주입 → 0건) | TestClient + sqlite |
| Front | RolesStep, applyResult 전이, wizardResultToForm, LeftConfigPanel 초안, 저장 payload | Vitest + RTL + MSW |
| 실런 | 삼성전자(명시) / ③ 담당 없음(제안) / ① 규정 상담(skip) 위저드 + 저장 + 실행 | 브라우저 + DB 확인 |

### 8.2 Unit — RoleSplitPolicy

| # | 시나리오 | 기대 |
|---|---|---|
| R-1 | "세 담당으로 나눠줘" | EXPLICIT |
| R-2 | "역할을 분담해서" / "서브에이전트로 나눠" | EXPLICIT |
| R-3 | "담당자에게 메일" (나누다 없음) | 명시 아님 |
| R-4 | DART 1 + KIS 2, 담당 언급 없음 | SUGGESTED |
| R-5 | tavily + data_analysis + excel_export | SKIP (결과물 제외 2개) |
| R-6 | 고객문의 MCP 4개(출처 1) | SKIP |
| R-7 | 검증: 결과물 도구 배정 → 부모로 이동 | 성립 |
| R-8 | 검증: 확정 밖 도구 제거, 중복 도구 첫 담당만 | 성립 |
| R-9 | 검증: 담당 4개 → 3개 + note | 성립 |
| R-10 | 검증 후 담당 1개 → 폐기 | 성립 |
| R-11 | parent_tool_ids 순서 유지 | 성립 |
| R-12 | child_name 200자 절단 / 부록 문자열 결정적 | 성립 |

### 8.3 Application / API

| # | 시나리오 | 기대 |
|---|---|---|
| P-1 | R2 skip(① 형태) | ROLES skipped, prompt_ready, 계획 LLM 0회, final_tool_ids 불변 |
| P-2 | R2 explicit | roles_proposed, PROMPT 미실행, role_plan.mode=explicit |
| P-3 | R2 suggested | roles_proposed, mode=suggested |
| P-4 | R3 echo roles | 계획 LLM 0회, compose(tool_ids=부모, appendix 포함), prompt_ready.role_plan 에코 |
| P-5 | R3 roles=[] | 분할 없음, 기존 prompt 와 같은 입력 |
| P-6 | 계획 LLM 실패 | ROLES degraded, prompt_ready |
| C-1 | new_sub_agents 2개 | 하위 2개 저장(이름 접두·private·도구), 부모 워커에 sub_agent 2개 |
| C-2 | 기존 참조 2 + 새 2 | ValueError, 저장 0 |
| C-3 | 두 번째 하위 도구 권한 없음 | 예외, 저장 0(같은 세션) |
| C-4 | new_sub_agents 미전송 | 기존과 동일 |
| T-1 | API: 하위 생성 후 부모 검증 실패 주입 | 응답 4xx, DB 에이전트 0건 증가 |

### 8.4 Front

| # | 시나리오 |
|---|---|
| F-1 | roles_proposed → RolesStep 렌더(explicit/suggested 문구, 부모 카드, note) |
| F-2 | 담당 빼기 → [이대로 진행] 요청 body 에 남은 roles |
| F-3 | [나누지 않기] → roles: [] |
| F-4 | prompt_ready.role_plan → WizardResult.roleDrafts → 폼 newSubAgents |
| F-5 | LeftConfigPanel "저장 시 생성" 표시·빼기 |
| F-6 | 생성 저장 payload new_sub_agents, 편집 저장엔 없음 |
| F-7 | skip 응답(roles 단계 없음)은 기존 화면 흐름 그대로 |

### 8.5 실런 (SC-1~6)

- 삼성전자 명시 요청 → 카드(하위 2 + 부모 문서생성기) → 스튜디오 → 문서 유형 수동 설정 → 저장 → DB: 하위 2(private, 이름 접두) + 부모 sub_agent 2 → 실행: 하위 위임 step·보고서 수치·비용/시간 기록.
- 같은 요청을 "담당" 없이 → 제안 카드 → [나누지 않기] → 결과가 기존과 동일.
- ① 규정 상담 → roles 단계 없음.
- 4 담당 요청 → 3 + note.

---

## 9. Clean Architecture

### 9.4 Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `RoleSplitMode`·`RoleDraft`·`RolePlan`·`RoleSplitPolicy` | Domain | `src/domain/agent_create_pipeline/roles.py` |
| `RolePlannerPort` | Domain(인터페이스) | `src/domain/agent_create_pipeline/interfaces.py` |
| `LLMRolePlanner`·`NullRolePlanner`·프롬프트 | Infrastructure | `src/infrastructure/agent_create_pipeline/role_planner.py` |
| ROLES 단계 | Application | `src/application/agent_create_pipeline/use_case.py` |
| `new_sub_agents` 처리 | Application | `src/application/agent_builder/create_agent_use_case.py` |
| `appendix` | Application | `src/application/prompt_composer/compose_prompt_use_case.py` |
| 스키마·DI | Interfaces | `src/interfaces/schemas/agent_pipeline.py`, `src/application/agent_builder/schemas.py`, 라우터, `main.py` |

---

## 10. Coding Convention Reference

- 백엔드: 함수 ≤ 40줄·중첩 ≤ 2, print 금지, 설정 하드코딩 금지(계획 모델·timeout 은 config), ruff 는 수정 파일 목록만.
- 프론트: `as const` 는 `src/types/*.ts`, 컴포넌트 파일 런타임 상수 export 금지, MSW `formData()` 금지, prettier 금지, 회귀는 `--no-file-parallelism`.
- 주석: `# Design Ref: wizard-role-subagents §x`.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/agent_create_pipeline/roles.py                     (신규)
idt/src/domain/agent_create_pipeline/interfaces.py                (RolePlannerPort)
idt/src/domain/agent_create_pipeline/stages.py                    (ROLES)
idt/src/domain/agent_create_pipeline/policies.py                  (stages_to_run 등 ROLES 반영)
idt/src/infrastructure/agent_create_pipeline/role_planner.py      (신규)
idt/src/application/agent_create_pipeline/use_case.py, events.py
idt/src/application/prompt_composer/compose_prompt_use_case.py    (appendix)
idt/src/application/agent_builder/schemas.py, create_agent_use_case.py
idt/src/interfaces/schemas/agent_pipeline.py, src/api/routes/agent_pipeline_router.py, src/api/main.py
idt_front/src/types/agentPipeline.ts, types/agentBuilder.ts
idt_front/src/pages/AgentCreateEntryPage/index.tsx, components/RolesStep.tsx(신규), WizardProgress.tsx
idt_front/src/store/agentDraftStore.ts, utils/wizardResultToForm.ts
idt_front/src/components/agent-builder/LeftConfigPanel.tsx, pages/AgentBuilderPage/index.tsx
```

### 11.2 Implementation Order

1. domain 정책·VO(R-1~12) → 2. 플래너 어댑터 → 3. 파이프라인 ROLES·스키마·appendix(P-1~6) → 4. 생성 new_sub_agents(C-1~4, T-1) → 5. 프론트 계약·RolesStep·폼·저장(F-1~7) → 6. 실런·화면·회귀

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 역할 정책 | `module-1` | domain roles.py + 포트 + R 테스트 | 10-15 |
| 플래너·파이프라인 | `module-2` | LLM 어댑터, ROLES 단계, 스키마, appendix, DI + P 테스트 | 20-25 |
| 생성 확장 | `module-3` | new_sub_agents + C·T 테스트 | 10-15 |
| 프론트 | `module-4` | 타입·RolesStep·전이·폼·LeftConfigPanel·저장 + F 테스트 | 20-30 |
| 실측 | `module-5` | 위저드 실런 3종·저장·실행·회귀(백엔드·프론트) | 15-20 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 1 | `module-1,module-2` | 35 |
| 2 | `module-3,module-4` | 40 |
| 3 | `module-5` + analyze | 25 |

작업 공간: worktree `../wt/wizard-role-subagents`(백엔드·프론트, `idt_front/node_modules` junction, 정리 시 junction 먼저 제거), `.env`·`samples` 복사.

---

## 12. v0.2 구현 반영 (Do·Check 결과)

구현과 다른 부분은 아래가 우선한다.

| 항목 | v0.1 | v0.2 (구현) | 이유 |
|------|------|-------------|------|
| 논스톱 경로 (§3.4) | 논스톱 CREATE 도 new_sub_agents 를 채움 | ROLES 는 위저드(stop_after 있음)에서만 실행. `stages_to_run(None)` 은 ROLES 제외 | 논스톱 회귀 잠금(FR-B09) 유지 |
| 계획 LLM 모델 (§2.3) | 프롬프트 생성기와 같은 모델 | 도구 추천용 경량 모델(`_build_tool_selector_llm_model`) + Null 폴백 | 지연·비용, 실측에서 계획 품질 충분 |
| roles=[] 에코 (D10) | mode 유지 + 빈 담당 | plan None, ROLES skipped "나누지 않기" | 결과 동일, 분할 없음 표현 단순화 |
| 부모 전용 도구 (D4) | 결과물 도구 + 위키 | + `internal:internal_document_search`(KNOWLEDGE_TOOL_ID) | Check G-1: KB 설정은 부모에만 붙음 |
| 담당별 도구 수 | 상한 없음 | `MAX_TOOLS_PER_ROLE = 10`, 넘친 도구는 부모 | Check G-6: RoleIn·NewSubAgentRequest 상한과 일치 |
| 스튜디오 서브에이전트 선택 창 | 기존 참조만 3개 상한 | 기존 참조 + "저장 시 생성" 초안 합계로 3개 상한 | Check G-8 |
| 초안 필드명 (§5.2) | `instruction` | 프론트 `NewSubAgentDraft.systemPrompt` (요청 시 `system_prompt`) | 저장 요청 필드와 맞춤 |
| T-1 (§8.3) | TestClient 롤백 | UseCase + sqlite `session.begin()` 경계 테스트 + 실측 실패 주입(422·고아 0) | 라우터 조립 비용 대비 같은 경계 검증 |
| 하위 결과 전달 (추가 A-1) | (없음) | 하위 그래프의 워커 산출 전부를 워커별 최신·첫 등장 순 `[워커]` 머리말로 이어 부모에 전달(`sub_agent_result.py`) | module-5 SC-3: 마지막 메시지 1개만 전달돼 재무 수치 누락 |
| 의도 판정 실패 (추가 A-2) | (없음) | 위저드에서 intent degraded → status `intent_failed` 정지, 화면 실패 카드 + [다시 시도](직전 요청 재전송)·[직접 만들기]. 논스톱·재사용 의도는 기존대로 | 사용자 A안: LLM 장애 시 빈 추천으로 넘어가지 않음 |

이월: 이어 붙인 하위 결과 길이 상한(A-1), 하위 생성 시 viewer_role 전달(G-7), `mcp_{server}` 출처 인식(G-5), 편집 저장에 new_sub_agents 없음 테스트(F-6).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 초안 — C안, 제안 기준(결과물 제외 도구 3↑ + 출처 2↑), 위저드 왕복 R2/R3, 생성 재귀 1단 | 배상규 |
| 0.2 | 2026-12-06 | §12 구현 반영 — 논스톱 제외·경량 모델·문서 검색 부모 전용·담당별 도구 10개·초안 상한·하위 결과 전체 전달·intent_failed | 배상규 |
