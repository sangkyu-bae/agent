# wizard-existing-subagent-recommend Design Document

> **Summary**: 위저드 TOOLS 단계에서 접근 가능한 기존 에이전트의 이름·설명만으로 하위 후보를 고르고, 사용자가 체크한 것을 역할 분담·위임 부록·스튜디오 저장(`sub_agent_configs`)까지 잇는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-11
> **Status**: Draft
> **Planning Doc**: [wizard-existing-subagent-recommend.plan.md](../../01-plan/features/wizard-existing-subagent-recommend.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드가 기존 에이전트를 모르고 하위 에이전트를 항상 새로 만든다 |
| **WHO** | 자연어로 에이전트를 만드는 사용자(P2 운영자·일반 사용자), 공개 에이전트를 만든 운영자 |
| **RISK** | 이름·설명만으로 판단해 엉뚱한 에이전트를 추천(오탐), 참조한 원본이 나중에 바뀌거나 삭제됨 |
| **SUCCESS** | 맞는 에이전트가 있는 요청에서 추천 적중, 맞는 것이 없는 요청에서 추천 0건, 논스톱 결과 불변 |
| **SCOPE** | 백엔드 TOOLS 단계 추천 + ROLES 연동 + 생성 요청 전달 / 프론트 도구 카드 묶음 — 한 PR |

---

## 1. Overview

### 1.1 Design Goals

- 파이프라인 단계(`PipelineStage` 6개)와 정지 지점을 바꾸지 않는다 — wire 계약 불변.
- 권한 규칙을 새로 만들지 않는다 — 후보는 `ListAvailableSubAgentsUseCase`, 저장 검증은 `SubAgentWorkerBuilder`가 그대로 맡는다.
- 저장 경로를 새로 만들지 않는다 — 위저드는 결과를 스튜디오 폼 `subAgents`에 넣고, 스튜디오가 기존처럼 `sub_agent_configs`로 저장한다.
- 매칭 실패는 "추천 없음"이다. TOOLS 단계 상태에 영향을 주지 않는다.

### 1.2 Design Principles

- LLM에는 요청 단위 번호(`a1`…)만 보여 주고 서버가 id로 되돌린다([[llm-id-selection-contract]]).
- 위저드 왕복은 stateless — 사용자가 확정한 기존 에이전트 id를 에코로 받고 서버가 접근 가능 목록과 다시 대조한다([[stateless-hitl-clarification]]).
- 사람이 확인하는 기능은 위저드 전용(논스톱 회귀 잠금).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| 기준 | A: 최소 변경 | B: 새 단계 | **C: 실용 균형** |
|------|:-:|:-:|:-:|
| 방식 | 프론트가 별도 매칭 API 호출 후 스튜디오로 전달 | `AGENTS` 단계 추가(7단계) | TOOLS 단계 안에서 매처를 셀렉터와 병렬 실행 |
| ROLES 중복 제거·위임 부록(FR-07·09) | ✗ | ✓ | ✓ |
| wire 계약 변경 | 새 API | `steps[]` 7개·진행바 변경 | 응답 필드 추가만 |
| 논스톱 회귀 위험 | 없음 | 중 | 없음(`stop_after=tools` 첫 호출에서만 실행) |
| 신규 파일 | 2 | 6+ | 4 |

**Selected**: C — 사용자 선택(2026-12-11). Plan FR 전부를 덮으면서 단계·저장 경로를 건드리지 않는다.

### 2.1 Component Diagram

```
POST /api/v1/agents/pipeline (stop_after=tools, tools_confirmed=false)
  TOOLS ─┬─ ToolSelector.select(...)                     (기존)
         └─ SubAgentCandidateReader.list_for_user(user)  (신규, ListAvailableSubAgentsUseCase 래핑)
              → SubAgentMatchPolicy.prepare_candidates   (자기 제외·정렬·상한)
              → SubAgentMatcherPort.match(request, cands) (신규 LLM 1회, 번호 a1…)
              → SubAgentMatchPolicy.resolve              (번호→id, 상한 3)
  → tools_proposed + sub_agent_suggestions[]

POST ... (tools_confirmed=true, existing_sub_agents=[{agent_id, task}], stop_after=prompt)
  ROLES ─ _confirm_existing: echo ∩ 접근 가능 목록 → ctx.existing_sub_agents
        ─ RolePlanner.plan(covered=existing, max_roles=3-len(existing))
  PROMPT ─ 위임 부록 = 새 담당 + 기존 에이전트
  → prompt_ready + existing_sub_agents[] (확정본)

스튜디오 저장 → form.subAgents → sub_agent_configs (기존 검증·권한·깊이·합계 3)
```

### 2.2 Data Flow

요청 문장 → (TOOLS) 후보 읽기 → 이름·설명만 LLM → 추천 ≤3 → 도구 카드 체크 묶음(기본 해제) → 확정 에코 → 서버 재검증 → 역할 계획기 "이미 맡은 일" + 위임 부록 → `WizardResult.existingSubAgents` → 스튜디오 `form.subAgents` → `sub_agent_configs` 저장.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `AvailableSubAgentCandidateReader` | `ListAvailableSubAgentsUseCase` | 권한 범위 후보(본인·부서·전체 공개, 상한 200) |
| `LLMSubAgentMatcher` | `LLMFactoryInterface`, 셀렉터 경량 모델(`_build_tool_selector_llm_model`) | 매칭 LLM 1회 |
| `AgentCreatePipelineUseCase` | 위 두 포트(선택 주입, 미주입 = 기존 동작) | 오케스트레이션 |
| `LLMRolePlanner` | `covered` 입력 추가 | 같은 일의 새 담당 금지 |

---

## 3. Data Model

DB 변경 없음(마이그레이션 0). 도메인 값 객체만 추가한다.

### 3.1 Entity Definition (domain/agent_create_pipeline/sub_agent_match.py)

```python
@dataclass(frozen=True)
class SubAgentCandidateRef:
    agent_id: str
    name: str
    description: str
    source_type: str          # owned | department | public

@dataclass(frozen=True)
class SubAgentSuggestion:
    agent_id: str
    name: str
    description: str
    source_type: str
    task: str                 # 이 에이전트에 맡길 일 한 줄 (≤200자)

@dataclass(frozen=True)
class SubAgentPick:          # 매처 원시 출력(번호 기준)
    alias: str                # "a1"
    task: str

@dataclass(frozen=True)
class SubAgentMatchResult:
    picks: tuple[SubAgentPick, ...] = ()
    degraded: bool = False
    reason: str | None = None
```

### 3.2 SubAgentMatchPolicy

| 메서드 | 규칙 |
|--------|------|
| `should_match(stop, tools_confirmed)` | `stop is PipelineStop.TOOLS and not tools_confirmed` — 첫 도구 추천 호출에서만 |
| `prepare_candidates(cands, exclude_ids)` | 삭제·자기 자신 제외 → 정렬(owned → department → public, 원 순서 유지) → 상한 `MAX_PROMPT_CANDIDATES=100`, 설명 `DESCRIPTION_PREVIEW=160`자 |
| `alias_book(cands)` | `a1…aN` ↔ agent_id |
| `resolve(result, book)` | 후보 밖 번호·중복 버림, `task` 공백이면 버림, 200자 절단, 최대 `MAX_SUGGESTIONS=3` |
| `confirm_echo(echo, accessible)` | 접근 가능 목록에 있는 id만, 중복 제거, 최대 3. 이름·설명은 서버 값으로 다시 채움(에코 신뢰 안 함). `task`는 에코 값(≤200자, 공백이면 서버 description) |
| `role_budget(existing_count)` | `RoleSplitPolicy.MAX_ROLES - existing_count`. 2 미만이면 새 담당 계획 생략 |

---

## 4. API Specification

### 4.1 Endpoint List

변경 엔드포인트: `POST /api/v1/agents/pipeline`, `POST /api/v1/agents/pipeline/stream` (요청·응답 필드 추가, 하위 호환).

### 4.2 Detailed Specification

**요청 추가 필드** (`src/interfaces/schemas/agent_pipeline.py`)

```python
class ExistingSubAgentIn(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=36)
    task: str = Field("", max_length=200)

class AgentPipelineRequest(...):
    existing_sub_agents: list[ExistingSubAgentIn] = Field(default_factory=list, max_length=3)
```

**응답 추가 필드**

```python
class SubAgentSuggestionOut(BaseModel):
    agent_id: str
    name: str
    description: str
    source_type: str     # owned | department | public
    task: str

class AgentPipelineResponse(...):
    sub_agent_suggestions: list[SubAgentSuggestionOut] = []   # tools_proposed 에서만 채움
    existing_sub_agents: list[SubAgentSuggestionOut] = []     # roles_proposed / prompt_ready: 서버 확정본
```

미지정 시 기존 응답과 동일(빈 배열). SSE `pipeline_result` payload에도 그대로 실린다.

**매처 LLM 출력 계약** (시스템 프롬프트에 예시 포함)

```json
{"matches": [{"id": "a1", "task": "○○규정에서 해당 조항을 찾아 요약"}]}
```
맞는 것이 없으면 `{"matches": []}`.

---

## 5. UI/UX Design

### 5.1 Screen Layout (위저드 도구 카드)

```
┌ 추천 도구 ───────────────────────────────┐
│ [x] 문서 검색  [x] 엑셀 …                 │
│ ▸ ○○ 도구 3개 더 보기 (SameServerSuggestions)│
├ 쓸 만한 기존 에이전트 ────────────────────┤
│ [ ] 여신규정 담당   [내 것]                │
│     여신 내규 조항을 찾아 답한다            │
│     맡길 일: 규정 조항 확인                 │
│ [ ] 리스크 검토 담당 [부서 공개]           │
│ 체크하면 하위 에이전트로 붙습니다.         │
│ 원본이 바뀌면 이 에이전트 동작도 바뀝니다. │
└────────────────────────────────────────┘
```

- 추천 0건이면 섹션 자체를 숨긴다.
- 기본은 체크 해제(사용자 결정 2026-12-11).
- 도구 확정 이후에는 체크 상태를 바꿀 수 없다(같은 서버 묶음과 같은 규칙: 확정 후 숨김 → 확정 목록 요약 한 줄 "기존 에이전트 n개 연결").

### 5.2 User Flow

요청 입력 → 도구 카드(+기존 에이전트 체크) → [도구 확정] → (문서/역할 카드) → 프롬프트 → [스튜디오로] → 스튜디오 하위 목록에 기존 에이전트 표시 → 저장.

### 5.3 Component List

| Component | Location | 역할 |
|-----------|----------|------|
| `ExistingAgentSuggestions` | `src/pages/AgentCreateEntryPage/components/` | 체크 묶음(신규) |
| `ToolsStep` | 같은 폴더 | 묶음 배치, 체크 상태 props 전달 |
| `RolesStep` | 같은 폴더 | 상단에 "기존 에이전트가 맡는 일" 읽기 전용 줄 |
| `AgentCreateEntryPage` | `index.tsx` | 상태(`subAgentSuggestions`, `selectedExistingIds`), 에코, handoff |
| `wizardResultToForm` | `src/utils/` | `existingSubAgents` → `form.subAgents` |

### 5.4 Page UI Checklist

- [ ] 추천 있을 때만 "쓸 만한 기존 에이전트" 제목 표시
- [ ] 항목마다 체크박스(기본 해제)·이름·설명·맡길 일·출처 배지(내 것/부서 공개/전체 공개)
- [ ] 참조 안내 문구 1줄
- [ ] 도구 확정 요청에 체크한 항목만 `existing_sub_agents`로 전송
- [ ] 역할 카드 상단에 기존 에이전트 이름 목록(있을 때만)
- [ ] 스튜디오 진입 시 하위 에이전트 목록에 기존 에이전트가 들어 있음

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 후보 조회 실패 | 리더가 빈 튜플 + warning 로그 → 추천 없음. TOOLS 상태 불변 |
| 후보 0건 | LLM 호출 없이 추천 없음 |
| 매처 LLM 실패·시간 초과(`AGENT_PIPELINE_SUBAGENT_MATCHER_TIMEOUT_SEC`, 기본 20초)·파싱 실패 | `degraded=True` → 추천 없음, warning 로그. TOOLS 상태 불변 |
| 에코에 접근 불가·삭제된 id | 조용히 버리고 info 로그(`dropped_ids`). 422 아님 |
| 기존+새 담당 합계 3 초과 | `role_budget`로 새 담당 수를 줄이고 note "기존 에이전트 n개를 포함해 하위는 최대 3개입니다" |
| 저장 시 중첩 깊이·순환 위반 | 기존 `SubAgentWorkerBuilder` 422 그대로(드묾 — 후보가 손자까지 가진 경우) |

---

## 7. Security Considerations

- 후보는 요청 사용자 기준 `list_accessible(scope="all")` — 다른 부서 department·남의 private는 후보·추천·확정 어디에도 없다.
- 에코는 접근 가능 목록과 대조, 이름·설명은 서버 값 사용(에코 신뢰 안 함).
- 저장 시 `VisibilityPolicy.can_access` 재검증(기존).
- 매처 프롬프트에는 이름·설명만 — 남의 에이전트 지침·도구는 LLM에 보내지 않는다.

**알려진 한계(범위 밖, 기존 동작)**: 실행 시 `workflow_compiler`는 참조 원본이 삭제되면 `ValueError("서브 에이전트를 찾을 수 없습니다")`로 부모 실행 전체가 실패하고, 원본이 private로 바뀌어도 실행은 계속된다. 수동으로 붙인 하위에도 같은 동작이다. 후속 후보로 기록한다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위(domain) | `SubAgentMatchPolicy` 전 메서드 | pytest |
| 단위(infra) | `LLMSubAgentMatcher` 파싱·실패·프롬프트 계약 | pytest + 가짜 LLM |
| 단위(app) | 파이프라인 유스케이스 분기·에코·역할 예산·부록 | pytest |
| API | 라우터 직렬화·하위 호환 | pytest TestClient |
| 프론트 | 컴포넌트·페이지·handoff | Vitest + RTL + MSW |

### 8.2 L1: API Test Scenarios

| # | 요청 | 기대 |
|---|------|------|
| 1 | `stop_after=tools`, 매처 가짜가 a1 반환 | `sub_agent_suggestions` 1건, id 되돌림 |
| 2 | 매처가 `[]` 반환 | 빈 배열, TOOLS ok |
| 3 | 매처 예외 | 빈 배열, TOOLS 상태 셀렉터 결과 그대로 |
| 4 | 논스톱(stop 없음) | 매처 미호출, 응답 필드 빈 배열 |
| 5 | `tools_confirmed=true` | 매처 미호출 |
| 6 | `existing_sub_agents`에 접근 불가 id | 확정본에서 빠짐 |
| 7 | 기존 2개 확정 + 명시 분담 | 역할 계획기 `max_roles=1` → 새 담당 계획 생략, note |
| 8 | 기존 1개 확정, `stop_after=prompt` | compose `appendix`·`roles`에 기존 에이전트 포함 |
| 9 | 필드 없는 기존 요청 | 기존 응답과 동일(회귀) |

### 8.3 L2: UI Action Test Scenarios

| # | 동작 | 기대 |
|---|------|------|
| 1 | `tools_proposed`에 추천 2건 | 섹션 표시, 2건 모두 체크 해제 |
| 2 | 추천 0건 | 섹션 없음 |
| 3 | 1건 체크 후 도구 확정 | 요청 body `existing_sub_agents` 1건 |
| 4 | prompt_ready 후 스튜디오로 | `form.subAgents`에 1건(ref_agent_id·name·description=task) |
| 5 | 역할 카드 | 기존 에이전트 이름 줄 표시 |

### 8.4 L3: E2E (실 LLM, 크레딧 확보 후)

- SC-1: 로컬에 "여신규정 담당"류 에이전트 3~5개를 만들고, 맞는 요청 5건 → 4건 이상 추천.
- SC-2: 무관한 요청 5건 → 추천 0건.
- SC-4: 기존 1개 체크해 저장 → 실행 → 부모 답변에 하위 결과 포함.

### 8.5 Seed Data

로컬 DB에 공개·부서 공개·private(남의 것) 에이전트를 1개씩 이상. 이름·설명이 모호한 에이전트("테스트") 1개 포함(오탐 확인용).

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `SubAgentCandidateRef`·`SubAgentSuggestion`·`SubAgentMatchPolicy` | Domain | `src/domain/agent_create_pipeline/sub_agent_match.py` |
| `SubAgentMatcherPort`·`SubAgentCandidateReaderPort` | Domain | `src/domain/agent_create_pipeline/interfaces.py` |
| `AvailableSubAgentCandidateReader` | Application | `src/application/agent_create_pipeline/sub_agent_candidates.py` |
| 유스케이스 변경 | Application | `src/application/agent_create_pipeline/use_case.py` |
| `LLMSubAgentMatcher`·`NullSubAgentMatcher` | Infrastructure | `src/infrastructure/agent_create_pipeline/sub_agent_matcher.py` |
| 요청·응답 스키마, 직렬화 | Interfaces | `src/interfaces/schemas/agent_pipeline.py`, `src/api/routes/agent_pipeline_router.py` |
| 조립 | Composition | `src/api/main.py` `_build_pipeline_sub_agent_matcher` |

domain은 LLM·DB를 모른다. 매처 프롬프트·파싱은 infra, 번호 되돌림·상한·에코 검증은 domain Policy.

---

## 10. Coding Convention Reference

### 10.3 Environment Variables

| Variable | 기본 | 위치 |
|----------|------|------|
| `AGENT_PIPELINE_SUBAGENT_MATCHER_TIMEOUT_SEC` | 20 | `agent_create_pipeline_config.py` |

모델은 셀렉터 경량 모델을 공유한다(새 모델 설정 없음). 미구성 시 `NullSubAgentMatcher`(항상 빈 결과).

### 10.4 This Feature's Conventions

- 함수 40줄·if 중첩 2단 이하. `_run_tools`가 길어지므로 매칭은 `_match_sub_agents(ctx)`로 분리하고 `asyncio.gather`로 셀렉터와 병렬 실행.
- 포트 계약: 매처·리더 모두 **예외 금지**(역할 계획기·후보 리더와 같은 규칙).
- 파이프라인 LLM 호출은 채팅 스트림을 타지 않으므로 역할 계획기와 같게 태그 없이 호출한다. Plan FR-10의 `INTERNAL_LLM_TAG`는 해당 없음으로 정정(채팅 경로가 아님).
- 매처 시스템 프롬프트 계약 테스트: 출력 예시에 `matches`·`id`·`task` 키, "맞는 것이 없으면 빈 목록" 문장, "이름·설명만 보고 판단" 문장 포함.
- 프론트: 상수 export는 `src/types/*.ts`, prettier 실행 금지, MSW `formData()` 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/agent_create_pipeline/sub_agent_match.py        (신규)
idt/src/domain/agent_create_pipeline/interfaces.py             (포트 2개 추가)
idt/src/domain/agent_create_pipeline/roles.py                  (validate max_roles, 부록에 기존 에이전트)
idt/src/domain/agent_create_pipeline/interfaces.py RolePlannerPort.plan(covered=…)  (인자 추가)
idt/src/application/agent_create_pipeline/sub_agent_candidates.py (신규)
idt/src/application/agent_create_pipeline/use_case.py
idt/src/infrastructure/agent_create_pipeline/sub_agent_matcher.py (신규)
idt/src/infrastructure/agent_create_pipeline/role_planner.py   (covered 프롬프트 블록)
idt/src/infrastructure/config/agent_create_pipeline_config.py  (타임아웃)
idt/src/interfaces/schemas/agent_pipeline.py
idt/src/api/routes/agent_pipeline_router.py
idt/src/api/main.py
idt_front/src/types/agentPipeline.ts
idt_front/src/store/agentDraftStore.ts (WizardResult.existingSubAgents)
idt_front/src/utils/wizardResultToForm.ts
idt_front/src/pages/AgentCreateEntryPage/index.tsx
idt_front/src/pages/AgentCreateEntryPage/components/ExistingAgentSuggestions.tsx (신규)
idt_front/src/pages/AgentCreateEntryPage/components/ToolsStep.tsx
idt_front/src/pages/AgentCreateEntryPage/components/RolesStep.tsx
idt_front/src/mocks/handlers (파이프라인 응답 필드)
```

### 11.2 Implementation Order

1. [ ] domain 값 객체·Policy·포트 (테스트 먼저)
2. [ ] 역할 정책: `validate(..., max_roles)`, `render_parent_appendix(plan, existing)` — plan 없이 기존만 있어도 부록
3. [ ] infra 매처 + 프롬프트 계약 테스트, 역할 계획기 `covered` 블록
4. [ ] application 후보 리더, 유스케이스(`_match_sub_agents`, `_confirm_existing`, 역할 예산, compose extra, outcome 필드)
5. [ ] 스키마·라우터·main.py 조립
6. [ ] 프론트 타입·MSW → 컴포넌트 → 페이지 상태·에코 → handoff → 스튜디오 폼
7. [ ] 실 LLM E2E(SC-1·2·4), 화면 확인

### 11.3 Session Guide

| Module | Scope key | 내용 | 예상 |
|--------|-----------|------|------|
| 도메인 | `module-1` | 1·2 | 백엔드 테스트 위주, ~250줄 |
| 어댑터 | `module-2` | 3 + 타임아웃 설정 | ~250줄 |
| 유스케이스·API | `module-3` | 4·5 | ~300줄 |
| 프론트 | `module-4` | 6 | ~400줄 |
| 실측 | `module-5` | 7 (OpenAI 크레딧 필요) | — |

권장: 세션 1 = module-1·2, 세션 2 = module-3, 세션 3 = module-4, module-5는 크레딧 확보 후.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | 초안 — C안 선택, 기본 체크 해제, FR-10 태그 해당 없음 정정, 원본 삭제 시 실행 실패는 기존 동작으로 범위 밖 기록 | 배상규 |
