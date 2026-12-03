# analysis-source-carryover Completion Report

> **Summary**: 같은 대화의 후속 요청에서 이전 턴 원천 표를 구조 그대로 이어받아, 엑셀 생성이 "데이터 없음"으로 실패하고 원천을 다시 수집하던 경로를 없앴다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Completed
> **PR**: #201 (module-1·2, `d1b8d09`), #203 (Act-1, `d4167ad`)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | analysis-source-carryover |
| 발견 경위 | excel-number-format 화면 재시연(2026-12-01) — 같은 대화 후속 요청에서 엑셀 1회 실패 후 위키 재열람 |
| 기간 | 2026-12-02 ~ 2026-12-03 |
| 변경 규모 | 수정 5파일(신규 소스 0), 테스트 2파일 26건, DB 스키마 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 99.0% → Act-1 **100%** |
| Success Criteria | **6/6** 충족 |
| 반복 | Act 1회 (Minor 로그 2건) |
| 범위 밖 결함 | 1건(F-1 다운로드 링크 누락) — 별도 사이클 |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | 후속 요청에서 엑셀 노드가 빈 원천(`analysis_source: []`)으로 시작해 "데이터 없음"으로 실패하고, supervisor 가 위키를 다시 열어 엑셀을 재시도했다(입력 85.3k). |
| **Solution** | 턴 종료 스냅샷에 원천 표를 구조 그대로(`sources`) 저장하고, 다음 턴 시작 시 가장 최근 스냅샷의 원천을 초기 state 로 복원했다. supervisor 인벤토리에 `[이전 턴 원천 표]` 줄을 넣어 재수집 없이 엑셀을 부를 수 있음을 알린다. 셀 20만을 넘으면 저장하지 않고 재수집 안내를 띄운다. |
| **Function/UX Effect** | 화면 실측: 후속 요청 "달성률을 소수 둘째 자리로 다시"가 재수집 없이 엑셀 1회로 끝났다. 숫자 불일치 0, 달성률 서식 `#,##0.00`, 후속 턴 입력 85.3k → 43.6k(49% 감소). |
| **Core Value** | 보고 에이전트의 흔한 사용 패턴인 "방금 만든 파일 고쳐줘"가 한 번에 처리되고, 숫자는 이전 턴과 같은 원천 표에서 계산된다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 구조 원천 저장, 상한 초과 시 미저장 | ✅ | `AnalysisSnapshotPolicy.attach_sources`, T-2·T-3·T-8 |
| SC-2 | 다음 턴 복원, 같은 origin 재수집 시 대체 | ✅ | `_build_turn_context`·`_carried_sources` → `build_initial_state`, T-7·T-9 |
| SC-3 | 인벤토리 복원/재수집 필요 표시 | ✅ | `_render_carried_sources`, T-10 |
| SC-4 | 다음 스냅샷 중복 누적 없음 | ✅ | 최근 1건 복원 + reducer 교체 + `carried_from` 제거 |
| SC-5 | 화면: 후속 엑셀 1회 성공·불일치 0·토큰 감소 | ✅ | 세션 `5527b04e…` 턴 3, 85.3k → 43.6k |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,457 통과 / 55 실패 = master 상시 54 + 메인 `.env` ES 1 |

**Success Rate: 6/6.** Context Anchor 의 "입력 토큰이 첫 턴 수준"은 부분 달성(첫 턴 27.1k 대비 +16.5k). 차이는 이전 대화 본문과 기존 "[이전 턴 보유]" 텍스트 재주입이다.

## 1.5 Decision Record Summary

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 원천 표를 구조 그대로 이어받기(재수집 안내만 하는 안 기각) | Plan | ✅ | 후속 엑셀이 재수집 없이 성공 |
| 모든 원천(tool_table·첨부 엑셀) | Plan FR-02 | ✅ | `analysis_source` 전체 저장 |
| 셀 상한 20만·설정값 | Plan FR-03 | ✅ | `analysis_snapshot_source_max_cells` |
| C안(domain 정책 + 유스케이스 배선, 신규 파일 0) | Design §2 | ✅ | 엑셀 노드·DB 무변경 |
| 최근 스냅샷 1건만 복원(Plan "최근 2턴"에서 좁힘) | Design §3.2 | ✅ | 중복 누적이 구조적으로 생기지 않음 |
| `_build_messages` 유지 + `_build_turn_context` 신설 | Do | ✅ | 기존 호출처 무변경 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | `docs/01-plan/features/analysis-source-carryover.plan.md` |
| Design | `docs/02-design/features/analysis-source-carryover.design.md` |
| Check | `docs/03-analysis/analysis-source-carryover.analysis.md` |
| Report | 이 문서 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01·02 | 구조 원천 저장(전 원천), 기존 텍스트 스냅샷 유지 | ✅ |
| FR-03 | 셀 상한 설정값, 초과 시 미저장 + 로그 | ✅ (로그는 Act-1) |
| FR-04·05 | 다음 턴 복원, 같은 origin 대체 | ✅ |
| FR-06 | 인벤토리 표시 | ✅ |
| FR-07 | 중복 누적 방지 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|------|------|
| domain 순수성 | 정책 함수는 외부 의존 0, 로그는 application 에서만 |
| 함수 40줄 | 준수(`_build_messages` 를 헬퍼 3개로 분리) |
| 로그에 원천 값 금지 | 셀 수·개수만 기록 |
| ruff 신규 위반 | 0 |
| graceful | 복원 실패·손상 항목은 빈 원천으로 계속 |

### 3.3 Deliverables

| 구분 | 위치 |
|------|------|
| domain | `src/domain/conversation/analysis_snapshot_policy.py` (`count_cells`·`attach_sources`·`latest_sources`·`latest_snapshot`) |
| application | `run_agent_use_case.py`, `supervisor_nodes.py`, `supervisor_state.py` |
| config | `config.py` `analysis_snapshot_source_max_cells`, `api/main.py` 주입 |
| tests | `tests/domain/conversation/test_analysis_snapshot_sources.py`, `tests/application/agent_builder/test_analysis_source_carryover.py` |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 내용 | 다음 |
|------|------|------|
| F-1 | 후속 턴 최종 답변에서 새 엑셀 다운로드 링크 누락(메시지 879). final_answer 의 링크 결정적 보정이 이미지에만 있다 | 별도 fix 사이클 — 이번 턴 워커 출력의 파일 링크 중 답변에 없는 것을 끝에 덧붙임 |
| 토큰 | 후속 턴이 첫 턴보다 16.5k 많음(이전 대화 + 텍스트 재주입) | 구조 원천이 있으면 같은 origin 의 텍스트 재주입을 줄이는 방안 검토(후보) |

### 4.2 Cancelled/On Hold Items

- 일반 채팅(general_chat) 경로 이어받기 — Plan 범위 밖.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|----|:-----:|:-----:|
| Structural | 100% | 100% |
| Functional | 96% | 100% |
| Contract | 100% | 100% |
| Runtime | 100% | 100% |
| **Overall** | **99.0%** | **100%** |

### 5.2 Resolved Issues

| ID | 내용 | 해결 |
|----|------|------|
| G-1 | 상한 초과 info 로그 없음 | `_attach_carried_sources` 에서 `analysis sources omitted`(cells) |
| G-2 | 손상 항목 조용히 버림 | `_carried_sources` 에서 `carried sources dropped`(dropped·restored) |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 화면 재시연에서 결함을 발견하고, 같은 시나리오로 수정 효과를 숫자(85.3k → 43.6k, 불일치 0)로 닫았다.
- reducer 의 기존 origin 교체 규칙과 "최근 1건 복원"을 조합해 중복 방지 코드를 따로 쓰지 않았다.
- 실측 중 범위 밖 결함(F-1)을 DB(메시지·런 단계)로 원인까지 좁혀 다음 사이클 입력으로 남겼다.

### 6.2 What Needs Improvement (Problem)

- module-1 구현을 테스트보다 먼저 작성해 TDD 순서를 어겼다(사용자에게 보고함).
- Act-1 헬퍼 이름 `_attach_sources` 가 기존 근거 칩 메서드와 겹쳐 13건이 실패했다. 큰 클래스에 메서드를 추가할 때 이름 충돌을 먼저 grep 해야 한다.

### 6.3 What to Try Next (Try)

- 큰 클래스(`RunAgentUseCase`)에 private 메서드를 추가하기 전 `grep "def <name>"` 확인을 체크리스트에 넣는다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 화면 검증 시나리오에 "최종 답변에 새 산출물 링크가 있는가"를 기본 확인 항목으로 넣는다(F-1 은 숫자 대조만으로는 놓친다).

### 7.2 Tools/Environment

- master 상시 실패 목록에 `test_create_agent_degraded_gate::test_gate_rejection_maps_to_422` 추가.

## 8. Next Steps

### 8.1 Immediate

- [ ] `/pdca archive analysis-source-carryover`
- [ ] worktree `wt/analysis-source-carryover` 정리(머지 확인 후 브랜치 삭제)

### 8.2 Next PDCA Cycle

| 후보 | 근거 |
|------|------|
| answer-download-link-guard(가칭) | F-1: 엑셀·문서·발표 다운로드 링크가 최종 답변에서 빠질 수 있음 |

## 9. Changelog

### v1.0.0 (2026-12-03)

- **Added**: 스냅샷 `sources`/`sources_omitted` 키, 다음 턴 원천 복원, supervisor `[이전 턴 원천 표]` 인벤토리, 설정 `analysis_snapshot_source_max_cells`
- **Changed**: `_build_messages` → `_build_turn_context` 래핑, `build_initial_state` 인자 2개
- **Fixed**: 같은 대화 후속 요청의 엑셀 "데이터 없음" 실패·재수집

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-03 | 완료 보고서 — 100%, SC 6/6, F-1 이월 | 배상규 |
