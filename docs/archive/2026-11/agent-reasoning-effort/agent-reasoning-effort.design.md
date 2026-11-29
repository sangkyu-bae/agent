# agent-reasoning-effort 설계 문서

> **요약**: 에이전트별 추론 강도 저장(V105) + 실행 덮어쓰기 + 모델 이름 기반 지원 판정 + provider 별 전달. 설계안 C(절충).
>
> **프로젝트**: sangplusbot (Agent Builder)
> **작성자**: 배상규
> **작성일**: 2026-11-27
> **상태**: 초안 (v0.2)
> **계획 문서**: [agent-reasoning-effort.plan.md](../../01-plan/features/agent-reasoning-effort.plan.md)

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 추론 강도를 못 정해서 신형 모델이 항상 기본 `high` 로 돌고, 비용을 줄일 가장 큰 수단을 쓰지 못한다 |
| **WHO** | P2 에이전트 소유자(빌더에서 기본값 설정), 채팅 사용자(메시지마다 조절), 시장 분석 운영자 |
| **RISK** | 모델이 받지 않는 값을 보내면 400 으로 실행이 실패한다. 판정 규칙이 실제 API 와 어긋나면 안 된다 |
| **SUCCESS** | 미설정 에이전트는 요청 본문이 이전과 같다. 설정·덮어쓰기 값이 실제 요청에 실린다. 미지원 모델은 메뉴가 숨고 값도 보내지 않는다. 시장 분석 회차 실측에서 비용이 줄어든다 |
| **SCOPE** | 백엔드(정책·스키마·V105·팩토리·실행 경로·WS) → 프론트(타입·빌더 모달·채팅 툴바) → 시장 분석 기본값과 실측 |

---

## 1. 개요

### 1.1 설계 목표

1. effort 를 정하지 않은 에이전트의 LLM 생성 인자가 **바이트 단위로 이전과 같다**.
2. 모델이 받지 않는 effort 는 **어떤 경로로도 API 에 나가지 않는다**(저장 시 422, 실행 시 재판정으로 제거).
3. 판정 규칙은 domain 한 곳에만 있고, provider 형식 변환은 infrastructure 한 곳에만 있다.

### 1.2 설계 원칙

- temperature 선례를 그대로 따른다: 저장값(`agent_definition`) + 덮어쓰기(`RunAgentRequest.*_override`) + 해석 헬퍼 1개(`_effective_*`).
- 판정은 `sampling_policy.py` 선례처럼 **모델 이름으로** 한다(사용자 결정). 이름을 모르는 모델은 "미지원"으로 둔다(보수적).
- 일반화가 이긴다: 시장 분석 전용 코드는 bootstrap 기본값 한 곳뿐이다.

---

## 2. 설계안

### 2.0 비교

| 기준 | A. 최소 변경 | B. 정석 분리 | **C. 절충 (선택)** |
|------|-------------|-------------|---------------------|
| 판정 정책 | sampling_policy 에 함수 추가 | VO·정책 클래스·enum | 새 domain 모듈 `reasoning_effort_policy.py` |
| 최종값 해석 | use case 인라인 | application 서비스 클래스 | 공용 헬퍼 1개 `application/agent_builder/reasoning_effort.py::resolve_run_effort` (최상위·서브·승인 재개 공용) |
| provider 변환 | 팩토리 분기 | 전략 클래스 | 팩토리의 provider 별 메서드 안 |
| 실행 기록 | 로그 | 컬럼 + 조회 API | `ai_run.reasoning_effort` 컬럼 |
| 복잡도 | 낮음 | 높음 | 중간 |
| 실측 비교(SC-5) | 어려움 | 가능 | 가능 |

**선택: C** — 기존 패턴과 일치하고, 실행별 effort 를 DB 로 대조할 수 있다(사용자 결정 2026-11-27).

### 2.1 구성도

```
[idt_front]
 ModelSettingsModal ──PATCH/POST reasoning_effort──┐
 ChatInput(EffortMenu) ─ ChatPage state ─ ActiveStream ─ useAgentRunStream ─ WS subscribe{reasoning_effort}
                                                    │                               │
[idt api]                                           ▼                               ▼
 agent_builder routes ── Create/UpdateAgentUseCase ──▶ agent_definition.reasoning_effort
 llm_model routes ── LlmModelResponse.reasoning_efforts (정책 계산)
 ws_router ── RunAgentRequest(reasoning_effort_override)
                                                    │
[application]                                       ▼
 RunAgentUseCase._prepare_graph
   effort = _resolve_reasoning_effort(agent, request) → resolve_run_effort(...)   ← domain 정책으로 재판정
   compiler.compile(..., reasoning_effort=effort) ─▶ llm_factory.create(model, temp, reasoning_effort=effort)
   tracker.start_run(..., reasoning_effort=effort)  ─▶ ai_run.reasoning_effort
 WorkflowCompiler._compile_sub_agent → 서브 에이전트 자기 저장값(재판정)
[domain]
 llm/reasoning_effort_policy.py  (단계 표 · supported · resolve)
[infrastructure]
 LLMFactory: anthropic → output_config={"effort"}, openai → reasoning_effort(+temperature 규칙), ollama → 미전달
```

### 2.2 데이터 흐름 (실행 1건)

1. WS subscribe 에 `reasoning_effort` 가 있으면 `RunAgentRequest.reasoning_effort_override` 로 들어간다(허용 문자열만, 그 외 422 성격의 subscribe 거부).
2. `_prepare_graph` 가 실행 모델(`_effective_model_id`)을 먼저 로드한 뒤 `resolve_effective_effort(override, agent.reasoning_effort, model)` 로 최종값을 정한다.
   - override 가 모델에서 유효 → override
   - override 가 무효 → **경고 로그** 후 저장값으로 낙하(FR-06)
   - 저장값이 모델에서 무효(모델 교체·DB 직접 수정) → **경고 로그** 후 None
3. 최종값을 compile 과 tracker 에 같은 값으로 넘긴다(`_effective_model_id` 와 같은 "단일 해석 지점" 계약).
4. 승인 재개(`_resume_graph`)는 override 가 없으므로 저장값을 재판정해 쓴다.

### 2.3 의존성

| 구성요소 | 의존 | 목적 |
|----------|------|------|
| `reasoning_effort_policy` | 없음(순수 함수) | 단계 표·판정 |
| `LLMFactory` | 정책(`supported_reasoning_efforts`) | 방어적 최종 필터(이중 안전) |
| `Create/UpdateAgentUseCase` | 정책 + LlmModelRepository | 저장 시 422 |
| `LlmModelResponse.from_domain` | 정책 | `reasoning_efforts` 계산 |
| `RunAgentUseCase` | 정책 | 최종값 해석 |
| market_analysis `AgentCreator` | 정책 + 기본 모델 조회 | bootstrap 기본값 |

---

## 3. 데이터 모델

### 3.1 단계 표 (SoT — 정책 docstring 에 출처와 함께 복제 금지, 이 표는 설계 근거)

`ReasoningEffort = Literal["none","minimal","low","medium","high","xhigh","max"]`

| provider | 모델 이름 패턴 | 받는 단계 | 근거 |
|----------|---------------|-----------|------|
| anthropic | opus·sonnet·haiku **4.7 이상**(4.7, 4.8, 5, 5.5 …), fable·mythos 전부 | low, medium, high, xhigh, max | claude-api 스킬 Thinking & Effort 표 |
| anthropic | opus-4-6, sonnet-4-6 | low, medium, high, max | 동일(`xhigh` 는 4.7 부터) |
| anthropic | opus-4-5 | low, medium, high | 동일 |
| anthropic | sonnet-4-5, haiku-4-5, 4.0~4.1, 3.x, 이름 모름 | (없음) | effort 가 오류를 낸다 |
| openai | gpt-5.1 계열(`gpt-5.1`, `gpt-5.1-*` 스냅샷·mini 포함) | none, low, medium, high | OpenAI gpt-5.1 모델 페이지 |
| openai | gpt-5, gpt-5-mini, gpt-5-nano(5.1 이전) | minimal, low, medium, high | OpenAI 추론 가이드(5.1 이전은 none 미지원) |
| openai | gpt-5-pro | high | 동일(high 만) |
| openai | o1, o3, o3-mini, o4-mini | low, medium, high | 동일 |
| openai | gpt-4o, gpt-4.1, 그 외·이름 모름·**base_url 있음(self-host)** | (없음) | 추론 미지원 / OpenAI 호환 서버는 보장 없음 |
| ollama | 전부 | (없음) | 사용자 결정(qwen 등 로컬 미지원) |
| perplexity·기타 | 전부 | (없음) | — |

- 스냅샷 접미사(`-2025-11-13`, `-YYYYMMDD`)는 `ModelNameResolver`·`sampling_policy` 와 같은 방식으로 떼고 판정한다.
- **gpt-5.2 이후처럼 표에 없는 새 OpenAI 이름은 미지원**으로 둔다 — 단계가 모델마다 달라(`xhigh` 추가 등) 추측하면 400 위험. 새 모델은 표를 고쳐 추가한다(§10.4 절차).
- anthropic 은 `claude-<family>-<major>[-<minor>]` 를 파싱해 4.7 이상이면 5단계로 본다(새 Opus 6 도 자동 지원). 파싱 실패는 미지원.

### 3.2 엔티티

```python
# domain/agent_builder/schemas.py — AgentDefinition
reasoning_effort: str | None = None   # None = 모델 기본값(미전달)
# apply_update(..., reasoning_effort=_UNSET) — _UNSET 이면 무변경, None 이면 해제
```

### 3.3 DB 스키마 (V105)

`idt/db/migration/V105__add_reasoning_effort.sql`

```sql
ALTER TABLE agent_definition
  ADD COLUMN reasoning_effort VARCHAR(16) NULL
  COMMENT '추론 강도(none|minimal|low|medium|high|xhigh|max). NULL=모델 기본값(미전달)';

ALTER TABLE ai_run
  ADD COLUMN reasoning_effort VARCHAR(16) NULL
  COMMENT '이 실행에 실제 적용한 추론 강도. NULL=미전달(모델 기본값)';
```

- ORM: `infrastructure/agent_builder/models.py`(`AgentDefinitionModel`), `infrastructure/persistence/models/agent_run.py`(`AiRunModel`)에 `comment=` 동일 반영.
- **배포 주의**: 두 컬럼 모두 ORM 매핑이라 V105 미적용 시 에이전트 조회·실행 전 경로가 SQL 에러 → 위키 [마이그레이션 배포 의존성](../../wiki/ops/migration-deploy-deps.md) 갱신 후보(위키 갱신은 `/wiki update` 때만).
- 값 검증은 DB 가 아니라 정책이 한다(새 단계가 생겨도 마이그레이션 불필요).

---

## 4. API 명세

### 4.1 변경 목록

| 메서드 | 경로 | 변경 | 인증 |
|--------|------|------|------|
| POST | `/api/v1/agents` | 요청 `reasoning_effort?: string \| null` / 응답 `reasoning_effort` | 기존 |
| PATCH | `/api/v1/agents/{id}` | 요청 `reasoning_effort?` — **생략=무변경, null=해제**(`model_fields_set`) / 응답 포함 | 기존 |
| GET | `/api/v1/agents/{id}` | 응답 `reasoning_effort: string \| null` | 기존 |
| GET | `/api/v1/llm-models` | 각 모델 `reasoning_efforts: string[]`(정책 계산, 저장 아님) | 기존 |
| WS | `/ws/agent/{run_id}` subscribe | `reasoning_effort?: string \| null` | 기존 |
| POST | `/api/v1/agents/{id}/run` (REST) | `RunAgentHttpRequest` 가 상속하므로 `reasoning_effort_override` 자동 노출 — **의도된 노출**(허용 문자열 + 실행 시 재판정) | 기존 |

### 4.2 검증 규칙

- 스키마 레벨: `ReasoningEffort` Literal 7종 외 문자열은 422(pydantic).
- 생성: `llm_model_id`(또는 기본 모델)를 해석한 뒤 `reasoning_effort ∉ supported(model)` 이면 `422 {code: "REASONING_EFFORT_NOT_SUPPORTED", supported: [...]}`.
- 수정: 최종 상태(바뀐 모델 + 바뀐/기존 effort)로 판정. **모델만 바꿨는데 기존 저장값이 새 모델에서 무효**면 422 로 알린다(프론트는 모달에서 이미 '모델 기본값'으로 되돌리므로 정상 흐름에선 안 생김).
- WS: Literal 위반은 subscribe 거부(`INVALID_SUBSCRIBE`, 기존 검증 경로). 모델 무효는 거부하지 않고 §2.2 낙하.

### 4.3 응답 예

```json
// GET /api/v1/llm-models
{"models":[
  {"model_name":"claude-sonnet-5-5","provider":"anthropic", "...":"...",
   "reasoning_efforts":["low","medium","high","xhigh","max"]},
  {"model_name":"gpt-5.1","provider":"openai","reasoning_efforts":["none","low","medium","high"]},
  {"model_name":"gpt-4o","provider":"openai","reasoning_efforts":[]}
]}
```

---

## 5. UI/UX

### 5.1 빌더 — 모델 설정 모달

```
┌ 모델 설정 ─────────────────────────────┐
│ 모델        [anthropic:Claude Sonnet 5.5 ▾] │
│ 추론 강도   [모델 기본값 ▾]                 │  ← reasoning_efforts 비면 행 자체 숨김
│             모델 기본값 / 낮음 / 보통 / 높음 / 매우 높음 / 최대 │
│ 안내: 높을수록 답이 깊어지고 비용·시간이 늘어납니다 │
│ Temperature ─────●──── 0.7                │
│                          [취소] [적용]     │
└────────────────────────────────────────┘
```

- 모델을 바꿔 현재 값이 새 목록에 없으면 즉시 '모델 기본값'(null)으로 되돌린다.
- 라벨(표시용, `src/types/reasoningEffort.ts` 의 `as const`): none=사고 안 함, minimal=최소, low=낮음, medium=보통, high=높음, xhigh=매우 높음, max=최대.
- `ModelSettingsValue` 에 `reasoningEffort: ReasoningEffort | null` 추가 → `onApply` → 폼 → 생성·수정 요청.

### 5.2 채팅 — 입력창 툴바

```
[문서 검색] [엑셀] [이미지] [🧠 에이전트 기본 ▾]          [백그라운드] 0/2000 [전송]
                             ├ 에이전트 기본          ← 저장값은 표시하지 않음(목록 API 에 effort 없음, 사용자 결정)
                             ├ 낮음
                             ├ 보통  ✓
                             └ 높음 …
```

- 보이는 조건: 에이전트 채팅(`selectedAgent && id !== 'super'`) **그리고** 그 에이전트 모델의 `reasoning_efforts` 가 비어 있지 않음(`visionSupported` 계산과 같은 방식).
- 상태: ChatPage `{agentId, effort}`(effort null=에이전트 기본). 고른 값은 유지, `selectedAgent.id` 가 바뀌면 렌더 중에 null 로 비운다(effect 미사용 — A→B→A 로 돌아와도 되살아나지 않음, Act-1 I-1).
- 전송: `ActiveStream`(agent 분기)에 `reasoningEffort` → `useAgentRunStream` options → subscribe `reasoning_effort`(null 이면 키 생략).
- 버튼 라벨에 현재 선택이 보인다(기본이면 '기본', 아이콘·aria-label '추론 강도'로 의미 보완).

### 5.3 컴포넌트 목록

| 컴포넌트 | 위치 | 역할 |
|----------|------|------|
| (별도 컴포넌트 없음) | `ModelSettingsModal.tsx` 안 | 기존 `Dropdown` 을 모달에서 바로 사용 |
| `EffortMenu` | `components/chat/` | 툴바 버튼 + 메뉴 |
| `reasoningEffort.ts` | `src/types/` | 타입·라벨 상수(`as const`) |

### 5.4 화면 점검표

#### 모델 설정 모달
- [ ] 추론 미지원 모델(gpt-4o, ollama)에서 '추론 강도' 행이 없다
- [ ] 지원 모델에서 그 모델 단계만 보인다(Sonnet 4.6 에 '매우 높음' 없음)
- [ ] 모델을 바꾸면 무효 값이 '모델 기본값'으로 되돌아간다
- [ ] 수정 화면 진입 시 저장값이 선택돼 있다(`mapDetailToForm`)

#### 채팅 입력창
- [ ] 일반 채팅(에이전트 미선택)에서 메뉴가 없다
- [ ] 미지원 모델 에이전트에서 메뉴가 없다
- [ ] 고른 값이 다음 메시지에도 유지된다
- [ ] 에이전트를 바꾸면 '에이전트 기본'으로 돌아간다
- [ ] '에이전트 기본'이면 subscribe 에 `reasoning_effort` 키가 없다

---

## 6. 오류 처리

| 상황 | 결과 | 비고 |
|------|------|------|
| 생성·수정에서 모델이 받지 않는 값 | 422 `REASONING_EFFORT_NOT_SUPPORTED` + `supported` | |
| 스키마 외 문자열 | 422(pydantic) | |
| WS override 가 모델에서 무효 | 실행 계속, 저장값으로 낙하, `warning` 로그(`reasoning effort override ignored`) | 실패보다 기본값 |
| 저장값이 실행 모델에서 무효 | 실행 계속, None, `warning` 로그 | 모델 교체·DB 수정 |
| 공급사가 그래도 400 | 기존 실행 실패 경로 그대로(스택 트레이스 로그) | 표 오류 → §10.4 로 표 수정 |

---

## 7. 보안

- [ ] override 는 Literal 7종만 받는다 — 프롬프트·헤더로 새는 자유 문자열 없음
- [ ] 실행 직전 재판정으로 모델 무효 값 차단(이중 방어: 팩토리에서도 한 번 더 필터)
- [ ] REST `RunAgentHttpRequest` 노출은 의도됨(C1 과 달리 프롬프트에 들어가는 값이 아님). 계약 테스트로 노출 사실을 고정한다
- [ ] 비용 상한은 기존 에이전트 토큰 상한(token_limit)이 그대로 막는다

---

## 8. 테스트 계획

### 8.1 범위

| 종류 | 대상 | 도구 |
|------|------|------|
| L0 단위 | 정책·팩토리·해석 헬퍼·use case·스키마 | pytest |
| L0 단위(프론트) | 모달·EffortMenu·ChatPage 상태·훅 subscribe | Vitest + RTL + MSW |
| L1 API | 생성·수정·상세·모델 목록·WS subscribe | TestClient 인프로세스 |
| 실호출 | Claude 1회·OpenAI 1회 요청 본문 확인 | 로컬 백엔드 |
| 실측 | 시장 분석 회차 1회 | 로컬 백엔드 |

### 8.2 백엔드 핵심 테스트

| # | 테스트 | 기대 |
|---|--------|------|
| T1 | 정책 표 전수(§3.1 행마다 대표 이름 + 스냅샷 접미사) | 단계 목록 일치 |
| T2 | ollama·base_url 있는 openai·이름 모름 | 빈 목록 |
| T3 | **팩토리 무변경**: effort None 이면 Anthropic·OpenAI·Ollama kwargs 가 변경 전과 동등 | SC-1 |
| T4 | 팩토리 Anthropic: `output_config == {"effort": "low"}`, `thinking`·`reasoning_effort` 필드 미설정 | thinking 자동 켜짐 방지 |
| T5 | Anthropic 구조화 출력 + effort: 요청 payload 에 `format` 과 `effort` 가 둘 다 있다(`_get_request_payload` 로 확인) | merge 확인 |
| T6 | 팩토리 OpenAI: `reasoning_effort` 설정, effort ∉ {none} 이면 temperature 미전달(§10.3 실측으로 확정) | |
| T7 | 팩토리: 모델이 받지 않는 effort 를 받아도 미전달(이중 방어) | |
| T8 | `resolve_effective_effort` 진리표(override 유효/무효 × 저장값 유효/무효/None) | §2.2 |
| T9 | `_prepare_graph` 가 compile 과 tracker 에 같은 effort 를 넘긴다 | 단일 해석 지점 |
| T10 | 서브 에이전트는 자기 저장값(재판정), 부모 override 미전파 | |
| T11 | 생성·수정 422, PATCH 생략=무변경·null=해제 | |
| T12 | `LlmModelResponse.reasoning_efforts` | |
| T13 | WS subscribe `reasoning_effort` → RunAgentRequest override | |
| T14 | 계약: `RunAgentHttpRequest` 가 `reasoning_effort_override` 를 노출하고 `reference_context` 는 계속 숨긴다 | C1 회귀 방지 |
| T15 | 시장 분석 bootstrap: 역할별 기본값, 기본 모델이 미지원이면 None | FR-11 |
| T16 | V105 DDL COMMENT 검사(`test_migration_ddl_comments.py` 자동) | |

### 8.3 실호출(SC-2)

1. claude-sonnet-5-5 에이전트를 effort low 로 1회 실행 → 공급사 요청을 로그(httpx 이벤트 훅 또는 langchain payload 덤프)로 `output_config.effort=low` 확인, `ai_run.reasoning_effort='low'`.
2. gpt-5.1 에이전트를 effort low 로 1회 → 400 없이 완료(temperature 동시 전달 가능 여부 확정 → T6 반영).

### 8.4 시장 분석 실측(SC-5)

- 기준: 회차 #69(gpt-5.1, 3종목, 입력 124,610·출력 42,113, $0.58).
- 측정: Sonnet 5.5 + 역할별 effort 로 1회. 필요하면 effort 미설정(Sonnet 5.5 기본 high) 1회를 비교군으로 돌린다(사용자 승인 후 — 과금).
- 지표: `ma_round.total_tokens·total_cost_usd`, 역할별 `ai_run`(prompt/completion·reasoning_effort), 리포트 6섹션 완료 여부.

---

## 9. 레이어 배치

| 구성요소 | 레이어 | 위치 |
|----------|--------|------|
| 단계 표·판정·해석 | domain | `src/domain/llm/reasoning_effort_policy.py` |
| AgentDefinition 필드 | domain | `src/domain/agent_builder/schemas.py` |
| 팩토리 포트 시그니처 | domain | `src/domain/llm/interfaces.py`(`reasoning_effort: str \| None = None`) |
| 해석 헬퍼·전달 | application | `run_agent_use_case.py`, `workflow_compiler.py`, `create/update_agent_use_case.py`, `tracker.py` |
| 요청/응답 스키마 | application/api | `agent_builder/schemas.py`, `llm_model/schemas.py`, `api/routes/ws_schemas.py` |
| provider 변환 | infrastructure | `infrastructure/llm/llm_factory.py` |
| ORM·저장소 매핑 | infrastructure | agent_builder models·repository, agent_run model·repository |
| 시장 분석 기본값 | infrastructure(adapter) + application | `market_analysis/adapters/agent_creator.py`, `bootstrap_agents.py` |

domain → infrastructure 참조 없음(verify-architecture).

---

## 10. 규칙

### 10.1 이름

- 백엔드 필드: `reasoning_effort`(저장·응답·WS), `reasoning_effort_override`(실행 요청), `reasoning_efforts`(모델 목록의 지원 단계).
- 프론트: `reasoningEffort`(상태·props), 타입 `ReasoningEffort`.

### 10.2 주석

- 모듈: `# Design Ref: agent-reasoning-effort §N — 이유`
- 핵심 로직: `# Plan SC-N: …`

### 10.3 OpenAI temperature 규칙

gpt-5 계열(chat 제외)은 effort 가 `none` 이 아니면 temperature 를 받지 않는다. **팩토리에 별도 분기를 두지 않는다** — langchain-openai 의 `validate_temperature` 가 이 경우 temperature 를 스스로 뺀다(구현 시 확인, gpt-5.1 은 원래부터 temperature 미전달). 2026-11-27 실호출(gpt-5.1, effort low)에서 temperature 생략·200 확인. 테스트 T6 은 이 동작을 고정한다.

### 10.4 새 모델 추가 절차

1. 공식 모델 페이지에서 effort 단계 확인 → 2. `reasoning_effort_policy.py` 표 수정 + docstring 출처 → 3. T1 에 대표 이름 추가 → 4. 실호출 1회.

---

## 11. 구현 가이드

### 11.1 파일

**백엔드(idt/)**

| 파일 | 신규/수정 |
|------|-----------|
| `db/migration/V105__add_reasoning_effort.sql` | 신규 |
| `src/domain/llm/reasoning_effort_policy.py` | 신규 |
| `src/domain/llm/interfaces.py` | 수정 |
| `src/domain/agent_builder/schemas.py` | 수정 |
| `src/infrastructure/llm/llm_factory.py` | 수정 |
| `src/infrastructure/agent_builder/models.py` + repository 매핑 | 수정 |
| `src/infrastructure/persistence/models/agent_run.py` + run repository | 수정 |
| `src/application/agent_builder/schemas.py` | 수정 |
| `src/application/agent_builder/create_agent_use_case.py` · `update_agent_use_case.py` · 상세 조회 | 수정 |
| `src/application/agent_builder/run_agent_use_case.py` | 수정 |
| `src/application/agent_builder/workflow_compiler.py` | 수정 |
| `src/application/agent_run/tracker.py` | 수정 |
| `src/application/llm_model/schemas.py` | 수정 |
| `src/api/routes/ws_schemas.py` · `ws_router.py` | 수정 |
| `src/infrastructure/market_analysis/adapters/agent_creator.py` · `src/application/market_analysis/bootstrap_agents.py` | 수정 |

**프론트(idt_front/)**

| 파일 | 신규/수정 |
|------|-----------|
| `src/types/reasoningEffort.ts` | 신규 |
| `src/types/llmModel.ts` · `agentBuilder.ts` · `agentStore.ts` · `websocket.ts` | 수정 |
| `src/utils/agentDetailMapping.ts` | 수정 |
| `src/components/agent-builder/ModelSettingsModal.tsx` · `LeftConfigPanel.tsx` | 수정 |
| `src/pages/AgentBuilderPage/index.tsx` | 수정 |
| `src/components/chat/EffortMenu.tsx` | 신규 |
| `src/components/chat/ChatInput.tsx` · `src/pages/ChatPage/index.tsx` | 수정 |
| `src/hooks/useAgentRunStream.ts` | 수정 |
| `src/mocks/*` (MSW 핸들러) | 수정 |

### 11.2 순서

1. 정책(T1·T2) → 2. 팩토리(T3~T7) → 3. V105·ORM·엔티티·저장소 → 4. 생성·수정·상세 API(T11) + 모델 목록(T12) → 5. 실행 경로·compile·tracker·WS(T8~T10·T13·T14) → 6. 실호출(SC-2) → 7. 프론트 타입·모달 → 8. 채팅 툴바·훅 → 9. 시장 분석 bootstrap(T15) + 로컬 11개 데이터 갱신 → 10. 실측(SC-5)

### 11.3 세션 가이드

#### 모듈 지도

| 모듈 | 내용 | 주요 파일 | 테스트 |
|------|------|-----------|--------|
| module-1 | domain 정책 + 팩토리 변환 | `reasoning_effort_policy.py`, `interfaces.py`, `llm_factory.py` | T1~T7 |
| module-2 | V105 + 저장(엔티티·ORM·저장소) + 생성·수정·상세 API + 모델 목록 | migration, agent_builder schemas/use cases, llm_model schemas | T11·T12·T16 |
| module-3 | 실행 경로(해석·compile·서브 에이전트·tracker·ai_run) + WS·REST 노출 + 실호출 | run_agent_use_case, workflow_compiler, tracker, ws_* | T8~T10·T13·T14, SC-2 |
| module-4 | 프론트 타입 + 빌더 모달(api-contract-sync) | types, ModelSettingsModal, AgentBuilderPage, mapping | 프론트 단위 |
| module-5 | 프론트 채팅 툴바 + 훅 + `attachments` 타입 정리 | EffortMenu, ChatInput, ChatPage, useAgentRunStream | 프론트 단위 |
| module-6 | 시장 분석 기본값 + 로컬 데이터 갱신 + 회차 실측 | agent_creator, bootstrap_agents | T15, SC-5 |

#### 권장 세션

| 세션 | 범위 | 명령 |
|------|------|------|
| 1 | module-1, module-2 | `/pdca do agent-reasoning-effort --scope module-1,module-2` |
| 2 | module-3 | `/pdca do agent-reasoning-effort --scope module-3` |
| 3 | module-4, module-5 | `/pdca do agent-reasoning-effort --scope module-4,module-5` |
| 4 | module-6 → Check | `/pdca do agent-reasoning-effort --scope module-6` → `/pdca analyze` |

로컬 DB 에 V105 를 적용하면 메모리에 "적용됨(재적용 금지)"을 기록한다(flyway 이력 없음).

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.2 | 2026-11-29 | Check 후 코드 정합 — §10.3 분기 없음(langchain 위임), 헬퍼 `resolve_run_effort`, 모달 내 Dropdown, 채팅 메뉴 '에이전트 기본'만·렌더 중 초기화 | 배상규 |
| 0.1 | 2026-11-27 | 최초 작성 — 설계안 C, 단계 표(Anthropic 스킬 표·OpenAI 모델 페이지), langchain 1.6.1 확인 사실(reasoning_effort 필드는 adaptive thinking 자동 켜짐 → output_config 사용, format 과 merge), 서브 에이전트는 자기 저장값 | 배상규 |
