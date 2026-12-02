# excel-number-format Planning Document

> **Summary**: 엑셀 생성기의 컬럼 의미 타입에 소수 자릿수를 적을 수 있게 하고(`"number:1"`), 엑셀 미리보기가 셀 서식(천 단위·소수 자리·%·날짜)을 적용해 엑셀에서 보이는 모양대로 표시하게 한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **발견 경위**: 위키 원천 5시트 분석 엑셀 화면 시연(2026-12-01, 에이전트 `[시연] 위키 기반 영업실적 분석 보고서`)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | "달성률은 소수 첫째 자리"를 요청해도 파일에는 둘째 자리(`#,##0.00`)로 들어간다. 의미 타입에 자릿수를 적을 방법이 없기 때문이다. 채팅 미리보기는 셀 서식을 무시해 `107.7046783625731`, `14440`처럼 원값을 그대로 보인다. |
| **Solution** | 의미 타입 뒤에 자릿수를 붙이는 표기(`number:1`, `percent:2`, `currency:0`)를 허용하고 셀 서식에만 반영한다(값은 그대로). 미리보기 리더는 셀의 `number_format`을 읽어 자주 쓰는 서식(천 단위·소수 자리·%·날짜)을 해석해 표시 문자열을 만든다. |
| **Function/UX Effect** | 요청한 자릿수대로 엑셀이 보이고, 미리보기에서도 `14,440`, `107.7`, `10.5%`처럼 엑셀과 같은 모양으로 보인다. |
| **Core Value** | 보고서를 내려받기 전에 미리보기만으로 숫자를 읽을 수 있고, 사용자가 말한 표시 형식이 그대로 반영된다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 요청한 소수 자리가 반영되지 않고, 미리보기 숫자가 서식 없이 보여 보고서를 읽기 어렵다 |
| **WHO** | 엑셀 보고서를 받는 에이전트 사용자, 보고 에이전트를 만드는 P2 소유자 |
| **RISK** | ① `number:1` 같은 새 표기가 기존 타입 판정(합계 대상·값 변환)을 깨뜨림 ② 미리보기 문자열이 바뀌어 숫자를 다시 읽는 소비자(E2E 스크립트 등)가 깨짐 ③ 해석 못 하는 서식에서 잘못된 표시 |
| **SUCCESS** | 시연 재실행에서 달성률 셀 서식 `#,##0.0`·미리보기 `107.7`, 금액 미리보기 `14,440`. 기존 `number`·`percent` 표기 결과 무변화 |
| **SCOPE** | idt 백엔드만. 엑셀 생성기 의미 타입(검증·서식·합계·값 변환·계획 프롬프트) + 미리보기 리더 표시 문자열 |

---

## 1. Overview

### 1.1 Background (코드로 확인한 사실, master `6faa589`)

- 의미 타입은 `SEMANTIC_TYPES = {text, integer, number, currency, percent, date}`이고 서식은 `NUMBER_FORMATS`에 고정돼 있다. `number`는 `#,##0.00`, `percent`는 `0.0%`다 (`domain/excel_generator/spec_policies.py:21-32`).
- 의미 타입은 서식(`styled_excel_exporter._number_format`)뿐 아니라 값 변환(`coerce_cell`)과 합계 대상 판정(숫자 타입만 SUM)에도 쓰인다. 새 표기는 이 세 곳에서 기본 타입으로 읽혀야 한다.
- 계획 프롬프트는 의미 타입 6가지만 안내한다 (`infrastructure/excel_generator/generator.py:76-79`).
- 미리보기는 `ExcelPreviewReader`가 셀 원값을 `serialize_cell`로 문자열화한다. 셀 서식은 보지 않는다 (`infrastructure/excel/preview_reader.py`, `domain/excel_preview/policies.py`). 프론트는 받은 문자열을 그대로 표시한다.
- 미리보기는 에이전트 산출 파일과 사용자 첨부 파일이 같은 API(`/document-extractor/files/{id}/preview`)를 쓴다.

### 1.2 Related
- excel-generator-spec-ops(의미 타입 도입), excel-report-pivot-sources(합계 수식·미리보기 수식 계산), wiki-complex-excel-demo(발견)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 의미 타입 표기 확장: `<타입>:<자릿수>` (자릿수 0~6). 대상 타입은 `number`·`currency`·`percent`. 기존 표기는 그대로 유효
- [ ] FR-02 검증: 알 수 없는 타입·범위 밖 자릿수·자릿수를 못 쓰는 타입(`text`·`integer`·`date`)은 지금처럼 검증 오류로 재시도 유도
- [ ] FR-03 서식: 자릿수가 있으면 서식 문자열을 만든다(`number:1` → `#,##0.0`, `percent:2` → `0.00%`, `currency:0` → `#,##0`). 값은 반올림하지 않는다
- [ ] FR-04 기본 타입 해석: 값 변환(`coerce_cell`)·합계 대상 판정·서식 조회가 `number:1`을 `number`로 읽는다
- [ ] FR-05 계획 프롬프트: 자릿수 표기와 "사용자가 소수 자리를 말하면 자릿수를 붙여라"를 안내
- [ ] FR-06 미리보기 서식 적용: 셀 `number_format`이 천 단위(`#,##0`), 고정 소수(`0.0`·`#,##0.00`), 퍼센트(`0%`·`0.0%`), 날짜(`yyyy-mm-dd` 계열)면 그 모양의 문자열로 표시. 해석 못 하는 서식·`General`은 지금처럼 원값
- [ ] FR-07 미리보기 수식 셀: 계산값(FormulaGrid)에도 같은 서식 적용
- [ ] FR-08 서식 해석 규칙은 domain 순수 함수(엑셀 의존 없음)

### 2.2 Out of Scope
- 값 반올림(사용자 결정: 서식만)
- 통화 기호·음수 괄호·조건부 서식·사용자 정의 서식 전체 지원
- 프론트 변경(백엔드 문자열만 바뀜)
- 미리보기 숫자 오른쪽 정렬 같은 표시 스타일

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01·02 | 자릿수 표기·검증 | High |
| FR-03·04 | 서식 생성·기본 타입 해석 | High |
| FR-05 | 계획 프롬프트 안내 | High |
| FR-06·07 | 미리보기 서식 적용(일반·수식 셀) | High |
| FR-08 | 서식 해석 domain 순수 함수 | Medium |

### 3.2 Non-Functional

| 항목 | 기준 |
|------|------|
| 무회귀 | 기존 `number`·`percent`·`integer` 명세의 산출 파일 동일 |
| 호환 | 미리보기 숫자를 다시 읽는 스크립트(E2E `_num`은 쉼표 제거)가 그대로 동작 |
| 안전 | 서식 해석 실패 시 원값 표시(예외 없음) |

---

## 4. Success Criteria

- [ ] SC-1 단위: `number:1`·`percent:2`·`currency:0` 검증 통과, `integer:1`·`number:9`·`foo:1` 검증 오류
- [ ] SC-2 단위: `number:1` 컬럼 셀 서식 `#,##0.0`, 값은 원값 유지, 합계 SUM 대상 포함
- [ ] SC-3 단위: 미리보기 표시 — `14440`/`#,##0` → `14,440`, `107.7046…`/`#,##0.0` → `107.7`, `0.105`/`0.0%` → `10.5%`, 날짜 → `2026-07-05`, `General` → 원값, 모르는 서식 → 원값
- [ ] SC-4 단위: 수식 셀(합계 `=SUM`) 미리보기도 `#,##0` 적용
- [ ] SC-5 화면: 위키 시연 에이전트로 같은 요청 재실행 → 달성률 셀 서식 `#,##0.0`, 미리보기 `107.7`·금액 `14,440`, 기대값 불일치 0
- [ ] SC-6 idt 전체 회귀 신규 실패 0

---

## 5. Risks

| Risk | Mitigation |
|------|------------|
| 새 표기가 합계·값 변환을 깨뜨림 | 기본 타입 해석 함수 1곳으로 모으고, 세 사용처 모두 거치게 한 뒤 테스트 |
| 미리보기 문자열 변경으로 소비자 깨짐 | 소비자 조사(E2E 스크립트는 쉼표 제거), 프론트는 문자열 그대로 표시 |
| 첨부 파일의 특이 서식 오표시 | 지원 서식만 해석, 나머지는 원값 |
| LLM이 자릿수 표기를 안 씀 | 프롬프트 예시 + 시연 재실행으로 확인 |

---

## 6. Impact Analysis

| Resource | Consumers | Impact |
|----------|-----------|--------|
| `SEMANTIC_TYPES`·`NUMBER_FORMATS`·`resolve_column_type` | 생성기 검증, styled exporter(서식·값 변환·합계) | 표기 확장, 기본 타입 해석 추가 |
| 미리보기 응답 `rows` 문자열 | 프론트 ExcelPreviewGrid, E2E 스크립트 | 숫자가 서식 문자열로 바뀜 |
| 계획 프롬프트 | 엑셀 생성 LLM | 안내 1줄 추가 |

---

## 7. Next Steps

1. `/pdca design excel-number-format` — 표기 파서 위치, 서식 해석 규칙 표, 미리보기 리더가 서식을 읽는 방법(read_only 셀 `number_format`)
2. 구현 → 회귀 → 화면 재시연

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-01 | 초안 — 사용자 결정: 표기 `타입:자릿수`, 서식만(값 유지), 미리보기는 모든 xlsx, 검증은 단위+화면 재시연 |
