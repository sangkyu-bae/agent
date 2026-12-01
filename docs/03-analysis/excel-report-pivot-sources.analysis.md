# excel-report-pivot-sources Analysis Report (Check)

> **Feature**: excel-report-pivot-sources
> **Date**: 2026-12-01
> **기준 문서**: Plan v0.2, Design v0.3 (`docs/01-plan|02-design/features/excel-report-pivot-sources.*.md`)
> **대상 코드**: idt 통합 브랜치 `e2e/excel-report-integration`(로컬, master + PR #183 + PR #185 + module-9 스크립트), agent_mcp `feat/mcp-ledger-server`(PR agent_mcp#8)
> **방식**: 정적 대조(gap-detector) + 이미 수집한 실행 증거(회귀·MCP 실조회·3경로 실 LLM E2E)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 집계형 업무 엑셀(팀×월×항목, 계산 항목, 합계)을 만들 연산과 원천 경로가 없어, 지금은 LLM이 숫자를 옮겨 적거나 계산해야 한다 |
| **WHO** | P2(KB 운영자·에이전트 소유자) — 위키·사내 DB·첨부 엑셀을 원천으로 정기 보고 엑셀을 만드는 에이전트를 조립하는 사용자, 그리고 그 파일을 받는 실무자 |
| **RISK** | ① 수식 셀 미리보기 빈칸 ② `analysis_source` 덮어쓰기 ③ 급여 데이터가 스냅샷·로그에 남음 ④ DB 서버가 임의 조회 통로 ⑤ LLM이 잘못된 피벗·계산식 명세 |
| **SUCCESS** | 3경로(첨부·위키·DB) 보고서 5시트 전 셀이 기대값과 일치, 경로 간 동일, 합계 셀은 수식이고 미리보기 값이 기대값과 같음, 기존 경로 무회귀 |
| **SCOPE** | PR-A(연산) → PR-B(표 결과 규약) → PR-C(원장 MCP + E2E) |

---

## Strategic Alignment Check

### 문제 해결 여부 (WHY)

해결됐다. 실 LLM(claude-sonnet-5-5)이 "팀별·월별 급여·퇴직급여·인건비합계·경비·판관비합계 엑셀"을 첨부 엑셀·위키 문서·원장 DB 세 원천에서 각각 만들었고, 숫자는 모두 코드가 계산했다. LLM은 계획 JSON(pivot·derive·totals 명세)만 썼다. 600개 이상의 셀(5시트 × 10부서 × 12개월 + 연간합계 + 합계행)이 기대값과 모두 일치했다.

### Success Criteria Status

| SC | 상태 | 근거 |
|----|:---:|------|
| SC-1 derive·pivot·totals 결과가 기준 계산과 일치(긴 표·넓은 표) | ✅ | `test_ops_executor.py` C1(pivot→derive→pivot, 순수 파이썬 기대값)·C2(넓은 표), `test_expression_policy.py` U3, `test_spec_policies.py` U9 |
| SC-2 합계 셀이 `=SUM` 수식이고 범위가 맞음 | ✅ | `test_styled_excel_exporter.py` C3, `test_generator.py` totals 전달, E2E 3경로 모든 시트 |
| SC-3 미리보기 합계 값 = 기대값 | ✅ | `test_preview_reader.py` TestFormulaEvaluation(C5), E2E가 `ExcelPreviewReader`로 값을 읽어 대조 |
| SC-4 ToolMessage 표 → raw 원천 → `raw:` 시트 | ✅ | `test_generator.py` TestToolTableSources, `test_tool_table_sources.py` C7·C10, E2E 위키·DB 경로 |
| SC-5 워커 순서가 바뀌어도 원천 유지 | ✅ | `test_tool_table_sources.py` C8(reducer)·C9(실행 캡처 병합) |
| SC-6 MCP 소스 스캔 + 실조회 표준 표 | ✅ | `mcp-ledger-server/tests/test_read_only_path.py`, 실 SSE 왕복 358행 표준 표, 거부 시 허용 목록, 서버 로그에 금액 0건 |
| SC-7 3경로 전 셀 일치 + 경로 간 동일 | ✅ | 실 LLM E2E 첨부·위키·DB 모두 1차 통과, 불일치 0건, 경로 간 결과 동일 |
| SC-8 idt 전체 회귀 + agent_mcp 테스트 | ✅ | PR-A 15,038 통과·PR-B 14,969 통과, 실패 60건은 모두 기존 실패(§2.7). agent_mcp 13개 멤버 mypy·pytest 통과 |

**8/8 충족.**

### Decision Record Verification

| 결정 | 지켜졌는가 |
|------|:---:|
| D-1 원천 첨부·위키·DB | ✅ 세 경로 모두 구현·검증 |
| D-2 계산 컬럼은 값, 합계만 수식 | ✅ derive 결과는 값, totals만 `=SUM` |
| D-3 합계는 수식 + 미리보기 계산 | ✅ |
| D-4 긴 표·넓은 표 둘 다 | ✅ 첨부·DB는 긴 표, 위키는 넓은 표로 E2E |
| D-5 항목별 시트 × 월 가로 | ✅ E2E 산출 형태 |
| D-6 공통 표 결과 규약 | ✅ 도구 이름을 모르는 추출(react 래퍼·collect 노드 공통) |
| D-7 고정 조회 MCP | ✅ SQL 입력 없음, ReadOnlyDB, 읽기 전용 계정 |
| D-8 한 Plan·PR 3개 | ⚠️ PR-A #183, PR-B #185, agent_mcp #8. module-9 스크립트(PR-C의 idt 쪽)는 미커밋 |
| D-9 3곳 동일 데이터 + 기대값 JSON | ✅ 같은 시드, 위키만 같은 숫자를 넓은 표로 배치 |
| Design Option C | ✅ 순수 규칙 3개 domain, `workflow_compiler`에는 호출 1곳 |

---

## 1. Analysis Overview

### 1.1 Analysis Purpose
Design v0.3과 구현을 대조하고, Plan 성공 기준을 실행 증거로 판정한다.

### 1.2 Analysis Scope
- idt: Design §9.3 파일 20개(신규 7·수정 13) + 테스트
- agent_mcp: `mcp_shared.schemas.table`, `mcp-ledger-server/**`, compose·루트 CLAUDE.md
- 스크립트: `idt/scripts/demo_ledger/generate.py`, `idt/scripts/e2e_excel_report_sources.py`

---

## 2. Gap Analysis (Design vs Implementation)

### 2.1 API (REST·MCP)

| 항목 | Design | 구현 | 상태 |
|------|--------|------|:---:|
| REST | 변경 없음 | 변경 없음(미리보기 응답 스키마 유지) | ✅ |
| `ledger_dimensions()` | 부서·계정·기간 범위 | 동일 | ✅ |
| `ledger_query(...)` 인자·상한 | 기간 필수, 36개월, limit 1~5000, 필터 50 | 동일 | ✅ |
| 거부 코드 6종 | INVALID_PERIOD 외 5종 | 동일 | ✅ |
| 거부 응답 키 | `{rejected, reason, allowed}` | `{rejected, code, message, allowed}` | ⚠️ G-4 |
| `table_payload` | 키 고정, 행 길이 검증 | 동일 + 컬럼 중복·빈 이름 검증 | ✅ |

### 2.2 Data Model (명세 스키마)

| 항목 | 상태 |
|------|:---:|
| derive `{as, expr}` 토큰 50·bool 거부·단항 미지원·빈칸 규칙 | ✅ |
| pivot `{index, columns, values, fn, order}`·라벨·`(빈값)`·행 순서 | ✅ |
| column_types `"*"` | ✅ |
| totals row/column/label(30자)·숫자 컬럼 판정·모서리 셀 | ✅ |
| 표준 표 키·상한(5표·2만 행·턴당 20) | ✅ |
| reducer(origin 단위 교체) | ✅ |
| §3.9 첨부 분석 원천이 없을 때만 첨부 직접 파싱 | ✅ |
| `ledger_entry` DDL(전 컬럼 COMMENT) | ✅ |

### 2.3 Component Structure
§9.3 파일이 모두 있다. 레이어 방향은 idt `-k architecture/layer` 테스트와 agent_mcp `test_layers.py`로 확인했다.

### 2.4 Functional Depth (FR)

FR-01~FR-16 **16/16 구현**. 위치는 gap-detector 결과 §3과 같다(주요: `expression_policy.py`, `spec_policies.py`, `ops_executor.py`, `generator.py` dry-run, `styled_excel_exporter.py` totals, `formula_policy.py`·`formula_cache_filler.py`·`preview_reader.py`·`pandas_excel_parser.py`, `table_extract_policy.py`, `tool_table_sources.py`, `supervisor_state.py`, `collect_pipeline.py`, `mcp-ledger-server`). FR-15·16(스크립트)은 미커밋.

### 2.5 Page UI Checklist
해당 없음(화면 변경 없음).

### 2.6 Contract Verification
표준 표 규약이 세 곳에서 맞물린다: 생산(`mcp_shared.schemas.table_payload`) → 추출(`table_extract_policy.extract_tables`) → 원천 항목(`tool_table_sources` — 기존 `ExcelData.to_dict` 형태). DB 경로 E2E가 이 계약을 실제로 통과했다.

### 2.7 Runtime Verification Results

| 종류 | 결과 |
|------|------|
| idt 전체 회귀 PR-A | 15,038 passed / 60 failed |
| idt 전체 회귀 PR-B | 14,969 passed / 60 failed |
| 통합 브랜치 관련 테스트 | 1,579 passed / 26 failed |
| 실패 내역 | 모두 기존 실패: master 상시 52(pymupdf4llm 21, stream 9, general_chat 7, parent_child 7, collection_embedding 4, ws_auth 2, main, main_logging) + 기존 알려진 2(module_boundaries·pii boundary_contract — 이번에 안 건드린 파일) + worktree 전용 blueprint 6(샘플 PDF 미추적) |
| agent_mcp 게이트 | 13개 멤버 mypy·pytest 통과(ledger 50, common 179) |
| 원장 MCP 실조회 | SSE 왕복, 358행 표준 표, 거부 응답, 서버 로그 금액 0건 |
| 실 LLM E2E (claude-sonnet-5-5) | 첨부 32초·위키 59초·DB 74초, 모두 1차 통과, 불일치 0건, 경로 간 동일 |
| E2E 토큰(입력/출력) | 첨부 15.7k/3.8k, 위키 52k/9k, DB 74k/12k |

E2E 실행 흐름(ai_run_step):
- 첨부: supervisor → excel_export_worker → final_answer (LLM 5회)
- 위키: supervisor → wiki_read_worker → excel_export_worker → final_answer (LLM 8회)
- DB: supervisor → ledger_query_worker(react 경로) → excel_export_worker → final_answer (LLM 8회)

### 2.8 Match Rate Summary

| 축 | 점수 |
|----|:---:|
| Structural | 97% |
| Functional | 96% |
| Contract | 95% |
| Runtime | 98% |
| **Overall** (S×0.15 + F×0.25 + C×0.25 + R×0.35) | **96.6%** |

---

## 3. Code Quality Analysis

### 3.1 Complexity
함수 40줄 상한 — collect 노드는 계약 테스트(`test_collect_pipeline_functions_are_within_limit`)로 확인했고, 초과분은 헬퍼(`_with_table_sources`)로 분리했다.

### 3.2 Gap 목록 (전부 Minor)

| ID | 확신도 | 위치 | 내용 |
|----|:---:|------|------|
| G-1 | 95% | `idt/tests/infrastructure/excel_generator/test_no_eval_in_excel_paths.py` | S1 스캔 경로에 `domain/tabular_source`·`tool_table_sources.py`가 빠짐(PR-A 때 만든 테스트를 PR-B에서 안 넓힘). 실제로는 `json.loads`만 씀 |
| G-2 | 90% | `preview_reader.py`, `formula_cache_filler.py` | Design §6.2의 `formula evaluated`(debug) 로그 없음 |
| G-3 | 70% | `tool_table_sources.py`, `collect_pipeline.py` | 로그 필드 이름 `tool_names`(목록)로 Design의 `tool_name`과 다름, request_id 명시 안 함 |
| G-4 | 95% | `mcp-ledger-server/.../query_ledger.py` | 거부 응답 키 `code`+`message`(Design은 `reason`). idt는 이 키를 파싱하지 않아 기능 영향 없음 |
| G-5 | 90% | `mcp-ledger-server/tests/integration/` | M5 조건부 통합 테스트 없음(실조회로 대체 검증) |
| G-6 | 80% | `table_extract_policy.py` `_pipe_blocks` | 마크다운 묶음 판정이 "`|`로 시작" 대신 "`|` 포함"(바깥 `|` 없는 표 지원 — 테스트로 고정). Design 미기록 |
| G-7 | 80% | `table_extract_policy.py` `_as_table` | 행 폭이 다른 JSON 표를 경고 없이 무시(Design은 무시 + 경고) |
| G-8 | 75% | `generator.py` `_dry_run` | 와일드카드 뒤 column_types의 명시 컬럼이 결과에 없어도 검사하지 않음 — 서식만 조용히 빠짐 |
| G-9 | 70% | — | Plan NFR 성능(360행 → 5시트 코드 연산 < 1초) 측정 기록 없음 |

Critical·Important(확신도 80% 이상): **0건**.

### 3.3 Security
- 문자열 eval 0(S1, 범위 보강 필요 G-1)
- MCP: SQL 입력 없음, ReadOnlyDB, `GRANT SELECT` 계정, 소스 스캔
- 로그 금액 0: I3 테스트, MCP 서버 로그 실측, `LOG_REQUEST_RESPONSE=false`
- 사용자·AI 메시지 속 표는 원천에서 제외(`type == "tool"`만)

---

## 4. Performance
- E2E 전체 실행 32~74초(LLM 포함). 코드 연산 시간 단독 측정은 없음(G-9).
- 미리보기 리더 이중 로드 후에도 기존 2초 성능 테스트 통과.

---

## 5. Test Coverage
Design §8 시나리오 U1~U9, C1~C10, I1~I3, M1~M4·M6, E1~E4 구현. S1 범위 부족(G-1), M5 미구현(G-5).

---

## 6. Clean Architecture Compliance
- domain 신규 3모듈(`expression_policy`, `formula_policy`, `table_extract_policy`)은 표준 라이브러리만 import
- `TOOL_TABLE_SOURCE_TYPE`을 domain에 둬서 infrastructure → application 역방향 의존을 피함(v0.3)
- agent_mcp: tools → application → domain/infrastructure, MCP SDK는 `server.py`만(레이어 테스트)

---

## 7. Convention Compliance
- ruff: 이번에 생긴 경고만 수정, 남은 경고는 master 기존분(파일별 HEAD 대비로 판정)
- 한글 편집은 Write 파일 스크립트로(heredoc 이스케이프 문제 회피)
- agent_mcp: `ruff format --check`는 이번 추가 파일 기준 통과(doc-convert 기존 미포맷 2개는 손대지 않음)

---

## 8. Overall Score

**96.6%** — 90% 이상, Critical·Important 0건.

### Design 미기록 사항 (v0.4로 기록 권장)
- 위키 E2E는 넓은 표(120행)로 진행 — 위키 본문 상한 8,000자 때문에 358행 긴 표를 넣을 수 없음
- G-4 거부 응답 키, G-6 마크다운 판정, G-3 로그 필드 이름

### 권장 조치
1. 문서: 위 미기록 사항을 Design v0.4에 기록
2. 코드(작음): G-1 S1 스캔 범위 확대, G-7 무시된 표 경고, G-2 debug 로그
3. agent_mcp(선택): G-5 조건부 통합 테스트
4. module-9 스크립트 2개를 master 기준 PR-C로 커밋
5. 이월 후보: 위키 본문 상한(행이 많은 원천을 위키로 못 다룸), 여러 원천 표를 합치는 연산(union), 코드 연산 성능 측정(G-9)

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-01 | 최초 분석 — Overall 96.6%, Minor 9건 |
| 0.2 | 2026-12-01 | 사용자 결정 "작은 것만 고치고 진행": G-1(표 추출 경로 eval 스캔)·G-7(버린 JSON 표 경고) 수정 — PR-B 커밋 562d574. G-3·G-4·G-6·위키 넓은 표는 Design v0.4에 기록. G-2·G-5·G-8·G-9는 이월 |
