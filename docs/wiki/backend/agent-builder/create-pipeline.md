---
title: 에이전트 생성 파이프라인 — 위저드·논스톱 6단계, 정지 지점, 역할 분담, 저장 검증
status: approved
reviewer: 배상규
source_type: conversation
source_refs:
  - idt/src/domain/agent_create_pipeline/stages.py (PipelineStage 6단계·PipelineStop·StageStatus — value가 wire 계약)
  - idt/src/domain/agent_create_pipeline/policies.py (stages_to_run 논스톱 ROLES 제외, halts_on_intent_failure)
  - idt/src/domain/agent_create_pipeline/roles.py (RoleSplitPolicy — 명시/제안/생략, 부모 전용 도구, 상한)
  - idt/src/application/agent_create_pipeline/use_case.py (_run_roles·_apply_confirmed_roles·_intent_failed_outcome·_draft_generation_type)
  - idt/src/application/agent_builder/create_agent_use_case.py (_create_new_sub_agents — 같은 세션 재귀 1단)
  - idt/src/domain/document_generator/policies.py (GenerationTypeRequirementPolicy, GENERATION_TYPE_REQUIRED)
  - idt/src/api/routes/agent_pipeline_router.py (POST /api/v1/agents/pipeline, /stream) · document_generator_router.py (POST /outline-draft)
  - idt/src/infrastructure/config/agent_create_pipeline_config.py (AGENT_PIPELINE_SELECTOR_TOP_K=12)
  - idt/src/api/main.py _build_pipeline_tool_selector (tool_selector_enabled와 독립, 실패 시 NullToolSelector)
  - docs/archive/2026-12/wizard-role-subagents/wizard-role-subagents.report.md (PR #265)
  - docs/archive/2026-12/builder-doc-type-guard/builder-doc-type-guard.report.md (PR #259)
  - docs/archive/2026-12/tool-recommendation-coverage/tool-recommendation-coverage.report.md (PR #272)
  - docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md (출발점 E2E, P1-2·P1-3·P1-4)
confidence: 0.85
version: 1
created: 2026-12-08
updated: 2026-12-08
verified_at: 45569d06
---

# 에이전트 생성 파이프라인 — 위저드·논스톱

> 읽는 시점: **자연어로 에이전트를 만드는 경로(위저드 `AgentCreateEntryPage`, 논스톱 파이프라인 API)를 고치기 전**,
> 파이프라인에 단계를 추가하거나 정지 지점을 바꿀 때, "위저드로 만든 에이전트가 첫 실행에서 실패한다 / 서브에이전트가 안 생긴다 /
> 추천 도구가 빠진다"를 추적할 때.

## 문제

자연어 에이전트 생성 E2E(2026-12-05, 4종 요청)에서 ③ 종목 보고서 요청이 세 군데에서 동시에 무너졌다:
도구 추천이 핵심 도구를 0개 냄(P1-4), "세 담당으로 나눠줘"가 단일 에이전트로 만들어짐(P1-2),
문서생성기를 고른 에이전트가 문서 유형 없이 저장돼 첫 실행이 반드시 실패(P1-3). 세 사이클(#259·#265·#272)이
같은 파이프라인의 다른 단계를 고쳤으므로, 단계 구조와 각 단계의 계약을 한곳에 둔다.

## 검증된 사실

### 1. 고정 6단계와 두 실행 방식

```
POST /api/v1/agents/pipeline (+ /stream, SSE)
INTENT → TOOLS → ROLES → PROMPT → CREATE → BIND
```
- `PipelineStage`·`StageStatus`(ok/degraded/failed/skipped)의 **value 문자열이 응답 `steps[]`와 SSE payload에 그대로** 실린다 — 바꾸면 프론트 계약 파괴.
  미도달 단계는 `finalize_steps`가 skipped로 채워 항상 6개([[sync-sse-dual-exposure]]).
- **위저드** = `stop_after`(`tools`|`prompt`)가 있는 호출. 사람이 단계마다 확인한다.
  **논스톱** = `stop_after` 없음. `stages_to_run(None)`은 ROLES를 **뺀다**(회귀 잠금 — 논스톱 결과는 역할 분담 도입 전과 같다).
- 위저드 ROLES는 TOOLS 다음, 사용자 확인 전이면 `status=roles_proposed`로 정지. 사용자가 고친 역할을 `roles_decided=true`+`roles`로
  다시 보내면 LLM 없이 **재검증만**(에코 신뢰 안 함, [[stateless-hitl-clarification]]). 빈 목록 = 나누지 않기.

### 2. 의도 판정 실패 처리가 두 방식에서 다르다

`halts_on_intent_failure(degraded, stop)` = `degraded and stop is not None`.
- 위저드: INTENT가 degraded면 `status=intent_failed`로 멈추고 화면은 [다시 시도] 카드. 예전엔 의도 없이 진행해 **빈 도구 추천**으로 넘어갔고
  원인을 알 수 없었다(OpenAI 크레딧 소진 때 실측으로 드러남).
- 논스톱: 되물을 사람이 없으므로 기존 계약(degraded여도 진행) 유지.

### 3. TOOLS — 셀렉터

- 파이프라인 셀렉터는 일반 채팅 `tool_selector_enabled` 킬스위치와 **독립**이고, 모델은 env 전용(`tool_selector_model_name`, [[utility-llm-model-resolution]] 표 3행).
  미구성·조립 실패면 `NullToolSelector` → steps.tools=degraded로 지정 도구만 가지고 진행.
- 상한 `AGENT_PIPELINE_SELECTOR_TOP_K` 12(8에서 상향, 실측 최대 7개). 번호 id·서버 묶음 → [[llm-id-selection-contract]].
- 후보 리더(`CatalogCandidateReader`)는 MCP 서버 이름·설명을 `MCPServerRepository`로 채운다 — cipher 필수([[mcp-runtime-tool-shape]] §6).
- 위저드 도구 카드는 추천된 MCP 서버의 나머지 도구를 "○○ 도구 N개 더 보기" 접힌 묶음으로 제안(`SameServerSuggestions`, 형제 0개면 숨김, 확정 후 숨김).
  묶음 제목은 도구 목록 API 응답의 `mcp_server_name`.

### 4. ROLES — 역할 분담 판단과 서브에이전트 생성

- 판단(`RoleSplitPolicy.decide`): **명시** = 요청에 분담 대상어(담당·역할·분담·서브/하위 에이전트)와 나누기 동사가 **함께** 있음(오탐 방지).
  **제안** = 부모 전용을 뺀 도구 3개 이상 AND 출처(MCP 서버 id, 내부는 'internal' 하나) 2개 이상. 그 외 생략.
- **부모 전용 도구**: 결과물 도구(문서생성기·추출기·엑셀·발표·이미지) + 문서 검색(KB 설정이 부모에만 붙으므로 하위로 보내면 KB 없는 검색이 된다, Check G-1) + `internal:wiki_*`.
- 상한: 담당 3개(=`MAX_SUB_AGENTS`, 넘으면 합치고 note), 담당당 도구 10개(넘으면 나머지 부모 — 11개 이상이 응답 500/저장 422를 냈다, G-6), 담당 2개 미만이면 계획 폐기.
- 저장: 생성 요청 `new_sub_agents`(최대 3)를 `CreateAgentUseCase`가 **같은 요청 세션에서 하위 먼저 재귀 생성(1단)** → `sub_agent_configs` 참조로 치환.
  하위도 모델·도구 권한·지침 검증을 전부 거치고, 어느 단계든 예외면 하위까지 롤백(실패 주입 422·고아 0 실측). 하위 이름은 `부모 · 담당`, visibility private.
- 부모 지침에는 `## 담당 위임` 부록이 붙는다.
- 실행 시 하위 결과는 워커 산출 전부가 부모로 간다([[supervisor-graph-contracts]] §5(d)) — 이게 없으면 보고서에서 재무 수치가 빠졌다.
  비용: 역할 분담 부모 실행 $0.75·6분 56초(단일 에이전트 기준선 $0.58·약 2분).

### 5. CREATE — 문서생성기는 문서 유형 없이 저장 불가

- `GenerationTypeRequirementPolicy`를 생성·수정·파이프라인 3경로가 공유. 문서생성기가 있는 **신규 저장**에 문서 유형(섹션 ≥1)이 없으면
  422 `GENERATION_TYPE_REQUIRED`. 수정은 **문서생성기를 새로 붙일 때만** 막는다(기존 미등록 에이전트의 이름 수정 등은 통과).
- 위저드: `POST /api/v1/document-generator/outline-draft`(요청 문장 → 섹션 초안, LLM 1회, 20초, 무저장, 실패해도 200 `degraded=true`)로 카드를 채우고 사용자가 확정.
- 논스톱: CREATE에서 같은 초안을 자동으로 만들어 채운다(`_draft_generation_type`). 섹션 0개일 때만 422 — 예전엔 앞 단계 LLM 비용을 다 쓴 뒤 422로 끝났다(Act-1 G-1).
- 초안 LLM은 보조 LLM 공급자 경유 + `INTERNAL_LLM_TAG`(사용자 스트림에 안 섞임).

### 6. Fix 탭(compose) — 도구 id 표기

composer는 현재 설정 블록을 후보와 같은 표기로 바꿔 보여준다(`to_candidate_tool_id`). 두 표기가 섞이면 LLM이 `internal:` 표기를 돌려주고
검증이 버려 문서생성기가 사라졌다(3/3 재현) — [[llm-id-selection-contract]] §4.

### 7. 알려진 미수정 결함(2026-12-07 기준)

- 위저드가 만든 프롬프트가 4,785자 > 저장 상한 4,000자면 스튜디오 저장 422(실측 발견, 범위 밖).
- 같은 도구 두 표기(`document_generator` + `internal:document_generator`)를 함께 PATCH하면 이후 `agent_tool` 중복키 500(저장 전 표기 정규화 없음).
- 하위 생성 시 `viewer_role` 미전달 → 관리자 KB·그래프 권한이 하위에 적용 안 됨(일반 사용자 영향 없음, G-7).
- 하위 간 참고자료 4000자 절단으로 일부 수치(당기순이익) 누락 가능, 하위 결과 이어붙이기 길이 상한 없음.
- 비활성 서버의 도구가 카탈로그에 남으면 이름 없는 묶음 `MCP 도구 n`(화면 깨짐 없음).

## 다음에 적용하는 법

1. 파이프라인에 단계를 넣으면 `PipelineStage` value(=wire 계약)·`STAGE_ORDER`·프론트 진행바를 함께 바꾸고, **논스톱에서 돌지 여부를 `stages_to_run`에서 명시**한다.
   사람이 확인해야 하는 단계는 위저드 전용이 기본이다.
2. Design에서 "정지하지 않는 경로(논스톱)의 사용자 경험"을 따로 적는다 — 위저드만 생각하면 논스톱이 비용을 다 쓰고 422로 끝나는 경로가 생긴다.
3. 저장 검증 규칙은 도메인 정책 하나에 두고 생성·수정·파이프라인이 같은 함수를 부르게 한다. 수정 경로는 "새로 붙일 때만" 막아 기존 데이터를 볼모로 잡지 않는다.
4. 여러 에이전트를 한 번에 만드는 저장은 같은 세션 재귀로 원자성을 얻는다(별도 보상 트랜잭션 불필요).
5. 실측은 실행 성공 여부가 아니라 **결과물(보고서 docx) 안의 수치**까지 연다 — 하위 결과 1개 전달 결함은 그렇게만 보였다.
6. 백엔드 응답 필드와 위저드 화면이 함께 바뀌므로 한 PR로 머지(API 계약 동기화), 배포는 백엔드 → 프론트, 마이그레이션 없음.

## 관련 문서

- 화면 쪽 API 절단면: [[agent-screens]]
- 프롬프트 생성 이력 테이블: [[erd-prompt-composer]]
- 되묻기 왕복: [[stateless-hitl-clarification]], 단계별 degraded 경계: [[degradation-vs-failure-boundary]]
