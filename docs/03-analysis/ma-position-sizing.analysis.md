# ma-position-sizing Analysis (Check)

> **Feature**: ma-position-sizing
> **Date**: 2026-12-05
> **Plan**: [ma-position-sizing.plan.md](../01-plan/features/ma-position-sizing.plan.md)
> **Design**: [ma-position-sizing.design.md](../02-design/features/ma-position-sizing.design.md)
> **방식**: 정적 분석(gap-detector) + 실행한 테스트 결과. 서버 L1/L2 런타임 검증은 하지 않음

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 모든 진입이 1슬롯 고정이라 약세장·경계 점수 진입도 같은 크기로 위험을 진다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | 줄인 비중이 수익 종목까지 줄여 누적 수익률이 오히려 낮아짐 → shadow 로 먼저 "줄였다면" 수익률을 비교한 뒤 live 결정 |
| **SUCCESS** | shadow 에서 진입 결과 불변·기록 100%, live 에서 slot_weight 저장과 누적 수익률 반영, 판단표 행 표시, 과거 청산 거래 재계산으로 "줄였다면" 수익률 산출 |
| **SCOPE** | 도메인 비중 정책 → 매수 판단 기록·live 저장 → 설정·V118·API·프론트 → 판단표 장치 행·보유 비중 표시 → 과거 거래 재계산 실측 |

---

## 1. 일치율

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 97% | §11.1 파일·V118 DDL·모델 comment·매핑·라우터·포트·프론트 타입 모두 있음. 시그니처 표기만 설계와 다름 |
| Functional | 96% | FR-01~10 로직 모두 있음. 테스트 일부 누락(G-1·G-2·G-4), 입력 단계 값 차이(G-3) |
| Contract | 100% | 설정 3필드: 백엔드 스키마 ↔ `types/marketAnalysis.ts` ↔ MSW mock ↔ 설정 탭 일치. gate-stats 종류 `sizing`·detail 키 일치 |
| **정적 종합** | **97.8%** | 0.2×97 + 0.4×96 + 0.4×100 |

## 2. 전략 정합성

- 문제(모든 진입 1슬롯 고정)를 직접 다룬다: 약세 체제·경계 점수 진입을 축소 비중으로 표시·적용한다.
- 설계 결정 준수: 비중 규칙은 domain 순수 함수(`position_sizing.py`), application 은 `_sized()` 헬퍼로 기록·전달만. 게이트(`EntryGatePolicy`)는 진입 결과를 바꾸지 않았고 최소 점수만 `setting.min_score()` 로 통일(계약 테스트).
- shadow 기본: off·shadow 에서 저장 비중 1.000, 진입 여부 불변(T-7·T-9).

## 3. 결함 목록

| # | 심각도 | 내용 | 근거 | 확신도 |
|---|---|---|---|:-:|
| G-1 | Minor | 배지 테스트 F-4 가 `slot_weight=null` 미표시를 검사하지 않음 (설계 §5.4) | `idt_front/src/pages/MarketAnalysisPage/positionSizing.test.tsx:113-129` | 90% |
| G-2 | Minor | T-10 이 실패 로그 기록을 확인하지 않음 | `idt/tests/application/market_analysis/test_buy_judgement_sizing.py:70-78` | 85% |
| G-3 | Minor | 축소 비중 입력 `step="0.05"` ↔ 설계 "0.1 단계". 검증이 소수 둘째 자리라 0.05 가 맞음 → 설계 갱신 | `SettingsTab.tsx:458` | 95% |
| G-4 | Minor | 소수 셋째 자리 거부(`exponent < -2`) 테스트 없음 | `setting_validation.py:187-189` | 90% |
| G-5 | Minor | 판단표 하단 설명에 "축소"의 뜻(live 면 줄여서 진입) 없음 | `DeviceTable.tsx:73-75` | 70% |
| G-6 | Minor | `_gate_and_enter` 는 기존부터 40줄 제한 초과(약 170줄), 이번에 4줄 늘어남. 비중 처리는 `_sized`(34줄)로 분리돼 새 위반은 아님 | `judgement.py:611-614,632` | 80% |

idt/CLAUDE.md 규칙 위반(domain→infrastructure import, print, DDL COMMENT 누락) 없음. 예외 로그는 `warning(exception=e)` 로 traceback 이 남는다.

## 4. Plan Success Criteria

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 정책 단위 테스트 | ✅ Met | `test_position_sizing.py`(체제 5종·경계·여유·복수 사유·3자리), T-11 브리프 보정, `test_min_score_contract.py` |
| SC-2 off·shadow 불변·기록 | ✅ Met | T-7·T-9 (`test_buy_judgement_sizing.py`) |
| SC-3 live 반영 | ✅ Met | T-8·T-14(비중 저장) + 기존 비중 반영 누적 수익률 테스트(`test_regime_and_performance.py`). live→누적 수익률을 한 번에 잇는 테스트는 없음 |
| SC-4 설정·V118 왕복 | ✅ Met | `test_setting_repository.py`, API 테스트, `test_models_match_migration.py`, 로컬 V118 적용 후 실제 MySQL 에서 저장소로 조회(shadow·0.50·0) |
| SC-5 판단표·배지 | ⚠️ Partial | Vitest F-3·F-4 통과, 실제 화면 확인 안 함 |
| SC-6 과거 거래 재계산 | ⚠️ Partial | 스크립트 실행됨. 로컬 청산 2건 중 판단 있는 1건(strong_bear -9.42%)뿐 — 1슬롯 -0.94% → 0.5슬롯 -0.47% 계산만 확인, 비교 근거로는 부족 |
| SC-7 회귀 없음 | ✅ Met | 백엔드 전체 15,789 passed · 63 failed(모두 시장 분석 밖, 경계 검사 3건은 변경 전 코드에서도 실패 확인). 프론트 시장 분석·훅·서비스 63파일 430 passed. module-3 이후 백엔드 전체는 재실행하지 않고 관련 89건만 재확인 |

**Success Rate**: 5/7 Met, 2 Partial (Not Met 0)

## 5. 코드와 달라진 설계 문서 항목

1. §2.1 `_sizing(...)` → 실제 `_sized(draft, score, adjustment, regime, setting, target, request_id) -> (draft, weight)`
2. §3.1 `sizing_record(result, mode)` → 실제 `sizing_record(result, mode, *, margin)`
3. §6·§10 `logger.exception` → 실제 `logger.warning(..., exception=e)` (traceback 남음)
4. §11.1 파일 목록 누락: `criteria_block.py`·`judgement.py`(`_macro_gate`)의 `min_score()` 교체, 테스트 `test_min_score_contract.py`·`test_buy_judgement_sizing.py`·`positionSizing.test.tsx`
5. §5.1 "0.1 단계" → 0.05
6. §5.1 설정 카드 설명에 "보유 종목 수 한도는 종목 수로 셉니다" 문장 추가

## 6. 이월

- SC-5 실제 화면 확인
- SC-6 실측: shadow 기록이 20건 이상 쌓인 뒤 판단표 + `sizing_replay.py` 로 live 결정
- 배포 순서: V118 → 백엔드 → 프론트

---

## 7. Act-1 (2026-12-05)

사용자 결정: Minor 테스트·문서만 보완, G-6 은 별도 리팩터링으로 이월.

| # | 조치 | 확인 |
|---|---|---|
| G-1 | F-4 에 `slot_weight=null` 행 추가 — 배지 없음 검사 | Vitest 4 passed |
| G-2 | `test_t10_policy_error_is_logged_with_the_exception` — warning 1회·exception·symbol | pytest |
| G-3 | 설계 §5.1 을 0.05 단계로 갱신 (코드 유지) | 설계 v0.2 |
| G-4 | `test_reduced_slot_weight_with_three_decimals_is_rejected` | pytest |
| G-5 | 판단표 설명에 "진입 비중 축소의 축소 = 켜면 1슬롯보다 작게 진입하는 판단" | 기존 `shadowReview.test.tsx` 5 passed |
| G-6 | 이월 — `_gate_and_enter` 분리는 기능 밖 리팩터링 | - |
| 문서 | §5 의 6항목을 설계 v0.2 에 반영 | - |

백엔드 대상 테스트 110 passed, 프론트 positionSizing 4·shadowReview 5 passed, 린트 깨끗.

**Act-1 후 일치율**: Structural 100% · Functional 99% · Contract 100% → 정적 종합 **99.6%** (남은 차이는 G-6 이월뿐)
