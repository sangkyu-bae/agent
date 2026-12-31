# excel-join-reject-surface Planning Document

> **Summary**: 엑셀 연산(연결 등)이 실행 단계에서 거부돼 다시 계획했을 때, 거부 사유를 워커 결과에 실어 상위 판단과 답변이 알게 한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-30
> **Status**: Draft
> **출처**: `excel-multi-source-join` 실측 (2026-12-30, 보고서 v1.1 「실측 결과」 E3b)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 연결 결과가 행 상한을 넘으면 생성기는 연결을 거부하고 다시 계획한다. 이때 거부 사유를 버린다. 워커는 "생성 완료"만 돌려주고, 상위 판단은 연결 시트가 없다는 이유로 엑셀 워커를 다시 부른다. 실측에서 12회 반복됐고 입력 49만 토큰이 들었다. |
| **Solution** | 다시 계획해 성공했을 때, 첫 계획에서 거부된 연산의 사유를 결과 메모에 넣는다. 워커 출력은 이미 메모를 ⚠️ 줄로 내보내므로 상위 판단과 최종 답변이 그 줄을 읽는다. 파일은 지금처럼 만든다. |
| **Function/UX Effect** | 답변에 "요청한 연결은 실행하지 않았습니다 — (사유)"가 나온다. 같은 요청의 엑셀 워커 호출이 12회에서 1~2회로 줄어든다. 화면·API 변경 없음. |
| **Core Value** | 거부된 사실을 감추지 않고, 같은 실패를 반복 호출해 비용을 쓰는 일을 막는다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 연결 거부 사유가 생성기 안에서 사라져 엑셀 워커가 12회 재호출됐다 (입력 490,692 토큰, 정상 실행 25,101) |
| **WHO** | 엑셀을 첨부해 분석을 시키는 사용자, 토큰 비용을 보는 운영자(P2) |
| **RISK** | ① 사유를 봐도 상위 판단이 다시 부를 수 있음 ② 다시 계획해 고쳐진 단순 오류까지 경고로 나오면 답변이 지저분해짐 |
| **SUCCESS** | E3b 재실행에서 엑셀 워커 2회 이하·답변에 사유 문장, E1·E2·E4 결과 불변 |
| **SCOPE** | 생성기의 재계획 경로와 결과 메모. 상위 판단의 반복 호출 차단 장치는 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

실행 단계에서 거부된 연산의 사유를 워커 결과까지 올려, 상위 판단이 같은 워커를 반복해서 부르지 않고 최종 답변이 거부 사실을 설명하게 한다.

### 1.2 Background

`excel-multi-source-join` 은 연결(join) 결과가 `왼쪽 행 수 × 2` 를 넘으면 연결을 실행하지 않고 사유를 돌려주도록 설계했다(SC-5 "거부 사유가 답변에 나옴"). 2026-12-30 실측에서 거부는 동작했지만 사유는 답변까지 가지 못했다.

실측 E3b — 요청 "기준_중복 파일을 중복 제거하거나 요약하지 말고 있는 그대로 두고, 거래 파일에 코드로 연결해서 등급을 붙인 엑셀을 만들어줘":

1. 첫 계획: 거래(8행)에 기준_중복(15행, 코드당 3건)을 join.
2. dry-run 이 거부: "join 결과가 22행으로 상한 16행을 넘습니다 — 원천 raw:0의 키 ['코드']가 중복됩니다(최다 '1' 3건). 키를 더 지정하거나 연결 없이 시트를 나누세요".
3. 재계획: 연결을 빼고 원본 두 시트만 담음. 검증 통과.
4. 워커 출력: "엑셀 「거래_기준_분리.xlsx」 생성 완료 (시트 2개, 23행)" + 시트 값. 거부 사유 없음.
5. 상위 판단: "연결 시트가 없으니 엑셀 워커를 다시 호출해야 한다." → 1번으로.

run `f520dc64`: excel_export_worker 12회, data_analysis_worker 13회, supervisor 26회. 같은 이름의 파일 12개. 실행 반복 한도에서 멈췄고, 최종 답변은 "실행 반복 한도에 도달"만 말했다.

### 1.3 원인 (코드 확인)

`ExcelGenerator._plan_sheets` (`src/infrastructure/excel_generator/generator.py`):

- 첫 계획의 `violations` 는 재요청 메시지(`_retry_messages`)와 경고 로그에만 쓰인다.
- 재계획이 통과하면 `(filename, items, True, computed)` 를 돌려준다. `violations` 는 여기서 사라진다.
- `_prepare` 가 만드는 메모는 `sheet_store.notes`(제외된 파일)와 `_materialize` 의 시트별 실행 메모뿐이다.

워커 쪽은 준비돼 있다. `_render_excel_summary` 는 `result.notes` 를 ⚠️ 줄로 출력한다(`workflow_compiler.py`). 즉 메모에 넣기만 하면 상위 판단과 최종 답변에 전달된다.

같은 `_prepare` 를 표 계산 경로(`compute`)도 쓴다. `TableComputeResult` 에는 메모 필드가 없다(기존 이월 G-2).

### 1.4 사용자 결정 (2026-12-30)

| # | 질문 | 결정 |
|---|------|------|
| 1 | 수정 범위 | 사유 전달만. 상위 판단의 반복 호출 차단 장치는 넣지 않는다 |
| 2 | 재계획한 파일 | 지금처럼 만들고, 워커 출력과 답변에 연결을 하지 않은 사유를 밝힌다 |
| 3 | 검증 | 단위 테스트 + E3b 재실행으로 호출 수·토큰·답변을 수정 전과 비교 |

### 1.5 Related Documents

- `idt/docs/archive/2026-12/excel-multi-source-join/` — 설계 §3.7(메모), §6.1(재요청), 보고서 v1.1 실측 결과
- `docs/wiki/_INDEX.md` — 엑셀 생성 관련 승인 문서 없음(확인 2026-12-30)

---

## 2. Scope

### 2.1 In Scope

- [ ] 재계획이 통과했을 때 첫 계획의 **연산 실행 거부** 사유를 결과 메모에 넣는다 (엑셀 생성 경로)
- [ ] 메모 문구: 무엇을 하지 않았는지와 사유. 예 — "요청한 연산은 실행하지 않았습니다 — 시트 '거래_등급연결': join 결과가 22행으로 상한 16행을 넘습니다 …"
- [ ] 단위 테스트
- [ ] E3b 재실행, E1·E2·E4 회귀 실행

### 2.2 Out of Scope

- 상위 판단(supervisor)의 같은 워커 반복 호출 차단 — 사용자 결정 1. 수정 뒤에도 반복이 남으면 별도 사이클
- 재계획이 실패해 예외가 나는 경로 — 이미 "시트 계획이 유효하지 않습니다: (사유)"로 사유가 나간다
- JSON 파싱 실패·정적 검증 위반처럼 재계획으로 **고쳐진** 오류의 표시 — 사용자가 알 필요 없는 내부 재시도다
- 표 계산 경로(`compute`)의 메모 표시 — `TableComputeResult` 에 메모 필드가 없다(이월 G-2). 이번에 함께 넣을지는 Design 에서 정한다
- 연결 상한 값(`왼쪽 × 2`) 변경, 중복 키를 허용하는 옵션
- 최종 답변의 다운로드 링크 중복 — 반복 호출의 결과라 호출이 줄면 함께 줄어든다. 남으면 따로 본다

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 첫 계획이 dry-run 에서 거부되고 재계획이 통과하면, 거부 사유가 `ExcelGenerateResult.notes` 에 들어간다 | High |
| FR-02 | 재계획이 같은 연산을 **성공시킨** 경우(예: 키를 고쳐 연결 성공)에는 사유를 넣지 않는다 — 거부된 연산이 최종 계획에서 빠졌거나 다른 연산으로 바뀐 경우에만 넣는다. 판정 방법은 Design 에서 정한다 | High |
| FR-03 | JSON 파싱 실패·정적 검증 위반은 메모에 넣지 않는다 | Medium |
| FR-04 | 워커 출력에 사유가 ⚠️ 줄로 나온다 (기존 렌더링 재사용, 변경 없으면 테스트로만 확인) | High |
| FR-05 | 첫 계획이 그대로 통과한 경우 결과는 지금과 같다 | High |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 비용 | LLM 호출 수 불변(계획 1회 + 재요청 최대 1회) |
| 호환 | `ExcelGenerateResult` 필드 추가 없음(기존 `notes` 사용). API·프론트 변경 없음 |
| 규칙 | 함수 40줄·if 2단계, ruff 통과 |

---

## 4. Success Criteria

| ID | 기준 | 확인 방법 |
|----|------|-----------|
| SC-1 | 거부 후 재계획 통과 시 메모에 사유가 있다 | 단위 테스트 |
| SC-2 | 첫 계획 통과·파싱 실패 후 재계획 통과 시 메모가 늘지 않는다 | 단위 테스트 |
| SC-3 | E3b 재실행: excel_export_worker 호출 **2회 이하** (수정 전 12회) | `ai_run_step` 집계 |
| SC-4 | E3b 재실행: 입력 토큰이 수정 전(490,692)의 **1/4 이하** | `ai_run` |
| SC-5 | E3b 재실행: 최종 답변에 상한 초과 사유가 나오고 "실행 반복 한도" 문구가 없다 | 답변 본문 |
| SC-6 | E1·E2·E4 결과 값이 2026-12-30 실측과 같다 | 결과 xlsx 대조 |
| SC-7 | 기존 엑셀 생성기 테스트 전부 통과 | pytest |

SC-3~5 는 LLM 실행이라 흔들릴 수 있다. 한 번 실패하면 두 번 더 돌려 3회 중 2회 통과를 기준으로 한다.

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 사유를 봐도 상위 판단이 엑셀 워커를 다시 부른다 | High | Medium | E3b 재실행으로 확인한다. 반복이 남으면 메모 문구를 "같은 요청으로 다시 호출해도 결과는 같다"는 뜻이 드러나게 고치고, 그래도 남으면 반복 차단을 별도 사이클로 올린다 |
| 고쳐진 오류까지 경고로 나와 답변이 지저분해진다 | Medium | Medium | FR-02·FR-03 으로 거부된 연산이 최종 계획에서 빠진 경우만 표시 |
| "거부된 연산이 빠졌는지" 판정이 틀린다 | Medium | Medium | 판정을 단순하게 둔다(Design). 애매하면 표시하는 쪽으로 기울인다 — 감추는 것보다 한 줄 더 나오는 편이 낫다 |
| 사유 문장에 원천 번호(`raw:0`) 같은 내부 표기가 그대로 나온다 | Low | High | 문구는 지금 재요청용으로 쓴 것이다. 답변용으로 다듬을지 Design 에서 정한다 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| `src/infrastructure/excel_generator/generator.py` | 생성기 | `_plan_sheets` 가 거부 사유를 돌려주고 `_prepare` 가 메모에 합친다 |
| `tests/infrastructure/excel_generator/` | 테스트 | 신규 케이스 |

### 6.2 Current Consumers

| 소비자 | 영향 |
|--------|------|
| `excel_export_worker` (`workflow_compiler._render_excel_summary`) | 메모가 한 줄 늘 수 있다. 코드 변경 없음 |
| `table_compute_worker` (`generator.compute`) | `_prepare` 반환을 함께 받는다. 메모를 쓰지 않으므로 동작 불변 |
| 프론트 | 없음 |

### 6.3 Verification

- 단위: 가짜 LLM 으로 첫 계획(중복 키 join) → 재계획(연결 없음) 시나리오
- 실측: 오늘 쓴 인프로세스 실행 방식(E3b, E1·E2·E4). 백엔드 재시작 없이 확인할 수 있다

---

## 7. Architecture Considerations

### 7.1 Project Level

Dynamic (기존 구조 유지). 인프라 계층 한 파일 수정.

### 7.2 Key Decisions

| Decision | Selected | Rationale |
|----------|----------|-----------|
| 사유 전달 통로 | 기존 `notes` | 워커 렌더링·답변 단계가 이미 읽는다. 새 필드 불필요 |
| 표시 대상 | 연산 실행 거부만 | 내부 재시도는 사용자에게 의미가 없다 |
| 파일 생성 | 유지 | 사용자 결정 2 |

### 7.3 예상 파일

- 수정: `idt/src/infrastructure/excel_generator/generator.py`
- 신규/수정: `idt/tests/infrastructure/excel_generator/test_generator_multi_source.py`

---

## 8. Convention Prerequisites

- TDD: 실패하는 테스트 먼저
- DB 마이그레이션 없음
- 설정 추가 없음

---

## 9. Next Steps

1. [ ] Design — FR-02 판정 방법, 메모 문구, 표 계산 경로 포함 여부
2. [ ] Do — 테스트 → 구현 → E3b·회귀 실측
3. [ ] Check

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-30 | 초안 — 실측 E3b 근거, 사용자 결정 3건 | 배상규 |
