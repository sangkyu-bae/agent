# excel-number-format Completion Report

> **Summary**: 엑셀 보고서에서 사용자가 말한 소수 자리가 반영되고, 채팅 미리보기가 엑셀과 같은 모양(천 단위·소수·%·날짜)으로 숫자를 보인다. 숫자 값과 기존 서식은 그대로다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-02
> **PR**: #194 (머지 `3b5836b`), #197 (Act-1)
> **Match Rate**: 98.8% → Act-1 후 100% (SC 6/6)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| 발견 | 위키 원천 5시트 분석 엑셀 화면 시연(2026-12-01) |
| 기간 | 2026-12-01 ~ 12-02 (Plan → Design → Do 3모듈 → Check → Act-1) |
| 범위 | idt 백엔드만. 컬럼 의미 타입 자릿수 표기 + 미리보기 셀 서식 적용 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 98.8% → 100% |
| 성공 기준 | 6/6 |
| 신규 파일 | 1 (domain `number_format_policy.py`) + 테스트 2 |
| 회귀 | idt 전체 신규 실패 0 |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | "달성률은 소수 첫째 자리"를 요청해도 파일은 둘째 자리(`#,##0.00`)였다. 채팅 미리보기는 셀 서식을 무시해 `107.7046783625731`, `14440`처럼 원값을 그대로 보였다. |
| **Solution** | 컬럼 타입 뒤에 자릿수를 붙이는 표기(`number:1`, `currency:2`, `percent:0`)를 만들고, 해석을 domain 함수 한 곳으로 모아 검증·합계·서식·값 변환이 같은 결과를 내게 했다. 미리보기는 셀 `number_format`을 읽어 엑셀과 같은 문자열을 만든다. |
| **Function/UX Effect** | 같은 요청을 다시 보냈을 때 달성률 셀 서식이 `#,##0.0`이 되었고, 미리보기에 `107.7`, `14,440`, `126,032`로 보였다. 5시트 숫자 불일치 0. |
| **Core Value** | 파일을 받기 전에 미리보기만으로 숫자를 읽을 수 있고, 사용자가 말한 표시 형식이 그대로 반영된다. 값은 반올림하지 않아 합계 오차가 없다. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 근거 |
|----|------|:--:|------|
| SC-1 | 자릿수 표기 검증(정상·오류) | ✅ | `test_column_type_decimals.py` T-1~T-3, Act-1 `number:²` |
| SC-2 | `number:1` 서식 `#,##0.0`·값 원값·합계 대상 | ✅ | T-5·T-6 |
| SC-3 | 미리보기 표시 규칙 | ✅ | T-8·T-9 |
| SC-4 | 수식 셀 미리보기 서식 | ✅ | T-10 |
| SC-5 | 화면 재시연 | ✅ | 2026-12-01 12:10 UTC, 불일치 0, `107.7`·`14,440`·`126,032` |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 기존 실패·환경 의존·묶음 실행 오류만 |

**Success Rate: 6/6**

## 1.5 Decision Record Summary

| 결정 | 단계 | 따랐나 | 결과 |
|------|------|:--:|------|
| 표기 `타입:자릿수`(number·currency·percent, 0~6) | Plan | ✅ | 기존 문자열 스키마 그대로 수용 |
| 서식만, 값 반올림 없음 | Plan | ✅ | 합계 `=SUM`이 원값으로 계산 |
| 미리보기는 모든 xlsx | Plan | ✅ | 단일 리더 경로, 소비자 호환(E2E 쉼표 제거) |
| C안: 해석 domain 한 곳 + domain 표시 규칙 | Design | ✅ | 타입 사용처 5곳 누락 없음 |
| 검증: 단위 + 화면 재시연 | Plan | ✅ | 실 LLM 1회 |

---

## 2. Related Documents

| 문서 | 경로 |
|------|------|
| Plan | `docs/01-plan/features/excel-number-format.plan.md` |
| Design | `docs/02-design/features/excel-number-format.design.md` (v0.2) |
| Analysis | `docs/03-analysis/excel-number-format.analysis.md` |
| 발견 기록 | 위키 원천 5시트 시연(에이전트 `[시연] 위키 기반 영업실적 분석 보고서`) |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 위치 |
|----|------|------|
| FR-01·02 | 자릿수 표기·검증 | `domain/excel_generator/spec_policies.py` `parse_column_type`, `validate_column_types` |
| FR-03 | 서식 생성(값 유지) | `number_format_for` |
| FR-04 | 기본 타입 해석(값 변환·합계) | `base_column_type`, `resolve_total_columns`, exporter `_coerce_rows` |
| FR-05 | 계획 프롬프트 안내 | `infrastructure/excel_generator/generator.py` `_PLAN_GUIDELINES` |
| FR-06·07 | 미리보기 서식(일반·수식 셀) | `infrastructure/excel/preview_reader.py` |
| FR-08 | 표시 규칙 domain 순수 함수 | `domain/excel_preview/number_format_policy.py` |

### 3.3 Deliverables

- 코드: 신규 1, 수정 4 (+ Act-1 수정 2)
- 테스트: 신규 2파일, 기존 3파일 보강, 기존 기대값 2건 갱신(미리보기 `1234` → `1,234`)

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 | 시점 |
|------|------|------|
| G-8 | `test_plain_types_unchanged_from_table`이 자기 비교(실효 보장은 T-4·T-7) | 해당 테스트 수정 시 |
| 범위 밖 결함 | 같은 대화의 후속 요청에서 원천 표가 턴 간 전달되지 않아 엑셀 생성이 한 번 실패 후 재열람(입력 85.3k vs 34.6k) | 별도 사이클 후보 |
| 배포 | idt만 변경, 마이그레이션 없음 | 다음 배포 |

## 5. Quality Metrics

| 축 | 점수 |
|---|:-:|
| Structural | 100% |
| Functional | 100% (Act-1 후) |
| Contract | 100% |
| Runtime | 100% |
| **Overall** | **100%** |

Act-1에서 해결: G-1(큰 수 미리보기 예외 → 원값), G-2(비ASCII 자릿수), G-3·G-4·G-7(테스트 보강), G-5·G-6·G-9(설계 반영).

## 6. Lessons Learned

### 6.1 Keep

- 사용처를 먼저 전부 찾았다(검증·합계·서식 2곳·값 변환). 해석을 한 함수로 모아 `number:1`이 합계에서 빠지는 위험을 막았다.
- 화면 시연에서 찾은 결함을 같은 에이전트·같은 요청으로 재현해 전후를 비교했다.

### 6.2 Problem

- `Decimal.quantize`의 정밀도 한계(28자리)를 설계에서 다루지 않아 Check에서 발견했다.
- 재시연을 새 대화가 아닌 기존 대화에서 보내 다른 결함(턴 간 원천 표)이 섞였다.

### 6.3 Try

- 숫자 서식 처리는 극단값(아주 큰 수·NaN·음수 0)을 설계 표에 같이 적는다.
- 화면 시연은 항상 "새 대화"에서 시작한다.

## 7. Process Improvement

- 메인 체크아웃 전체 회귀는 `.env` 때문에 DB 통합·ES 테스트가 켜지고, 특정 파일에서 멈출 수 있다. 1시간 제한에 걸리면 남은 파일만 나눠 돌린다.
- Git Bash에서 `/api/...`로 시작하는 인자는 Windows 경로로 바뀐다.

## 8. Next Steps

1. #197 머지 → `/pdca archive excel-number-format`
2. 후속 후보: 턴 간 원천 표 전달(같은 대화 후속 요청)

## 9. Changelog

### 2026-12-02

- **Added**: 컬럼 의미 타입 자릿수 표기 `number:N`·`currency:N`·`percent:N`(0~6)
- **Changed**: xlsx 미리보기가 셀 서식(천 단위·소수·%·날짜)을 적용해 표시
- **Fixed**: 아주 큰 수에 소수 서식이 붙은 셀 때문에 미리보기 전체가 실패하던 경우

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-12-02 | 완료 보고 |
