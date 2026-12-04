# followup-reinjection-trim Completion Report

> **Summary**: 같은 대화 후속 턴에서 이전 턴 원천 표의 글자 사본이 모든 LLM 호출에 반복되던 것을, 사본이 이미 잘리던 큰 원천에 한해 짧은 미리보기로 바꿨다. 이 과정에서 드러난 값 질문 후퇴는 엑셀 작은 결과 시트 값 반환(Act-1)과 작은 원천 사본 유지(Act-2)로 막았다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Completed
> **PR**: #216 (module-1·2), #218 (Act-1), #220 (Act-2)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | followup-reinjection-trim |
| 발견 경위 | analysis-source-carryover 이월 — 후속 턴 입력이 첫 턴보다 큼 |
| 기간 | 2026-12-03 ~ 2026-12-04 |
| 변경 규모 | 수정 9파일(재주입·미리보기·엑셀 생성기·워커 요약·설정·주입), 테스트 4파일 23건. API·DB·프론트 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 88.25% → Act-1·Act-2 → **96.5%** |
| Success Criteria | **6/7 충족, 1 부분**(SC-5) |
| 반복 | Act 2회 |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | 후속 턴 LLM 호출 하나하나에 이전 턴 원천 표 전체 글자 사본(144행 CSV 3,405자)이 반복돼, 첫 supervisor 호출이 3.4k→7.6k 로 커졌다. |
| **Solution** | 구조로 복원된 원천 중 글자 사본이 이미 잘리던 큰 원천(>200행 또는 ≥6,000자)은 머리글·열·앞 5행 미리보기로 바꾼다. 엑셀 생성기는 작은 결과 시트(≤20행·≤10열)의 계산된 값(합계 수식 포함)을 답변 단계로 넘긴다. |
| **Function/UX Effect** | 축소만 적용했던 단계에서 후속 엑셀 재생성 입력이 42.7k→27.4k(−36%)로 줄었지만 값 질문이 실패했다. 최종 구성에서 값 질문 "강남 예금 상반기 합계"는 **7,367백만원**으로 정답이다. 시연 표처럼 작은 원천은 수정 전과 같은 입력을 쓴다. |
| **Core Value** | 큰 표의 후속 턴 비용을 줄이면서, 이전 표의 값을 묻는 질문은 코드가 계산한 숫자로 답한다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 복원 origin 의 raw_source 재주입 축소 | ✅ | `_reinjection_item_body`, 단위 테스트(250행 원천) |
| SC-2 | 구조 없음·비 raw 항목 무변경 | ✅ | 단위 테스트 |
| SC-3 | 다음 턴 스냅샷 전체 저장 | ✅ | 단위 테스트 |
| SC-4 | 인벤토리 안내 | ✅ | 단위 테스트 |
| SC-5 | 엑셀 재생성 토큰 감소·불일치 0 | ⚠️ 부분 | 축소 적용 시 42.7k→27.4k·불일치 0 확인. Act-2 후 작은 원천(시연 표)은 축소 대상에서 빠져 시연에선 절감 없음 |
| SC-6 | 값 질문 정답 | ✅ | run `3311c2c6` "7,367백만원" |
| SC-7 | 전체 회귀 신규 실패 0 | ✅ | 15,630 통과 / 58 실패 = 기존 55 + 실행 중 다른 PR pull 영향 3(단독 통과) |

**Success Rate: 6/7 + 부분 1.**

## 1.5 Decision Record Summary

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 구조 복원된 origin 만 미리보기(머리글+열+앞 5행) | Plan | ✅ → Act-2 로 범위 축소 | 큰 원천에만 적용 |
| 값 질문은 원천 재열람·계산 워커로 | Plan | ❌ 가정 실패 | 재열람은 큰 표 요약으로 5행만, 계산 워커 없음 → Act-1·Act-2 로 보완 |
| C안(domain 미리보기 + 재주입 배선) | Design §2 | ✅ | |
| Act-1 A안: 엑셀 작은 결과 시트 값 반환 | Check | ✅ | 값 질문을 엑셀로 계산하면 숫자가 답변에 남음 |
| Act-2: 사본이 잘리지 않는 작은 원천은 유지 | Act-1 재실측 | ✅ | 계산 도구 없는 에이전트의 값 질문 보존 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | `docs/01-plan/features/followup-reinjection-trim.plan.md` |
| Design | `docs/02-design/features/followup-reinjection-trim.design.md` (v0.3, §3.5·§3.6) |
| Check | `docs/03-analysis/followup-reinjection-trim.analysis.md` (v0.4) |
| Report | 이 문서 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01·02 | 복원 origin 의 raw_source 미리보기 | ✅ (Act-2: 큰 원천만) |
| FR-03·04 | 구조 없음·비 raw 무변경 | ✅ |
| FR-05 | 저장 무변경 | ✅ |
| FR-06 | 값 질문 안내 | ✅ (단독으로는 효과 없어 Act-1·2 로 보완) |
| FR-07 | 미리보기 행 수 설정 | ✅ |
| (Act-1) | 엑셀 작은 결과 시트 값 반환 | ✅ |
| (Act-2) | 작은 원천 사본 유지 | ✅ |

### 3.2 Non-Functional

| 항목 | 결과 |
|------|------|
| LLM 호출 추가 | 0 |
| domain 순수 | 유지 |
| ruff 신규 위반 | 0 |
| content 직접 접근 계약 | 준수(`message_text`) |

### 3.3 Deliverables

| 구분 | 위치 |
|------|------|
| domain | `analysis_snapshot_policy.py` (`render_raw_source(max_rows)`·`render_carried_preview`·`carried_preview_needed`), `excel_generator/schemas.py`(`SmallSheet`)·`policies.py`(상한) |
| application | `run_agent_use_case.py`(재주입), `supervisor_nodes.py`(안내), `workflow_compiler.py`(`[결과 시트 값]`) |
| infrastructure | `excel_generator/generator.py`(`preview_reader`·`_small_sheets`) |
| config/API | `analysis_snapshot_carried_preview_rows`, 생성기에 `ExcelPreviewReader` 주입 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 | 다음 |
|------|------|------|
| 큰 원천 실측 | 200행 초과 원천으로 후속 턴 축소·값 질문 실측 안 함(시연 위키 상한 8,000자로 144행이 한계) | DB·첨부 원천 시연 때 |
| 값 질문의 부수 파일 | 값 질문을 엑셀로 계산하면 사용자가 요청하지 않은 파일이 생김 | 계산 전용 워커 또는 파일 없이 계산하는 경로 검토 |
| 이전 대화 본문 | 후속 턴 첫 supervisor +1.9k(이전 질문·답변 본문) | 대화 요약 정책 검토 시 |
| 큰 결과 시트 값 | 20행을 넘는 결과 시트(예: 지점·상품별 24행)는 값이 답변에 안 감 | 필요 시 상한 조정 |

## 5. Quality Metrics

| 축 | Check | Act-2 후 |
|----|:-----:|:--------:|
| Structural | 100% | 100% |
| Functional | 95% | 100% |
| Contract | 100% | 100% |
| Runtime | 70% | 90% |
| **Overall** | **88.25%** | **96.5%** |

| ID | 내용 | 해결 |
|----|------|------|
| G-1 | 값 질문 후퇴 | Act-1(엑셀 값 반환)+Act-2(작은 원천 유지) |

## 6. Lessons Learned

### 6.1 Keep
- 토큰을 줄이기 전에 DB 로 호출별 입력을 분해해 원인(재주입 사본 반복)을 숫자로 짚었다.
- 화면 실측에서 기능 후퇴(값 질문)를 바로 찾아 Critical 로 올렸다.

### 6.2 Problem
- Plan 의 가정("값은 원천 재열람·계산 워커로")을 실제 에이전트 구성(요약된 재열람·계산 워커 없음)에 대어 보지 않았다. 컨텍스트를 줄이는 변경은 "그 정보가 다른 경로로 정말 다시 닿는가"를 먼저 확인해야 한다.
- Act-1 재실측을 백엔드 재시작 전에 열린 페이지에서 해 옛 대화에 이어 썼다.

### 6.3 Try
- 컨텍스트 축소 기능의 성공 기준에 "줄인 정보를 묻는 질문 1건"을 처음부터 넣는다.
- 재시작 후 화면 확인은 페이지 새로고침부터.

## 7. Next Steps

- [ ] `/pdca archive followup-reinjection-trim`
- [ ] worktree `wt/followup-reinjection-trim`(idt/.env 사본 먼저 제거)·브랜치 정리

## 8. Changelog

### v1.0.0 (2026-12-04)
- **Added**: 구조 원천 미리보기(큰 원천), 엑셀 작은 결과 시트 값 반환, 설정 `analysis_snapshot_carried_preview_rows`
- **Changed**: 재주입이 큰 원천의 글자 사본을 미리보기로 대체, supervisor 안내에 값 질문 경로
- **Fixed**: (Act) 축소로 생긴 값 질문 후퇴

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-04 | 완료 보고서 — 96.5%, SC 6/7 + 부분 1 | 배상규 |
