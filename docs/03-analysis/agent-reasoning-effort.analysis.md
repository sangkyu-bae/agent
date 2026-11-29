# agent-reasoning-effort 갭 분석 보고서 (Check)

- 대상: worktree `C:\Users\tkdrb\project\agent\wt\agent-reasoning-effort` (`feature/agent-reasoning-effort`, base 7a498bf, 미커밋)
- 문서: `docs/01-plan/features/agent-reasoning-effort.plan.md`, `docs/02-design/features/agent-reasoning-effort.design.md`
- 분석일: 2026-11-29
- 방식: 정적 분석. Bash를 쓸 수 없어 `git diff --stat` 대신 Grep/Read로 변경 파일 70개를 찾았습니다. 런타임 점수는 Do 단계에서 전달받은 실측 근거로 매겼습니다.

---

## 1. 요약

| 항목 | 값 |
|------|----|
| Match Rate (정적: 구조×0.2 + 기능×0.4 + 계약×0.4) | **95.6%** |
| Match Rate (런타임 가중: 구조×0.15 + 기능×0.25 + 계약×0.25 + 런타임×0.35) | **91.9%** |
| Critical | 0건 |
| Important | 2건 (채팅 effort 초기화 범위, SC-5 미측정·로컬 11개 데이터 갱신 미확인) |
| Minor | 9건 |
| Plan SC | 6개 중 충족 4, 부분 1, 미충족(미측정) 1 |

FR-01~FR-12는 모두 실제 로직으로 구현됐고 placeholder는 없습니다. API 계약 3방향(백엔드 스키마, 라우트, 프론트 타입·훅)은 모두 맞습니다.

남은 것은 두 가지입니다.
- 채팅에서 에이전트 A → B → A로 돌아오면 A에서 고른 값이 다시 살아납니다.
- 시장 분석 회차 실측(SC-5)을 아직 하지 않았습니다.

---

## 2. Context Anchor

| 키 | 값 |
|----|----|
| WHY | 추론 강도를 정할 수 없어 신형 모델이 항상 기본값 `high`로 돈다. 비용을 줄일 가장 큰 수단을 쓰지 못한다 |
| WHO | P2 에이전트 소유자(빌더에서 기본값 설정), 채팅 사용자(메시지마다 조절), 시장 분석 운영자 |
| RISK | 모델이 받지 않는 값을 보내면 400으로 실행이 실패한다. 판정 규칙이 실제 API와 어긋나면 안 된다 |
| SUCCESS | 미설정 에이전트의 요청 본문이 이전과 같다. 설정값·덮어쓰기 값이 실제 요청에 실린다. 미지원 모델은 메뉴가 숨고 값도 보내지 않는다. 시장 분석 회차 실측에서 비용이 줄어든다 |
| SCOPE | 백엔드(정책·스키마·V105·팩토리·실행 경로·WS) → 프론트(타입·빌더 모달·채팅 툴바) → 시장 분석 기본값과 실측 |

---

## 3. 전략 정합

| 점검 | 결과 | 근거 |
|------|------|------|
| WHY 해결 | 충족 | Claude는 `output_config.effort`(`idt/src/infrastructure/llm/llm_factory.py:90-91`), OpenAI는 `reasoning_effort`(`:69-70`)로 보낸다. 실호출(SC-2)로 확인됨 |
| RISK 대응 (400 방지) | 충족 | 세 겹으로 막는다: 저장 시 422(`create_agent_use_case.py:615-623`, `update_agent_use_case.py:522-542`), 실행 시 재판정(`application/agent_builder/reasoning_effort.py:15-41`), 팩토리 최종 필터(`llm_factory.py:125-132`) |
| 일반화 원칙 | 충족 | 시장 분석 전용 코드는 `default_prompts.py:177-185`(기본값)와 `agent_creator.py:47-104`(재시도)뿐이다. 코어에 하드코딩 없음 |
| 레이어 배치 (Design §9) | 충족 | 판정은 `domain/llm/reasoning_effort_policy.py`(외부 import는 re·dataclass·typing뿐), 변환은 infrastructure 팩토리 |
| 설계안 C | 충족 | domain 정책 모듈 + 해석 헬퍼 1개 + `ai_run.reasoning_effort` 컬럼. 헬퍼는 설계의 `_effective_reasoning_effort` 대신 `resolve_run_effort`라는 공용 모듈로 뽑혔다. 최상위 실행·서브 에이전트·승인 재개가 함께 쓰므로 설계보다 낫다 |

---

## 4. Plan 성공 기준(SC)

| SC | 상태 | 근거 |
|----|------|------|
| SC-1 미설정 에이전트의 LLM 생성 인자 무변경 | 충족 | `workflow_compiler.py:739-745`는 effort가 None이면 `create(llm_model, temperature)`로 예전과 같이 호출한다. `run_agent_use_case.py:985-987`은 값이 없으면 모델 조회를 건너뛴다. 테스트: `test_llm_factory_reasoning_effort.py:44,53,64`(Anthropic·OpenAI·Ollama kwargs 동등), `test_run_agent_reasoning_effort.py:49`. 백엔드 전체 회귀 55건 = master 기준선(신규 0) |
| SC-2 저장값·덮어쓰기 값이 실제 요청에 실림 | 충족 | 실호출 통과(Do 근거): Sonnet 5.5는 `output_config={effort:low, format:...}`이고 thinking 없음. gpt-5.1은 `reasoning_effort=low`이고 temperature 생략. 두 경우 모두 `ai_run.reasoning_effort=low`. 테스트: `test_llm_factory_reasoning_effort.py:73,84,94` |
| SC-3 Ollama·gpt-4o는 메뉴 없음, 덮어쓰기 무시 | 충족 (화면 실확인 없음) | 정책은 빈 튜플을 돌려준다(`reasoning_effort_policy.py:47-57`). 모달은 행을 숨기고(`ModelSettingsModal.tsx:142`), 채팅은 메뉴를 숨긴다(`ChatInput.tsx:258`). 덮어쓰기는 `resolve_effective_effort`가 버린다(`reasoning_effort_policy.py:91-105`). 테스트: `reasoningEffort.test.tsx:117`, `test_reasoning_effort_policy.py:82,98`, `test_run_agent_reasoning_effort.py:82` |
| SC-4 선택 유지, 에이전트 전환 시 초기화 | **부분** | 다음 메시지에서도 값이 유지된다(`reasoningEffort.test.tsx:124`). A→B 전환 시 '기본'으로 보인다(`:142`). 그러나 A→B→A로 돌아오면 A의 선택이 되살아난다(Important #1) |
| SC-5 시장 분석 회차 비용 감소, 6섹션 완료 | **미충족(미측정)** | 평일 장중에만 측정할 수 있다. 로컬 기존 11개 에이전트 데이터 갱신 여부도 코드로는 확인되지 않는다 |
| 단위 테스트 통과, 새 실패 0 | 충족 | 백엔드 55 = 기준선. agent_builder/run/api 묶음 24 = 기준선. 프론트 15 = master 10 + 부하 시 간헐 실패 5(단독 실행 시 모두 통과). tsc 211 = master. eslint 건수 무변동 |

---

## 5. 구조·기능·계약 점수

### 5.1 구조 (Structural) — 96%

| 구분 | 결과 |
|------|------|
| 백엔드 파일 (§11.1, 16행) | 16/16 있음. 설계에 없던 공용 헬퍼 `src/application/agent_builder/reasoning_effort.py`가 추가됨 |
| 프론트 파일 (§11.1) | `reasoningEffort.ts`, `llmModel.ts`, `agentBuilder.ts`, `agentStore.ts`, `websocket.ts`, `chat.ts`, `agentDetailMapping.ts`, `ModelSettingsModal.tsx`, `LeftConfigPanel.tsx`, `AgentBuilderPage/index.tsx`, `EffortMenu.tsx`, `ChatInput.tsx`, `ChatPage/index.tsx`, `useAgentRunStream.ts` 모두 있음. **`src/mocks/*` 수정은 0건**(Minor #1) |
| §5.3 컴포넌트 | `EffortMenu`는 있음. `ReasoningEffortSelect`는 따로 만들지 않고 모달 안에서 기존 `Dropdown`을 썼다(설계 의도 "Dropdown 재사용" 범위 안) |
| 테스트 T1~T16 | 모두 대응 파일이 있음. T1·T2·T8 `tests/domain/llm/test_reasoning_effort_policy.py`. T3~T7 `tests/infrastructure/llm/test_llm_factory_reasoning_effort.py`. T9 `test_run_agent_reasoning_effort.py:61`. T10 `test_compile_reasoning_effort.py`. T11 `test_create/update_agent_use_case.py`·`test_reasoning_effort_contract.py:28`. T12 `test_reasoning_efforts_response.py`. T13 `test_ws_agent_router.py`. T14 `test_run_agent_reasoning_effort.py:131`. T15 `test_bootstrap_agents.py`·`test_agent_creator.py`. T16 `tests/db/test_reasoning_effort_migration.py` |

### 5.2 기능 깊이 (Functional) — 93%

| FR | 상태 | 구현 위치 |
|----|------|-----------|
| FR-01 정책 | 충족 | `reasoning_effort_policy.py:22-79`. Anthropic은 4.7 이상 5단계, 4.6은 max 포함·xhigh 없음, opus-4-5는 3단계. OpenAI는 gpt-5.1·gpt-5·pro·o 계열. base_url이 있거나 ollama면 빈 튜플 |
| FR-02 V105·ORM | 충족 | `V105__add_reasoning_effort.sql:5-11`(두 컬럼 모두 COMMENT 있음), `infrastructure/agent_builder/models.py:35`, `persistence/models/agent_run.py:27`, 저장소 `agent_definition_repository.py:40,120,438`, `agent_run_repository.py:393,435` |
| FR-03 생성·수정·상세 + 422 | 충족 | 스키마 `application/agent_builder/schemas.py:140,193,212,255,315`. 생성 `create_agent_use_case.py:159-162`. 수정은 최종 상태로 판정(`update_agent_use_case.py:248-250,522-542`), 생략과 null은 `model_fields_set`으로 구분(`:755-759`). 422 매핑 `agent_builder_router.py:200-202,288-289,735-746`(`code`·`supported` 포함) |
| FR-04 모델 목록 | 충족 | `application/llm_model/schemas.py:98,119-123` |
| FR-05 팩토리 변환 | 충족 | `llm_factory.py:36-50,66-70,87-91,125-132` |
| FR-06 덮어쓰기 해석 | 충족 | `schemas.py:351`, `run_agent_use_case.py:420-429`(관측 시작 전 1회 해석, compile·tracker에 같은 값), `:977-995`, 경고 로그 `reasoning_effort.py:29-40` |
| FR-07 WS subscribe | 충족 | `ws_schemas.py:38`(Literal, 위반 시 기존 `INVALID_SUBSCRIBE`), `ws_router.py:283` |
| FR-08 빌더 모달 | 충족 | `ModelSettingsModal.tsx:54-68,142-160`, `LeftConfigPanel.tsx:640-650`, `AgentBuilderPage/index.tsx:120,353,438`, 수정 진입 시 복원 `agentDetailMapping.ts:70` |
| FR-09 채팅 툴바 | 부분 | `EffortMenu.tsx`, `ChatInput.tsx:43-45,258-265`, `ChatPage/index.tsx:176-195,275,505,635-637`, `useAgentRunStream.ts:106-107,199-209`(기본이면 키 생략). 초기화 범위가 설계와 다름(Important #1) |
| FR-10 TestChatView | 충족 (구조상) | 같은 훅을 `reasoningEffort` 없이 호출하므로 키가 빠지고 저장값으로 동작한다 |
| FR-11 시장 분석 기본값 | 충족 | 코드: `default_prompts.py:177-185`(섹션 6·요약 low, STRATEGY·BUY·SELL·JOURNAL medium), `bootstrap_agents.py:103`, `agent_creator.py:47-104`, `ports.py:151`. 로컬 11개 데이터 갱신 완료(주 세션 DB 조회로 확인) |
| FR-12 ai_run 기록 | 충족 | `tracker.py:98-123`, `domain/agent_run/entities.py:49` |
| 기타: 서브 에이전트·승인 재개 | 충족 | 서브는 자기 저장값으로 재판정하고 부모 덮어쓰기는 전파되지 않는다(`workflow_compiler.py:1529-1532`). 재개는 저장값을 재판정한다(`run_agent_use_case.py:1491-1494`) |
| 기타: `attachments` 타입 정리 | 충족 | `types/websocket.ts:126` |

### 5.3 API 계약 3방향 (Contract) — 98%

| # | 계약 | 설계 | 백엔드 | 프론트 | 판정 |
|---|------|:----:|:------:|:------:|:----:|
| 1 | POST `/agents` `reasoning_effort` | 맞음 | `schemas.py:140,193` | `agentBuilder.ts:64,114`, `AgentBuilderPage:438` | PASS |
| 2 | PATCH `/agents/{id}` (생략=무변경, null=해제) | 맞음 | `schemas.py:212,255`, `update_agent_use_case.py:755-759` | `agentBuilder.ts:129,172`, `AgentBuilderPage:353`(null도 명시 전송) | PASS |
| 3 | GET `/agents/{id}` `reasoning_effort` | 맞음 | `schemas.py:315`, `get_agent_use_case.py:149` | `agentStore.ts:57`, `agentDetailMapping.ts:70` | PASS |
| 4 | GET `/llm-models` `reasoning_efforts[]` | 맞음 | `llm_model/schemas.py:98` | `llmModel.ts:26`(optional, 구버전 응답이면 빈 배열) | PASS |
| 5 | WS subscribe `reasoning_effort?` | 맞음 | `ws_schemas.py:38` | `websocket.ts:128`, `useAgentRunStream.ts:208` | PASS |
| 6 | REST `RunAgentHttpRequest.reasoning_effort_override` 노출, `reference_context`는 계속 숨김 | 맞음 | `schemas.py:351,362-377` | `chat.ts:189` | PASS |
| 7 | 422 `REASONING_EFFORT_NOT_SUPPORTED` + `supported` | 맞음 | `agent_builder_router.py:735-746` | 프론트 전용 처리는 없고 기존 에러 표시 경로를 탄다 | PASS (Minor) |

감점 2%: 프론트 MSW 핸들러에 새 필드가 없습니다(Minor #1). WS 라우터 docstring의 wire protocol도 갱신되지 않았습니다(Minor #6).

### 5.4 Match Rate

- 정적: 96×0.2 + 93×0.4 + 98×0.4 = 19.2 + 37.2 + 39.2 = **95.6%**
- 런타임 가중: 런타임 점수는 85로 잡았습니다. SC-1 회귀·SC-2 실호출·프론트 회귀는 통과했고, SC-5 실측과 SC-3·4 화면 실확인은 하지 않았습니다.
  - 96×0.15 + 93×0.25 + 98×0.25 + 85×0.35 = 14.4 + 23.25 + 24.5 + 29.75 = **91.9%**

**Overall Match Rate: 95.6% (정적) / 91.9% (런타임 가중)**

---

## 6. 갭 목록

### Critical
없음.

### Important (확신도 80% 이상)

| # | 위치 | 내용 | 권고 |
|---|------|------|------|
| I-1 | `idt_front/src/pages/ChatPage/index.tsx:186-195` | 선택값을 `{agentId, effort}`로 묶어 두고 현재 에이전트와 비교해서 보여 줍니다. 에이전트를 바꿔도 상태 자체는 지우지 않습니다. `AgentChatLayout.tsx:179`의 `<Outlet>`에 key가 없어 ChatPage가 다시 마운트되지도 않습니다. 그래서 A에서 '높음'을 고르고 B로 갔다가 B에서 아무것도 고르지 않고 A로 돌아오면 '높음'이 다시 적용됩니다. 설계 §5.2("`selectedAgent.id`가 바뀌면 null로 초기화")와 SC-4에 어긋납니다. 버튼에 값이 보이므로 숨은 과금은 아니지만, 사용자가 모르고 high·max로 보낼 수 있습니다. 테스트(`reasoningEffort.test.tsx:142`)는 A→B만 검사합니다 | 에이전트 변경을 감지해 상태를 null로 비웁니다. effect 대신 렌더 중 이전 agentId 비교 패턴을 쓰면 React Compiler 린트에도 걸리지 않습니다. A→B→A 테스트를 추가합니다 |
| I-2 | Plan SC-5 | 시장 분석 회차 실측을 하지 않았습니다(평일 장중에만 가능 — 수동 회차도 휴장 판정을 받음). ~~로컬 11개 데이터 갱신 미확인~~ → **주 세션 정정(2026-11-29)**: module-6 에서 SQL 로 갱신하고 조회로 확인함(섹션 6·요약 low 7개, strategy·buy/sell_judge·journal medium 4개, 모두 claude-sonnet-5-5) | 평일 장중에 1회 측정합니다(기준 회차 #69, 스크립트 scratchpad `effort_round.py`). 결과를 Report에 넣거나, 이월로 명시하고 Report에 진행합니다 |

### Minor

| # | 위치 | 내용 |
|---|------|------|
| M-1 | `idt_front/src/mocks/*` | 설계 §11.1에 있는 MSW 핸들러 수정이 0건입니다. 개발 모드 mock 응답에 `reasoning_efforts`가 없어 메뉴가 항상 숨습니다. 테스트는 훅 vi.mock으로 대체했습니다 |
| M-2 | `ModelSettingsModal.tsx:65-66` + `AgentBuilderPage/index.tsx:353` | 모델 목록이 로딩 중이거나 오류이거나, 현재 모델이 목록에 없을 때(미등록 모델 유지) 저장을 누르면 지원 목록이 빈 배열이 되어 effort가 null로 바뀝니다. PATCH가 null을 명시 전송하므로 저장값이 조용히 해제됩니다 |
| M-3 | `update_agent_use_case.py:529-533` + 프론트 PATCH의 상시 전송 | 프론트는 항상 `reasoning_effort`를 보내므로 `touched`가 늘 참입니다. DB 직접 수정 등으로 저장값이 모델에서 무효가 되면, 이름만 고쳐도 422가 나고 모달에서 해제하기 전까지 저장이 막힙니다(설계 §4.2의 의도된 동작에 가깝지만 안내가 없음) |
| M-4 | `domain/agent_builder/schemas.py:143-147` | Literal 7종 밖의 문자열이 DB에 있으면 `__post_init__`의 ValueError 때문에 에이전트 로드 자체가 실패합니다. 설계 §2.2의 "DB 직접 수정 → 경고 후 None"은 유효 단계에만 적용됩니다. 일어날 가능성은 낮습니다 |
| M-5 | `EffortMenu.tsx:59` | 기본 상태의 버튼 텍스트가 설계의 '추론: 기본'이 아니라 '기본'입니다(아이콘과 aria-label "추론 강도"로 보완). 메뉴에 저장값 표시가 없는 것은 결정 2로 승인된 사항입니다 |
| M-6 | `ws_router.py:216-218` | docstring의 wire protocol에 `reasoning_effort`가 빠져 있습니다 |
| M-7 | `reasoning_effort_policy.py:38` | `^gpt-5\.1(?:-.+)?$`가 `gpt-5.1-chat-latest`·`gpt-5.1-codex` 같은 변형까지 4단계(none 포함)로 판정합니다. 변형별 실제 허용 단계는 확인되지 않았습니다(확신도 낮음, 등록 시 §10.4 절차로 확인 권장) |
| M-8 | `ChatPage/index.tsx:523` | 백그라운드 전송(`handleSendBackground`)에는 채팅에서 고른 effort가 실리지 않습니다. Plan 범위 밖이지만, 화면에 보이는 값과 실제 실행이 다를 수 있습니다 |
| M-9 | 프론트 422 처리 | `REASONING_EFFORT_NOT_SUPPORTED`의 `supported` 목록을 화면이 쓰지 않습니다. 정상 흐름에서는 모달이 먼저 막으므로 영향이 작습니다 |

---

## 7. 결정 기록 검증

| # | 결정 | 구현 일치 | 근거 |
|---|------|:--------:|------|
| 1 | OpenAI temperature 별도 분기 없음 (langchain-openai `validate_temperature`에 맡김) | 일치 | `llm_factory.py:66-70`(분기 없이 effort만 실음, 주석에 근거). 테스트 `test_llm_factory_reasoning_effort.py:94`(effort low → temperature 빠짐), `:100`(none → 유지). SC-2 실호출에서 temperature 생략 확인. 설계 §10.3 문서 갱신 필요 |
| 2 | 채팅 메뉴 첫 항목은 '에이전트 기본'만 표시 | 일치 | `EffortMenu.tsx:41-44` |
| 3 | 프론트 폼 `reasoningEffort`는 optional | 일치 | `types/agentBuilder.ts:191,264`. 사용처는 `?? null`로 처리(`AgentBuilderPage:353,438`, `ModelSettingsModal.tsx:40,47`) |
| 4 | 덮어쓰기나 저장값이 있을 때만 LLM 모델을 한 번 더 조회 | 일치 | `run_agent_use_case.py:985-987`. 테스트 `test_run_agent_reasoning_effort.py:49`(`loads_model_once`) |
| 5 | bootstrap은 기본 모델이 거부하면 effort 없이 재시도 | 일치 | `agent_creator.py:54-63`(재시도), `:93-95`(일반 실패로 삼키지 않고 다시 던짐) |
| 설계 | Anthropic은 `reasoning_effort` 필드 대신 `output_config` 사용 (thinking 자동 켜짐 방지, format과 병합) | 일치 | `llm_factory.py:87-91`, 테스트 `:73,84` |
| 설계 | 서브 에이전트는 자기 저장값, 부모 덮어쓰기 미전파 | 일치 | `workflow_compiler.py:685-687,1529-1532` |
| 설계 | compile과 tracker에 같은 값 (단일 해석 지점) | 일치 | `run_agent_use_case.py:420-429,472`, 테스트 `:61` |
| 설계 | 모르는 이름·self-host는 미지원 | 일치 | `reasoning_effort_policy.py:54-57,60-79` |

---

## 8. 권고

1. **I-1 수정 (권장, 작은 변경)**: ChatPage에서 에이전트가 바뀌면 선택 상태를 null로 비우고, A→B→A 테스트를 추가합니다.
2. **I-2 처리**:
   - 로컬 시장 분석 11개 에이전트의 `reasoning_effort` 값을 DB에서 확인하거나 갱신합니다(V105는 로컬에 적용됨, 재적용 금지).
   - 평일 장중에 회차 1회를 실측해 `ma_round.total_cost_usd`와 역할별 `ai_run.reasoning_effort`를 #69와 비교합니다.
   - 실측이 늦어지면 SC-5를 이월로 명시하고 Report로 진행할 수 있습니다(Match Rate는 90% 이상).
3. **Minor 중 손쉬운 것**: M-1(MSW 핸들러에 `reasoning_efforts`·`reasoning_effort` 추가), M-2(모델 목록이 없거나 오류일 때는 저장값을 그대로 두기), M-6(docstring).
4. **문서 갱신**(코드가 진실이므로 문서를 맞춤):
   - 설계 §10.3은 "팩토리 분기 없음, langchain `validate_temperature`에 맡김"으로 바꿉니다.
   - §2.1·§2.2의 `_effective_reasoning_effort`는 `application/agent_builder/reasoning_effort.py::resolve_run_effort`로 바꿉니다.
   - §5.3의 `ReasoningEffortSelect`는 "모달 안 Dropdown"으로 바꿉니다.
5. **배포 메모**: V105의 두 컬럼 모두 ORM에 매핑돼 있어, 미적용 상태로 배포하면 에이전트 조회·실행이 전부 SQL 에러를 냅니다. 운영 Flyway 순서(V103·V104 document-theme 다음)를 확인해야 합니다.

### 다음 단계

- I-1 수정과 SC-5 실측(또는 이월 결정) 후 `/pdca report agent-reasoning-effort`로 진행합니다.
- 바로 수정하려면 `/pdca iterate agent-reasoning-effort`로 I-1과 M-1·M-2를 처리합니다.
---

## 9. Act-1 결과 (2026-11-29, 사용자 결정: "I-1 + 손쉬운 Minor 수정")

| # | 처리 | 근거 |
|---|------|------|
| I-1 | **수정** — ChatPage 가 `{agentId, effort}` 를 보관하고, 에이전트가 바뀌면 **렌더 중에** `{agentId, null}` 로 비운다(effect 미사용, React Compiler 린트 건수 변화 없음) | `idt_front/src/pages/ChatPage/index.tsx` effortChoice 블록, 테스트 `reasoningEffort.test.tsx` 'A 에서 고른 뒤 B 를 거쳐 A 로 돌아오면 에이전트 기본이다' 통과 |
| I-2 | **이월** — SC-5 평일 장중 실측(스크립트 준비됨). 로컬 11개 데이터 갱신은 이미 완료 | — |
| M-1 | **수정** — 테스트 MSW 핸들러(`src/__tests__/mocks/handlers.ts`)의 모델 3개에 `reasoning_efforts` 추가(`src/mocks/` 에는 LLM 목이 없음) | 빌더·관리자 모델·통합 테스트 400건 중 실패 1 = 상시 TC-FE-2 |
| M-2 | **수정** — 목록 로딩·오류·현재 모델 미발견이면 저장값을 그대로 둔다 | `ModelSettingsModal.tsx` handleSave, 테스트 2건 추가 통과 |
| M-6 | **수정** — WS 라우터 docstring wire protocol 에 `reasoning_effort` 추가 | `ws_router.py` |
| 문서 | **수정** — 설계 v0.2: §10.3(분기 없음, langchain 위임), 헬퍼 `resolve_run_effort`, 모달 내 Dropdown, 채팅 메뉴 '에이전트 기본'만·렌더 중 초기화 | `docs/02-design/features/agent-reasoning-effort.design.md` |
| M-3·M-4·M-5·M-7·M-8·M-9 | 기록만(이월) | — |

재평가: I-1 해소로 SC-4 충족, FR-09 충족. 기능 93→96%, 계약 98→99% → **정적 Match Rate 97.4%**(96×0.2 + 96×0.4 + 99×0.4). SC-5 만 미측정.
