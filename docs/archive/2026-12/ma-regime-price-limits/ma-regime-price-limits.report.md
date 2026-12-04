# ma-regime-price-limits Completion Report

> **Feature**: ma-regime-price-limits (prism 비교 문서 §2.2 국면 매트릭스 — 체제별 손익비·최대 손절폭)
> **Date**: 2026-12-04
> **Author**: 배상규
> **Code**: worktree `wt/ma-regime-price-limits` (feat/ma-regime-price-limits, 미커밋, base b21b6fa)
> **Docs**: Plan v0.1 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 진입 조건 중 최소 손익비·최대 손절폭을 체제별로 덮어쓸 수 있게 함. 빈 체제는 기존 값 |
| 기간 | 2026-12-04 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(설정 메서드 `price_limits`, 진입 게이트·판단 기준 줄·필요 목표가·카드 집계, 검증, V116·저장소·API) + 프론트(설정 탭 입력칸, 카드 문구) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.2% → **100%** (Act-1, 정적) |
| Success Criteria | **7/7** |
| 테스트 | 백엔드 시장 분석·DB 1284 passed, 프론트 MarketAnalysis·utils·types 564 passed |
| 마이그레이션 | V116 (`ma_setting.min_rr_by_regime`·`max_stop_pct_by_regime` JSON NULL) — 로컬 적용됨 |
| 진입 판정 | 배포만으로는 불변(덮어쓰기 기본 없음) |
| 지침 | 변경 없음 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 최소 점수·모멘텀은 체제별인데 손익비(2.0)·최대 손절폭(7%)은 강세장·약세장이 같았다. 한 체제만 엄하게 하려면 모든 체제 값을 바꿔야 했다 |
| **Solution** | 설정 메서드 `price_limits(regime)` 하나가 체제 값(없으면 기본값)을 정하고, 진입 게이트·판단 기준 줄·필요 목표가 진단·미진입 사유 카드가 모두 이를 쓴다. 계약 테스트가 판정 코드의 직접 읽기를 막는다 |
| **Function/UX Effect** | 설정 탭 진입 규칙 카드에 체제 5개 × 두 값 입력칸(비우면 기본값). 덮어쓴 체제만 사유에 체제 표시(`RR_BELOW_MIN(2.40<2.50, strong_bear)`), 카드는 '(체제별 기준 이상 N건 / n건)'. 로컬 재현: 강한 하락 손익비 2.5(메모리) → 기준 이상 5→4, 직접 계산과 일치 |
| **Core Value** | prism 국면 매트릭스의 남은 두 항목을 설정으로 갖췄다. 값은 우리 표본으로 정하고(AGPL 수치 복사 없음), 배포 자체는 진입 수를 바꾸지 않는다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 조회 함수·소비처 | ✅ | `test_l1_price_limits_falls_back_to_defaults`, `test_price_limits_contract.py` |
| SC-2 무영향 | ✅ | `test_l2_without_override_reason_strings_are_unchanged` + 기존 게이트·카드·판단 기준 테스트 |
| SC-3 체제 값 적용 | ✅ | L2·`test_l4_*`·`test_l5_*`·`test_l6_*` |
| SC-4 검증·저장 | ✅ | 검증 6건+범위 안, V116 모델 일치, 저장소 왕복·깨진 값(NaN·dict 아님), API 왕복 |
| SC-5 화면 | ✅ | `regimePriceLimits.test.tsx` 4건 |
| SC-6 로컬 재현 | ✅ | scratchpad `rp_replay.py` — 카드 = 직접 계산 |
| SC-7 회귀 | ✅ | 백엔드 1284·프론트 564 |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 손익비 + 최대 손절폭만 (사용자) | 국면에 따라 달라질 값만, 최소 손절폭은 체제 무관 | 두 dict |
| 체제별 덮어쓰기, 빈 체제는 기본값 (사용자) | 기존 설정·what-if 그대로 동작 | NULL = 덮어쓰기 없음 |
| 바로 적용, 기본값 불변 (사용자) | 배포만으로 판정 불변, shadow 장치를 늘리지 않음 | 모드 컬럼 없음 |
| 판단 기록은 체제 값, 카드는 행별, what-if 는 한 값 (사용자) | 카드 숫자가 실제 판정과 어긋나지 않게 | `gate.levels.min_rr` 에 실제 쓴 값 |
| Design C안 — 설정 메서드 하나 | 결정 지점 하나로 어긋남 방지 | Act-1 계약 테스트로 고정 |
| 덮어쓴 체제만 사유에 체제 표시 | 기본이면 기존 문자열·카드 집계 불변 | `normalize_reason` 영향 없음 |
| 카드 문구 '체제별 기준 이상' (Act-1) | 건수와 표시 기준의 불일치 해소 | 덮어쓰기 없으면 기존 문구 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-regime-price-limits.plan.md` |
| Design | `docs/02-design/features/ma-regime-price-limits.design.md` |
| Analysis | `docs/03-analysis/ma-regime-price-limits.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §2.2 매수 국면별 매트릭스 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 두 dict | ✅ | 기본 `{}` |
| FR-02 결정 함수 하나 | ✅ | `price_limits`, 계약 테스트 |
| FR-03 게이트 사유 | ✅ | 덮어쓴 체제만 체제 표시 |
| FR-04 판단 기준 줄 | ✅ | |
| FR-05 `gate.levels` | ✅ | `_levels(regime)` |
| FR-06 카드 | ✅ | 행별 기준, what-if 한 값, `regime_overrides` |
| FR-07 검증 | ✅ | 키·범위·최소 손절폭 |
| FR-08 V116·저장소 | ✅ | 문자열 저장, 깨진 값·NaN 건너뜀 |
| FR-09 API·타입 | ✅ | 빠지면 빈 dict |
| FR-10 설정 탭 | ✅ | 자리표시 = 기본값, 빈 칸 = 키 삭제 |

### 3.2 Non-Functional

- 덮어쓰기가 비면 진입 판정·사유 문자열·판단 기준 줄·카드 숫자가 기존과 같음.
- 도메인은 표준 라이브러리 + 같은 도메인만, 새 함수 40줄·if 2단계 이내.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `V116__ma_setting_regime_price_limits.sql`, `test_price_limits_contract.py`, `regimePriceLimits.test.tsx` |
| 수정(도메인) | `setting.py`(PriceLimits·`price_limits`), `account.py`, `entry_diagnostics.py`, `setting_validation.py` |
| 수정(응용) | `criteria_block.py`, `judgement.py`, `queries.py` |
| 수정(인프라·API) | `models.py`, `repositories.py`, `market_analysis_router.py` |
| 수정(프론트) | `types/marketAnalysis.ts`, `SettingsTab.tsx`, `GateStatsCard.tsx`, `marketAnalysisMocks.ts` |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| 체제별 값 결정 | 로컬 표본은 강한 하락 45·중립 32, 점수 통과 6건뿐 — 장중 회차 표본으로 미진입 사유 카드(what-if)를 보고 정함 |
| `repositories._setting_values` 40줄 초과 | 이번 전부터 긴 dict 리터럴(+6줄) — 기존 부채 |
| 설정 탭 테스트 부하 시 시간 초과 | 전체 동시 실행 때 설정 탭 3개 파일이 간헐 시간 초과, 단독 재실행 통과. 입력칸 증가로 렌더가 무거워졌을 수 있음 |

### 4.2 On Hold

- 최소 손절폭 체제별, prism "추가 확인" 규칙, 체제별 권장값.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 직접 읽기 막는 계약 테스트 |
| G-2 | 저장소 NaN·무한·dict 아님 건너뜀 |
| G-3·G-8 | Design v0.3 (선택 필드, V116 2문, `_level_reasons(regime)`) |
| G-4 | 덮어쓴 설정이 카드 응답까지 흐르는 테스트 |
| G-5 | `validate` 가격 규칙 `_price_errors` 분리 |
| G-6 | 한 체제 두 값 테스트 |
| G-7 | 카드 '체제별 기준 이상 N건' |

## 6. Lessons Learned

### 6.1 Keep
- 값을 읽는 곳이 넷이라 결정 지점을 하나로 두고, 계약 테스트로 직접 읽기를 막았다.
- 덮어쓰기가 없으면 문자열까지 기존과 같게 해 기존 테스트가 그대로 무영향 증거가 됐다.

### 6.2 Problem
- 카드 문장이 "기준 2 이상 N건"으로 기본값을 보이면서 N 은 체제별로 세는 불일치를 Do 에서 놓쳤다(G-7).
- DB 직접 수정으로 들어올 NaN 을 "깨진 값"에 넣지 않았다(G-2).

### 6.3 Try
- 집계 기준이 행마다 달라지면 화면 문구의 기준값도 같이 점검한다.
- "깨진 값" 테스트에는 숫자 아님·NaN·무한·형식 다름을 한 번에 넣는다.

## 7. Process Improvement Suggestions

- 설정 탭 입력이 계속 늘고 있다(체제별 표 둘). 카드별 접기 또는 탭 분리를 다음 화면 정리 후보로 둔다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V116 → 백엔드 → 프론트** (지침 초기화 없음). V116 은 ORM 매핑 컬럼이라 미적용 시 설정 조회부터 실패.

### 8.2 Next PDCA Cycle
- 장중 표본으로 체제별 손익비·손절폭 값 결정.
- `_gate_and_enter` 리팩터, F1·F3·F4 서버 판정, '금융' 묶음 세분화(prism 남은 차이).

## 9. Changelog

### v1.0.0 (2026-12-04)
- 추가: 체제별 최소 손익비·최대 손절폭 덮어쓰기(설정·검증·설정 탭), 덮어쓴 체제 사유 표시, 미진입 사유 카드 `thresholds.regime_overrides`.
- 변경: 진입 게이트·판단 기준 줄·필요 목표가·카드 집계가 `price_limits(regime)` 사용, `summarize_gates(limits, overrides, whatif…)`.
- DB: V116 `ma_setting.min_rr_by_regime`·`max_stop_pct_by_regime`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-04 | 완료 보고 — 100%, SC 7/7, 로컬 재현 일치 | 배상규 |
