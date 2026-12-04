# table-compute-worker Planning Document

> **Summary**: 엑셀 생성 도구를 가진 에이전트에 '표 계산' 워커를 자동으로 붙여, 이전 표·수집한 표의 값을 묻는 질문은 파일 없이 코드가 계산한 값으로 답한다. 계산은 엑셀 생성기의 계획·연산(ops)을 재사용하고 저장·링크만 뺀다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **발견 경위**: followup-reinjection-trim 이월 — 값 질문을 엑셀로 계산하면 요청하지 않은 파일이 생김(archive 2026-12 _INDEX)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | "강남 지점 예금 상반기 합계는?"처럼 표의 값을 물으면, 정확히 계산하는 유일한 경로가 엑셀 생성 워커라 사용자가 요청하지 않은 xlsx 파일과 다운로드 링크가 생긴다(run `3311c2c6`). 분석 워커는 LLM 이 문맥을 읽고 답해 숫자를 코드가 계산하지 않는다. |
| **Solution** | 엑셀 생성 도구가 있는 에이전트에 '표 계산' 워커를 자동으로 추가한다. 같은 원천 카탈로그·계획(LLM)·연산(ops)·합계를 코드로 계산하되 파일 저장·링크 없이 결과 표(시트당 최대 50행·10열)를 워커 출력으로 돌려준다. |
| **Function/UX Effect** | 값 질문에는 숫자만 답하고 파일은 생기지 않는다. 파일을 요청하면 지금처럼 엑셀 생성 워커가 xlsx 를 만든다. |
| **Core Value** | 숫자는 계속 코드가 원천 표로 계산하고(할루시네이션 방지), 사용자는 원하지 않는 산출물을 받지 않는다. 빌더·프론트 설정 변경 없이 기존 에이전트에 바로 적용된다. |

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

### 1.1 Background (코드로 확인한 사실, master `b21b6fa`)

- 엑셀 생성 워커(`tool_id == "excel_export"`, `workflow_compiler.py:990`)는 `ExcelGenerator.generate` 로 카탈로그(`_build_catalog`) → LLM 계획(`_plan_sheets`) → 연산(`_materialize`, ops·합계) → xlsx 저장 → 링크를 반환한다.
- followup-reinjection-trim Act-1 로 작은 결과 시트(≤20행) 값이 워커 출력에 붙지만, 파일은 여전히 만들어진다.
- 분석 워커(`category == "analysis"`)는 첨부 엑셀이 없으면 대화 문맥을 LLM 이 분석한다(`_analyze_context`) — 숫자를 코드가 계산하지 않음.
- supervisor 가 부를 수 있는 워커 목록은 `workflow.workers` 에서 권한으로 뺀 것을 제외해 만든다(`run_agent_use_case.py:1166-1171`).

### 1.2 Related
- 선행: excel-generator-node·spec-ops·pivot-sources(계획·ops·합계), analysis-source-carryover(구조 원천 복원), followup-reinjection-trim(작은 결과 시트 값)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 엑셀 생성 도구(`excel_export`)를 가진 에이전트에 '표 계산' 워커를 자동으로 추가(저장된 에이전트 정의는 바꾸지 않음)
- [ ] FR-02 표 계산 워커는 엑셀 생성기와 같은 원천 카탈로그·계획·ops·합계 계산을 쓰고, xlsx 저장·다운로드 링크를 만들지 않음
- [ ] FR-03 결과는 시트당 최대 50행·10열을 표 글자로 워커 출력에 넣음. 넘으면 앞 50행 + "전체 N행 — 파일이 필요하면 엑셀 생성 워커" 안내
- [ ] FR-04 supervisor 워커 설명·안내: 값·합계·순위 질문은 표 계산, 파일(엑셀) 요청은 엑셀 생성
- [ ] FR-05 도구 권한으로 엑셀 생성이 제외된 실행에서는 표 계산도 제외
- [ ] FR-06 원천이 없으면 "계산할 표 없음" 안내(그래프 비중단)
- [ ] FR-07 결과 상한(행·열)은 설정값

### 2.2 Out of Scope
- 빌더 도구 목록·프론트 변경
- 분석 워커(analysis) 동작 변경
- 엑셀 생성 워커의 작은 시트 값 반환 제거(유지)

---

## 3. Requirements

| ID | 요구 | Priority |
|----|------|:--------:|
| FR-01·02 | 자동 추가·파일 없는 계산 | High |
| FR-03 | 결과 상한·안내 | High |
| FR-04 | supervisor 선택 기준 | High |
| FR-05 | 권한 연동 | High |
| FR-06·07 | 원천 없음·설정 | Medium |

### 3.1 Non-Functional
- 엑셀 생성기 코드 재사용(중복 금지), LLM 호출은 계획 1회(엑셀과 동일), 함수 40줄, ruff 신규 위반 0

---

## 4. Success Criteria

- [ ] SC-1 단위: 엑셀 도구가 있으면 표 계산 워커가 추가되고, 없으면 추가되지 않음
- [ ] SC-2 단위: 표 계산은 파일 저장을 호출하지 않고, 합계(수식 대신 계산값) 포함 결과 표를 반환
- [ ] SC-3 단위: 50행 초과 시 절단·안내, 원천 없음 안내
- [ ] SC-4 단위: 권한으로 엑셀 제외 시 표 계산도 제외
- [ ] SC-5 화면: 위키 시연 에이전트 새 대화 — 첫 엑셀 요청(파일 1개) → 값 질문 2개("강남 예금 상반기 합계" 7,367 / "대출 실적 1위 지점" 분당 7,399) 정답·새 파일 0개
- [ ] SC-6 idt 전체 회귀 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | 대응 |
|------|------|
| 파일 요청에 표 계산 선택 | 워커 설명에 "파일 만들지 않음" 명시, SC-5 에서 엑셀 요청도 확인 |
| 값 질문에 엑셀 선택 | 설명·안내에 "값 질문은 표 계산" 명시, SC-5 |
| 권한 우회 | 엑셀 제외 목록에 따라 함께 제외(FR-05·SC-4) |
| 큰 결과로 문맥 증가 | 50행·10열 상한(FR-03) |
| 코드 중복 | 생성기에서 '계산까지' 를 분리해 두 경로가 공유(Design) |

## 6. Impact Analysis

| 영역 | 변경 |
|------|------|
| `infrastructure/excel_generator/generator.py` | 계산 단계 분리(`compute`), 저장 경로는 그대로 |
| `application/agent_builder/workflow_compiler.py` | 표 계산 노드·워커 자동 추가 |
| `application/agent_builder/run_agent_use_case.py` 또는 권한 필터 | 엑셀 제외 시 함께 제외 |
| `domain/excel_generator` | 결과 표 렌더·상한 정책 |
| `config.py` | 행·열 상한 |

## 7. Architecture Considerations
- 생성기 '계산' 단계 공유 + 새 노드. 상세안은 Design.

## 8. Convention Prerequisites
- TDD, 함수 40줄, domain 순수, 내부 LLM 호출 태그 규약(계획 호출은 기존 태그 그대로).

## 9. Next Steps
- `/pdca design table-compute-worker`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 엑셀 도구 있으면 표 계산 워커 자동 추가, 50행·10열, 단위+화면 | 배상규 |
