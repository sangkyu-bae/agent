# ma-position-sizing Planning Document

> **Summary**: 가상 계좌의 진입 비중을 조건에 따라 줄인다. 시장 체제가 약세·강한 약세이거나 점수가 체제별 최소 점수에 딱 맞게 통과하면 1슬롯 대신 설정 비중(기본 0.5슬롯)으로 진입한다. 새 모드(off/shadow/live, 기본 shadow)로 켜며, shadow 는 줄였을 비중만 기록하고 실제 진입은 1슬롯 그대로 둔다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **출처**: 사용자 확인 요청(2026-12-05) — "실제 얼마가 들어가 있고, 종목별로 나눠서 하게 되어 있는지" + prism-insight 비교

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 시장 분석 자동매매는 가상 계좌이고 슬롯 N개(기본 10)를 종목 수로 나눈다. 진입하는 모든 종목이 1슬롯(10%)으로 같은 비중이라, 약세장이나 겨우 기준을 넘긴 종목도 확신 높은 종목과 같은 크기로 들어간다. `slot_weight` 컬럼과 비중 반영 수익률 계산은 이미 있지만 값은 항상 1.000이다. |
| **Solution** | 도메인 정책 하나가 진입 비중을 정한다: 약세·강한 약세 체제 또는 경계 점수(보정 점수 ≤ 최소 점수 + 여유, 기본 여유 0)이면 설정 비중(기본 0.50), 아니면 1.00. 조건이 여러 개 걸려도 더 줄이지 않는다. 새 모드 `position_sizing_mode`(V118, 기본 shadow). |
| **Function/UX Effect** | shadow: 진입 기록 `gate.sizing` 에 줄였을 비중·사유가 쌓이고 shadow 장치 판단표에 행이 생긴다. 실제 진입은 1슬롯. live: 포지션이 줄인 비중으로 저장되고 계좌 누적 수익률·사용 슬롯이 그 비중을 반영한다. 대시보드 보유 종목에 비중이 표시되고, 설정 탭에서 모드·비중·여유를 바꾼다. |
| **Core Value** | 불리한 조건의 진입 손실을 줄여 계좌 곡선의 낙폭을 줄인다. prism 은 약세장 반등 시험 매수를 0.5슬롯으로 산다. |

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

## 1. Overview

### 1.1 Purpose

진입 비중을 조건에 따라 줄이고, 모드로 기록만 하거나 실제 비중에 반영한다.

### 1.2 Background — 현재 상태 (2026-12-05 확인)

- **실제 돈 없음**: 가상 계좌다. 기본 에이전트에 주문 도구를 붙이지 않는다(`application/market_analysis/bootstrap_agents.py:5`). 원 단위 금액·원금 개념이 코드에 없다.
- **슬롯 균등 배분**: `slot_count` 기본 10(설정 1~20, `domain/market_analysis/setting.py:61`). 진입 시 `slot_weight=Decimal("1.000")` 고정(`infrastructure/market_analysis/account_repository.py:116`). 보유 종목 수 ≥ slot_count 면 `NO_SLOT`(`domain/market_analysis/account.py:164`), 이미 보유면 `ALREADY_HELD` — 추가 매수 없음.
- **비중 반영 계산은 이미 있음**: 누적 수익률 = Σ(수익률 × slot_weight) ÷ slot_count(`account.py:351`), 성과 스냅샷 `used_slots` = Σslot_weight(`application/market_analysis/performance.py:60`), 컬럼 `ma_position.slot_weight NUMERIC(4,3)`.
- **prism-insight 비교** (저장소·공개 `dashboard_data.json` 확인, 코드 복사 금지 — AGPL):
  - 장부는 10슬롯 모의 계좌(`MAX_SLOTS = 10`), 업종 3종목·30% 한도.
  - 기본 `position_fraction = 1.0`, 약세장 반등 시험 매수만 0.5. 거래 기록 227건 중 211건이 1.0, 16건이 0.175~0.68.
  - 별도로 KIS 실계좌 주문(1회 매수 금액 `buy_amount_krw`) — 이번 범위 밖.

### 1.3 Related Documents

- prism 비교: `docs/research/prism-insight-comparison.md` (이번 기능은 §4 후보 목록 밖 — 완료 후 갱신 후보)
- 체제별 가격 조건: `docs/archive/2026-12/ma-regime-price-limits/`
- 판단표: `docs/archive/2026-12/ma-shadow-review/`
- 모드 패턴: `docs/archive/2026-12/ma-server-f1-f3/` (V117)

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 진입 비중 정책 (체제·경계 점수 → 비중·사유)
- [ ] 매수 판단: 게이트 통과 진입마다 `gate.sizing` 기록, live 면 `open_position` 에 비중 전달
- [ ] 저장소: `open_position(slot_weight=...)` 인자 (기본 1.000 — 기존 호출 불변)
- [ ] 설정: `position_sizing_mode`(off/shadow/live, 기본 shadow)·`reduced_slot_weight`(기본 0.50)·`sizing_score_margin`(기본 0), V118, 검증, API 스키마
- [ ] 프론트: 설정 카드(모드·비중·여유), 타입 동기화, 대시보드 보유 종목 비중 표시(1.0 이 아닐 때)
- [ ] shadow 장치 판단표에 비중 장치 행 (기록·해당=줄였을 진입 수)
- [ ] 실측: 과거 청산 거래를 정책으로 재계산해 "줄였다면" 누적 수익률·최대 낙폭 비교 (scratchpad 스크립트)

### 2.2 Out of Scope

- 실계좌·모의투자 주문 연동, 원 단위 원금·금액 표시 (사용자 선택에서 제외)
- 손절폭·시장 브리프 기준 축소 (사용자 선택에서 제외)
- 조건별 곱하기·조건별 다른 비중 (설정값 한 개로 결정)
- 비중 합계로 슬롯 세기 — 보유 한도는 지금처럼 종목 수로 센다 (0.5 종목도 1개)
- 추가 매수·분할 매수, 비중 확대(1.0 초과)
- 이미 보유한 포지션의 비중 소급 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 비중 정책: 체제가 `bear`·`strong_bear` 이면 사유 `REGIME_WEAK` | High | Pending |
| FR-02 | 경계 점수: 진입 게이트가 쓴 보정 점수(`effective_score`, live 시장 브리프 보정 포함)가 체제별 최소 점수 + `sizing_score_margin` 이하이면 사유 `SCORE_BOUNDARY` | High | Pending |
| FR-03 | 사유가 하나 이상이면 비중 = `reduced_slot_weight`, 없으면 1.000. 여러 사유여도 더 줄이지 않음 | High | Pending |
| FR-04 | 모드 off: 계산·기록 안 함. shadow: 게이트 통과 진입에 `gate.sizing`(비중·사유·모드) 기록, 실제 비중 1.000. live: 기록 + 포지션을 그 비중으로 저장 | High | Pending |
| FR-05 | 보유 한도(`NO_SLOT`)는 종목 수 기준 그대로 | High | Pending |
| FR-06 | 설정 검증: `reduced_slot_weight` 0.10~1.00(소수 2자리), `sizing_score_margin` 0~2 정수. V118 기본값 shadow·0.50·0 | High | Pending |
| FR-07 | 설정 API·프론트: 모드·비중·여유 저장·조회, 타입 동기화 | Medium | Pending |
| FR-08 | 판단표에 비중 장치 행 — 기록 수, 해당(줄였을 진입) 수. 추가 차단은 해당 없음 | Medium | Pending |
| FR-09 | 대시보드 보유 종목에 비중이 1.0 이 아니면 "0.5슬롯" 표시 | Low | Pending |
| FR-10 | 계산 실패(예외)는 진입을 막지 않는다 — 기록에 오류를 남기고 1.000 으로 진입 | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement |
|----------|----------|-------------|
| 호출 | 추가 LLM·MCP 호출 0 | 코드 |
| 하위 호환 | off·shadow 에서 진입 여부·저장 비중 불변 | 테스트 |
| 계산 | 누적 수익률·사용 슬롯은 기존 식 그대로 (비중만 달라짐) | 테스트 |
| 배포 | V118 미적용 시 설정 조회 실패 — 배포 V118 → 백엔드 → 프론트 | 이월 표 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~10, TDD (백엔드 pytest, 프론트 Vitest)
- [ ] 로컬 V118 적용, 실측
- [ ] PR 머지, 배포 순서 기록

### 4.2 Quality Criteria

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | 정책 단위 테스트(체제 5종·경계 점수·여유·브리프 보정 반영·복수 사유·비중 경계값) | pytest |
| SC-2 | off·shadow 에서 진입 여부와 저장 비중 1.000 불변, shadow 기록 100% | 테스트 |
| SC-3 | live 에서 slot_weight 저장 → 누적 수익률·used_slots 반영 | 테스트 |
| SC-4 | 설정 저장·검증·V118 왕복 | pytest + 로컬 DB |
| SC-5 | 판단표 비중 행·보유 비중 표시 | Vitest + 화면 |
| SC-6 | 과거 청산 거래 재계산: 해당 건수, 1슬롯 대비 누적 수익률·최대 낙폭 차이 산출 | scratchpad 스크립트 |
| SC-7 | 회귀 없음 | pytest·vitest |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 줄인 비중이 수익 종목을 줄여 누적 수익률이 낮아짐 | High | Medium | 기본 shadow, SC-6 재계산과 판단표 표본(20건 이상) 확인 후 live |
| 약세 체제 진입이 대부분이라 사실상 전체 축소 | Medium | Medium | 판단표 해당 비율로 확인, 비중·여유는 설정값 |
| 경계 점수 기준이 브리프 보정(shadow/live)과 어긋남 | Medium | Low | 게이트가 실제로 쓴 보정 점수를 그대로 받음(FR-02), 기록에 점수·최소 점수 남김 |
| live 전환 후 화면·수익률 해석 혼동 | Low | Medium | 보유 종목 비중 표시(FR-09), 기록에 모드 남김 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `ma_setting` | DB | V118: `position_sizing_mode`·`reduced_slot_weight`·`sizing_score_margin` 추가 (전 컬럼 COMMENT) |
| `MarketAnalysisSetting` | Domain | 필드 3개 추가 |
| `PositionRepository.open_position` | Port/Infra | `slot_weight` 인자 추가(기본 1.000) |
| 매수 판단 (`judgement.py`) | Application | 게이트 통과 후 비중 계산·기록·전달 |
| `shadow_review.DEVICES` | Domain | 비중 장치 추가 |
| 설정 API 스키마 | Interface | 필드 3개 |
| 프론트 설정 탭·대시보드·타입 | UI | 입력 3개, 보유 비중 표시 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `ma_position.slot_weight` | CREATE | `account_repository.open_position` | 인자 기본값으로 불변 |
| `ma_position.slot_weight` | READ | `performance.PerformanceRecorder`, `queries`(누적 수익률), `judgement.render_account`(사용 슬롯), `query_repository`(대시보드) | live 에서 값만 달라짐 — 식 불변 |
| `ma_setting` | READ/UPDATE | `repositories` 매핑, `market_analysis_router` 설정 API, `setting_validation` | 필드 추가 — 매핑 누락 시 기본값 |
| `ma_decision.gate` | READ | `shadow_review.summarize_devices`, 미진입 사유 카드 | 새 키 `sizing` — 키 없는 행은 세지 않음 |
| `EntryGatePolicy.check` | — | 변경 없음 (비중은 게이트 통과 후 별도 정책) | 없음 |

### 6.3 Verification

- [ ] 기존 매수 판단 테스트 통과 (off·shadow 불변)
- [ ] `test_migration_ddl_comments` 통과
- [ ] 판단표·설정 탭 기존 테스트 통과

---

## 7. Architecture Considerations

- 레벨: 기존 Thin DDD. 비중 결정은 domain 정책(순수 함수), application 은 모드에 따라 기록·전달만.
- 게이트(`EntryGatePolicy`)는 진입 여부, 비중 정책은 진입 크기 — 책임을 나눈다. Design 에서 A(게이트 결과에 비중 포함)·B(별도 정책 모듈)·C(account.py 안 작은 정책 클래스) 비교.
- 모드 문자열은 기존 `*_mode` 와 같은 off/shadow/live.

## 8. Convention Prerequisites

- DDL 전 컬럼 COMMENT, SQLAlchemy `comment=` 동일 반영
- 함수 40줄·if 중첩 2단계 제한 — `judgement.py` 진입 메서드가 길어 비중 처리를 헬퍼로 분리
- 프론트 런타임 상수는 `src/types/*.ts`, 테스트는 MSW
- worktree `../wt/ma-position-sizing` 에서 작업, idt_front node_modules 는 junction

## 9. Next Steps

1. `/pdca design ma-position-sizing` — 설계안 3개 비교
2. worktree 생성 후 Do (module 분할)
3. 과거 청산 거래 재계산(SC-6)으로 live 판단 재료 준비

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 최초 작성 (현재 상태 확인·prism 비교·사용자 결정 반영) | 배상규 |
