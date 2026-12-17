# pipeline-trace-tree Design Document

> **Summary**: 파이프라인 요청마다 루트 run을 요청 컨텍스트에 들고, 단계의 `await` 구간에서만 부모를 지정해 트리를 만든다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-17
> **Status**: Draft
> **Planning Doc**: [pipeline-trace-tree.plan.md](../../01-plan/features/pipeline-trace-tree.plan.md)
> **선택 아키텍처**: Option C — 전용 모듈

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

### 1.1 Design Goals

- LangSmith Traces에서 요청 1건이 행 하나로 보이고, 펼치면 단계와 LLM 호출이 나온다.
- 위저드 한 번에 보낸 요청들이 Threads에서 한 묶음이 된다.
- 추적 실패와 API 키 부재가 파이프라인 결과에 영향을 주지 않는다.

### 1.2 Design Principles

- 부모 run은 contextvar가 아니라 `_Run`(요청 컨텍스트)이 소유한다.
- 추적 컨텍스트는 단계의 `await`만 감싸고 `yield`를 포함하지 않는다.
- 루트·단계 run에 싣는 값은 허용 목록으로 고정한다. 사용자 입력과 예외 메시지는 싣지 않는다.

### 1.3 실측 결과 (Design 단계)

langsmith 0.11.1 / langchain_core 1.6.0. `Client.create_run`·`update_run`을 가로채 전송 내용을 검사했다. 네트워크 전송은 없었다.

| 확인 항목 | 결과 |
|---|---|
| `anext()`마다 새 task로 소비할 때 트리 유지 | 루트 > 단계 > LLM 연결, 같은 trace |
| `asyncio.gather` 병렬 LLM 호출 | 2건 모두 같은 단계의 자식 |
| 소비자 쪽 컨텍스트 누출 | 0건 |
| `tracing_context(parent=...)` 사용 시 `thread_id` 전파 | 단계·LLM run까지 전파 |
| `ls.trace(parent=...)`만 사용 시 `thread_id` 전파 | LLM run에는 전파되지 않음 → 채택하지 않음 |
| `create_child`로 단계 run을 직접 열고 닫기 | 예외 타입만 기록 가능. 예외 메시지는 전송 내용에 없음 |
| `yield` 지점에서 소비자가 `aclose` 없이 사라짐 | 루트가 닫힘 (`GeneratorExit`) |
| LLM 대기 중 취소 | 루트·단계·LLM run 모두 닫힘 (`CancelledError`) |

Threads 탭에서 `thread_id`가 실제로 한 묶음이 되는지는 LangSmith 화면이 필요하므로 Do 단계의 실측(SC-4)에서 확인한다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 포트 분리 | C: 전용 모듈 |
|----------|:-:|:-:|:-:|
| **방식** | `langsmith.py`에 함수 추가 | 추적 포트 + 구현체 2개 주입 | 파이프라인 추적 파일 1개 |
| **신규 파일 (테스트 제외)** | 0 | 3~4 | 1 |
| **복잡도** | 낮음 | 높음 | 중간 |
| **유지보수성** | 중간 (325줄 파일이 더 커짐) | 높음 | 높음 |
| **위험** | 루트 개폐 책임이 유스케이스에 흩어짐 | 구현체가 하나인 추상화 | 낮음 |

**Selected**: Option C — **Rationale**: run을 열고 닫는 책임이 한 객체에 모이고, DI 배선을 늘리지 않는다. application에서 `infrastructure/langsmith`를 import하는 선례가 이미 있다.

### 2.1 Component Diagram

```
AgentCreateEntryPage (wizardId)
   │  wizard_id
   ▼
agent_pipeline_router ──▶ AgentCreatePipelineUseCase.run()
                               │ _Run.trace
                               ▼
                          PipelineTrace ──▶ langsmith RunTree
                            ├ open()    루트 생성
                            ├ stage()   단계 run + 부모 지정
                            └ close()   루트 종료
```

### 2.2 LangSmith 트리

```
에이전트 생성 · round 0 · tools          ← 루트
├─ 1. intent                  {status, reason, elapsed_ms}
│   └─ RunnableSequence → ChatAnthropic
└─ 2. tools                   {status, reason, elapsed_ms}
    ├─ ChatAnthropic          도구 선별
    └─ ChatAnthropic          하위 에이전트 매칭
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `PipelineTrace` | `langsmith.RunTree`, `langsmith.tracing_context` | run 생성, 부모 지정 |
| `PipelineTrace` | `langsmith.py`의 `_tracing_enabled`, `PIPELINE_PROJECT_NAME`, `PIPELINE_COMMON_TAG` | 키 판별·프로젝트명 공유 |
| `use_case.py` | `PipelineTrace` | `pipeline_tracing` 대체 |

---

## 3. 추적 데이터 모델

DB 변경은 없다. LangSmith로 보내는 값은 아래로 고정한다.

### 3.1 루트 run

| 항목 | 값 |
|---|---|
| name | `에이전트 생성 · round {n} · {stop_after}` (`stop_after` 미지정이면 `nonstop`) |
| run_type / project | `chain` / `agent-create-pipeline` |
| inputs | `round`, `stop_after`, `request_length`, `history_count`, `answer_count`, `tool_count`, `tools_confirmed`, `intent_reused`, `roles_decided` |
| outputs | `status`, `steps: [{stage, status, elapsed_ms}]` |
| metadata | `request_id`, `thread_id`(위저드 ID가 있을 때만) |
| tags | `agent-create-pipeline`, `request:{id}`, `round:{n}`, `stop:{stop}` |
| error | 예외 타입 이름만 |

`status`는 정상 종료면 `PipelineOutcome.status`, 예외면 `failed`, 취소·연결 종료면 `aborted`다. 예외로 끝난 단계는 `steps`에 들어가지 않고, 트리의 단계 run에 오류로 표시된다.

### 3.2 단계 run

| 항목 | 값 |
|---|---|
| name | `{순번}. {stage}` (실행 순서) |
| outputs | `status`, `reason`, `elapsed_ms` (예외로 끝나면 `status`만) |
| tags | 루트 태그 + `stage:{stage}` |
| error | 예외면 타입 이름. 예외 없이 `failed` 기록이면 `stage_failed` |

- `reason`은 `ok`·`degraded`·`skipped` 기록에서만 싣고 200자로 자른다. `failed`의 사유는 `str(e)`에서 오므로(`_run_bind`) 싣지 않는다. 상세 내용은 서버 로그를 `request_id`로 조회한다.
- LLM run은 단계의 태그를 물려받아, `stage:`·`request:` 태그로 저장한 필터가 유지된다.

---

## 4. API Specification

### 4.1 Endpoint List

| Method | Path | 변경 |
|--------|------|------|
| POST | `/api/v1/agents/pipeline` | 요청 필드 1개 추가 |
| POST | `/api/v1/agents/pipeline/stream` | 동일 |

### 4.2 요청 필드

```python
# idt/src/interfaces/schemas/agent_pipeline.py
wizard_id: UUID | None = None
"""위저드 1회를 묶는 추적용 ID. 실행 결과에 영향을 주지 않는다."""
```

```typescript
// idt_front/src/types/agentPipeline.ts
wizard_id?: string | null;
```

- UUID가 아니면 422. 태그·메타데이터에 임의 문자열이 들어가지 않게 한다.
- 응답 변경은 없다. `session_id`(프롬프트 세션)와는 다른 값이다.
- 권한 판단과 데이터 조회에 쓰지 않는다.

---

## 5. UI/UX Design

화면 변경은 없다.

### 5.1 위저드 ID 수명

| 시점 | 동작 |
|---|---|
| 페이지 마운트 | `useState(() => crypto.randomUUID())` (`TestChatView.tsx:29`와 같은 방식) |
| 모든 요청 | `dispatch()` 한 곳에서 `body`에 `wizard_id`를 합친다. 발송 경로 4곳이 전부 이 함수를 지난다 |
| 의도 판정 재시도 | 같은 ID |
| [처음부터] | `handleRestart`에서 새 ID |

---

## 6. Error Handling

| 상황 | 동작 |
|---|---|
| API 키 없음 | 빈 동작. run을 만들지 않는다 |
| 루트 생성 실패 | 경고 로그 1회. 이후 단계도 추적 없이 진행한다 |
| 단계 run 생성 실패 | 경고 로그. 해당 단계는 추적 없이 실행한다. 순번은 건너뛴다 |
| 부모 지정(`tracing_context`) 실패 | 경고 로그. 단계는 실행되고 단계 run도 닫힌다 |
| run 종료 실패 | 경고 로그. 원래 예외와 반환값을 유지한다 |
| 단계 예외 | 단계와 루트를 오류로 닫고 같은 예외를 다시 던진다 |
| 취소·연결 종료 | `finally`에서 루트를 `aborted`로 닫는다 |

추적 코드의 `try/except`가 단계 본문의 예외를 삼키면 안 된다. 추적 호출과 본문 실행을 분리해 감싼다.

---

## 7. Security Considerations

- [ ] 루트·단계 run에 `user_request`, 답변 내용, 이력, 에이전트 이름, 예외 메시지를 싣지 않는다
- [ ] 허용 키 목록을 테스트로 고정한다
- [ ] `wizard_id`는 UUID 형식만 받는다

LLM run의 입력은 지금처럼 PII 마스킹 프록시를 거친 값이다. 마스킹은 현재 설정(shadow/on)을 따르며 이번 작업에서 바꾸지 않는다. LLM run의 오류 본문도 기존과 같다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | `PipelineTrace` | pytest, `Client` 가로채기 (`test_trace_tree.py`의 `posted` 방식) |
| 통합 | 유스케이스·라우터 | pytest |
| 프론트 | 위저드 요청 본문 | Vitest + MSW |
| 실측 | LangSmith 화면 | 브라우저 |

### 8.2 백엔드

| ID | 내용 | 근거 |
|---|---|---|
| T-01 | 키 없음 → 전송 0건, 본문은 실행됨 | NFR |
| T-02 | 루트 1개, 단계는 루트의 자식, 전부 같은 trace | FR-01·03 |
| T-03 | 단계 안 LangChain 호출과 `gather` 2건이 단계의 자식 | FR-05 |
| T-04 | 위저드 ID가 있으면 전 run에 `thread_id`, 없으면 키 자체가 없음 | FR-10·12 |
| T-05 | 루트·단계의 inputs/outputs/metadata 키가 §3 목록과 같음 | FR-07 |
| T-06 | 사용자 요청·예외 메시지 문자열이 루트·단계 전송 내용에 없음 | FR-07, SC-6 |
| T-07 | 단계 예외 → 단계·루트가 오류로 닫히고 같은 예외가 전파됨 | FR-08 |
| T-08 | 단계 도중 취소, `yield` 지점에서 소비 중단 → 루트가 닫힘 | FR-09 |
| T-09 | 루트 생성·단계 생성·종료가 각각 예외를 던져도 이벤트 순서와 결과가 같음 | NFR |
| T-10 | 논스톱 실행에서 create·bind 포함 실행된 단계가 모두 순서대로 기록됨 | FR-03·04 |
| T-11 | `anext()`를 새 task로 소비해도 트리가 유지되고 소비자 쪽 누출 0 | 격리 |
| T-12 | 같은 어댑터를 파이프라인 밖에서 부르면 부모가 없음 | FR-14 |
| T-13 | LLM 호출 1회당 run 1개 (이중 기록 없음), 기존 태그 유지 | FR-13 |
| T-14 | 라우터: `wizard_id`가 유스케이스로 전달됨, 잘못된 형식 422, 미전송 시 기존과 동일 | FR-10 |

기존 `test_tracing.py`는 관측 대상을 `tracing_v2_callback_var`에서 현재 run tree로 바꾼다. `test_pipeline_tracing.py`는 대상 함수가 없어져 삭제하고 `test_pipeline_trace.py`가 대신한다. 두 파일이 검증하던 성질(누출 없음·공유 어댑터 격리·이벤트 순서)은 유지한다.

### 8.3 프론트

| ID | 내용 |
|---|---|
| F-01 | 되묻기 → 도구 확인 → 프롬프트 요청의 `wizard_id`가 모두 같음 |
| F-02 | [처음부터] 이후 요청은 다른 `wizard_id` |
| F-03 | 의도 판정 재시도는 같은 `wizard_id` |

### 8.4 실측

| SC | 확인 방법 |
|---|---|
| SC-1·2 | 위저드 요청 1건 → Traces 루트 1행, 도구 단계 아래 LLM 2건 |
| SC-3 | 논스톱 요청 1건 → create·bind 단계 표시 |
| SC-4 | 되묻기 포함 위저드 1회 → Threads 1묶음 |
| SC-5 | 실패 단계가 오류 또는 degraded로 구분됨 |

SC-3은 주의가 필요하다. 위저드 화면은 프롬프트 단계까지만 파이프라인을 쓰므로(`stop_after`가 `tools` 또는 `prompt`) create·bind는 `stop_after` 없는 API 호출에서만 실행된다. 실측하면 테스트 에이전트가 하나 저장된다. 위저드의 최종 저장(스튜디오)은 Plan §2.2에 따라 이 스레드에 들어가지 않는다.

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| `PipelineTrace` | Infrastructure | `idt/src/infrastructure/langsmith/pipeline_trace.py` |
| `run` / `_stage` | Application | `idt/src/application/agent_create_pipeline/use_case.py` |
| `wizard_id` | Interfaces | `idt/src/interfaces/schemas/agent_pipeline.py` |
| 전달 | API | `idt/src/api/routes/agent_pipeline_router.py` |
| ID 생성 | Frontend | `idt_front/src/pages/AgentCreateEntryPage/index.tsx` |

domain 계층은 바꾸지 않는다. `PipelineTrace`는 단계 이름·상태를 문자열로 받아 application 타입에 의존하지 않는다.

---

## 10. Coding Convention Reference

- 함수 40줄·if 중첩 2단계 이내 (`idt/CLAUDE.md` §3)
- 단계 순번·이름·reason 길이 상한은 모듈 상수로 둔다
- 프론트 컴포넌트 파일에서 런타임 상수를 export하지 않는다

---

## 11. Implementation Guide

### 11.1 인터페이스와 배선

```python
# idt/src/infrastructure/langsmith/pipeline_trace.py
class PipelineTrace:
    @classmethod
    def open(cls, *, request_id, round_, stop_after, inputs, wizard_id=None) -> "PipelineTrace": ...

    @contextmanager
    def stage(self, stage: str) -> Iterator["StageSpan"]: ...

    def close(self, *, status: str, steps: list[dict], error: str | None = None) -> None: ...

class StageSpan:
    def finish(self, *, status: str, reason: str | None, elapsed_ms: int) -> None: ...
```

`stage()` 내부: `root.create_child(...)` → `post()` → `tracing_context(parent=child, enabled=True, project_name=...)` 안에서 본문 실행 → `finally`에서 `end()`·`patch()`.

```python
# use_case.py — run() 은 컨텍스트 생성, _traced() 는 루트 수명, _execute() 는 단계 진행을 맡는다
# 아래는 _traced() 의 골자. 의도 단계 직후의 정지 판단은 _intent_halt() 로 분리했다
ctx.trace = PipelineTrace.open(...)
status, error = "aborted", None
try:
    async with aclosing(self._execute(ctx)) as events:
        async for item in events:
            if isinstance(item, PipelineOutcome):
                status = item.status
            yield item
except Exception as e:
    status, error = "failed", type(e).__name__
    raise
finally:
    ctx.trace.close(status=status, steps=_trace_steps(ctx.records), error=error)
```

- `run()`의 `yield`는 추적 컨텍스트 밖에 있다. 루트는 객체로만 들고 있으므로 §7-2 규칙을 지킨다.
- `aclosing`은 바깥 제너레이터가 닫힐 때 `_execute()`도 즉시 닫기 위해 쓴다.
- `_stage()`는 `with ctx.trace.stage(stage) as span:` 안에서 `await stage_fn(ctx)`를 실행하고 `span.finish(...)`를 부른 뒤, 블록 밖에서 `yield`한다.
- 기존 `pipeline_tracing`·`_pipeline_tags`는 호출자가 없어지므로 삭제한다. `scoped_tracing`·`trace_tree`는 그대로 둔다.

### 11.2 Implementation Order

1. [x] T-01~T-07 작성 → 실패 확인 → `pipeline_trace.py` 구현
2. [x] T-08~T-13 작성, 기존 추적 테스트 2개 파일 갱신 → `use_case.py` 배선 → `pipeline_tracing` 삭제
3. [x] T-14 작성 → 스키마·라우터에 `wizard_id` 추가
4. [x] F-01~F-03 작성 → 프론트 타입·`dispatch`·`handleRestart` 수정
5. [x] 회귀: 파이프라인·langsmith·market-analysis 백엔드 테스트, 위저드 프론트 테스트
6. [x] `/verify-architecture`, `/verify-logging`
7. [ ] 실측 SC-1~SC-5

| 파일 | 유형 |
|---|---|
| `idt/src/infrastructure/langsmith/pipeline_trace.py` | 신규 |
| `idt/src/infrastructure/langsmith/langsmith.py` | 수정 (삭제) |
| `idt/src/application/agent_create_pipeline/use_case.py` | 수정 |
| `idt/src/interfaces/schemas/agent_pipeline.py` | 수정 |
| `idt/src/api/routes/agent_pipeline_router.py` | 수정 |
| `idt_front/src/types/agentPipeline.ts` | 수정 |
| `idt_front/src/pages/AgentCreateEntryPage/index.tsx` | 수정 |
| 테스트 | 신규·갱신 |

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | 선행 |
|--------|-----------|-------------|------|
| 추적 트리 | `module-1` | `PipelineTrace` + 유스케이스 배선 (T-01~T-13) | — |
| 위저드 스레드 | `module-2` | API 필드 + 프론트 ID (T-14, F-01~F-03) | module-1 |
| 실측 | `module-3` | LangSmith 화면 확인 (SC-1~SC-5) | module-2, 서버 기동 |

#### Recommended Session Plan

module-1과 module-2는 규모가 작아 한 세션에서 이어서 진행할 수 있다. module-3은 백엔드·프론트 서버가 worktree 코드로 떠 있어야 한다.

### 11.4 배포

- DB 마이그레이션과 환경변수 추가는 없다.
- 백엔드를 먼저 배포한다. 프론트가 먼저 나가도 요청 스키마가 모르는 필드를 무시하면 동작하며, 이 동작은 T-14에서 확인한다.

---

## 12. Plan 대비 변경 사항

| Plan 항목 | Design | 사유 |
|---|---|---|
| §5 "`trace_tree` 재사용 후보" | 재사용하지 않음 | contextvar로 부모를 유지해 제너레이터 전체를 감싸야 한다 |
| FR-04 "사유 기록" | `failed`의 사유는 제외 | `str(e)`에 입력값이 섞일 수 있다 (FR-07 우선) |
| FR-11 "위저드를 새로 열면 새 ID" | [처음부터]도 새 ID | 입력을 전부 비우고 다른 작업을 시작하는 동작이다 |
| SC-3 "위저드 생성 요청" | 논스톱 API 요청으로 확인 | 위저드 화면은 create·bind 단계를 호출하지 않는다 |
| SC-4 "되묻기 → 도구 확인 → 생성" | 프롬프트 단계까지의 요청으로 판정 | 위와 같음 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-17 | 최초 작성. Option C 확정, 실측 2회 반영. | 배상규 |
| 0.2 | 2026-12-17 | module-1·2 구현 반영. 결과를 내보낸 뒤의 연결 종료는 `aborted`가 아니라 결과 상태로 기록한다. | 배상규 |
| 0.3 | 2026-12-17 | Act-1: 부모 지정 실패 격리, SSE 연결 종료 시 즉시 닫기, 예외 시 전송 항목 명시. | 배상규 |
