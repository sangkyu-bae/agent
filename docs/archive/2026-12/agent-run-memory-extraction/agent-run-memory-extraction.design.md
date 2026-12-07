# agent-run-memory-extraction Design Document

> **Summary**: 에이전트 대화 라우트의 정상 답변 뒤 메모리 후보 추출을 1회 호출한다. 판정은 도메인 순수 함수, 호출은 use case 헬퍼 1개, 정밀도는 조회 전용 스크립트
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft (v0.3)
> **Planning Doc**: [agent-run-memory-extraction.plan.md](../../01-plan/features/agent-run-memory-extraction.plan.md)
> **Architecture**: C안 (Pragmatic Balance)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 에이전트 경로에 추출 호출이 0건이라 Phase 3 "자동 축적 메모리 정밀도"를 주 경로에서 측정할 수 없다 |
| **WHO** | P1 에이전트 사용자(대화로 메모리가 쌓임), 운영자(켤지 판단) |
| **RISK** | 웹훅·스케줄 결과가 소유자 메모리 후보로 새어 들어감 / 데이터 위주 답변에서 엉뚱한 후보 / 답변 지연 |
| **SUCCESS** | 대화 라우트 정상 턴만 kickoff 1회, 백그라운드·비정상 턴 0회, 플래그 off 면 no-op, 답변 이벤트 지연 0, 경로별 집계 출력 |
| **SCOPE** | 백엔드만: RunAgentUseCase 호출 1곳 + DI + 계약 테스트 + 조회 스크립트. 마이그레이션·화면 0 |

---

## 1. Overview

### 1.1 Design Goals

1. 추출 여부 판정을 한 곳(도메인 순수 함수)에 모아 조건별 표 테스트로 고정한다.
2. `stream()` 변경은 헬퍼 호출 1줄로 제한한다(2,245줄 파일에 조건을 흩지 않음).
3. 기존 `MemoryExtractionService`(dedup·pending 상한·실패 격리·플래그 no-op)를 그대로 공유한다.

### 1.2 Design Principles

- 호출자 opt-in(fail-closed): `inject_memory=True` 인 대화 라우트만 대상
- 메모리 주입과 추출의 기준을 같게: 에이전트 `include_user_context=False` 면 주입도 추출도 안 함(사용자 결정)
- 추출은 부수 효과 — 실패·지연이 답변에 영향 없음

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 | B 분리 | **C 균형** |
|---|---|---|---|
| 접근 | stream() 인라인 조건 | 정책+포트+협력 객체 | 도메인 순수 판정 + use case 헬퍼 1개 |
| 신규 파일 | 0 | 3~4 | 1(+스크립트) |
| 조건 테스트 | stream 전체 실행 | 단위 | 단위(표) |
| 위험 | 큰 파일에 판정 섞임 | 과설계 | 낮음 |

**Selected**: C안 — 사용자 선택.

### 2.1 Component Diagram

```
대화 라우트 (ws_router / agent_builder_router ×2)
   │ inject_memory=True
   ▼
RunAgentUseCase.stream()
   ├─ … 그래프 실행 → _resolve_answer → _save_assistant_message
   ├─ _persist_approval_if_pending
   ├─ self._maybe_extract_memory(...)        ← 신규 (sync)
   │     └─ AgentRunMemoryExtractionPolicy.should_extract(...)   (domain, 순수)
   │     └─ memory_extractor.kickoff(user_id, query, answer, run_id, request_id)
   │            (MemoryExtractionService — 기존, enabled=False 면 no-op, create_task)
   └─ yield ANSWER_COMPLETED → complete_run → RUN_COMPLETED

웹훅 / 백그라운드 잡 / 스케줄 / 시장 분석 / RAGAS
   │ inject_memory 미전달(False)  → should_extract=False
```

### 2.2 Data Flow

정상 답변 저장 → 승인 대기 영속 → 판정 → (대상이면) kickoff → ANSWER_COMPLETED 송출.
kickoff 는 `asyncio.create_task` 만 하고 즉시 반환한다. 추출 결과는 `agent_memory`(status=pending, source_run_id=run_id).

호출 위치를 ANSWER_COMPLETED **이전**으로 둔 이유: WS 클라이언트가 답변 수신 후 바로 끊으면 다음 `yield` 에서 GeneratorExit 가 나 이후 코드가 실행되지 않는다. 대화 저장이 끝난 시점이므로 추출 근거는 확정돼 있다.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| RunAgentUseCase | `memory_extractor`(선택, `MemoryExtractionService` 덕타이핑 `kickoff`) | 후보 추출 시작 |
| RunAgentUseCase | `AgentRunMemoryExtractionPolicy` (domain) | 대상 판정 |
| main.py RunAgentUseCase 팩토리(`:3750`) | `get_memory_extraction_service()` (`:2860`, 싱글턴) | 주입 |
| scripts/memory_extraction_precision.py | `agent_memory`, `ai_run` (SELECT) | 정밀도 집계 |

---

## 3. Data Model

변경 없음. 사용하는 기존 컬럼:

| 테이블 | 컬럼 | 용도 |
|---|---|---|
| `agent_memory` | `source_run_id`, `status`(pending·active·rejected·expired), `scope`, `created_at` | 후보 출처·상태 |
| `ai_run` | `id`, `agent_id` | 경로 구분: `agent_id = "general-chat"` → 일반 채팅, 그 외 → 에이전트 |

주의: 메모리 삭제는 행 삭제(`repository.delete`)라 삭제된 후보는 집계에서 사라진다. 정밀도는 남은 행 기준으로 보고 이 한계를 스크립트 출력에 적는다.

---

## 4. Interface Specification

### 4.1 Domain — `src/domain/memory/run_extraction_policy.py` (신규)

```python
class AgentRunMemoryExtractionPolicy:
    """에이전트 런 1턴이 메모리 후보 추출 대상인지 (agent-run-memory-extraction §4.1)."""

    @staticmethod
    def should_extract(
        *,
        inject_memory: bool,          # 대화 라우트 opt-in (FR-02)
        include_user_context: bool,   # 에이전트 설정 (주입과 같은 기준)
        persist_conversation: bool,   # 대화 저장 안 하는 턴 제외
        approval_pending: bool,       # 승인 대기 턴 제외
        limit_reached: bool,          # 반복 한도 도달 제외
        answer: str,                  # 빈 답변 제외
    ) -> bool: ...
```

- 모두 충족해야 True: `inject_memory and include_user_context and persist_conversation and not approval_pending and not limit_reached and answer.strip()`
- 가드 차단·실패·취소 턴은 정상 분기에 도달하지 않으므로 호출 자체가 없다(구조로 보장, 테스트로 확인).
- (v0.3) 승인 후 재개 답변(`resume_from_snapshot` → `_save_resumed_answer`)과 반복 한도 강등 답변(`_degraded_completion_events`)도 추출하지 않는다. 재개 시점에는 원래 실행의 `inject_memory` 를 알 수 없어 fail-closed 로 둔다.

### 4.2 Application — `RunAgentUseCase`

```python
def __init__(..., memory_extractor=None) -> None:
    self._memory_extractor = memory_extractor   # None = 추출 안 함 (FR-04)

def _maybe_extract_memory(
    self, *, agent, request: RunAgentRequest, answer: str,
    state: "_StreamState", run_id: RunId | None,
    inject_memory: bool, request_id: str,
) -> None:
    """sync — kickoff 는 create_task 만. 어떤 예외도 런에 전파하지 않는다."""
```

- 판정 입력: `include_user_context=getattr(agent, "include_user_context", True)`(주입 코드와 같은 읽기 방식 확인 후 맞춤), `approval_pending=bool(state.approval_pending)`, `limit_reached=state.limit_reached`
- kickoff 인자: `(request.user_id, request.query, answer, run_id.value if run_id else None, request_id)`
- try/except 로 감싸 warning 로그만 남긴다(서비스 자체도 격리하지만 판정·인자 구성 예외까지 막음)
- `__new__` 로 만드는 기존 테스트 픽스처가 `_memory_extractor` 속성 없이 stream 을 타면 AttributeError → 헬퍼는 `getattr(self, "_memory_extractor", None)` 로 읽는다

### 4.3 stream() 호출 위치

`_persist_approval_if_pending(...)` 다음, `answer_payload` 구성 전 한 줄:

```python
self._maybe_extract_memory(
    agent=agent, request=request, answer=answer, state=state,
    run_id=run_id, inject_memory=inject_memory, request_id=request_id,
)
```

`execute()` 는 `stream()` 을 소비하므로 별도 호출 없음(중복 0).

### 4.4 DI — `src/api/main.py:3750`

`RunAgentUseCase(..., memory_assembler=get_memory_assembler(), memory_extractor=get_memory_extraction_service())`

### 4.5 Script — `idt/scripts/memory_extraction_precision.py`

```
python -m scripts.memory_extraction_precision [--days 30] [--json]
```

- 순수 함수 `summarize(rows) -> list[PathSummary]` — rows: `(path, status, count)`
- 쿼리(SELECT 만): `agent_memory m LEFT JOIN ai_run r ON r.id = m.source_run_id WHERE m.source_run_id IS NOT NULL AND m.created_at >= :since GROUP BY path, m.status`
  - path = `general-chat`(r.agent_id='general-chat') / `agent`(그 외) / `unknown`(ai_run 없음 — 관측 degraded)
- 출력: 경로별 pending·active·rejected·expired 건수, 승인률 = active/(active+rejected)(분모 0 이면 "-"), 마지막 줄에 "삭제된 후보는 집계에 없음"
- 수동 등록(source_run_id NULL)과 평가 환류(source_run_id NULL, eval-feedback-loop 결정 ④)는 제외된다는 점을 docstring 에 적는다
- (v0.2, Do 실측) 두 테이블 정렬 규칙이 다르다 — `agent_memory` 는 `utf8mb4_0900_ai_ci`, `ai_run` 은 `utf8mb4_unicode_ci` → 조인이 1267 오류. 조인 조건에 `COLLATE utf8mb4_unicode_ci` 를 명시하고 테스트로 고정
- (v0.3, Act-1 G-1) 수정 전 일반 채팅은 `str(run_id)` 로 넘겨 `source_run_id` 에 `RunId(value='<uuid>')`(51자)를 저장했다 → 일반 채팅 `run_id.value` 로 수정 + 조인은 옛 형식에서 UUID 를 꺼낸다(`SUBSTRING(…, 14, 36)`)
- (v0.2, Do 실측) 출력 문구에 이모지를 쓰면 Windows 콘솔(cp949)에서 UnicodeEncodeError → 출력은 cp949 로 표현 가능한 문자만

---

## 5. UI/UX Design

해당 없음(화면 변경 0). 후보는 기존 메모리 화면의 승인 대기 목록에 나타난다.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 추출 서비스 미주입 | no-op |
| 플래그 off | 서비스 kickoff no-op(기존) |
| 판정·인자 구성 예외 | 헬퍼 try/except → warning, 런 계속 |
| 추출 LLM·DB 실패 | 서비스 `_run_guarded` 격리(기존) |
| pending 상한(20) 도달 | 서비스가 건너뜀(기존) |

---

## 7. Security Considerations

- [x] 외부 발송 결과가 소유자 메모리 후보가 되지 않음 — inject_memory fail-closed + 기존 계약 테스트 W3(`tests/api/test_memory_injection_di.py`: 웹훅·잡·스케줄 파일에 `inject_memory` 문자열 없음)
- [x] 후보는 pending — 사람 승인 전 주입 안 됨
- [x] 메모리는 질문자(`request.user_id`) 소유 — 에이전트 소유자에게 가지 않음

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위(도메인) | `should_extract` 표 | pytest parametrize |
| 단위(application) | `_maybe_extract_memory`, stream 경로 | pytest + fake extractor |
| 계약 | 백그라운드 호출자 opt-in 없음(기존 W3 유지) + 대화 라우트 3곳 | AST |
| 스크립트 | `summarize` 순수 함수 | pytest |
| 실측 | 로컬 플래그 on 대화 1회 | 인프로세스/서버 |

### 8.2 Test Cases

| ID | 내용 |
|---|---|
| T-1 | 모든 조건 충족 → True |
| T-2~7 | inject_memory=False / include_user_context=False / persist=False / approval_pending / limit_reached / 빈·공백 답변 → 각각 False |
| T-8 | 헬퍼: 대상이면 kickoff 1회, 인자(user_id, query, answer, run_id 문자열, request_id) |
| T-9 | 헬퍼: extractor None → 예외 없이 no-op |
| T-10 | 헬퍼: kickoff 가 예외를 던져도 런 계속, warning 1회 |
| T-11 | stream 정상 런(inject_memory=True): kickoff 1회, 이벤트 순서 RUN_STARTED…ANSWER_COMPLETED→RUN_COMPLETED 불변 |
| T-12 | stream inject_memory=False: kickoff 0회 |
| T-13 | stream 가드 차단: kickoff 0회 |
| T-14 | execute(): kickoff 1회(중복 없음) |
| T-15 | `summarize`: 경로 분류·승인률·분모 0 처리 |
| T-16 | 스크립트 SQL 문자열에 INSERT/UPDATE/DELETE 없음 |

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| AgentRunMemoryExtractionPolicy | Domain | `src/domain/memory/run_extraction_policy.py` |
| `_maybe_extract_memory` | Application | `src/application/agent_builder/run_agent_use_case.py` |
| DI | Interfaces/API | `src/api/main.py` |
| 집계 스크립트 | Ops | `scripts/memory_extraction_precision.py` |

도메인은 외부 의존 없음. application 은 extractor 를 덕타이핑(기존 general_chat 과 같은 방식)으로 받는다.

---

## 10. Coding Convention Reference

- 로그: `self._logger.warning("agent run memory extraction skipped by error", request_id=..., exception=e)`
- 주석: `# Design Ref: agent-run-memory-extraction §4.x`
- 기존 파일에 `ruff --fix` 금지(무관 import 삭제 사고)

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
├── src/domain/memory/run_extraction_policy.py            (신규)
├── src/application/agent_builder/run_agent_use_case.py   (수정: 생성자·헬퍼·호출 1줄)
├── src/api/main.py                                       (수정: DI 1줄)
├── scripts/memory_extraction_precision.py                (신규)
└── tests/
    ├── domain/memory/test_run_extraction_policy.py       (신규)
    ├── application/agent_builder/test_run_agent_memory_extraction.py (신규)
    └── scripts/test_memory_extraction_precision.py       (신규, 위치는 기존 스크립트 테스트 관례 따름)
```

### 11.2 Implementation Order

1. [ ] 도메인 정책 테스트(T-1~7) → 구현
2. [ ] 헬퍼 테스트(T-8~10) → 생성자·헬퍼 구현
3. [ ] stream 경로 테스트(T-11~14) → 호출 1줄
4. [ ] DI 연결, 앱 임포트 확인
5. [ ] 스크립트 테스트(T-15·16) → 구현
6. [ ] 실측: 로컬 플래그 on + 대화 1회 → pending 후보·스크립트 출력(SC-4·5)

### 11.3 Session Guide

| Module | Scope Key | 내용 | 예상 |
|---|---|---|---|
| 판정·호출 | `module-1` | 도메인 정책 + 헬퍼 + stream 호출 + DI (11.2 의 1~4) | ~150줄(테스트 포함) |
| 집계 스크립트 | `module-2` | 스크립트 + 테스트 (11.2 의 5) | ~120줄 |
| 실측 | `module-3` | 로컬 플래그 on 대화·스크립트 실행 (11.2 의 6) | — |

권장: 한 세션에 module-1·2, 실측(module-3)은 서버 기동 후.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.3 | 2026-12-07 | Act-1 — 일반 채팅 source_run_id 형식 수정·옛 형식 조인, 재개·강등 답변 제외 명시 | 배상규 |
| 0.2 | 2026-12-07 | Do 실측 반영 — 집계 조인 정렬 규칙 명시, 출력 cp949 안전 | 배상규 |
| 0.1 | 2026-12-07 | C안. 에이전트 include_user_context 도 따름(주입과 같은 기준), 호출은 ANSWER_COMPLETED 이전, 정밀도는 source_run_id→ai_run.agent_id 집계 | 배상규 |
