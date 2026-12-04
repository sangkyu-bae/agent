# ma-shadow-review Completion Report

> **Feature**: ma-shadow-review (shadow 판단 장치 전환 판단표)
> **Date**: 2026-12-04
> **Author**: 배상규
> **Code**: worktree `wt/ma-shadow-review` (feat/ma-shadow-review, 미커밋, base bd57218)
> **Docs**: Plan v0.1 · Design v0.4 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 기록만 하는 판단 장치 9개(매수 7·매도 2)의 `gate.*` 기록을 기간·체제·미확정 필터로 세어, 장치마다 기록·해당·추가 차단·오류를 미진입 사유 카드에 보인다 |
| 기간 | 2026-12-03 ~ 2026-12-04 (Plan → Design → Do 3모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인 장치 표·집계 순수 함수, 매도 행 조회, `entry_gate_stats.devices`) + 프론트(판단 장치 표) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.4% → **100%** (Act-1, 정적) |
| Success Criteria | **6/6** |
| 테스트 | 백엔드 시장 분석·DB 1263 passed, 프론트 MarketAnalysis·utils·types 560 passed |
| 커버리지 | `shadow_review.py` 100% |
| 마이그레이션 | 없음 |
| 추가 조회 | 매도 행 조회 1회(기존 매수 조회 그대로) |
| 지침 | 변경 없음 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 재진입·재무·동반 등락·분산일·F2·브리프 보정·과거 거래·매도 공시가 기록만 하고 있었다. 켜도 되는지 보려면 매수·매도 기록의 gate JSON 을 장치마다 직접 열어 세야 했다 |
| **Solution** | 장치 표(`DEVICES` 9개)와 종류별 규칙(GATE·F2·MACRO·RECALL·DISCLOSURE)을 도메인 순수 함수로 두고, 기존 미진입 사유 집계와 같은 행·같은 필터로 장치 요약을 낸다. 응답은 `devices` 키만 추가 |
| **Function/UX Effect** | 관심종목 탭 미진입 사유 카드 아래 '판단 장치 (기록으로 본 전환 영향)' 표 — 모드·기록·해당(뜻·건수·비율)·추가 차단·오류, 20건 미만은 '표본 부족'. 로컬 30일(매수 74·매도 3) 재현: 게이트 4종 막힘 대상 0, F2 불일치 1(서버 fail 2), 브리프 기록 23, 매도 장치는 기록 0 — 숫자가 DB 직접 집계와 일치 |
| **Core Value** | shadow → live/on 전환을 감이 아니라 같은 기간·같은 기록에서 센 숫자로 정할 수 있다. 권장 문구 없이 '추가 차단'(켜면 새로 막히는 건)을 따로 보여 영향을 과대평가하지 않는다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 집계 표 테스트 | ✅ | `test_shadow_review.py` V1·V5 (키 없음·None·깨진 값·passed 없음·오류·19/20 경계) |
| SC-2 종류별 정의 | ✅ | V2(F2)·V3(브리프)·V4(과거 거래·공시) |
| SC-3 응답 계약·매도 필터 | ✅ | Q2(매도 체제·미확정 필터·기존 키 불변), R2(`gate_rows` kind), A2(API 가 devices 를 그대로) |
| SC-4 화면 | ✅ | `shadowReview.test.tsx` T1~T3 + 빈 응답 + 제목·F2 서버 fail·안내 문장 |
| SC-5 로컬 재현 | ✅ | scratchpad `shadow_replay.py` — 장치별 기록 수 = DB 직접 집계 |
| SC-6 회귀 | ✅ | 백엔드 1263·프론트 560, ruff·eslint 0 |

**Success Rate: 6/6**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 미진입 사유 카드 확장 (Plan, 사용자) | 같은 기간·체제 필터와 같은 API 재사용 | 새 탭·새 엔드포인트 없음 |
| 막힘 대상 + 추가 차단 + 오류 (Plan, 사용자) | 막힘 비율만으로는 이미 다른 사유로 막힌 건까지 세어 live 영향을 과대평가 | 추가 차단 = `would_block ∧ gate.passed is True` (F2 는 새로 fail, 브리프는 새로 막힘) |
| 숫자 + 표본 부족 표시 (Plan, 사용자) | 새 기준값을 만들지 않음 | 20건 미만 '표본 부족', 권장 문구 없음 |
| 매수 + 매도 (Plan, 사용자) | 매도 과거 거래·중대 공시도 판단 대상 | 매도 행에도 같은 미확정·체제 필터 |
| Design C안 — 도메인 장치 표 + 종류별 규칙 | 장치가 늘면 표 한 줄 추가로 끝남 | `gate_rows(kind)`, `buy_gate_rows` 는 위임 |
| 표 항상 펼침 (Design v0.4) | 카드 안 6열 9행이면 접을 만큼 길지 않음 | Plan §5 미정 사항 정리 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-shadow-review.plan.md` |
| Design | `docs/02-design/features/ma-shadow-review.design.md` |
| Analysis | `docs/03-analysis/ma-shadow-review.analysis.md` |
| 출발점 | ma-correlation-guard·ma-distribution-days 보고서 §7·§8 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 매수 게이트 4종 | ✅ | 기록·오류·막힘 대상·추가 차단 |
| FR-02 F2 서버 판정 | ✅ | 판정 불가는 오류 열, 불일치는 해당, `server_fail` 은 해당 칸 보조 표시 |
| FR-03 브리프 보정 | ✅ | `to_pass`·`to_block` 분리, 둘 다 bool 일 때만 |
| FR-04 과거 거래 매수·매도 | ✅ | 사례 고른 수·오류 |
| FR-05 보유 중 공시 | ✅ | 모드 '항상' |
| FR-06 현재 모드 | ✅ | 설정값, 과거 거래는 RECALL 라벨 |
| FR-07 표본 부족 | ✅ | `SAMPLE_MIN = 20` |
| FR-08 필터 | ✅ | `_sell_rows` 가 매도에 같은 규칙 |
| FR-09 기존 키 불변 | ✅ | 기존 테스트 통과 |
| FR-10 화면 표 | ✅ | |

### 3.2 Non-Functional

- 판단·진입·청산·기존 집계 숫자 불변(읽기 전용 집계).
- 도메인은 표준 라이브러리만, 함수 40줄·if 2단계 이내.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/shadow_review.py`, `test_shadow_review.py`, `DeviceTable.tsx`, `shadowReview.test.tsx` |
| 수정(백엔드) | `query_repository.py`(`gate_rows`), `ports.py`, `queries.py`(`devices`·`_sell_rows`·`_by_regime`), `test_queries.py`, `test_query_repository.py`, `test_market_analysis_api.py` |
| 수정(프론트) | `types/marketAnalysis.ts`(`ShadowDevice`·라벨 상수), `GateStatsCard.tsx` |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| 장치별 live/on 결정 | 로컬 표본이 작다(게이트 기록 0~9건, 매도 0건) — 운영 기록이 20건 이상 쌓인 뒤 표로 판단 |
| 분산일 기준 재결정 | ma-distribution-days 이월 — 이 표의 분산일 행으로 확인 |
| 체제 선택지 | 매수 행 기준으로 만들어짐(영향 미미) |

### 4.2 On Hold

- 전환 권장 문구, 자동 전환, 장치별 상세 목록(어느 종목이 막힘 대상이었는지).

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 표 제목 |
| G-2 | Design v0.4 에 해당 셀 형식 기록 |
| G-3 | F2 해당 셀에 '· 서버 fail n' |
| G-4 | 미확정 매도 행 테스트 |
| G-5 | API devices 통과 테스트 |
| G-6 | `_sell_rows` 분리(40줄 기준) |
| G-7 | 안내 문장에 F2·브리프 추가 차단 뜻 |

## 6. Lessons Learned

### 6.1 Keep
- 장치를 데이터(표)로, 판정을 종류별 규칙으로 나눠 장치 추가 비용을 한 줄로 만들었다.
- 로컬 기록 재현을 DB 직접 집계와 대조해 집계 함수가 맞게 세는지 확인했다.

### 6.2 Problem
- `ruff check --fix` 를 src 전체에 돌려 무관한 419개 파일이 바뀌었다(되돌림).
- G-4·G-5 처럼 동작은 맞지만 테스트가 비어 있는 경로를 Check 에서야 찾았다.

### 6.3 Try
- ruff `--fix` 는 바뀐 파일 목록에만.
- 새 필터를 다른 행 종류에 적용할 때 그 종류의 필터 테스트를 Do 단계에서 같이 쓴다.

## 7. Process Improvement Suggestions

- shadow 장치가 늘 때마다 `DEVICES` 한 줄과 라벨 상수 한 줄을 같이 추가하도록 Design 체크리스트에 넣는다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **백엔드 → 프론트** (마이그레이션·지침 초기화 없음). 프론트는 `devices` 가 없으면 표를 그리지 않아 순서가 바뀌어도 깨지지 않음.

### 8.2 Next PDCA Cycle
- 운영 표본으로 장치별 live/on 결정(분산일 기준 재결정 포함).
- `_gate_and_enter` 리팩터.

## 9. Changelog

### v1.0.0 (2026-12-04)
- 추가: 미진입 사유 집계 응답 `devices`(장치 9개 요약), 미진입 사유 카드 '판단 장치' 표.
- 변경: `QueryRepository.gate_rows(kind)` 추가, `buy_gate_rows` 는 위임.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-04 | 완료 보고 — 100%, SC 6/6, 로컬 재현 일치 | 배상규 |
