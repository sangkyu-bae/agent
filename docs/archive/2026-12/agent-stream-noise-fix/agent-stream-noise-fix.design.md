# agent-stream-noise-fix Design Document

> **Summary**: 실행 경로 생성기의 내부 LLM 호출 4곳에 `INTERNAL_LLM_TAG`를 달고 계약 테스트로 고정한다. 큰 표(기본 50행 초과)는 domain 요약 정책으로 줄여 react 워커 LLM과 collect 노드 근거 본문에 넣고, 전체 표는 ToolMessage `additional_kwargs`에 보관해 엑셀 원천 추출이 그것을 읽는다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [agent-stream-noise-fix.plan.md](../../01-plan/features/agent-stream-noise-fix.plan.md)
> **기준 코드**: master `c238ec9`, worktree `wt/agent-stream-noise-fix` (branch `fix/agent-stream-noise`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 실행 중 채팅에 내부 계획 JSON·큰 표가 흘러 화면이 어지럽고 토큰이 낭비된다 |
| **WHO** | 에이전트 사용자(채팅 화면), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 요약 때문에 워커가 큰 표의 특정 값을 말로 답하지 못함 ② 원천 추출이 요약본을 읽으면 엑셀 숫자가 틀어짐 ③ 태그 누락이 다른 생성기에 다시 생김 |
| **SUCCESS** | 화면 시연 DB 경로에서 계획 JSON·표 반복 토큰 0, E2E 3경로 숫자 불일치 0 유지, DB·위키 경로 입력 토큰 감소 |
| **SCOPE** | idt 백엔드만. 태그(생성기 4곳 + 계약 테스트) + 큰 표 요약(react 워커 미들웨어 + collect 노드 + 원천 추출이 보관 원문 우선) |

---

## 1. Overview

### 1.1 Design Goals

1. 사람에게 보일 문장이 아닌 실행 경로 LLM 호출은 모두 채팅 스트림에서 빠진다. 새 생성기가 태그를 빠뜨리면 테스트가 실패한다.
2. 큰 표는 LLM에 요약만 들어가고, 숫자 계산(엑셀)은 언제나 전체 표로 한다.
3. 표가 없거나 작은 도구 결과는 지금과 바이트 단위로 같다(무회귀).

### 1.2 Design Principles

- 요약 규칙은 domain 순수 함수 한 곳에만 둔다. 워커 미들웨어와 collect 노드가 같은 함수를 쓴다.
- 원문 보관 위치는 하나의 키로 정하고, 읽는 쪽은 그 키를 먼저 보고 없으면 본문을 읽는다(기존 메시지 호환).
- 기준값은 설정에서 주입한다(`search_compress_threshold`와 같은 경로).

### 1.3 코드로 확인한 사실 (Design 단계 추가 조사)

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | MCP 도구는 `response_format="content_and_artifact"`라 ToolMessage `artifact` 자리를 이미 쓴다 | `langchain_mcp_adapters/tools.py:533` | 원문 보관은 `artifact`가 아니라 `additional_kwargs`에 한다 (Plan FR-06·07의 "artifact"를 이렇게 구체화) |
| F-2 | tool trace(`UsageCallback.on_tool_end`)와 스트림 `tool_end` 이벤트는 도구 실행 안쪽에서 발화한다. `wrap_tool_call` 미들웨어가 결과를 바꾸는 시점보다 먼저다 | `usage_callback.py:309`, `run_agent_use_case.py` `_map_tool_end` | 도구 실행 내역 화면은 지금처럼 원문 앞 1KB를 보인다. 영향 없음 |
| F-3 | react 워커 체인 = PII → middleware_plan → 호출 예산(미분류만) → 승인 게이트. 위키 분기는 예산 없음 | `workflow_compiler.py` 1178·1212 부근 | 새 미들웨어는 체인 **맨 끝**(승인 게이트 뒤)에 둔다 → 도구에 가장 가까워 PII 복원 전 원문을 받고, 바깥 미들웨어(PII)는 요약본을 본다 |
| F-4 | `INTERNAL_LLM_TAG`는 domain(`domain/hallucination/grounding.py`)에 있어 infrastructure에서 import해도 레이어 규칙을 지킨다 | `document_generator/generator.py:25` | 생성기 4곳은 같은 import |
| F-5 | collect 노드는 이미 압축 전 원문을 `_BodyOutcome.raw`로 들고 다니며 원천은 거기서 뽑는다 | `collect_pipeline.py` `_resolve_body`·`_table_sources` | FR-08은 `_maybe_compress` 앞에 요약 분기 하나만 추가 |
| F-6 | 컴파일러는 생성자로 `search_compress_threshold`를 받아 `CollectPipelinePolicy`를 만든다 | `main.py:3442`, `workflow_compiler.py:1809` | 요약 기준값도 같은 생성자 인자로 주입 |
| F-7 | 엑셀 분석 워크플로 `_invoke_llm`은 사용자에게 보이는 분석 문장을 만든다. `search_decision` 어댑터의 `decide()`는 구조화 판정이고 config를 넘기지 않는다 | `excel_analysis_workflow.py`, `infrastructure/search_decision/adapter.py` | FR-03 판정: `_invoke_llm`은 태그 제외, `decide()`는 태그 대상 |

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| **Approach** | 워커 미들웨어 안에 요약 로직, collect는 그대로(LLM 압축) | `ToolResultShaper` 포트 + react·collect·search 모두 경유 | domain 요약 정책 + 워커 미들웨어 + collect 요약 분기 + 원문 우선 추출 |
| **New Files** | 1 | 4 | 3 (+테스트) |
| **Modified Files** | 6 | 11 | 9 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Medium (규칙이 application에 섞임) | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | collect 경로 압축 비용 잔존 | 변경 범위가 문제 크기보다 큼 | 낮음 |

**Selected**: **Option C** — **Rationale**: 요약 규칙을 domain 한 곳에 두어 워커와 collect가 같은 결과를 내고, 문제 범위(react·collect 두 경로)에 맞는 변경만 한다. 사용자 선택(2026-12-01).

### 2.1 Component Diagram

```
                       ┌──────────────── react 워커 (create_agent) ────────────────┐
 LLM ◀── 요약본 ────── │ PII ─ plan ─ budget ─ approval ─ [LargeTableSummaryMW] ─▶ 도구 │
                       └────────────────────────────┬──────────────────────────────┘
                                                    │ ToolMessage
                                                    │   content           = 요약본
                                                    │   additional_kwargs[RAW_KEY] = 원문
                                                    ▼
                         tool_table_sources._from_messages ── raw_tool_text(msg) ──▶ raw_source(전체 표)

 collect 노드: 도구 원문 ─▶ summarize_large_tables ─(요약됨)─▶ 근거 본문 = 요약본 (LLM 압축 생략)
                      │                       └(요약 안 됨)─▶ 기존 _maybe_compress
                      └────────── outcome.raw (원문) ─────────▶ _table_sources (변경 없음)

 domain/tabular_source/table_summary_policy.py  ← 두 경로가 같은 순수 함수 사용
```

### 2.2 Data Flow (DB 경로, 358행)

```
ledger_query(MCP) → JSON {"columns":[4], "rows":[358], "total":358}
  → 미들웨어: summarize_large_tables(text, policy) → summarized=True
  → ToolMessage.content = 요약 JSON(rows 5개 + 안내), additional_kwargs["tool_raw_text"] = 원문
  → 워커 LLM은 요약만 보고 짧게 답 (채팅 스트림 짧아짐)
  → 워커 종료 후 table_sources_from_messages → 원문 358행 → analysis_source.raw_source
  → excel_export 노드: 계획 LLM(태그 → 스트림 제외) → 358행으로 pivot·합계
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `LargeTableSummaryMiddleware` (application) | `table_summary_policy`(domain), langchain `AgentMiddleware` | 도구 결과 교체·원문 보관 |
| `collect_pipeline._resolve_body` | `table_summary_policy` | 표 결과면 결정적 요약 |
| `tool_table_sources._from_messages` | `tool_result_raw.raw_tool_text` | 원문 우선 추출 |
| `WorkflowCompiler` | `TableSummaryPolicy` 값 객체(생성자) | 기준값 주입 |
| 생성기 4곳 (infra) | `INTERNAL_LLM_TAG`(domain) | 스트림 제외 |

---

## 3. Data Model

### 3.1 domain 값 객체·결과

```python
# src/domain/tabular_source/table_summary_policy.py
@dataclass(frozen=True)
class TableSummaryPolicy:
    min_rows: int = 50       # 이 행 수 "초과"인 표만 요약
    sample_rows: int = 5     # 요약에 남길 앞 행 수

    def __post_init__(self): # min_rows >= 1, 0 <= sample_rows <= min_rows 검증(ValueError)

@dataclass(frozen=True)
class TableSummaryResult:
    text: str                # LLM에 보일 텍스트 (요약 안 됐으면 입력 그대로)
    summarized: bool         # 표 1개 이상 요약했는가
    tables: int              # 요약한 표 수
    rows_total: int          # 요약한 표들의 원래 행 수 합 (로그용)

def summarize_large_tables(text: Any, policy: TableSummaryPolicy) -> TableSummaryResult
```

### 3.2 요약 형식 (FR-05)

입력 판별 순서는 `table_extract_policy`와 같다: **① 전체가 JSON → ② 마크다운 파이프 표**. 둘 다 아니면 원문 그대로.

**① JSON (MCP 표준 표 `{"columns","rows","total","truncated"}`, 중첩 포함)**
JSON 구조를 유지한 채 큰 표 객체만 바꾸고 다시 직렬화한다(`ensure_ascii=False`). 다른 키(예: `query`, `note`)는 그대로 둔다.

```json
{
  "columns": ["부서", "기간", "계정", "금액"],
  "rows": [["영업1팀", "2026-01", "급여", 41200000], "... 앞 5행"],
  "total": 358,
  "truncated": false,
  "summary": {
    "shown_rows": 5,
    "total_rows": 358,
    "note": "전체 358행 중 앞 5행만 표시했다. 전체 표는 다음 단계(엑셀 생성 등)의 원천으로 그대로 전달된다. 특정 값이 필요하면 조건을 좁혀 다시 조회하라."
  }
}
```

- `total`·`truncated`는 원래 값을 유지한다(도구가 잘랐는지 여부는 그대로 의미를 갖는다).
- `rows`가 dict 목록인 형식도 같은 방식(앞 N개)으로 줄인다.

**② 마크다운 표 (위키·문서 본문)**
표 블록만 바꾸고 앞뒤 글은 유지한다.

```
| 부서 | 1월 | 2월 | ... |
|---|---|---|---|
| (앞 5행) |
> 전체 120행 중 앞 5행만 표시했다. 전체 표는 다음 단계의 원천으로 그대로 전달된다. 특정 값이 필요하면 조건을 좁혀 다시 조회하라.
```

- 안내 문구는 domain 상수 하나(`TABLE_SUMMARY_NOTE_TEMPLATE`)로 두고 두 형식이 같이 쓴다.
- 행 수가 `min_rows` 이하인 표는 손대지 않는다. 모든 표가 작으면 `summarized=False`이고 `text`는 입력과 **동일 객체/문자열**이다.

### 3.3 원문 보관 키

```python
# src/application/agent_builder/tool_result_raw.py
TOOL_RAW_TEXT_KEY = "tool_raw_text"      # ToolMessage.additional_kwargs 키

def raw_tool_text(msg) -> str:
    """보관 원문이 있으면 그것, 없으면 message_text(msg)."""
```

- `message_content` 계약(content 접근 단일 지점)을 지키기 위해 본문 읽기는 `message_text`를 그대로 쓴다.
- `additional_kwargs`는 Anthropic·OpenAI 메시지 변환에서 ToolMessage 입력으로 나가지 않는다 → LLM 입력 토큰에 원문이 다시 들어가지 않는다. **단위 테스트로 고정**(§8 T-12).

---

## 4. 변경 명세

### 4.1 태그 (FR-01~03)

| # | 위치 | 변경 | 기존 유지 |
|---|------|------|-----------|
| T-1 | `infrastructure/excel_generator/generator.py` `_invoke` | config에 `"tags": [INTERNAL_LLM_TAG]` 추가 (1차·재시도 공통 경로) | `run_name`, `metadata.request_id` |
| T-2 | `infrastructure/document_extractor/composer.py` `_build_trace_config` | `tags`에 `INTERNAL_LLM_TAG` 덧붙임 | `[DOCUMENT_EXTRACTOR_PROJECT_NAME, "compose"]` |
| T-3 | `infrastructure/document_extractor/slot_extractor.py` (~125) | 같은 방식 | 기존 LangSmith 태그 |
| T-4 | `infrastructure/search_decision/adapter.py` `decide()` | `chain.ainvoke(..., config={"tags": [INTERNAL_LLM_TAG]})` | 입력 dict |
| — | `application/workflows/excel_analysis_workflow.py` `_invoke_llm` | **태그 안 함** — 사용자에게 보이는 분석 문장(F-7) | — |

### 4.2 계약 테스트 확대 (FR-04)

`tests/application/agent_builder/test_internal_llm_stream_contract.py`에 규칙 3을 더한다.

```python
# 규칙 3: 실행 경로 infrastructure 생성기의 내부 호출 지점은 INTERNAL_LLM_TAG 를 참조한다.
INTERNAL_CALL_SITES = [
    ("infrastructure/excel_generator/generator.py", "_invoke"),
    ("infrastructure/document_extractor/composer.py", "_build_trace_config"),
    ("infrastructure/document_extractor/slot_extractor.py", "<함수명 Do에서 확정>"),
    ("infrastructure/search_decision/adapter.py", "decide"),
]
```

- 검사: 해당 함수 AST 안에 `Name(id="INTERNAL_LLM_TAG")`가 있어야 한다. 함수가 없어지면 실패(이름 변경 시 목록 갱신 강제).
- 추가로 RUN_PATH 구조화 출력 검사(규칙 1)를 `infrastructure/search_decision`·`infrastructure/excel_generator`·`infrastructure/document_extractor`까지 넓힌다. 이미 규칙 3에서 잡히는 곳이 겹쳐도 무방하다.
- SC-1 "일부러 뺀 경우 실패"는 테스트 안에서 소스 문자열의 태그를 지운 AST로 검사 함수를 다시 돌려 실패함을 확인하는 메타 테스트로 확인한다.

### 4.3 큰 표 요약 미들웨어 (FR-06)

```python
# src/application/agent_builder/large_table_summary_middleware.py
class LargeTableSummaryMiddleware(AgentMiddleware):
    def __init__(self, policy: TableSummaryPolicy, logger: LoggerInterface): ...
    def wrap_tool_call(self, request, handler):           # 동기
        return self._shape(handler(request), request)
    async def awrap_tool_call(self, request, handler):    # 비동기
        return self._shape(await handler(request), request)
    def _shape(self, result, request):
        # ToolMessage 가 아니면(Command 등) 그대로.
        # status == "error" 면 그대로.
        # 이미 TOOL_RAW_TEXT_KEY 가 있으면 그대로(중복 적용 방지).
        # text = message_text(result); r = summarize_large_tables(text, policy)
        # summarized=False → result 그대로 반환 (동일 객체)
        # summarized=True  → result.model_copy(update={
        #       "content": r.text,
        #       "additional_kwargs": {**result.additional_kwargs, TOOL_RAW_TEXT_KEY: text}})
        #   info 로그: tool, tables, rows_total, chars_before, chars_after
```

- **위치**: react 워커 체인의 맨 끝(승인 게이트 뒤) — 미분류 react 분기와 위키 분기 둘 다 (F-3).
- 요약 중 예외가 나면 경고 로그 후 원래 결과를 그대로 돌려준다(워커 흐름 비중단).
- `artifact`는 손대지 않는다(F-1).
- 원문 텍스트에 PII 마스킹 토큰이 섞여 있는 경우: PII 미들웨어는 바깥(체인 맨 앞)이라 도구 결과를 이 미들웨어 **뒤에** 처리한다. 보관 원문(`additional_kwargs`)은 PII 미들웨어가 보지 않으므로, 기존에도 ToolMessage 본문의 원문이 상태에 남던 것과 노출 범위가 같다(새 노출 없음). Do에서 PII 미들웨어가 결과의 무엇을 바꾸는지 확인하고 테스트 1건으로 고정한다.

### 4.4 원문 우선 추출 (FR-07)

`tool_table_sources._from_messages`: `text = message_text(msg)` → `text = raw_tool_text(msg)`. 다른 변경 없음.

### 4.5 collect 노드 요약 분기 (FR-08)

`collect_pipeline._resolve_body` 정상 수집 갈래:

```python
raw = text
summary = summarize_large_tables(text, table_policy)
if summary.summarized:
    return _BodyOutcome(summary.text, True, False, raw=raw)   # LLM 압축 생략
text, chars, compressed = await _maybe_compress(...)          # 기존 경로
return _BodyOutcome(text, True, compressed, llm_chars=chars, raw=raw)
```

- `compressed=False`, `llm_chars=0` — 관측 필드 의미 유지(LLM을 안 썼으므로).
- 원천은 지금처럼 `outcome.raw`에서 뽑는다(변경 없음).
- `table_policy`는 `create_collect_node(..., table_policy=...)` 인자로 받는다. 기본값 `None`이면 요약 분기를 건너뛴다(기존 호출자·테스트 호환).

### 4.6 설정 (FR-09)

```python
# src/config.py (search_compress_threshold 근처)
# agent-stream-noise-fix: 도구 결과 표가 이 행 수를 넘으면 LLM에는 앞 N행 요약만 보인다.
tool_table_summary_min_rows: int = 50
tool_table_summary_sample_rows: int = 5
```

- `main.py:3442` `WorkflowCompiler(...)`에 `table_summary_policy=TableSummaryPolicy(settings.tool_table_summary_min_rows, settings.tool_table_summary_sample_rows)` 추가.
- `WorkflowCompiler.__init__`의 기본값 `None` → 미들웨어·collect 분기 모두 비활성(기존 테스트가 컴파일러를 직접 만드는 경우 무영향). 운영 배선은 main.py에서 항상 넣는다.

---

## 5. UI/UX

백엔드만 바뀐다. 화면 변화:
- 엑셀·문서 추출기 실행 중 채팅에 계획 JSON이 보이지 않는다.
- 큰 표를 조회한 워커의 스트림 문장이 짧아진다.
- 도구 실행 내역 패널은 그대로(원문 앞 1KB, F-2).

---

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 요약 정책 예외(비정상 JSON 등) | 미들웨어·collect 모두 경고 로그 후 원문 사용 |
| E-2 | 도구 오류 ToolMessage(`status="error"`) | 요약하지 않음 |
| E-3 | ToolMessage가 아닌 결과(Command) | 그대로 통과 |
| E-4 | 보관 원문 키가 없는 옛 메시지 | `raw_tool_text`가 본문으로 폴백 |
| E-5 | 정책 값 오류(min_rows<1 등) | `TableSummaryPolicy` 생성 시 ValueError → 앱 기동 단계에서 드러남 |

---

## 7. Security Considerations

- [x] 보관 원문은 기존에 ToolMessage 본문으로 상태에 남던 것과 같은 데이터 — 저장 범위 증가 없음
- [x] LLM 입력에는 요약본만 — 외부 LLM으로 나가는 데이터가 줄어든다
- [ ] PII 미들웨어와의 순서 확인 테스트(§4.3, T-13)

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | domain 요약 정책, 미들웨어, 추출, collect 분기, 태그 4곳, 계약 테스트 | pytest |
| E2E | 3경로(첨부·위키·DB) 숫자 불일치·토큰 | `scripts/e2e_excel_report_sources.py` (claude-sonnet-5-5) |
| 화면 | DB 경로 시연 — 스트림에 계획 JSON·358행 반복 없음 | 브라우저(사용자 백엔드 재기동 후) |

### 8.2 단위 테스트 목록

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | policy | JSON 358행 표 | rows 5개, `summary.total_rows=358`, 다른 키 유지, `summarized=True` |
| T-2 | policy | JSON 50행(경계) | 원문 동일 객체, `summarized=False` |
| T-3 | policy | 중첩 JSON(`{"result":{"columns",...}}`) | 안쪽 표만 요약 |
| T-4 | policy | 마크다운 120행 + 앞뒤 글 | 앞뒤 글 유지, 표는 헤더+구분선+5행+안내 |
| T-5 | policy | 표 없음·빈 문자열·None | 원문 그대로 |
| T-6 | policy | dict-rows 형식 | 앞 5개 |
| T-7 | policy | 잘못된 정책 값 | ValueError |
| T-8 | 미들웨어 | 큰 표 ToolMessage (sync·async) | content=요약, `additional_kwargs[TOOL_RAW_TEXT_KEY]`=원문, `artifact`·`tool_call_id`·`name` 유지 |
| T-9 | 미들웨어 | 작은 표·error status·Command·이미 보관됨 | 같은 객체 반환 |
| T-10 | 추출 | 보관 원문 있는 ToolMessage | raw_source 표 358행 (SC-3) |
| T-11 | collect | 큰 표 결과 | LLM 압축 미호출(mock 0회), body=요약, raw=원문, 원천 358행 |
| T-12 | 변환 | 보관 원문 있는 ToolMessage → langchain_anthropic / openai 메시지 변환 | 변환 결과에 원문 문자열 없음 |
| T-13 | 체인 | PII 미들웨어 + 요약 미들웨어 순서로 큰 표 결과 처리 | 워커 LLM에 들어가는 content가 요약본 |
| T-14 | 컴파일러 | `table_summary_policy` 주입 시 react·위키 워커 미들웨어 목록 끝에 요약 미들웨어 / 미주입 시 없음 | |
| T-15 | 태그 | 생성기 4곳 — fake LLM이 받은 config.tags에 `INTERNAL_LLM_TAG` | SC-1 |
| T-16 | 태그 | excel_analysis `_invoke_llm` config에 태그 **없음** | 사람용 문장 보존 |
| T-17 | 계약 | 규칙 3 + 태그 제거 메타 테스트 | SC-1 |

### 8.3 E2E·화면

| # | 시나리오 | 기준 |
|---|----------|------|
| S-1 | E2E 3경로 | 숫자 불일치 0, 경로 간 동일 (SC-4) |
| S-2 | E2E DB·위키 토큰 | 입력 토큰 < 74k·52k (SC-5). 결과표에 이전 값과 나란히 기록 |
| S-3 | 화면 DB 경로 | 실행 중 채팅에 `"sheets"`·`"pivot"` 등 계획 JSON 없음, 358행 반복 없음, 최종 미리보기 숫자 이전과 동일 (SC-6) |
| S-4 | idt 전체 회귀 | 기존 실패 목록 외 신규 실패 0 (SC-7) |

### 8.5 Seed Data

로컬 `ledger_demo.ledger_entry`(358행), "데모 원장 MCP"(8013), 시연 에이전트 `e851340d…` — 모두 남아 있음.

---

## 9. Clean Architecture

### 9.4 Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `TableSummaryPolicy`, `summarize_large_tables` | Domain | `src/domain/tabular_source/table_summary_policy.py` (신규) |
| `LargeTableSummaryMiddleware` | Application | `src/application/agent_builder/large_table_summary_middleware.py` (신규) |
| `TOOL_RAW_TEXT_KEY`, `raw_tool_text` | Application | `src/application/agent_builder/tool_result_raw.py` (신규, 작은 모듈) |
| 추출·collect·컴파일러 수정 | Application | 기존 파일 |
| 생성기 태그 | Infrastructure | 기존 4파일 |
| 설정·배선 | Config / API | `src/config.py`, `src/api/main.py` |

> 원문 키 모듈을 미들웨어와 분리해, 추출 모듈이 미들웨어 모듈을 import하지 않게 한다.

---

## 10. Coding Convention

| Item | Convention |
|------|-----------|
| 함수 길이 | 40줄 이하 (요약 정책은 JSON·마크다운 헬퍼로 분리) |
| domain | 외부 의존 없음 (json·dataclasses·re만) |
| 로그 | 요약 시 info 1줄(도구 이름·표 수·행 수·글자 수 전후), 금액 값은 로그에 쓰지 않음 |
| Design 참조 주석 | `# Design Ref: agent-stream-noise-fix §4.x` |
| ruff | HEAD 대비 신규 위반 0 |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/
├── domain/tabular_source/table_summary_policy.py           (신규)
├── application/agent_builder/
│   ├── large_table_summary_middleware.py                    (신규)
│   ├── tool_result_raw.py                                   (신규)
│   ├── tool_table_sources.py                                (수정: raw_tool_text)
│   ├── collect_pipeline.py                                  (수정: 요약 분기)
│   └── workflow_compiler.py                                 (수정: 주입·체인)
├── infrastructure/
│   ├── excel_generator/generator.py                         (태그)
│   ├── document_extractor/composer.py, slot_extractor.py    (태그)
│   └── search_decision/adapter.py                           (태그)
├── config.py, api/main.py                                   (설정·배선)
idt/tests/ … 각 대상 옆 + test_internal_llm_stream_contract.py 확대
```

### 11.2 Implementation Order

1. [ ] 태그 4곳 + 계약 테스트 규칙 3 (Red → Green)
2. [ ] domain 요약 정책 (T-1~7)
3. [ ] 원문 키 모듈 + 추출 원문 우선 (T-10, T-12)
4. [ ] 미들웨어 + 컴파일러 체인·주입 + 설정·main 배선 (T-8, T-9, T-13, T-14)
5. [ ] collect 요약 분기 (T-11)
6. [ ] idt 전체 회귀 → E2E 3경로 → 화면 확인

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 내부 호출 태그 | `module-1` | 생성기 4곳 태그 + 계약 테스트 규칙 3·메타 테스트 (T-15~17) | 15-20 |
| 표 요약 정책 | `module-2` | domain `table_summary_policy` (T-1~7) | 15-20 |
| 원문 보관·추출 | `module-3` | `tool_result_raw` + `tool_table_sources` 원문 우선 (T-10, T-12) | 10-15 |
| 워커 미들웨어 | `module-4` | 미들웨어 + 컴파일러 체인·주입 + config·main 배선 (T-8, T-9, T-13, T-14) | 20-25 |
| collect 분기 | `module-5` | `_resolve_body` 요약 분기 + `create_collect_node` 인자 (T-11) | 10-15 |
| 검증 | `module-6` | 전체 회귀 + E2E 3경로(토큰 비교) + 화면 시연 | 20-30 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 30-40 |
| Session 2 | Do | `--scope module-3,module-4,module-5` | 40-50 |
| Session 3 | Do + Check | `--scope module-6` → analyze | 30-40 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — C안 선택. 원문 보관은 `artifact` 대신 `additional_kwargs`(MCP가 artifact 사용), tool trace 영향 없음 확인, FR-03 판정(`_invoke_llm` 제외·`search_decision.decide` 포함) | 배상규 |
