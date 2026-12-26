# pipeline-trace-tree Planning Document

> **Summary**: 에이전트 생성 파이프라인의 LangSmith 추적을 요청 단위 트리와 위저드 단위 스레드로 묶는다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-15
> **Status**: Draft
> **선행 사이클**: `idt/docs/02-design/features/pipeline-langsmith-tracing.design.md` (2026-09-20)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 파이프라인의 LLM 호출이 LangSmith에 각각 독립된 트레이스로 올라간다. 요청 1건이 3~5개 행으로 흩어지고 `request:<id>` 태그로만 이어져, 어느 단계에서 무엇이 실패했는지 사람이 목록을 맞춰 봐야 한다. 위저드의 되묻기·도구 확인·생성 요청은 서로 이을 단서가 없다. |
| **Solution** | 요청마다 부모 run을 하나 만들고 단계 run과 LLM 호출을 그 아래에 붙인다. 프론트가 위저드를 열 때 만든 ID를 모든 요청에 실어 보내고, 서버는 이 값을 스레드 메타데이터로 기록한다. |
| **Function/UX Effect** | LangSmith Traces 탭에서 요청 1건이 행 하나가 되고, 펼치면 단계별 상태·사유·소요 시간과 그 아래 LLM 호출이 보인다. Threads 탭에서는 위저드 한 번의 모든 요청이 시간순으로 한 묶음이 된다. |
| **Core Value** | 에이전트 생성이 실패하거나 느릴 때 원인 단계를 트리 하나에서 찾는다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 요청 1건의 흐름이 여러 트레이스로 흩어져 있어 실패·지연 원인을 사람이 추적하기 어렵다. |
| **WHO** | 1차 백엔드 개발자·운영자(LangSmith 사용자). 2차 P2(에이전트 소유자) — 생성 실패 문의의 원인 규명 대상. |
| **RISK** | 파이프라인은 async generator이고 SSE 라우터가 `anext()`마다 새 task를 만든다. contextvar로 부모를 유지하면 단계 사이에서 끊기거나 소비자 쪽으로 샌다(선행 Design §7-2). |
| **SUCCESS** | 요청 1건 = 루트 트레이스 1개, 그 아래 실행된 단계 전부와 LLM 호출이 자식으로 붙는다. 같은 위저드 ID의 요청이 Threads에서 한 묶음이다. 기존 추적 경로 회귀 0. |
| **SCOPE** | 백엔드 추적 구조(트리) + API 요청 필드 1개 + 프론트 위저드 ID 전달. 다른 추적 경로(agent-run·general-chat 등)와 LangSmith 외 관측 수단은 범위 밖. |

---

## 1. Overview

### 1.1 Purpose

에이전트 생성 파이프라인(`/api/v1/agents/pipeline`, `/pipeline/stream`) 요청 1건을 LangSmith에서 하나의 트리로 보고, 위저드 한 번에 걸친 여러 요청을 한 스레드로 본다.

### 1.2 Background

2026-12-15 LangSmith `agent-create-pipeline` 프로젝트 실측(최근 1일, 12 트레이스):

- 요청 1건이 `RunnableSequence`(의도 분석) 1행 + `ChatOpenAI`(도구 선별) 1행 + `ChatOpenAI`(역할 계획 또는 하위 에이전트 매칭) 1행으로 따로 올라간다. 모두 `ls_run_depth: 0`인 루트다.
- 행 이름이 `RunnableSequence`·`ChatOpenAI`라 어느 단계인지는 태그(`stage:intent`)를 열어야 알 수 있다. 일부 행은 태그가 `+2 more`로 접혀 `request:` 태그가 목록에 보이지 않는다.
- LLM을 부르지 않는 단계(create·bind·의도 재사용)는 기록이 없다. 저장 단계에서 실패하면 LangSmith에는 흔적이 남지 않는다.
- 위저드는 되묻기(round 0·1·2) → 도구 확인(`stop_after=tools`) → 프롬프트 → 생성이 각각 별도 HTTP 요청이고 요청마다 `request_id`가 새로 발급된다. 요청 사이를 잇는 값이 없다.

선행 사이클(pipeline-langsmith-tracing)은 "추적이 아예 없던 상태"를 해결하면서 `tracing_v2_enabled` contextvar 방식을 골랐다. 이 API는 run 이름·메타데이터·부모 지정을 받지 않아 태그로 대체했고(선행 Design §7-3), 그 결과가 지금의 흩어진 트레이스다.

이후 market-analysis 작업에서 `trace_tree()` 헬퍼(`idt/src/infrastructure/langsmith/langsmith.py:283`)가 추가됐다. 부모 run을 열고 그 안의 실행을 자식으로 묶는 기능이며 이번 작업의 재사용 후보다.

### 1.3 Related Documents

- 선행 Plan/Design: `idt/docs/01-plan/features/pipeline-langsmith-tracing.plan.md`, `idt/docs/02-design/features/pipeline-langsmith-tracing.design.md`
- 위키: `docs/wiki/backend/patterns/stateless-hitl-clarification.md` (무상태 되묻기·에코백), `docs/wiki/backend/patterns/sse-heartbeat-async-generator.md` (SSE 제너레이터와 task)
- 코드: `idt/src/application/agent_create_pipeline/use_case.py` (`_stage`), `idt/src/api/routes/agent_pipeline_router.py`, `idt/src/infrastructure/langsmith/langsmith.py`

---

## 2. Scope

### 2.1 In Scope

- [ ] 요청 1건마다 루트 run 1개 생성 (이름으로 파이프라인임을 식별)
- [ ] 실행된 단계마다 단계 run 생성 — LLM을 부르지 않는 단계 포함, 상태·사유·소요 시간 기록
- [ ] 단계 안의 LLM 호출(병렬 호출 포함)이 해당 단계 run의 자식으로 붙음
- [ ] 동기 POST와 SSE 두 경로 모두 같은 트리 구조
- [ ] API 요청에 위저드 ID 필드 추가(선택값), 프론트 위저드가 생성·전달
- [ ] 위저드 ID를 LangSmith 스레드 메타데이터로 기록
- [ ] 기존 태그(`agent-create-pipeline`, `stage:`, `request:`, `round:`, `stop:`)와 프로젝트명 유지

### 2.2 Out of Scope

- agent-run·general-chat·document-extractor 등 다른 추적 경로의 구조 변경
- `ai_run.langsmith_trace_id` 적재 결함(선행 Design §12-2) 수정
- LangSmith에 `LANGSMITH_TRACING=false`인데도 트레이스가 올라가는 현상의 원인 조사 — 별도 확인 대상
- 위저드 ID의 DB 저장, 서버 측 세션 관리
- 위저드 이후 단계(스튜디오 편집, 생성된 에이전트의 첫 실행)를 같은 스레드에 잇는 일
- 추적 on/off 전용 스위치 추가 (API 키 유무로 제어하는 기존 계약 유지)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 파이프라인 요청 1건은 LangSmith에서 루트 트레이스 1개로 기록된다. | High | Pending |
| FR-02 | 루트 run 이름만으로 파이프라인 요청임을 알 수 있다 (`RunnableSequence`·`ChatOpenAI`가 루트로 보이지 않는다). | High | Pending |
| FR-03 | 실행된 단계마다 루트의 자식 run이 생기고, 이름에 단계가 드러난다. | High | Pending |
| FR-04 | 단계 run에는 상태(ok/degraded/failed)·사유·소요 시간이 남는다. LLM을 부르지 않는 단계도 같다. | High | Pending |
| FR-05 | 단계 안의 LLM 호출은 그 단계 run의 자식이다. `asyncio.gather`로 병렬 실행한 호출(도구 선별 + 하위 에이전트 매칭)도 같은 단계 아래에 붙는다. | High | Pending |
| FR-06 | 루트 run의 출력에 최종 상태(`need_input`/`tools_proposed`/`created`/`failed` 등)와 단계별 결과 요약이 남는다. | Medium | Pending |
| FR-07 | 루트 run의 입력에는 사용자 요청 원문을 넣지 않는다. 라운드·정지 지점·요청 길이 등 메타만 넣는다. | High | Pending |
| FR-08 | 단계가 예외로 끝나면 단계 run과 루트 run이 오류 상태로 닫힌다. 예외는 기존처럼 호출자에게 전파된다. | High | Pending |
| FR-09 | 클라이언트가 중간에 연결을 끊어 제너레이터가 닫혀도 루트 run이 열린 채 남지 않는다. | Medium | Pending |
| FR-10 | API 요청 스키마에 위저드 ID 필드(선택값, 형식·길이 검증)를 추가한다. 없으면 FR-01~09만 적용된다. | High | Pending |
| FR-11 | 프론트 위저드는 열릴 때 ID를 한 번 만들고, 그 위저드에서 보내는 모든 파이프라인 요청에 싣는다. 위저드를 새로 열면 새 ID다. | High | Pending |
| FR-12 | 위저드 ID가 있으면 루트 run에 LangSmith 스레드 메타데이터로 기록되어, 같은 ID의 요청이 Threads 탭에서 한 묶음으로 보인다. | High | Pending |
| FR-13 | 기존 태그와 프로젝트명(`agent-create-pipeline`)을 유지한다. 저장된 필터가 끊기지 않는다. | Medium | Pending |
| FR-14 | 파이프라인을 거치지 않는 호출(`intent_router`, `prompt_composer_router` 직접 호출)에는 이 트리가 붙지 않는다. | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 안정성 | 추적 설정·전송 실패가 파이프라인 결과와 SSE 이벤트를 바꾸지 않는다. | 추적 계층이 예외를 던지는 단위 테스트 + 기존 파이프라인 테스트 전체 통과 |
| 격리 | 추적 컨텍스트가 `yield`를 가로질러 소비자 쪽으로 새지 않는다 (선행 Design §7-2 유지). | 소비자 쪽에서 추적 컨텍스트가 보이지 않음을 단언하는 테스트 |
| 무키 환경 | API 키가 없으면 run을 만들지 않고 외부 전송을 시도하지 않는다. | 키 없는 환경 단위 테스트 |
| 개인정보 | 루트·단계 run에 마스킹을 거치지 않은 사용자 입력이 들어가지 않는다. | 루트·단계 run의 inputs/outputs/metadata 키를 고정하는 테스트 |
| 하위호환 | 위저드 ID를 보내지 않는 기존 클라이언트의 요청·응답이 바뀌지 않는다. | 기존 라우터 테스트 무수정 통과 |
| 계층 | domain 계층에 LangSmith·LangChain 의존이 생기지 않는다. | `/verify-architecture` |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] **SC-1** 위저드에서 요청 1건을 보내면 LangSmith Traces에 루트 행이 1개만 생긴다 (실측).
- [ ] **SC-2** 루트를 펼치면 실행된 단계가 순서대로 보이고, 도구 단계 아래에 병렬 LLM 호출 2건이 모두 붙어 있다 (실측).
- [ ] **SC-3** 저장 단계(create)까지 간 요청에서 create·bind 단계가 상태·소요 시간과 함께 보인다 (실측).
- [ ] **SC-4** 위저드 한 번(되묻기 1회 이상 → 도구 확인 → 생성)의 모든 요청이 Threads 탭에서 한 스레드로 묶인다 (실측).
- [ ] **SC-5** LLM 호출이 실패한 단계가 트리에서 오류 또는 degraded로 구분된다 (실측 또는 실패 주입).
- [ ] **SC-6** 루트·단계 run에 사용자 요청 원문이 없다 (테스트 + 실측).
- [ ] **SC-7** 기존 백엔드 파이프라인·langsmith 테스트와 프론트 위저드 테스트가 회귀 없이 통과한다.
- [ ] **SC-8** API 계약 동기화: 백엔드 스키마와 프론트 타입이 같은 필드를 갖는다 (`/api-contract-sync`).

### 4.2 Quality Criteria

- [ ] 신규 코드 단위 테스트 작성 (TDD: 실패 확인 → 구현)
- [ ] 함수 40줄·if 중첩 2단계 규칙 준수
- [ ] 수정 파일 기준 lint 신규 오류 0
- [ ] `/verify-architecture`, `/verify-logging` 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| SSE 라우터가 `anext()`마다 새 task를 만들어 contextvar가 단계 사이에 유지되지 않는다. 기존 `trace_tree`(contextvar 기반)로 제너레이터 전체를 감싸면 부모가 끊기거나 §7-2를 위반한다. | High | High | 부모 run을 contextvar가 아니라 요청 컨텍스트 객체(`_Run`)에 들고, 단계마다 `await` 구간에서만 부모를 지정해 연다. 구체 방식은 Design에서 실측으로 확정한다. |
| 제너레이터가 중간에 닫히면(need_input 반환, 클라이언트 연결 종료, 예외) 루트 run이 닫히지 않고 LangSmith에 "진행 중"으로 남는다. | Medium | Medium | 루트 종료를 `finally`에서 수행하고, 조기 종료 경로별 테스트를 둔다. |
| 단계 run과 기존 `tracing_v2_enabled` 스코프가 겹쳐 LLM 호출이 루트와 독립 트레이스 양쪽에 이중 기록된다. | Medium | Medium | 기존 `pipeline_tracing`을 새 방식으로 대체하고, 한 호출이 한 번만 기록되는지 테스트로 고정한다. |
| LangSmith 스레드 메타데이터 키(`session_id`/`thread_id`/`conversation_id`)와 자식 run 전파 조건이 예상과 다르다. | Medium | Medium | Design 단계에서 langsmith 0.11.1 문서와 실측으로 확인한다. |
| 루트 run을 수동으로 만들고 닫는 코드가 요청마다 네트워크 전송을 유발해 지연이 생긴다. | Low | Low | langsmith 클라이언트의 백그라운드 전송을 그대로 쓴다. Design에서 동기 구간이 없는지 확인한다. |
| 프론트가 위저드 ID를 재사용해(새로고침·뒤로가기) 서로 다른 작업이 한 스레드에 섞인다. | Low | Medium | ID 수명을 "위저드 컴포넌트 마운트 1회"로 정하고 저장소(localStorage 등)에 두지 않는다. |
| 타임아웃으로 취소된 LLM 호출의 run 상태가 트리에서 어떻게 보이는지 미확인 (선행 Design §7-4). | Low | Medium | 실측에서 확인하고, 단계 run의 사유 필드로 보완한다. |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `AgentPipelineRequest` (`idt/src/interfaces/schemas/agent_pipeline.py`) | API Schema | 위저드 ID 필드 추가 (선택값) |
| `AgentCreatePipelineUseCase.run()` / `_stage()` | Application | 인자 1개 추가, 루트·단계 run 생성 |
| `pipeline_tracing` 및 관련 헬퍼 (`idt/src/infrastructure/langsmith/langsmith.py`) | Infrastructure | 트리 방식으로 교체 또는 확장 |
| `AgentPipelineRequest` 타입 (`idt_front/src/types/agentPipeline.ts`) | Frontend Type | 같은 필드 추가 |
| 위저드 요청 조립부 (`idt_front/src/pages/AgentCreateEntryPage/index.tsx`, `useAgentPipelineStream.ts`) | Frontend | ID 생성·전달 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `AgentPipelineRequest` | READ | `agent_pipeline_router.py` `_run_kwargs` (동기·SSE 공용) | 필드 추가 — 인자 전달 1줄 |
| `AgentPipelineRequest` | CREATE | `idt_front` `agentPipelineService.ts` → `useAgentPipelineStream.ts` → `AgentCreateEntryPage` | 선택값이라 기존 호출 그대로 동작. 위저드만 값을 채움 |
| `use_case.run()` | CALL | `agent_pipeline_router.py` 2곳 (`run_pipeline`, `_sse_stream`) | 키워드 인자 추가 — 기본값으로 하위호환 |
| `use_case.run()` | CALL | `idt/tests/application/agent_create_pipeline/*` 11개 파일 | 기본값으로 무수정 통과가 목표 |
| `pipeline_tracing` | CALL | `use_case.py:_stage` 1곳 | 교체 대상 |
| `pipeline_tracing` | TEST | `tests/infrastructure/langsmith/test_pipeline_tracing.py`, `tests/application/agent_create_pipeline/test_tracing.py` | 계약이 바뀌면 테스트 갱신 필요 |
| `scoped_tracing` | CALL | `analyze_excel_use_case.py` 등 | 변경 없음 (건드리지 않음) |
| `trace_tree` | CALL | market-analysis 회차 실행 경로 | 재사용 시 시그니처를 바꾸지 않는다 |
| 의도·프롬프트 싱글턴 어댑터 | SHARED | `intent_router.py`, `prompt_composer_router.py` 직접 호출 | 파이프라인 경유 호출에만 트리가 붙어야 함 (FR-14) |

### 6.3 Verification

- [ ] 위 호출자 전부가 변경 후에도 동작함을 테스트로 확인
- [ ] 위저드 ID 미전송 요청의 응답이 변경 전과 동일
- [ ] market-analysis의 `trace_tree` 사용처 회귀 없음

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | 단순 구조 | 정적 사이트 | ☐ |
| **Dynamic** | 기능 모듈 + BaaS | 웹앱 MVP | ☐ |
| **Enterprise** | 계층 분리·DI | 복잡한 아키텍처 | ☑ |

기존 Thin DDD(domain → application → infrastructure) 구조를 그대로 따른다.

### 7.2 Key Architectural Decisions

Design 단계에서 3안을 비교해 확정한다. Plan에서 고정하는 것은 아래뿐이다.

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 부모 run 보관 위치 | contextvar / 요청 컨텍스트 객체 | 요청 컨텍스트 객체 | SSE 경로는 `anext()`마다 task가 달라 contextvar가 유지되지 않는다 |
| 추적 컨텍스트 범위 | 제너레이터 전체 / 단계의 `await` 구간 | `await` 구간 | 선행 Design §7-2 규칙 유지 |
| 위저드 ID 발급 주체 | 프론트 생성 / 서버 발급 후 에코백 | 프론트 생성 | 요청 필드 1개로 끝나고 첫 요청부터 ID가 있다 (사용자 확정) |
| 루트 입력 내용 | 원문 포함 / 메타만 | 메타만 | 마스킹되지 않은 입력을 외부로 보내지 않는다 (사용자 확정) |
| 표시 단계 | LLM 단계만 / 실행된 모든 단계 | 모든 단계 | 저장 단계 실패도 트리에서 보여야 한다 (사용자 확정) |
| domain Port 시그니처 | 변경 / 무변경 | 무변경 | 선행 Design D1 유지 |

### 7.3 Clean Architecture Approach

```
Selected Level: Enterprise

변경 계층:
  interfaces/schemas   — 요청 필드 1개
  api/routes           — 인자 전달
  application          — use_case.run / _stage 에서 추적 헬퍼 호출
  infrastructure       — langsmith 헬퍼 (루트·단계 run)
  domain               — 변경 없음
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종 (루트·idt·idt_front)
- [x] `idt/docs/rules/logging.md`, `testing.md`
- [x] ESLint·TypeScript 설정 (프론트)

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| run 이름 규칙 | 없음 (`RunnableSequence` 등 자동 이름) | 루트·단계 run 이름 형식 | High |
| 메타데이터 키 | 없음 (태그만 사용) | 루트·단계 run의 metadata/inputs/outputs 키 목록 | High |
| 위저드 ID 필드명·형식 | 없음 | 필드명, UUID 형식 검증, 최대 길이 | High |
| 프론트 상수 위치 | `as const`는 `src/types/*.ts` | 해당 시 준수 | Low |

### 8.3 Environment Variables Needed

없음. 기존 `LANGCHAIN_API_KEY` / `LANGSMITH_API_KEY`를 그대로 쓴다.

### 8.4 Pipeline Integration

해당 없음 (9단계 개발 파이프라인 미사용).

---

## 9. Next Steps

1. [ ] `/pdca design pipeline-trace-tree` — 3안 비교, langsmith 0.11.1 실측(부모 지정 방식, 스레드 메타데이터 키, 조기 종료 시 run 상태)
2. [ ] 설계 확정 후 `/pdca do`
3. [ ] 실측 SC-1~SC-5는 백엔드·프론트 dev 서버와 LangSmith 화면이 필요

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-15 | 최초 작성. 범위(요청 트리 + 위저드 스레드), 루트 입력 메타만, 프론트 ID 생성, 모든 단계 표시 확정. | 배상규 |
