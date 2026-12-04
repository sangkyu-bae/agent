# ma-regime-price-limits Planning Document

> **Summary**: 진입 조건 중 체제와 상관없이 하나였던 최소 손익비·최대 손절폭을 체제별로 덮어쓸 수 있게 한다. 비어 있으면 지금 값(기본값)을 그대로 쓰므로 배포만으로는 판정이 바뀌지 않는다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §2.2 매수 "국면별 매트릭스(최소 점수·손익비·최대 손절·모멘텀·추가 확인)" — 최소 점수·모멘텀은 이미 체제별, 손익비·손절폭이 남은 차이

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 최소 점수·모멘텀 신호 수는 체제별로 정하는데, 손익비(2.0)·최대 손절폭(7%)은 강세장·약세장 모두 같다. 약세장에서 손익비를 더 엄하게 하거나 강세장에서 손절폭을 넓히려면 모든 체제 값을 함께 바꿔야 한다 |
| **Solution** | 설정에 `min_rr_by_regime`·`max_stop_pct_by_regime`(체제별 덮어쓰기, 빈 체제는 기본값)을 더한다. 진입 게이트·판단 기준 블록·진단 기록(필요 목표가)·미진입 사유 카드가 판단 시점 체제의 값을 쓴다 |
| **Function/UX Effect** | 설정 탭 진입 조건 카드에 체제 5개 × 두 값 입력칸(비우면 기본값). 판단 기준 블록의 진입 조건 줄이 그 체제 값으로 나온다. 기본값만 쓰면 화면·판정 모두 지금과 같다 |
| **Core Value** | prism 국면 매트릭스의 남은 두 항목을 설정으로 갖춘다. 값은 우리 표본으로 정하고(AGPL 수치 복사 금지), 배포 자체는 진입 수를 바꾸지 않는다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·최대 손절폭만 체제와 무관 — 국면별로 다르게 둘 수 없다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 한 값을 여러 곳(게이트·판단 기준·진단·카드)이 따로 읽어 체제 값과 어긋남, 최소 손절폭 > 체제별 최대 손절폭 설정, 이전 기록·카드 숫자 해석 변화 |
| **SUCCESS** | 빈 덮어쓰기 = 기존 판정과 동일, 체제 값이 게이트·판단 기준·진단·카드에 같은 값으로 쓰임, 검증 규칙, 설정 왕복, 화면 |
| **SCOPE** | 손익비·최대 손절폭 체제별 덮어쓰기. 최소 손절폭·섹터 한도·청산 규칙·기본값 변경·shadow 모드·추가 확인 규칙은 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

진입 가격 조건(손익비·최대 손절폭)을 체제별로 정할 수 있게 해, 점수·모멘텀과 같은 수준의 국면 대응을 갖춘다.

### 1.2 Background — 코드·로컬 (2026-12-04)

| 항목 | 값 |
|---|---|
| 체제별 설정 | `min_score_by_regime`(체제 5개 필수)·`min_momentum_by_regime`(JSON, NULL 이면 기본) |
| 단일 설정 | `min_rr` 2.00 · `max_stop_pct` 7.00 · `min_stop_pct` 2.00 (`ma_setting` DECIMAL 컬럼) |
| 읽는 곳 | `account.py` 가격 사유(`RR_BELOW_MIN`·`STOP_TOO_WIDE`), `criteria_block._conditions`(판단 기준 블록), `judgement.py` `diagnose_levels(min_rr)`(gate.levels 필요 목표가), `queries.entry_gate_stats` → `entry_diagnostics`(손익비 분포·what-if) |
| 로컬 기록 | 매수 77건 — 강한 하락 45·중립 32(다른 체제 없음). 손익비 있는 기록 44, 점수 통과 6 중 손익비 단독 차단 1·손익비+손절폭 3 |
| 마지막 마이그레이션 | V115 → 이번 V116 |

로컬 표본이 작아 체제별 값을 정할 근거는 아직 없다. 이번 사이클은 값을 정할 수 있는 설정을 만들고 기본값은 그대로 둔다.

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인 설정: `min_rr_by_regime`·`max_stop_pct_by_regime`(dict, 빈 체제는 단일 값), 조회 함수 하나(체제 → 실제 값)
- [ ] 검증: 체제 키 5종만, 값 범위는 단일 값과 같음, 체제별 최대 손절폭 ≥ 최소 손절폭
- [ ] 진입 게이트 가격 사유가 판단 체제 값을 씀
- [ ] 판단 기준 블록 진입 조건 줄이 체제 값을 씀
- [ ] 진단 기록 `gate.levels` 필요 목표가가 체제 손익비를 씀
- [ ] 미진입 사유 카드: 손익비 분포·가격 사유를 각 기록의 체제 값으로 셈, what-if 입력은 지금처럼 한 값(모든 체제에 같게)
- [ ] V116: JSON 컬럼 2개(NULL = 덮어쓰기 없음)
- [ ] 설정 API 왕복 + 프론트 타입·설정 탭 입력칸

### 2.2 Out of Scope

- 최소 손절폭 체제별, 섹터 한도·청산 규칙 체제별
- 기본값 변경, 체제별 권장값
- shadow 모드(기본값이 같아 배포 영향 없음)
- prism 의 "추가 확인" 규칙

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 설정에 `min_rr_by_regime: dict[str, Decimal]`·`max_stop_pct_by_regime: dict[str, Decimal]`, 기본 빈 dict | High |
| FR-02 | 체제의 실제 값 = 덮어쓰기에 있으면 그 값, 없으면 단일 값. 한 함수가 정하고 모든 소비처가 그 함수를 쓴다 | High |
| FR-03 | 진입 게이트 `RR_BELOW_MIN`·`STOP_TOO_WIDE` 가 판단 체제의 값으로 판정, 사유 문자열에 체제 표시(예: `RR_BELOW_MIN(1.83<2.50, strong_bear)`) — 덮어쓰기 없으면 지금 문자열 그대로 | High |
| FR-04 | 판단 기준 블록 진입 조건 줄이 체제 값 | Medium |
| FR-05 | `gate.levels` 필요 목표가·`min_rr` 가 체제 값 | Medium |
| FR-06 | 미진입 사유 카드: 손익비 '기준 이상' 수와 가격 사유 판정을 각 기록의 체제 값으로, what-if 는 입력값을 모든 체제에 적용 | Medium |
| FR-07 | 검증: 키는 체제 5종만, 손익비 0.5~10·손절폭 0.5~30, 체제별 최대 손절폭 < 최소 손절폭이면 오류 | High |
| FR-08 | V116 `ma_setting.min_rr_by_regime`·`max_stop_pct_by_regime` JSON NULL, 저장소 양방향 매핑 | High |
| FR-09 | 설정 API 응답·요청에 두 dict, 프론트 타입·목 데이터 | High |
| FR-10 | 설정 탭 진입 조건 카드: 체제별 두 값 입력칸, 비우면 기본값(자리표시로 기본값 표시) | Medium |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | 덮어쓰기가 비면 진입 판정·사유 문자열·LLM 입력·카드 숫자가 지금과 같음 |
| 규칙 | 도메인 순수 함수, 함수 40줄·if 2단계 |
| 호환 | 이전 설정 행(NULL)은 빈 덮어쓰기 |

---

## 4. Success Criteria

- [ ] SC-1: 조회 함수 표 테스트 — 덮어쓰기 없음·일부 체제·전부, 소비처 4곳이 같은 함수 사용
- [ ] SC-2: 무영향 — 빈 덮어쓰기에서 게이트 사유·판단 기준 블록·`gate.levels`·카드 결과가 기존 테스트 그대로 통과
- [ ] SC-3: 체제 값 적용 — 같은 가격이 강세장 통과·약세장 `RR_BELOW_MIN`, 판단 기준 줄·필요 목표가가 체제 값
- [ ] SC-4: 검증·저장 — 잘못된 키·범위·최소>최대 오류, V116 + 모델 일치 테스트, 설정 왕복
- [ ] SC-5: 화면 — 입력칸, 빈 값 = 기본값, 저장 요청 모양
- [ ] SC-6: 로컬 재현 — 로컬 77건에 체제 값(예: 강한 하락 손익비 2.5)을 넣어 카드 결과와 직접 계산이 같음
- [ ] SC-7: 시장 분석 테스트 묶음 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 소비처가 단일 값을 직접 읽어 체제 값과 어긋남 | High | Medium | 조회 함수 하나 + 단일 값 직접 읽기를 막는 검색 테스트(또는 리뷰 체크리스트) |
| 체제별 최대 손절폭이 최소 손절폭보다 작음 | Medium | Low | 검증 오류 |
| 기존 사유 문자열 파싱(카드·진단)이 체제 표시로 깨짐 | Medium | Medium | 덮어쓰기 없으면 문자열 불변, 체제 표시 추가 형식은 파서 테스트 |
| 이전 기록의 카드 숫자가 설정 변경 후 달라 보임 | Low | Medium | 카드는 현재 설정 기준임을 기존처럼 유지(기록 시점 값은 `gate.levels.min_rr` 에 남음) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| `MarketAnalysisSetting` | Domain | dict 2개 + 조회 함수 |
| `setting_validation` | Domain | 규칙 |
| `account.py` 가격 사유 | Domain | 체제 값 |
| `entry_diagnostics` | Domain | 행별 체제 값 |
| `criteria_block`·`judgement` | Application | 체제 값 |
| `queries.entry_gate_stats` | Application | 설정 전달 |
| ORM·저장소·V116 | Infrastructure | 컬럼 2개 |
| 라우터 | API | 두 dict |
| 타입·설정 탭·목 | Frontend | 입력칸 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `setting.min_rr` | 게이트·진단·카드·판단 기준 | 조회 함수 경유로 교체 |
| `setting.max_stop_pct` | 게이트·카드·판단 기준 | 같음 |
| 설정 API | 설정 탭 | 키 추가 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 대상 값 | 손익비+최대 손절 / 셋 다 / 손익비만 | **손익비 + 최대 손절폭** (사용자 결정) | 국면에 따라 달라질 값만, 최소 손절폭은 체제 무관 |
| 저장 | 체제별 덮어쓰기 / 5개 필수 dict | **덮어쓰기, 빈 체제는 기본값** (사용자 결정) | 기존 설정·what-if 그대로 동작 |
| 모드 | 바로 적용 / shadow | **바로 적용, 기본값은 지금과 같게** (사용자 결정) | 배포만으로 판정 불변, 값은 운영자가 정할 때만 |
| 진단·카드 | 판단 기록+카드 행별 / 판단 기록만 | **판단 기록은 체제 값, 카드는 행별 체제 값, what-if 는 한 값** (사용자 결정) | 카드 숫자가 실제 판정과 어긋나지 않게 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-regime-price-limits` (프론트 변경 → node_modules junction, 삭제 전 먼저 제거)
- 마이그레이션 **V116** (다른 진행 갈래 ma-round-stall-guard 는 마이그레이션 없음 확인)
- 지침 변경 없음 — 판단 기준 블록은 서버가 만드는 참고 자료(기본값이면 문구 불변)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`
- AGPL: prism 수치표를 옮기지 않음, 기본값 변경 없음

---

## 9. Next Steps

1. [ ] Design: 조회 함수 위치·이름, 사유 문자열 형식, 카드 계산 방식, 설정 탭 배치
2. [ ] `/pdca design ma-regime-price-limits`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 손익비+최대 손절폭 체제별 덮어쓰기·바로 적용(기본값 불변)·판단 기록 체제 값·카드 행별 (사용자 결정), 로컬 77건(강한 하락 45·중립 32) | 배상규 |
