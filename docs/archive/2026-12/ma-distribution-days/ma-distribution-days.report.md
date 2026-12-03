# ma-distribution-days Completion Report

> **Feature**: ma-distribution-days (prism 비교 문서 §1 매수 게이트 — 분산일 kill switch)
> **Date**: 2026-12-03
> **Author**: 배상규
> **Code**: worktree `wt/ma-distribution-days` (미커밋, base 0b8b5a2)
> **Docs**: Plan v0.2 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 지수 분산일(전일 대비 0.2% 이상 하락 + 거래량 증가)을 최근 25 확정 거래일에서 세어 기준(5) 이상이면 신규 매수를 게이트 사유로 판정 |
| 기간 | 2026-12-03 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인 판정, 응용 지수 선택·기록, 체제 단계 지수 봉 전달, 매수 판단 연결, 설정·V115) + 프론트(설정 카드·판단 근거 줄·사유 라벨) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.2% → **100%** (Act-1, 정적) |
| Success Criteria | 7/8 충족, SC-8 장중 실측 이월 |
| 테스트 | 백엔드 시장 분석·DB 1249 passed, 프론트 MarketAnalysis·utils·types 555 passed |
| 커버리지 | `distribution.py` 100%, `distribution_check.py` 100% |
| 마이그레이션 | V115 (`ma_setting.distribution_mode`, 기본 shadow) — 로컬 적용됨 |
| KIS 추가 호출 | 0 (체제 단계 KOSDAQ 조회 봉 수만 5 → 62) |
| 지침 | 변경 없음 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 체제는 KOSPI 종가 이평선으로만 정했다. 거래량을 동반한 매도가 쌓이는 고점 국면을 놓치고, 그때도 신규 매수가 계속됐다 |
| **Solution** | 체제 단계가 이미 받는 KOSPI·KOSDAQ 일봉(거래량 포함)을 매수 대상까지 넘겨, 판단 시점에 종목 시장별 지수로 분산일을 센다. 기본 shadow 는 `gate.distribution` 에 수·날짜·"live 였다면 막혔는지"만 남기고, live 는 `DISTRIBUTION_DAYS(KOSPI 6/25)` 로 막는다 |
| **Function/UX Effect** | 과거 재현(확정 149봉, 2026-04~12): 기본값이면 판정 가능 124일 중 막힘 대상 **KOSPI 90%·KOSDAQ 84%** — 지금 시장(최근 KOSPI 9/25)은 분산일이 많다. 기준을 9로 올리면 약 20%. 판단 근거에 `분산일 — KOSPI 6/25 (기준 5) · 기록만 · 막힘 대상` |
| **Core Value** | 이평선이 꺾이기 전에 거래량으로 나타나는 매도 압력을 코드로 읽을 준비를 했다. 재현 덕분에 흔한 기준값이 한국 지수에는 지나치게 민감하다는 것을 live 전에 확인했다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판정 표 | ✅ | `test_distribution.py` D1·D2 (하락·거래량·경계·잠정 봉·기간·봉 부족·기준 경계) |
| SC-2 지수 선택 | ✅ | `test_index_for_board`, K2, dd_j6 |
| SC-3 shadow 무영향 | ✅ | dd_j2 — 판정·사유·포지션 수·LLM 입력이 off 와 같음 |
| SC-4 live 사유·would | ✅ | dd_j3·dd_j4 |
| SC-5 추가 호출 0 | ✅ | R1 — 체제 단계 호출 2회 그대로 |
| SC-6 과거 재현 | ✅ | 위 수치, 민감도 표(Design v0.2) |
| SC-7 회귀·계약 | ✅ | 백엔드 1249·프론트 555 |
| SC-8 장중 shadow 실측 | ⏸ | 이월 |

**Success Rate: 7/8 (SC-8 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| −0.2% 하락 + 거래량 증가, 25거래일 | 널리 쓰는 정의, 값은 설정 | 재현에서 한국 지수엔 과민 — 기준 조정 필요 |
| 종목 시장별 지수 | 코스닥 종목의 시장 상태 반영 | board 모르면 KOSPI |
| 신규 진입 중단 사유 | kill switch 본래 목적 | 청산·체제 강등 없음 |
| V115 모드, 기본 shadow | 다른 게이트와 같은 운영 | off·shadow 입력 불변 |
| Design C안, 판단 시점 계산 | 회차 도중 기준 변경을 반영, 재진입·재무·동반 등락과 같은 모양 | Plan 의 "회차당 결과 전달"을 "봉 전달"로 바꿈(Plan v0.2) |
| KOSDAQ 62봉 (Act-1) | 장중 마지막 잠정 봉 제외 후에도 기간 상한 60 판정 | 상한 계약 테스트 |
| 기본 기준 5 유지 (Check 후 사용자 결정) | 기록에 분산일 수가 남아 표본 후 조정 가능 | live 전 기준 재결정 필수 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-distribution-days.plan.md` |
| Design | `docs/02-design/features/ma-distribution-days.design.md` |
| Analysis | `docs/03-analysis/ma-distribution-days.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §1 매수 게이트 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 하락률·거래량 증가, 거래량 없음 제외 | ✅ | Decimal 경계 포함, 정수 문자열 거래량도 읽음 |
| FR-02 최근 확정 25봉, 잠정 제외 | ✅ | |
| FR-03 시장별 지수 | ✅ | |
| FR-04 기준·사유 | ✅ | `DISTRIBUTION_DAYS(KOSPI 6/25)` |
| FR-05 모드·기록 | ✅ | |
| FR-06 봉 부족 | ✅ | `{mode, index, error: "지수 봉 부족"}` |
| FR-07 추가 호출 0 | ✅ | 봉 전달·판단 시점 계산 |
| FR-08 시세 없음 경로 | ✅ | dd_j5 |
| FR-09 설정·V115·3키 | ✅ | 0.10~1.00%·10~60일·1~15일 |
| FR-10 판단 근거·라벨 | ✅ | '시장 분산일 과다' |

### 3.2 Non-Functional

- off·shadow 진입 판정·LLM 입력·지침 불변. 판정 예외는 막지 않고 기록(로그에 request_id·symbol).
- 도메인은 표준 라이브러리만, 새 함수 40줄·if 1단계.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/distribution.py`, `application/market_analysis/distribution_check.py`, `V115__ma_setting_distribution_mode.sql`, `test_distribution.py`, `test_distribution_check.py`, `distributionDays.test.tsx` |
| 수정(백엔드) | `judgement_facts.py`(3키), `report.py`(`AnalysisTarget.index_daily`), `regime.py`(KOSDAQ 62봉·`index_bars`), `round_runner.py`, `judgement.py`, 설정 4계층·라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`(`decisionDistributionNote`), `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-8 장중 shadow 실측 | 회차 기록 `gate.distribution` 확인 |
| **기준 재결정** | 기본값이면 대부분 날이 막힘 대상 — 표본으로 `distribution_threshold`(예: 9 ≈20%)·하락률 결정 후 live |
| 분산일 소멸(지수 반등) 규칙 | 범위 밖 — 과민도를 줄이는 다른 방법 |

### 4.2 On Hold

- 보유 포지션 청산, 체제 강등, 업종 지수 분산일, `ma_index_daily` 거래량 저장.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | KOSDAQ 62봉 + 상한 계약 테스트 |
| G-2 | 예외 로그 request_id·symbol |
| G-3 | 거래량 정수 문자열 |
| G-4·G-6 | Design §8·§5 정정 |
| G-5 | Plan FR-07·§6.1 정정 |
| G-7 | 오류 문구 '판정 실패' |

## 6. Lessons Learned

### 6.1 Keep
- 구현 직후 실제 KIS 지수 일봉으로 과거 재현을 해서, 흔한 기준값이 이 시장엔 맞지 않는다는 것을 live 전에 알았다.
- 이미 받는 데이터(체제 단계 지수 봉)를 넘겨 추가 호출 없이 기능을 붙였다.

### 6.2 Problem
- 조회 봉 수를 "기간 + 1"로만 계산해 장중 잠정 봉을 빠뜨렸다(G-1). 잠정 봉을 빼는 규칙과 조회 수를 같은 곳에서 보지 않았다.

### 6.3 Try
- 봉 개수를 정할 때 "확정 봉 기준"과 "잠정 봉 포함 조회 수"를 나눠 적고, 상한 계약 테스트를 같이 둔다.

## 7. Process Improvement Suggestions

- 판단 시점 게이트가 다섯(재진입·재무·동반 등락·분산일 + 기록용 과거 거래)이 됐다. `_gate_and_enter` 리팩터와 shadow 장치 전환 판단표를 다음 후보로 둔다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V115 → 백엔드 → 프론트** (지침 초기화 없음).

### 8.2 Next PDCA Cycle
- SC-8 실측 후 기준 재결정 → live 여부.
- shadow 장치 전환 판단표(여섯 장치 기록 집계).

## 9. Changelog

### v1.0.0 (2026-12-03)
- 추가: 시장 분산일 진입 게이트 — 모드 off/shadow/live(기본 shadow), `gate.distribution`, live 사유 `DISTRIBUTION_DAYS`, 설정 카드, 판단 근거 줄.
- 변경: 체제 단계 KOSDAQ 지수 조회 5 → 62봉(호출 수 그대로), `MarketSnapshot.index_bars`·`AnalysisTarget.index_daily` 추가.
- DB: V115 `ma_setting.distribution_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-03 | 완료 보고 — 100%, SC 7/8(SC-8 이월), 기본값 과민 재현 기록 | 배상규 |
