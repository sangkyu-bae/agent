# excel-report-pivot-sources Planning Document

> **Summary**: 엑셀 생성기에 계산 컬럼(derive)·피벗(pivot)·합계 행/열(수식) 연산을 추가하고, 위키 표와 DB 조회 결과를 코드가 계산하는 raw 원천으로 받는 공통 "표 결과" 규약과 읽기 전용 원장 조회 MCP 서버를 만든다. 팀별·월별 인건비/판관비 보고서처럼 여러 원천을 집계하는 엑셀을 LLM이 숫자를 옮겨 적지 않고 만든다.
>
> **Project**: sangplusbot (idt 백엔드 + agent_mcp, idt_front 영향 없음 예상)
> **Version**: idt 0.1.x
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 팀별·월별 급여·퇴직급여·인건비합계·경비·판관비합계 보고서를 에이전트로 만들 수 없다. 엑셀 생성기 연산은 select·filter·sort·top·groupby 5종뿐이라 컬럼 간 계산·월 가로 피벗·합계 행을 못 만들고, 코드가 계산하는 원천은 첨부 엑셀뿐이라 위키·DB 데이터는 LLM이 숫자를 옮겨 적는 llm 시트(300행 상한)로만 들어간다. |
| **Solution** | ① raw 시트 연산에 `derive`(컬럼 사칙연산)·`pivot`(행→열 펼침)을 추가하고 시트 단위 `totals` 명세로 합계 행·합계 열을 `=SUM` 수식으로 쓴다. 미리보기는 허용된 수식을 코드로 계산해 보여 준다. ② 도구 결과에 담긴 표(JSON columns+rows, 마크다운 표)를 워커 래퍼가 추출해 raw 원천으로 등록하는 공통 규약을 만든다. ③ agent_mcp에 SQL을 받지 않는 고정 조회형 원장 MCP 서버를 만든다. |
| **Function/UX Effect** | "팀별 월별 인건비·판관비 보고서 만들어줘" 한 번으로 첨부 엑셀·위키 문서·DB 중 어느 원천에서든 항목별 시트(팀 × 1~12월 + 연간합계, 합계 행)가 나온다. 파일을 열어 원천 숫자를 고치면 합계가 따라 바뀌고, 채팅 미리보기에서도 합계가 보인다. |
| **Core Value** | 금융 보고서 숫자를 LLM이 쓰지 않고 코드가 계산하므로 오류 가능성이 줄어든다. 표 결과 규약은 특정 도구용이 아니라 이후 추가되는 모든 도구가 같은 경로를 쓰므로, "도구를 추가하면 에이전트가 그 도구로 실제 업무를 한다"는 플랫폼 방향과 맞다. |

---

## Context Anchor

> Design/Do 문서로 전파되는 컨텍스트 앵커.

| Key | Value |
|-----|-------|
| **WHY** | 집계형 업무 엑셀(팀×월×항목, 계산 항목, 합계)을 만들 연산과 원천 경로가 없어, 지금은 LLM이 숫자를 옮겨 적거나 계산해야 한다 |
| **WHO** | P2(KB 운영자·에이전트 소유자) — 위키·사내 DB·첨부 엑셀을 원천으로 정기 보고 엑셀을 만드는 에이전트를 조립하는 사용자, 그리고 그 파일을 받는 실무자 |
| **RISK** | ① 수식 셀은 openpyxl이 계산값을 저장하지 않아 미리보기가 빈칸 ② `analysis_source`가 덮어쓰기 채널이라 원천이 서로 지워짐 ③ 급여 데이터가 대화 스냅샷·로그에 남음 ④ DB 서버가 임의 조회 통로가 됨 ⑤ LLM이 잘못된 피벗·계산식을 명세 |
| **SUCCESS** | 가상 10개 팀 × 12개월 데이터를 첨부 엑셀·위키·DB 세 경로로 각각 넣어 만든 보고서 5개 시트의 모든 셀이 미리 계산한 기대값과 일치하고, 세 경로 결과가 서로 같다. 합계 셀은 수식이며 미리보기 값이 기대값과 같다. 기존 엑셀 생성 경로는 출력이 바뀌지 않는다 |
| **SCOPE** | 한 Plan·Design, PR 3개: PR-A 연산(derive·pivot·totals 수식·미리보기 계산) → PR-B 표 결과 규약 + 위키 표 + 원천 누적 → PR-C 원장 MCP 서버(agent_mcp) + 3경로 E2E. PR-A만 머지돼도 첨부 엑셀 보고서는 완성된다 |

---

## 1. Overview

### 1.1 Purpose

여러 원천에서 데이터를 모아 **팀 × 월 × 항목** 형태로 집계하고, 계산 항목과 합계까지 넣은 업무 엑셀을 에이전트가 만들 수 있게 한다. 숫자는 전부 코드가 계산한다.

대표 시나리오 (검증 기준):

> "2026년 팀별 월별 급여, 퇴직급여, 인건비합계, 경비, 판관비합계 엑셀로 만들어줘"
>
> - 인건비합계 = 급여 + 퇴직급여
> - 판관비합계 = 인건비합계 + 경비
> - 산출: 항목별 시트 5개. 각 시트는 행 = 10개 팀, 열 = 1~12월 + 연간합계, 마지막 행 = 합계

이 시나리오는 검증용 예시일 뿐이다. 코드에 "급여·인건비" 같은 업무 용어를 넣지 않는다(USER-SCENARIOS: 특화는 데이터로, 코어는 일반화).

### 1.2 Background

현재 상태 (master `01ab2dc` 기준, 코드로 확인):

| 영역 | 현재 | 한계 |
|------|------|------|
| 연산 | `ALLOWED_OPS = {select, filter, sort, top, groupby}` (`idt/src/domain/excel_generator/spec_policies.py:11`) | 컬럼 간 계산, 행→열 피벗, 합계 행 없음 |
| 원천 | raw 원천은 `analysis_source`의 `raw_source`(엑셀 파싱 결과)와 첨부 엑셀뿐 (`idt/src/infrastructure/excel_generator/generator.py:142`) | 위키·MCP 결과는 텍스트라 llm 시트로만 들어감 → LLM 옮겨 쓰기, 300행 상한 |
| 원천 등록 | 분석 노드만 `raw_source`를 만든다 (`workflow_compiler.py:3013`) | react 워커(위키·MCP)는 최종 답 1건만 state로 올리고 ToolMessage는 버린다 (`_wrap_worker`, `workflow_compiler.py:3127`) |
| 원천 채널 | `SupervisorState.analysis_source: list[dict]` 덮어쓰기 (`supervisor_state.py:102`) | 여러 워커가 원천을 내면 뒤의 것이 앞의 것을 지운다 |
| 서식 | `StyledExcelExporter`가 column_types 기반 number_format·틀 고정·필터 적용 | 수식 셀 쓰기 없음 |
| 미리보기 | `load_workbook(read_only=True, data_only=True)` (`idt/src/infrastructure/excel/preview_reader.py:21`) | openpyxl로 쓴 수식은 캐시값이 없어 `None` → 빈칸 |
| DB 조회 | agent_mcp에 `ReadOnlyDB` 공통 모듈(`common/src/mcp_shared/db/readonly.py`)과 고정 조회형 서버 선례(mcp-customer-server, 금리 서버) 있음 | 집계용 원장 조회 서버 없음 |

이전 사이클과의 관계:
- excel-generator-spec-ops(2026-11, archive)가 ops·column_types를 도입했고, 다음 후보로 "③ 수식·합계 행"을 남겼다. 이 사이클이 그것을 포함한다.
- claude-agent-e2e-fixes(2026-11)에서 분석 LLM이 600행을 직접 세다 틀린 사례(69명→43·46명)가 있었다. 숫자를 LLM에 맡기지 않는다는 원칙의 근거다.

### 1.3 Related Documents

- 이전 사이클: `idt/docs/archive/2026-11/excel-generator-spec-ops/` (plan·design·analysis·report)
- 이전 사이클: `docs/archive/2026-11/claude-agent-e2e-fixes/`
- 위키: `docs/wiki/backend/patterns/supervisor-graph-contracts.md` (워커 산출물 = AIMessage 1건 규약)
- 위키: `docs/wiki/backend/patterns/mcp-runtime-tool-shape.md` (MCP 도구 이름 형태)
- 위키: `docs/wiki/frontend/screens/chat-screens.md` (.xlsx 미리보기 모달)
- MCP 선례: `agent_mcp/mcp-customer-server/CLAUDE.md` (고정 조회·소스 스캔 테스트)
- 규칙: `idt/docs/rules/tool-and-mcp.md`

---

## 2. Scope

### 2.1 In Scope

**PR-A — 보고서 연산 (idt)**
- [ ] `derive` op: 기존 컬럼·숫자 상수와 `+ - * /`로 새 컬럼을 만든다. 문자열 식을 eval하지 않고 토큰 배열로 받는다
- [ ] `pivot` op: index 컬럼(들) × columns 컬럼의 값을 열로 펼치고 values 컬럼을 집계한다(sum 등 기존 집계 함수)
- [ ] 긴 표(계정 단위)는 pivot으로 계정을 컬럼으로 펼친 뒤 derive를 적용하는 순서를 지원한다. 넓은 표(항목 컬럼)는 derive만으로 처리한다
- [ ] 시트 단위 `totals` 명세: 합계 행(열별 `=SUM`)·합계 열(행별 `=SUM`) 선택. 라벨 지정
- [ ] exporter가 totals를 엑셀 수식으로 쓰고 number_format을 적용한다
- [ ] 미리보기가 허용된 수식(`SUM(범위)`, 셀 참조 사칙연산)을 코드로 계산해 값으로 보여 준다. 허용 밖 수식은 빈칸이 아니라 "수식" 표시로 구분한다
- [ ] 계획 프롬프트·검증 정책·재시도 사유 갱신 (새 op·totals)

**PR-B — 표 결과 규약 (idt)**
- [ ] 도구 결과의 표를 추출하는 도메인 정책: JSON `{"columns": [...], "rows": [[...]]}`(표준 규약)과 마크다운 표(위키)를 인식
- [ ] `_wrap_worker`에서 ToolMessage의 표를 추출해 `raw_source` 항목으로 state에 올린다(메시지 규약은 그대로 — AIMessage 1건)
- [ ] `analysis_source`를 누적 채널로 바꾸고 출처(origin = 워커·도구)로 중복을 정리한다
- [ ] 엑셀 생성기 카탈로그에 출처가 보이도록 렌더링(LLM이 어느 원천을 쓸지 고를 수 있게)
- [ ] 행·표 수 상한과 상한 초과 시 경고 로그

**PR-C — 원장 조회 MCP 서버 + E2E (agent_mcp, idt 스크립트)**
- [ ] agent_mcp에 읽기 전용 원장 조회 서버(가칭 `mcp-ledger-server`): 계정 목록 조회, 기간·부서·계정 필터 조회 도구. SQL 문자열 미수용, `ReadOnlyDB` 사용, 결과는 표준 표 규약 JSON
- [ ] 소스 스캔 테스트(SELECT 외 문장 없음), 행 상한 + `truncated`
- [ ] 가상 데이터 생성 스크립트 1개: 같은 시드로 ① 첨부용 xlsx ② 위키 문서 마크다운 ③ 로컬 DB 시드 SQL ④ 기대값 JSON을 만든다
- [ ] 3경로 실 LLM E2E 스크립트: 각 경로로 보고서를 만들고 기대값·경로 간 일치를 셀 단위로 대조

### 2.2 Out of Scope

- 다단(병합) 헤더 보고서 — 항목별 시트 × 월 가로 배치를 기본으로 정했다
- 소계(그룹별 중간 합계) 행 — 합계 행·합계 열만 한다. 소계는 후속 후보
- 계산 컬럼의 수식화 — derive 결과는 값으로 쓴다(§7.2 D-2)
- 관리자 등록 SQL 템플릿, LLM이 SQL을 쓰는 방식
- 실제 급여·회계 시스템 연결(스키마 미확보) — 가상 원장 테이블로 검증
- 사내 xlsx 양식 채우기, 차트, 조건부 서식
- 프론트 변경 — 미리보기 API 응답 형태를 유지한다. 바뀌면 api-contract-sync로 처리
- 운영 배포 (로컬 검증까지)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | PR | Status |
|----|-------------|----------|----|--------|
| FR-01 | `derive` op: `{name, expr}` — expr은 컬럼명·숫자·연산자 토큰 배열. 없는 컬럼·0으로 나누기·숫자 아닌 값 처리 규칙 명시(빈칸 = 0 또는 결과 빈칸 — Design에서 확정) | High | A | Pending |
| FR-02 | `pivot` op: `{index: [..], columns: str, values: str, fn}` — 펼쳐진 열 순서는 원천 값 정렬(날짜형은 시간순). 빈 조합은 빈칸 | High | A | Pending |
| FR-03 | 검증 정책: 새 op의 컬럼 참조·결과 컬럼 이름 충돌·펼친 열 수 상한(예: 100) 검사. pivot 결과 컬럼은 실행 전 알 수 없으므로 이후 op 참조 검증 규칙을 정한다 | High | A | Pending |
| FR-04 | `totals` 시트 명세: `{row: {label}, column: {label}}`, 둘 다 선택. 대상은 숫자형 컬럼(column_types integer·number·currency 또는 dtype 숫자) | High | A | Pending |
| FR-05 | exporter가 totals를 `=SUM(...)` 수식으로 쓰고, 합계 셀에 해당 열 number_format과 굵은 글씨를 적용. 필터 범위에서 합계 행 제외 | High | A | Pending |
| FR-06 | 미리보기 리더: data_only 값이 `None`이고 셀이 허용 수식이면 계산해 값으로 표시. 허용 밖 수식은 수식임을 표시. 응답 스키마 유지 | High | A | Pending |
| FR-07 | 계획 프롬프트에 derive·pivot·totals 사용법과 "긴 표 → pivot → derive" 예시를 추가. 위반 사유가 재시도 메시지에 들어간다 | Medium | A | Pending |
| FR-08 | 표 추출 정책(domain, 순수 함수): 문자열에서 표준 JSON 표·마크다운 표를 찾아 `(columns, rows)` 목록으로 반환. 숫자 문자열("1,234")은 원천 그대로 두고 연산 시 기존 숫자 정규화를 쓴다 | High | B | Pending |
| FR-09 | `_wrap_worker`가 ToolMessage에서 표를 추출해 `analysis_source`에 `raw_source`로 추가. 출처는 워커 id + 도구 이름. state 메시지 규약(AIMessage 1건)은 바꾸지 않는다 | High | B | Pending |
| FR-10 | `analysis_source`를 누적 채널로 변경. 같은 출처는 마지막 것으로 교체. 기존 분석 노드 동작(엑셀 원천 1건)과 대화 스냅샷 동작 유지 | High | B | Pending |
| FR-11 | 카탈로그 렌더링에 출처(첨부·위키·도구) 표시 | Medium | B | Pending |
| FR-12 | 표 결과 원천이 대화 분석 스냅샷에 들어갈 때 기존 정책(샘플링)을 따르고, 로그에는 행 값을 남기지 않는다 | High | B | Pending |
| FR-13 | 원장 MCP 서버 도구 2개: 계정·부서 목록 조회, 원장 조회(기간 from/to 필수, 부서·계정 선택 필터). 응답은 표준 표 JSON + `total`·`truncated` | High | C | Pending |
| FR-14 | MCP 서버는 SQL 문자열을 받지 않고, 쿼리는 코드 안 고정 SELECT + 파라미터 바인딩만 쓴다. 소스 스캔 테스트로 강제 | High | C | Pending |
| FR-15 | 가상 데이터 생성 스크립트: 10개 팀 × 12개월 × 계정 3개(급여·퇴직급여·경비), 고정 시드, 4종 산출(xlsx·위키 md·DB 시드 SQL·기대값 JSON) | High | C | Pending |
| FR-16 | E2E 스크립트: 경로(첨부·위키·DB) × 실 LLM으로 보고서 생성 → 생성 파일을 다시 읽어 기대값 대조(수식 셀은 FR-06 계산기로 평가) | High | C | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 정확도 | 보고서 숫자 셀 100%가 기대값과 일치(소수 오차 0, 정수 원 단위) | E2E 대조 스크립트 |
| 무회귀 | 새 명세가 없는 기존 계획은 산출 파일 셀 값·서식이 동일 | 기존 엑셀 생성기 테스트 + 골든 파일 비교 |
| 보안 | MCP 서버 SELECT 외 문장 0, SQL 입력 경로 0, 읽기 전용 계정 | 소스 스캔 테스트, GRANT 스펙 |
| 개인정보 | 급여 행 값이 애플리케이션 로그에 남지 않음 | 로그 grep 테스트 |
| 성능 | 360행 원천 → 5시트 보고서 생성에서 코드 연산 시간 < 1초(LLM 호출 제외) | 단위 벤치 로그 |
| 상한 | 표 추출: 표당 행·표 수 상한, pivot 열 상한, MCP 응답 행 상한 | 정책 단위 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: derive·pivot·totals 단위 테스트에서 결과가 pandas 기준 계산과 일치 (긴 표·넓은 표 두 형태 모두)
- [ ] SC-2: 생성 파일을 openpyxl(formula 모드)로 열면 합계 셀이 `=SUM(...)` 수식이고 범위가 맞다
- [ ] SC-3: 같은 파일의 미리보기 API 응답에서 합계 셀 값이 기대값과 같다
- [ ] SC-4: 위키 마크다운 표·표준 JSON 표가 들어간 ToolMessage가 raw 원천으로 등록되고, 엑셀 생성기가 `raw:` 시트로 쓴다(llm 시트 아님)
- [ ] SC-5: 위키 워커 → 분석 워커 → 엑셀 순으로 돌아도 원천이 지워지지 않는다
- [ ] SC-6: 원장 MCP 서버 소스 스캔 테스트 통과, 로컬 DB 실조회로 표준 표 JSON 반환
- [ ] SC-7: 3경로 실 LLM E2E에서 5개 시트 전 셀이 기대값과 일치하고 세 경로 결과가 같다
- [ ] SC-8: idt 전체 회귀 통과(master 상시 실패 목록 제외), agent_mcp 해당 서버 테스트 통과

### 4.2 Quality Criteria

- [ ] TDD(Red → Green → Refactor), 새 모듈 테스트 파일 존재 (`verify-tdd`)
- [ ] 레이어 규칙 준수: 표 추출·수식 평가 규칙은 domain 순수 함수, pandas·openpyxl은 infrastructure (`verify-architecture`)
- [ ] 로깅 규칙 준수 (`verify-logging`), 함수 40줄·중첩 2단계 이하
- [ ] DDL 추가 시 전 컬럼 COMMENT (원장 데모 테이블은 agent_mcp 쪽 시드라 idt Flyway 대상 아님 — Design에서 확인)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 수식 캐시값 없음 → 미리보기·재파싱 빈칸 | High | High(확정) | FR-06 허용 수식 계산기. 엑셀 생성기가 같은 계산기로 결과를 자체 검증. 허용 밖 수식은 쓰지 않는다 |
| `analysis_source` 덮어쓰기 → 원천 소실 | High | Medium | FR-10 누적 reducer + 출처별 교체. 기존 분석 노드·스냅샷 테스트로 무회귀 확인 |
| 급여 데이터가 대화 스냅샷·로그·LangSmith에 남음 | High | Medium | FR-12 로그 행 값 금지, 스냅샷은 기존 샘플링 정책. PII 미들웨어가 도구 결과를 마스킹하면 숫자 표가 깨지는지 Design에서 확인 |
| 표 추출 오탐(설명문 속 표를 원천으로 등록) | Medium | Medium | 표준 JSON 규약 우선, 마크다운은 헤더 구분선 있는 표만. 출처를 카탈로그에 보여 LLM이 고르게 함 |
| LLM이 pivot·derive 명세를 틀림(값 컬럼 착오, 순서 오류) | Medium | Medium | 검증 + 1회 재시도(기존 구조), 프롬프트 예시, E2E로 실모델 확인 |
| pivot 뒤 열 이름을 실행 전 알 수 없어 검증 불가 | Medium | High | pivot 이후 op는 "펼친 열 전체"를 가리키는 방식이나 실행 시 검증으로 처리 — Design에서 결정 |
| DB 서버가 대량 조회 통로가 됨 | Medium | Low | 기간 필수, 행 상한 + truncated, 고정 SELECT, 읽기 전용 계정 |
| 3저장소(idt·agent_mcp·데모 데이터) 작업 범위가 커짐 | Medium | Medium | PR-A → B → C 순서. 각 PR이 단독으로 가치가 있게 나눔 |
| 위키 문서에 360행 표를 넣으면 wiki_read 응답이 커져 워커 LLM 입력 증가 | Low | Medium | 표 추출은 ToolMessage 원문에서 하므로 워커 답변 길이와 무관. 워커 입력 토큰은 E2E에서 측정 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `spec_policies.py` (ALLOWED_OPS·검증) | Domain policy | derive·pivot 추가, totals 검증 |
| `SheetPlanItem` | Domain schema | `totals` 선택 필드 추가 |
| `ops_executor.py` | Infra | derive·pivot 실행 |
| `ExcelSheetData` / `StyledExcelExporter` | Domain schema / Infra | 합계 행·열 수식 쓰기 |
| `preview_reader.py` + 수식 평가 정책 | Infra / Domain | 허용 수식 계산 |
| `ExcelGenerator` 계획 프롬프트·카탈로그 | Infra | 새 명세 설명, 출처 표시 |
| `_wrap_worker` | Application | ToolMessage 표 추출 → analysis_source |
| `SupervisorState.analysis_source` | Application state | 덮어쓰기 → 누적 reducer |
| agent_mcp 신규 서버 | 신규 저장소 모듈 | 원장 조회 도구 2개 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `analysis_source` | WRITE | `workflow_compiler.py:3036` 분석 노드 | Needs verification — 누적 reducer에서 같은 출처 교체 |
| `analysis_source` | READ | `workflow_compiler.py:2705` 엑셀 생성 노드 | Needs verification — 여러 원천 카탈로그 |
| `analysis_source` | READ | `run_agent_use_case.py:1669, 1810~1830` 대화 분석 스냅샷 | Needs verification — 표 원천도 스냅샷에 들어감(FR-12) |
| `_wrap_worker` | CALL | 모든 react 워커(위키·MCP·미분류) | Needs verification — 표가 없으면 출력 동일 |
| `ALLOWED_OPS`·`validate_ops` | READ | `generator.py` `_check_plan` | None — 추가만 |
| `StyledExcelExporter` | CALL | 엑셀 생성 노드 전용 | None — totals 없으면 동일 |
| `PandasExcelExporter` | CALL | REST `excel_export_router` | None — 변경 안 함 |
| `preview_reader` | CALL | 미리보기 API (`excel_preview`) — 업로드 엑셀·생성 엑셀 공용 | Needs verification — 수식 없는 파일은 동일, 사용자 업로드 수식 파일은 표시가 바뀔 수 있음 |
| 엑셀 업로드 파서(`excel_upload`, 분석 워크플로) | READ | 사용자가 우리 생성 파일을 다시 첨부할 때 | Needs verification — 수식 셀이 `None`으로 읽힘 → 재첨부 분석에서 합계 행 값 누락 가능(Design에서 처리 범위 결정) |

### 6.3 Verification

- [ ] 위 소비자 전부 테스트로 확인
- [ ] 권한·도구 접근 제어(tool_access) 변경 없음 — 새 MCP 도구는 기존 등록·권한 흐름을 따른다
- [ ] REST 엑셀 내보내기 응답 동일

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Selected |
|-------|-----------------|:--------:|
| Starter | 단순 구조 | ☐ |
| Dynamic | 기능 모듈 + BaaS | ☐ |
| **Enterprise** | 레이어 분리(Thin DDD), DI, MCP 마이크로서비스 | ☑ |

### 7.2 Key Architectural Decisions

| ID | Decision | Options | Selected | Rationale |
|----|----------|---------|----------|-----------|
| D-1 | 원천 범위 | 첨부만 / +위키 / +DB | **첨부 + 위키 + DB** | 사용자 결정. 세 경로가 같은 raw 원천 구조로 모인다 |
| D-2 | 계산 컬럼 쓰기 | 값 / 수식 | **값(pandas)** | 항목별 시트로 피벗된 뒤에는 원천 행이 시트에 없어 수식이 참조할 셀이 없다. 시트 간 참조 수식은 복잡도 대비 이득이 작다. 합계 행·열만 수식 |
| D-3 | 합계 셀 | 값 / 수식 / 수식+미리보기 계산 | **수식 + 미리보기 계산** | 사용자 결정. 파일에서 원천 수정 시 합계가 따라 바뀐다 |
| D-4 | 원천 형태 | 긴 표 / 넓은 표 / 둘 다 | **둘 다** | 사용자 결정. 긴 표는 pivot → derive |
| D-5 | 보고서 배치 | 항목별 시트×월 가로 / 다단 헤더 / 팀×월 행 | **항목별 시트 × 월 가로** | 사용자 결정. 헤더 1줄이라 미리보기·필터와 호환 |
| D-6 | 도구 결과 → 원천 | 공통 규약 / 도구별 배선 | **공통 표 결과 규약** | 사용자 결정. 일반화 우선 원칙 |
| D-7 | DB 도구 형태 | 고정 조회 MCP / SQL 템플릿 / LLM SQL | **고정 조회 MCP** | 사용자 결정. 기존 서버 보안 모델과 동일 |
| D-8 | 산출 단위 | 한 PR / 두 사이클 / 한 Plan·PR 3개 | **한 Plan·Design, PR 3개** | 사용자 결정 |
| D-9 | 검증 데이터 | 경로별 상이 / 3곳 동일 | **3곳 동일 + 기대값 JSON** | 사용자 결정. 경로 간 교차 대조 가능 |
| D-10 | 수식 평가 위치 | 리더 내부 / domain 정책 | **domain 순수 함수 + infra 리더가 호출** | 생성기 자체 검증과 미리보기가 같은 계산기를 공유 |

### 7.3 Layer Placement (Thin DDD)

```
idt/src/
  domain/excel_generator/spec_policies.py      ← derive·pivot·totals 검증 (수정)
  domain/excel_generator/schemas.py            ← SheetPlanItem.totals (수정)
  domain/excel_preview/formula_policy.py       ← 허용 수식 파싱·평가 (신규, 순수)
  domain/tabular_source/table_extract_policy.py← JSON·마크다운 표 추출 (신규, 순수)
  application/agent_builder/workflow_compiler.py ← _wrap_worker 표 추출 연결 (수정)
  application/agent_builder/supervisor_state.py  ← analysis_source reducer (수정)
  infrastructure/excel_generator/ops_executor.py ← derive·pivot 실행 (수정)
  infrastructure/excel_export/styled_excel_exporter.py ← totals 수식 (수정)
  infrastructure/excel/preview_reader.py       ← 수식 셀 계산 (수정)

agent_mcp/
  mcp-ledger-server/ (가칭, 신규)              ← mcp-server-scaffold 절차
```

파일 이름·위치는 Design에서 확정한다.

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종(루트·idt·idt_front) + `idt/docs/rules/`
- [x] `idt/docs/rules/tool-and-mcp.md` — 도구·MCP 추가 시 필수 확인
- [x] agent_mcp `CLAUDE.md` + mcp-server-scaffold 절차
- [x] TDD 필수, pytest는 `uv run python -m pytest`(또는 main venv)

### 8.2 Conventions to Verify

| Category | Current State | To Verify | Priority |
|----------|---------------|-----------|:--------:|
| op 명세 형식 | ops 배열 dict | derive expr 토큰 형식, pivot 키 이름 | High |
| 구조화 출력 | 계획은 JSON 텍스트 + 검증·재시도 | 유지 | High |
| 표준 표 JSON | 없음 | `{"columns","rows","total","truncated"}` 키 이름 고정, MCP 서버 공통 모듈에 둘지 | High |
| 로그 | structlog, 행 값 금지 | 표 추출·MCP 조회 로그 필드 | Medium |

### 8.3 Environment Variables Needed

| Variable | Purpose | Scope | To Be Created |
|----------|---------|-------|:-------------:|
| 원장 MCP 서버 DB 접속(호스트·계정·DB명) | 읽기 전용 원장 조회 | agent_mcp 서버 | ☐ |
| 원장 MCP 서버 포트 | 컨테이너 포트 (기존 서버 포트와 겹치지 않게) | agent_mcp | ☐ |
| (선택) 표 추출 상한 | 표당 행·표 수 | idt config | ☐ (Design에서 상수 vs 설정 결정) |

---

## 9. Next Steps

1. [ ] `/pdca design excel-report-pivot-sources` — 3안 비교, derive expr 형식·pivot 검증·누적 reducer·표 규약 키 확정
2. [ ] Design 미결 사항: FR-01 빈칸 처리, FR-03 pivot 이후 참조 검증, 재첨부 시 수식 셀 처리(§6.2 마지막 행), PII 미들웨어와 숫자 표의 상호작용
3. [ ] PR-A부터 구현 (`/pdca do excel-report-pivot-sources --scope module-…`)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — 사용자 결정 9건(D-1, D-3~D-9) 반영 | 배상규 |
| 0.2 | 2026-12-01 | Design 결정 반영: 재첨부 파서에도 수식 계산 적용(PR-A 범위 추가), derive 빈칸은 덧·뺄셈만 0, pivot 열 자연 정렬 | 배상규 |
