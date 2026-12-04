# table-compute-worker Design Document

> **Summary**: 엑셀 생성 워커가 있는 에이전트의 워크플로에 '표 계산' 워커를 자동으로 붙인다. 같은 tool_id(excel_export)에 계산 전용 표시를 달아 권한을 그대로 따르게 하고, 엑셀 생성기의 계획·연산·메모리 변환까지만 수행한 뒤 저장 없이 결과 표 값(시트당 50행·10열)을 돌려준다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **Planning Doc**: [table-compute-worker.plan.md](../../01-plan/features/table-compute-worker.plan.md)
> **기준 코드**: master `b21b6fa`, worktree `wt/table-compute-worker` (branch `feat/table-compute-worker`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 값 질문에 답하려고 요청하지 않은 엑셀 파일이 생긴다. 분석 워커는 숫자를 LLM 이 계산한다 |
| **WHO** | 보고·분석 에이전트 사용자(값 질문), P2 에이전트 소유자(설정 없이 적용) |
| **RISK** | ① supervisor 가 파일 요청에도 표 계산을 부름(파일 누락) ② 값 질문에 여전히 엑셀을 부름 ③ 도구 권한으로 엑셀을 뺀 사용자에게 표 계산이 남음 ④ 큰 결과가 문맥을 키움 ⑤ 엑셀 생성기 코드 중복 |
| **SUCCESS** | 값 질문 2개 정답·파일 0개, 엑셀 요청은 여전히 파일 1개, 단위 테스트·전체 회귀 신규 실패 0 |
| **SCOPE** | idt 백엔드 — 워커 자동 추가·표 계산 노드·supervisor 안내. 빌더·프론트·DB 변경 없음 |

---

## 1. Overview

### 1.1 Design Goals

1. 값 질문은 코드가 계산한 숫자로, 파일 없이 답한다.
2. 엑셀 생성 경로와 계획·연산 코드를 공유한다(복사 없음).
3. 권한·워커 목록·노드 이름 수집이 별도 배선 없이 따라오게 한다.

### 1.2 코드로 확인한 사실

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | 워커 목록은 `AgentDefinition.to_workflow_definition()` 한 곳에서 만들어지고, 일반 실행·승인 재개·서브에이전트·노드 이름 수집이 모두 이를 쓴다 | `schemas.py:153`, `run_agent_use_case.py:481·1104·1513`, `workflow_compiler.py:1563` | 여기서 표 계산 워커를 붙이면 모든 경로에 적용 |
| F-2 | 도구 권한은 워커의 `tool_id` 로만 판정 | `partition_tool_workers` | 표 계산 워커에 `tool_id="excel_export"` → 엑셀과 같은 판정 |
| F-3 | 컴파일러는 `tool_id == "excel_export"` 면 엑셀 생성 노드를 만든다 | `workflow_compiler.py:990` | `tool_config` 의 계산 전용 표시로 분기 |
| F-4 | 생성기는 카탈로그→계획(LLM 1회)→연산·합계(`_materialize`)→xlsx 바이트(`exporter.export`)→저장 순 | `generator.py:126-155, 500-517` | 저장 전까지를 공유하는 `compute()` |
| F-5 | 합계는 xlsx SUM 수식이며, `ExcelPreviewReader` 가 메모리 바이트에서 계산값을 읽는다(Act-1 에서 검증) | `generator._small_sheets` | 표 계산도 같은 방식 — 값이 엑셀 파일과 일치 |
| F-6 | 엑셀 노드 입력(evidence·conversation 블록)은 `_split_fill_context` 로 만든다 | `workflow_compiler.py:2683-` | 표 계산 노드도 같은 헬퍼 |

---

## 2. Architecture Options

| Criteria | A: 최소 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| Approach | 엑셀 워커 '값만' 모드 | 독립 도구 등록·권한 별칭·새 계산 클래스 | 워크플로 변환 때 자동 추가 + 생성기 `compute()` |
| New Files | 0 | 3+ | 1 |
| Modified Files | 2 | 6+ | 5 |
| Risk | 모드 판단 흔들림 | 범위 큼 | 낮음 |

**Selected**: **C** — 사용자 선택(2026-12-04).

### 2.1 Flow

```
AgentDefinition.to_workflow_definition()
  workers = sorted(...)
  attach_table_compute(workers)          # domain 정책: excel_export 워커가 있으면 1개 추가
    → WorkerDefinition(tool_id="excel_export", worker_id="table_compute_worker",
                       tool_config={"mode": "compute"}, description=...)

compile → 권한 판정(tool_id=excel_export 로 엑셀과 동일)
  excel_export & mode=compute → _create_table_compute_node
  excel_export & 그 외       → 기존 엑셀 생성 노드

table_compute_node
  generator.compute(...) → TableComputeResult(sheets=SmallSheet[...], cut_sheets=[...])
  → "[표 계산 결과]" 표 글자(파일·링크 없음)
```

---

## 3. Module Spec

### 3.1 domain

`domain/agent_builder/table_compute_policy.py` (신규, 순수)

```python
TABLE_COMPUTE_WORKER_ID = "table_compute_worker"
TABLE_COMPUTE_MODE = "compute"
TABLE_COMPUTE_DESCRIPTION = (
    "표 계산: 이미 수집했거나 이전 턴에서 이어받은 표로 합계·평균·순위·특정 행 값을 "
    "코드로 계산해 값만 돌려준다. 파일을 만들지 않는다. "
    "사용자가 엑셀 파일을 원하면 엑셀 생성 워커를 쓴다."
)

def attach_table_compute(workers: list[WorkerDefinition]) -> list[WorkerDefinition]:
    """excel_export 워커가 있고 표 계산 워커가 없으면 맨 뒤에 하나 추가(새 리스트)."""

def is_table_compute(worker: WorkerDefinition) -> bool:
    """tool_config.mode == compute 인 excel_export 워커."""
```

- `AgentDefinition.to_workflow_definition()` 이 `attach_table_compute(sorted(...))` 를 쓴다.
- 엑셀 워커가 여러 개여도 표 계산은 1개. 서브에이전트 워커는 무관.

`domain/excel_generator/`

| 위치 | 추가 |
|------|------|
| `policies.py` | `TABLE_COMPUTE_MAX_ROWS = 50`, `TABLE_COMPUTE_MAX_COLS = 10` (기본값; 실제 값은 설정 주입) |
| `schemas.py` | `TableComputeResult(sheets: tuple[SmallSheet, ...], cut_sheets: tuple[str, ...], total_rows: dict[str, int])` |

### 3.2 infrastructure `ExcelGenerator`

```python
async def compute(self, llm, *, analysis_source, attachments, evidence_block,
                  conversation_block, request_id, max_rows: int, max_cols: int,
                  owner_user_id: str = "", worker_context_block: str = "",
                  ) -> TableComputeResult:
    """generate 와 같은 카탈로그·계획·연산 → exporter.export(메모리) → preview_reader 로 읽기.
    저장(attachment_store) 호출 없음. 원천 없음/빈 계획은 NoExcelDataError."""
```

- 공유: `_build_catalog`·`_plan_sheets`·`_materialize`·`exporter.export` 를 `generate` 와 같이 쓴다. `generate` 의 앞부분을 `_prepare(...)` 헬퍼로 분리해 두 메서드가 호출(중복 없음). 저장 없는 변환은 `_export_bytes`, 읽기는 `_read_compute_result`. `owner_user_id` 는 첨부 엑셀 소유 확인(`_build_catalog`)에 쓰이며 노드가 실행자 id 를 넘긴다.
- 계획 프롬프트에 "파일 이름은 쓰지 않음" 등 변경 없음 — 같은 계획을 쓴다.
- 읽기: `preview_reader.read(BytesIO, max_rows, max_cols)`. `truncated` 인 시트는 `cut_sheets` 에 이름을, `total_rows` 에 전체 행 수를 담는다.
- `preview_reader` 미주입이면 `ExcelGenerateError("표 계산 리더 미구성")`.

### 3.3 application `workflow_compiler`

| # | 위치 | 변경 |
|---|------|------|
| C-1 | 워커 노드 분기(990) | `is_table_compute(worker_def)` 면 `_create_table_compute_node`, 아니면 기존 엑셀 노드 |
| C-2 | `_create_table_compute_node` | 엑셀 노드와 같은 입력(`_split_fill_context`)으로 `generator.compute` 호출, 결과를 `_render_table_compute` 로 글자화. NoExcelData → "계산할 표를 찾지 못했습니다. 먼저 데이터를 수집해 주세요." 실패 → "표 계산 실패: …"(그래프 비중단) |
| C-3 | `_render_table_compute(result)` (모듈 함수) | `[표 계산 결과]` + 시트마다 `시트 「이름」`, `열 \| 열`, 행 줄. 잘린 시트는 `(전체 N행 중 앞 50행 — 전체가 필요하면 엑셀 생성 워커로 파일을 만드세요)` |
| C-4 | 로그 | `table_compute_node done` (sheet 수·잘림 수, 값 없음) |

### 3.4 supervisor 안내

`_render_carried_sources` 안내의 "표의 개별 값… 계산 워커를 쓰세요"는 그대로 두고, 워커 설명(§3.1)으로 선택 기준을 전달한다. 워커 설명은 기존처럼 supervisor 프롬프트의 워커 목록에 실린다.

### 3.5 설정

`config.py`: `table_compute_max_rows: int = 50`, `table_compute_max_cols: int = 10`. 컴파일러에 주입(`main.py` 의 `WorkflowCompiler` 생성 인자).

---

## 4. Data / API

변경 없음. 저장된 에이전트 정의(DB)에는 표 계산 워커가 들어가지 않는다(실행용 변환에서만 추가).

## 5. UI/UX

프론트 변경 없음. 실행 내역(도구 실행 내역)에 `table_compute_worker` 단계가 보일 수 있다.

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 원천 없음·빈 계획 | 안내 메시지(비중단) |
| E-2 | 계획·연산·변환 실패 | `표 계산 실패: …` + error 로그 |
| E-3 | 리더 미주입 | E-2 와 같음 |
| E-4 | 권한으로 엑셀 제외 | tool_id 가 같아 함께 제외(별도 처리 없음) |

## 7. Security

새 데이터 접근 없음. 같은 사용자·실행의 `analysis_source`·첨부만 쓴다. 권한은 엑셀과 동일.

---

## 8. Test Plan

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | `attach_table_compute` | excel_export 있음 / 없음 / 이미 있음 / 엑셀 2개 | 1개 추가 / 그대로 / 그대로 / 1개 |
| T-2 | `to_workflow_definition` | 엑셀 워커 에이전트 | workers 에 표 계산 포함, 저장 workers 는 그대로 |
| T-3 | 권한 | 엑셀 불허 ToolAccessSet | 엑셀·표 계산 모두 제외 |
| T-4 | `ExcelGenerator.compute` | 합계 시트 | 합계 계산값 포함, store.save 미호출 |
| T-5 | 같은 | 60행 시트 | 50행 + cut_sheets·total_rows |
| T-6 | 같은 | 원천 없음 / 리더 미주입 | NoExcelDataError / ExcelGenerateError |
| T-7 | `generate` 무회귀 | 기존 생성기 테스트 | 통과 |
| T-8 | 노드 | 표 계산 노드 출력 | `[표 계산 결과]`·값·링크 없음 |
| T-9 | 노드 | 잘린 시트·원천 없음·실패 | 안내 문구 |
| T-10 | 컴파일 | 엑셀 워커 에이전트 | 엑셀 노드 + 표 계산 노드 모두 생성 |

화면(SC-5): 위키 시연 에이전트 새 대화 — 첫 엑셀 요청(파일 1) → 값 질문 2개(강남 예금 상반기 합계 7,367 / 대출 실적 1위 지점 분당 7,399) 정답·새 파일 0 → 실행 단계에 `table_compute_worker` 확인.

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| 자동 추가 규칙·워커 설명 | Domain | `domain/agent_builder/table_compute_policy.py` |
| 결과 VO·상한 기본값 | Domain | `domain/excel_generator/schemas.py`·`policies.py` |
| 계산(계획·연산·메모리 변환·읽기) | Infrastructure | `infrastructure/excel_generator/generator.py` |
| 노드·렌더 | Application | `application/agent_builder/workflow_compiler.py` |
| 설정·주입 | Config / API | `config.py`, `main.py` |

## 10. Coding Convention

함수 40줄·중첩 2단계, domain 순수, 로그에 값 금지(시트 수·잘림 수만), 내부 LLM 계획 호출은 기존 태그 그대로, ruff 신규 위반 0, 헬퍼 이름 충돌 사전 grep.

---

## 11. Implementation Guide

### 11.1 Order

1. [ ] domain 정책·VO·상한 (T-1~T-3)
2. [ ] 생성기 `compute`·공유 헬퍼 (T-4~T-7)
3. [ ] 노드·렌더·설정 주입 (T-8~T-10)
4. [ ] 관련 회귀 → 전체 회귀 → 화면

### 11.3 Session Guide

| Module | Scope Key | Description | Turns |
|--------|-----------|-------------|:-----:|
| 정책 | `module-1` | domain 자동 추가·VO·상한 (T-1~T-3) | 10 |
| 계산 | `module-2` | 생성기 compute·공유 헬퍼 (T-4~T-7) | 15 |
| 노드 | `module-3` | 노드·렌더·설정 (T-8~T-10) | 15 |
| 검증 | `module-4` | 전체 회귀 + 화면 | 20 |

| Session | Scope |
|---------|-------|
| 1 | `--scope module-1,module-2,module-3` |
| 2 | `--scope module-4` → analyze |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — C안, tool_id 공유·tool_config 모드, 생성기 compute, 50행·10열 | 배상규 |
| 0.2 | 2026-12-04 | Check G-1 — §3.2 헬퍼 이름(_prepare)·compute 인자(owner_user_id) 구현에 맞춤 | 배상규 |
