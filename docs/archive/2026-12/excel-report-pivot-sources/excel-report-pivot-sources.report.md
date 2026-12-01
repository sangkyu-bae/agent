# excel-report-pivot-sources 완료 보고서

> **Feature**: excel-report-pivot-sources
> **기간**: 2026-12-01 (Plan → Design → Do module-1~9 → Check)
> **결과**: Match Rate 96.6%, Plan 성공 기준 8/8 충족, 3경로 실 LLM E2E 통과
> **PR**: idt #183(PR-A 연산·문서), #185(PR-B 도구 표 원천), #186(PR-C E2E 스크립트), agent_mcp #8(원장 조회 서버) — 모두 OPEN, 서로 독립 브랜치

---

## Executive Summary

### 1.1 Project Overview

"팀별·월별 급여·퇴직급여·인건비합계·경비·판관비합계 엑셀을 위키나 DB에서 데이터를 가져와 만들 수 있느냐"는 질문에서 출발했다. 확인해 보니 엑셀 생성기 연산은 5종(select·filter·sort·top·groupby)뿐이었다. 계산 컬럼, 월을 가로로 펼치기, 합계 행을 만들 수 없었다. 또 코드가 계산하는 원천은 첨부 엑셀뿐이라, 위키·DB 숫자는 LLM이 옮겨 적어야 했다.

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| 모듈 | 9/9 완료 |
| Match Rate | 96.6% (Structural 97 · Functional 96 · Contract 95 · Runtime 98) |
| Plan 성공 기준 | 8/8 충족 |
| Gap | Critical·Important 0, Minor 9 (2건 수정, 4건 문서 기록, 4건 이월 — G-3은 문서 기록과 겹침) |
| idt 전체 회귀 | PR-A 15,038 통과 / PR-B 14,969 통과, 실패 60건은 모두 기존 실패 |
| agent_mcp 게이트 | 13개 멤버 mypy·pytest 통과 |
| 실 LLM E2E | 첨부·위키·DB 3경로 모두 1차 통과, 불일치 0, 경로 간 동일 |

### 1.3 Value Delivered

| 관점 | 내용 |
|------|------|
| **Problem** | 집계형 업무 엑셀(팀×월×항목, 계산 항목, 합계)을 만들 연산과 원천 경로가 없어, LLM이 숫자를 옮겨 적거나 계산해야 했다 |
| **Solution** | 계산 컬럼(derive)·피벗(pivot)·합계 행·열(`=SUM` 수식)을 추가했다. 미리보기·재첨부 파서가 수식을 직접 계산한다. 도구 결과의 표를 원천으로 받는 공통 규약을 만들었고, 읽기 전용 원장 조회 MCP 서버를 추가했다 |
| **Function/UX Effect** | 요청 한 번으로 5개 시트(10부서 × 12개월 + 연간합계 + 합계 행)가 나온다. 첨부 엑셀 32초, 위키 59초, DB 74초가 걸렸다. 파일에서 숫자를 고치면 합계가 따라 바뀌고, 채팅 미리보기에도 합계가 보인다 |
| **Core Value** | 600여 셀의 숫자를 LLM이 하나도 쓰지 않았다. LLM은 계획 JSON만 썼고 계산은 코드가 했다. 표 결과 규약은 도구 이름을 모르기 때문에, 앞으로 추가하는 MCP 서버도 `table_payload`로 표를 내면 같은 경로로 보고서 원천이 된다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|----|:---:|------|
| SC-1 derive·pivot·totals = 기준 계산(긴 표·넓은 표) | ✅ | 실행기 C1·C2 테스트(순수 파이썬 기대값), E2E 첨부·DB(긴 표)·위키(넓은 표) |
| SC-2 합계 셀이 `=SUM` 수식, 범위 정확 | ✅ | exporter C3, E2E 3경로 모든 시트 |
| SC-3 미리보기 합계 = 기대값 | ✅ | 미리보기 C5, E2E가 `ExcelPreviewReader` 값으로 대조 |
| SC-4 도구 표 → raw 원천 → `raw:` 시트 | ✅ | 생성기 I2 등, E2E 위키·DB |
| SC-5 워커 순서가 바뀌어도 원천 유지 | ✅ | reducer C8, 실행 캡처 C9 |
| SC-6 MCP 소스 스캔 + 실조회 | ✅ | 소스 스캔 테스트, SSE 실조회 358행, 로그에 금액 0건 |
| SC-7 3경로 전 셀 일치 + 경로 간 동일 | ✅ | 실 LLM E2E(claude-sonnet-5-5) |
| SC-8 회귀 | ✅ | idt 전체, agent_mcp 13개 멤버 |

**성공률 8/8.**

## 1.5 Decision Record Summary

| 결정 | 지켜졌는가 | 결과 |
|------|:---:|------|
| D-1 원천 첨부·위키·DB 모두 | ✅ | 3경로 E2E 통과 |
| D-2 계산 컬럼은 값, 합계만 수식 | ✅ | 피벗 뒤에도 합계 수식 범위가 단순(`=SUM(B2:B11)`)하게 유지됨 |
| D-3 수식 + 미리보기 계산 | ✅ | 미리보기·재첨부 파서가 같은 `FormulaGrid`를 씀. 엑셀이 저장한 캐시값은 그대로 사용 |
| D-4 긴 표·넓은 표 둘 다 | ✅ | 위키 본문 상한 때문에 넓은 표 경로가 실제로 필요했음 |
| D-5 항목별 시트 × 월 가로 | ✅ | LLM이 지시대로 시트 이름을 항목명으로 만듦 |
| D-6 공통 표 결과 규약 | ✅ | react 워커·collect 노드 모두 같은 헬퍼 사용 |
| D-7 고정 조회 MCP | ✅ | SQL 입력 0, ReadOnlyDB, SELECT 전용 계정 |
| D-8 한 Plan·PR 3개 | ✅ | PR-A·B·C + agent_mcp. PR-B는 master 기준 독립 브랜치로 만들어 쌓은 PR 사고를 피함 |
| D-9 3곳 동일 데이터 + 기대값 JSON | ✅ | 같은 시드 사용. 기대값은 pandas·우리 코드 없이 계산 |
| 빈칸 규칙(덧·뺄셈만 0) | ✅ | 퇴직급여 전표가 없는 달: 퇴직급여 칸은 빈칸, 인건비합계는 급여와 같음 |
| 피벗 열 자연 정렬 | ✅ | `2026-01~12` 순서 |
| 재첨부 파서도 수식 계산 | ✅ | 우리 보고서를 다시 첨부하면 합계가 숫자로 읽힘 |
| Design Option C | ✅ | 순수 규칙 3개만 domain 신규, `workflow_compiler`에는 호출 1곳 |

---

## 2. Related Documents

- Plan: `docs/01-plan/features/excel-report-pivot-sources.plan.md` (v0.2)
- Design: `docs/02-design/features/excel-report-pivot-sources.design.md` (v0.4)
- Analysis: `docs/03-analysis/excel-report-pivot-sources.analysis.md` (v0.2)
- agent_mcp 서버 문서: `agent_mcp/mcp-ledger-server/CLAUDE.md`

---

## 3. Completed Items

### 3.1 Functional Requirements

FR-01~FR-16 **16/16 구현** (Analysis §2.4).

| 묶음 | FR | 핵심 |
|------|----|------|
| 연산 | 01·02·03 | derive 토큰식(eval 없음)·빈칸 규칙, pivot 자연 정렬·100열 상한, 와일드카드 추적 + dry-run 검증(실행 오류를 재시도 사유로, 결과 재사용) |
| 합계 | 04·05 | `totals` 명세, `=SUM` 수식·굵게·숫자 서식, 자동 필터 제외, column_types `"*"` |
| 수식 읽기 | 06 | domain `formula_policy`(SUM·사칙연산) + `FormulaGrid`(창 안 셀 수집 뒤 계산, 수식→수식 참조, 순환은 원문) |
| 프롬프트 | 07 | 새 규칙과 "긴 표 → pivot → derive → pivot" 순서. 업무 용어가 없는지 테스트로 고정 |
| 표 원천 | 08~12 | JSON·마크다운 표 추출, react 래퍼·collect 노드(압축 전 원문), 워커 단위 누적 reducer, 카탈로그 출처 표시, 로그에 행 값 금지 |
| 원장 MCP | 13·14 | 도구 2종, SQL 입력 없음, ReadOnlyDB, 범위 상한, 거부 시 허용 목록 |
| E2E | 15·16 | 데모 데이터 생성기, 3경로 실 LLM 스크립트 |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|------|------|
| 정확도 | 3경로 × 5시트 전 셀 불일치 0 |
| 무회귀 | 새 명세가 없는 계획은 결과 동일(기존 테스트 통과). 의도된 변경 1건: openpyxl 수식 셀이 미리보기에서 빈칸 → 계산값 |
| 보안 | SQL 입력 0, 쓰기 SQL 0(소스 스캔), 엑셀·표 추출 경로 eval 0(스캔 2종) |
| 개인정보 | 로그 금액 0(I3 테스트, MCP 서버 로그 실측, `LOG_REQUEST_RESPONSE=false` 고정) |
| 성능 | 코드 연산 단독 측정 없음(이월). E2E 전체 32~74초 |

### 3.3 Deliverables

| 저장소 | 산출 | PR |
|--------|------|----|
| idt | `expression_policy`, spec 정책 확장, 실행기 derive·pivot, 생성기 dry-run·프롬프트, totals exporter, `formula_policy`, `formula_cache_filler`, 미리보기·파서 연결 | #183 |
| idt | `tabular_source/table_extract_policy`, `tool_table_sources`, reducer, `_wrap_worker`·collect 노드 연결, 카탈로그 출처 + Check 보완(G-1·G-7) | #185 |
| idt | `scripts/demo_ledger/generate.py`, `scripts/e2e_excel_report_sources.py` | #186 |
| agent_mcp | `mcp_shared.schemas.table_payload`, `mcp-ledger-server`(도구 2종, Dockerfile·compose 8013·registration·schema.sql·CLAUDE.md) | #8 |
| 문서 | Plan v0.2, Design v0.4, Analysis v0.2, 이 보고서 | #183 |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 | 비고 |
|------|------|------|
| **위키 본문 상한 8,000자** | 358행 긴 표를 위키에 넣을 수 없음(넓은 표 120행으로 대체 검증) | 행이 많은 원천은 위키보다 DB·첨부가 맞음. 상한을 올릴지는 별도 판단 |
| **여러 원천 표 합치기(union) 연산** | raw 시트 하나는 원천 하나만 참조. 위키 문서를 나눠 담으면 합칠 방법이 없음 | 위키 상한과 함께 다룰 후보 |
| G-2 `formula evaluated` debug 로그 | 관측성 개선 | 작음 |
| G-5 원장 MCP 조건부 통합 테스트 | 실조회로 대체 검증됨 | `ledger_demo`가 있을 때만 실행 |
| G-8 와일드카드 뒤 column_types 명시 컬럼 존재 검사 | 틀리면 서식만 조용히 빠짐 | dry-run 결과 컬럼으로 검사 가능 |
| G-9 코드 연산 성능 측정 | NFR 측정 기록 없음 | 360행 → 5시트 |
| 배포 | 로컬 검증까지가 범위 | 원장 서버는 실제 급여·회계 테이블을 네 컬럼 뷰로 노출하는 작업이 선행돼야 함 |

### 4.2 Cancelled/On Hold Items

| 항목 | 사유 |
|------|------|
| 다단(병합) 헤더 보고서 | Plan에서 제외(항목별 시트 × 월 가로 배치로 결정) |
| 소계(그룹별 중간 합계) | Plan에서 제외 |
| `list[dict]` 레코드 배열 표 추출 | 과다 추출 위험으로 범위 밖 |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 항목 | 값 |
|------|----|
| Match Rate | 96.6% |
| 신규·수정 테스트(idt) | 식 정책 31, 수식 정책 27, 표 추출 21, 원천 연결 15, spec·plan·실행기·생성기·exporter·미리보기·파서 확장 |
| agent_mcp 테스트 | ledger 50, common 179(+8) |
| E2E 토큰(입력/출력) | 첨부 15.7k/3.8k, 위키 52k/9k, DB 74k/12k |

### 5.2 Resolved Issues

| 문제 | 해결 |
|------|------|
| `kind in (...) != flag` 비교 연쇄 버그(식 문법 검사 전부 실패) | 괄호로 분리, 테스트로 즉시 발견 |
| 행을 읽으며 수식을 계산하면 아래쪽 참조를 못 계산 | 창 안 셀을 모은 뒤 계산(`FormulaGrid`) |
| collect 노드가 큰 결과를 LLM 압축 → 표 파괴 | 압축 전 원문에서 추출(Design v0.3) |
| infra가 application 상수를 import(레이어 역방향) | 상수를 domain으로 이동 |
| PR-A·B 통합 시 generator·테스트 파일 끝 충돌 | 양쪽 추가분을 모두 유지(머지 담당자 참고) |
| Python 3.11에서 안 되는 중첩 f-string | 변수로 분리 |
| agent_mcp 기본 `LOG_REQUEST_RESPONSE=true` → 금액 로깅 위험 | Dockerfile·compose에 `false` 고정 |
| G-1 S1 스캔 범위, G-7 버린 표 무경고 | PR-B 보완 커밋 |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)
- **기대값을 독립적으로 계산했다.** pandas나 이번 코드를 쓰지 않고 순수 파이썬으로 계산했기 때문에, 같은 버그를 공유한 채 "일치"로 판정될 위험을 막았다.
- **dry-run 검증.** 피벗 뒤 열 이름처럼 정적으로 알 수 없는 것을 실제 원천에 한 번 실행해 검증하고, 그 결과를 재사용했다. 재시도 사유도 구체적으로 나와서 LLM이 고칠 수 있었다. 실 E2E는 3경로 모두 재시도 없이 통과했다.
- **PR-B를 master 기준 독립 브랜치로 만들었다.** 쌓은 PR이 브랜치로 잘못 머지되던 사고 유형(#119)을 피했고, 로컬 통합 브랜치로 충돌·회귀를 미리 확인했다.
- **미리보기 리더로 E2E를 대조했다.** 계산 정확도와 미리보기 수식 계산(SC-3)을 한 번에 검증했다.

### 6.2 What Needs Improvement (Problem)
- **위키 본문 상한(8,000자)을 Design 단계에서 확인하지 않았다.** E2E 직전에 발견해 넓은 표로 바꿨다. 원천의 크기 제약을 Design에서 먼저 조사했어야 했다.
- **collect 노드의 LLM 압축 경로를 Design에서 놓쳤다.** module-7 착수 때 발견해 범위를 넓혔다. 도구 결과가 지나가는 노드 종류를 Design에서 전부 나열했어야 했다.
- **gap-detector가 30턴 한도에 걸렸다.** 저장소 3곳을 넓게 탐색하다 보고서 없이 멈췄고, 재개 지시로 해결했다. 범위가 넓은 분석은 처음부터 "파일을 먼저 쓰라"고 지시하는 편이 낫다.

### 6.3 What to Try Next (Try)
- 원천 크기 상한(문서·도구 응답·LLM 입력)을 Design 체크리스트에 넣는다.
- 새 MCP 서버는 처음부터 `table_payload`로 표를 내게 한다(엑셀 보고서 원천이 자동으로 됨).

---

## 7. Process Improvement Suggestions

### 7.1 PDCA Process
- 여러 저장소에 걸친 사이클은 세션 시작 시 worktree·브랜치·PR 표를 메모리에 두는 방식이 유효했다. 이번에는 worktree 4개와 PR 4개를 다뤘다.

### 7.2 Tools/Environment
- agent_mcp worktree는 `uv sync --all-packages --all-extras`가 필요하다(dev extras가 없으면 pytest가 없음).
- 한글이 섞인 heredoc은 인용 문제로 셸 파싱이 통째로 실패할 수 있다. 테스트·스크립트 파일은 Write 도구로 만든다(메모리에 이미 기록된 교훈을 재확인).

---

## 8. Next Steps

### 8.1 Immediate
1. PR 리뷰·머지: #183, #185, #186, agent_mcp #8(순서 무관). 다만 #183·#185는 `generator.py`·`test_generator.py` 파일 끝에서 서로 충돌하므로, 나중에 머지하는 쪽에서 양쪽 추가분을 모두 유지해야 한다.
2. 머지 후 `/pdca archive excel-report-pivot-sources`, worktree 4개 정리(`excel-report-pivot-sources`, `excel-report-tool-tables`, `excel-report-e2e`, `excel-report-e2e-scripts`) + agent_mcp `mcp-ledger-server`
3. 로컬에 남은 것: `ledger_demo` DB·`ledger_ro` 계정, idt DB의 "데모 원장 MCP" 등록(시연용)

### 8.2 Next PDCA Cycle 후보
- 위키 본문 상한 재검토 + 원천 표 union 연산
- 소계 행(그룹별 중간 합계)
- 실제 급여·회계 원장 연결(뷰 정의, 접근 권한 검토)

---

## 9. Changelog

### v1.0.0 (2026-12-01)
- 엑셀 생성기: derive·pivot 연산, totals(합계 행·열 `=SUM`), column_types `"*"`
- 미리보기·재첨부 파서: 캐시값 없는 허용 수식 계산
- 에이전트 빌더: 도구 결과 표 → 엑셀 raw 원천(react 워커·collect 노드), `analysis_source` 누적
- agent_mcp: `mcp_shared.schemas.table_payload`, `mcp-ledger-server`

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-12-01 | 완료 보고서 |
