# ma-high-position Planning Document

> **Summary**: 판단가가 최근 250봉 고점에서 크게 내려온 종목의 신규 매수를 체제별 기준(%)으로 가려내는 게이트를 만든다. 기본은 shadow(기록만)이고, 진입부 함수 `_gate_and_enter` 를 먼저 나눈다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-25
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4.3 5번

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 고점에서 크게 빠진 종목도 점수·가격 조건만 맞으면 진입할 수 있다. 고점 대비 위치는 이미 계산하지만(`gate.levels.high_n`) 판정에는 쓰지 않고, 이 조건이 우리 기록에서 유효한지도 아직 모른다. |
| **Solution** | 판단가 ÷ 최근 250봉 고점이 체제별 기준보다 낮으면 '막힘 대상'으로 판정한다. 기본 기준은 중립·약세·강한 약세 70%, 강세 둘은 판정 안 함. 모드 `high_position_mode`(off/shadow/live, 기본 shadow, V125). 게이트를 넣기 전에 `_gate_and_enter`(196줄)를 동작 변경 없이 나눈다. |
| **Function/UX Effect** | 매수 기록에 `gate.high_position` 이 쌓이고 판단 장치 표·사후 추적 카드에 행이 생긴다. 설정 탭에서 모드와 체제별 기준을 바꾼다. shadow 에서는 진입 결정이 바뀌지 않는다. |
| **Core Value** | 효과가 있는지 모르는 규칙을 바로 적용하지 않고, 막힘 대상과 비대상의 이후 수익률을 비교해 live 여부를 정한다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 고점에서 크게 내려온 종목의 진입을 거를 장치가 없고, 거르는 것이 맞는지 판단할 기록도 없다 |
| **WHO** | 시장 분석 운영자(P2) — 판단 장치 표와 사후 추적 카드를 보고 live 여부를 정하는 사람 |
| **RISK** | ① 과거 재현에서 효과가 10거래일에서만 보임 ② 기준 70%면 판단의 69%가 막힘 대상 ③ 함수 분리 중 기존 게이트 동작이 바뀜 |
| **SUCCESS** | 분리 전후 판단 결과 동일, off·shadow 판단 불변, live 차단, 재현 스크립트와 구현 판정 일치, 실회차 기록 |
| **SCOPE** | 진입부 함수 분리 → 도메인 판정 → 판단 연결 → 설정·V125·API → 프론트 → 과거 재현·실측 |

---

## 1. Overview

### 1.1 Purpose

고점 대비 위치를 코드로 판정해 기록하고, 근거가 쌓이면 설정만 바꿔 진입 조건으로 쓸 수 있게 한다.

### 1.2 Background

- prism 은 강세가 아닌 체제에서 고점 대비 위치가 낮은 종목을 새로 사지 않는다. 구조만 참고하고 기준값은 우리 기록으로 정한다(AGPL).
- 로컬 매수 판단 122건(2026-11-26~12-23)을 2026-12-25 에 재현했다. 고점은 `gate.levels.high_n` 59건, 저장된 일봉(`ma_evidence`) 55건에서 얻었고 8건은 알 수 없었다. 두 출처가 모두 있는 59건은 값이 전부 같았다. 같은 날 같은 종목을 하나로 합치면 107건이다.

지수 대비 수익률 중앙값(%p, 괄호는 측정 건수):

| 기준 | 막힘 대상 | 5거래일 미만 / 이상 | 10거래일 미만 / 이상 |
|---|---|---|---|
| 60% | 56/107 (52%) | −3.2 (51) / −3.4 (41) | −2.6 (48) / +4.3 (29) |
| **70%** | 74/107 (69%) | −3.2 (68) / −4.4 (24) | −2.0 (60) / +5.2 (17) |
| 75% | 79/107 (74%) | −3.2 (71) / −4.2 (21) | −1.6 (63) / +7.1 (14) |

기준 70% 의 체제별 결과:

| 체제 | 막힘 대상 | 5거래일 미만 / 이상 | 10거래일 미만 / 이상 |
|---|---|---|---|
| 중립 | 47/70 | −3.4 (41) / −2.4 (14) | −3.5 (36) / +8.5 (10) |
| 강한 약세 | 24/31 | −3.2 (24) / −12.0 (7) | +0.7 (24) / +4.3 (7) |
| 약세 | 3/6 | −0.5 (3) / −6.8 (3) | 측정 없음 |

**해석의 한계**

- 5거래일에서는 차이가 없거나 반대다. 효과는 10거래일에서만 보인다.
- '이상' 쪽 표본이 작고 기간이 한 달 안쪽이라 판단끼리 독립이 아니다. 이 표로 live 를 결정하지 않는다.
- 일봉을 새로 계산한 기록 중 20건은 저장된 봉이 120개라 250봉 고점보다 낮게 잡혔을 수 있다.

### 1.3 사용자 결정 (2026-12-25)

| 항목 | 결정 |
|---|---|
| 진행 여부 | 효과가 약하다는 재현 결과를 확인하고 shadow 로 진행 |
| 적용 체제 | 체제별 기준값. 비운 체제는 판정하지 않음 |
| 시작 기준 | 70% |
| 함수 분리 | 같은 PR 의 첫 커밋으로 분리 |

### 1.4 Related Documents

- 비교 문서: `docs/research/prism-insight-comparison.md` §1·§4.3
- 같은 모양의 게이트: `docs/archive/2026-12/ma-extra-confirmation/`, `docs/archive/2026-12/ma-distribution-days/`
- 판단 장치 표: `docs/archive/2026-12/ma-shadow-review/`
- 사후 추적: `docs/archive/2026-12/ma-outcome-tracking/`
- 동시에 진행 중: `ma-level-fill-outcome` (V124, 사후 추적 쪽)

---

## 2. Scope

### 2.1 In Scope

- [ ] `_gate_and_enter` 를 단계별 함수로 분리 (동작 변경 없음, 별도 커밋)
- [ ] domain: 고점 대비 위치 판정 (비율, 체제별 기준, 막힘 대상 여부)
- [ ] 매수 판단 연결: shadow 기록, live 사유 `HIGH_POSITION`, 예외 시 기록만
- [ ] 설정: `high_position_mode`, `high_position_by_regime`, V125
- [ ] 설정 API 와 프론트 타입 동기화, 설정 카드, 판단 근거 한 줄, 사유·장치 라벨
- [ ] 판단 장치 표에 GATE 장치 추가 (사후 추적 카드의 장치 비교는 GATE 종류를 자동으로 포함)
- [ ] 과거 기록 재현: 구현한 판정 함수로 §1.2 표를 다시 계산
- [ ] 비교 문서 §1(사후 추적·고점 대비 위치 행)·§4.3 5번·§5 갱신

### 2.2 Out of Scope

- live 전환 결정 (20거래일 결과가 쌓인 뒤)
- 과거 판단 기록(`ma_decision.gate`)을 고쳐 쓰는 소급 저장
- 매수 지침 문장 변경, 매도 판단
- 판단 장치 표의 '적용 건수' 열 (별도 후보)
- 비교 문서 §4.3 1·2번 완료 표시 (`ma-level-fill-outcome` 에서 반영)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | `_gate_and_enter` 를 시세 없음 처리·게이트 조립·진입 처리로 나눈다. 저장되는 gate 기록·사유·호출 순서·잠금 범위가 분리 전과 같다 | High | Pending |
| FR-02 | 비율 = 판단 시점 현재가 ÷ 최근 250봉 고점 × 100. 비율 < 기준이면 막힘 대상, 같으면 통과 | High | Pending |
| FR-03 | 기준은 `high_position_by_regime`(체제 → %). 기본 neutral·bear·strong_bear = 70, 강세 둘은 비움. 비운 체제는 판정·기록하지 않는다 | High | Pending |
| FR-04 | 모드 `high_position_mode`: off 는 기록 없음, shadow 는 기록만, live 는 막힘 대상이면 `HIGH_POSITION` 사유로 진입을 막는다. 기본 shadow | High | Pending |
| FR-05 | 고점이나 시세를 모르거나 봉 수가 모자라면 막지 않고 `error` 만 기록한다. 최소 봉 수는 200(Design 에서 사용자 결정, `judgement_params` 로 조정) | High | Pending |
| FR-06 | 기록 `gate.high_position`: mode·regime·pct·high·bars·threshold·would_block. 정상 기록에는 `error` 키를 두지 않는다(판단 장치 표가 키 존재로 오류를 셈) | High | Pending |
| FR-07 | 판정 중 예외는 진입을 막지 않고 기록만 남긴다 | High | Pending |
| FR-08 | live 사유는 기존 `extra_reasons` 로 전달해 브리프 보정·가격 후보의 가정 판정에도 같이 들어간다 | Medium | Pending |
| FR-09 | 설정 API·프론트에서 모드와 체제별 기준을 조회·저장한다. 범위(예: 30~95)와 체제 이름을 검증하고, 비운 값은 '판정 안 함'으로 저장한다 | Medium | Pending |
| FR-10 | 판단 근거 한 줄, 미진입 사유 라벨, 판단 장치 표 행을 표시한다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 결정성 | 같은 시세·일봉·설정이면 같은 결과 | 단위 테스트 |
| 비용 | 추가 MCP·LLM 호출 0 | 호출 수 테스트 |
| 호환 | off·shadow 에서 판단 결과와 프롬프트 불변 | 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

| ID | Criteria | 확인 |
|----|----------|------|
| SC-1 | 분리 커밋에서 기존 매수 판단 테스트가 수정 없이 통과하고, 나눈 함수가 각 40줄 이하 | pytest |
| SC-2 | 판정 단위 테스트: 기준 바로 아래·같음·위, 체제 비움, 고점·시세 없음, 봉 부족 | pytest |
| SC-3 | off·shadow 에서 판단 결과 불변 | pytest |
| SC-4 | live 에서 막힘 대상은 `HIGH_POSITION` 으로 미진입, 비대상은 통과 | pytest |
| SC-5 | 구현한 판정 함수로 과거 기록을 재현해 Design §1.3 의 200봉 행과 일치 (판정 87, 막힘 대상 60, 봉 부족 20) | 재현 스크립트 |
| SC-6 | 설정 카드·판단 근거·판단 장치 표 표시 | vitest + 화면 |
| SC-7 | 평일 장중 회차에서 shadow 기록 확인 | 실회차 |
| SC-8 | 기존 상시 실패 외 새 실패 0 | pytest·vitest |

### 4.2 live 전환을 검토할 조건

이번 작업의 완료 조건이 아니라 이후 판단 기준이다.

- 막힘 대상과 비대상이 각각 20거래일 측정 20건 이상
- 10·20거래일 모두에서 막힘 대상의 지수 대비 중앙값이 비대상보다 낮음
- 위 결과가 한 체제에서만 나오면 그 체제의 기준만 남김

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 조건에 효과가 없음 (5거래일에서는 차이 없음) | 중 | 높음 | shadow 로만 시작. §4.2 조건을 못 채우면 off 로 두거나 제거 |
| 기준 70%면 대부분 막혀 live 에서 진입이 더 줄어듦 | 높음 | 높음 | 체제별 기준을 따로 조정. 판단 장치 표의 추가 차단 수를 함께 확인 |
| 함수 분리로 기존 게이트 동작이 바뀜 | 높음 | 낮음 | 분리만 담은 커밋, 기존 테스트 무수정 통과, gate 기록 키와 순서 비교 |
| 상장 기간이 짧은 종목은 250봉 고점의 뜻이 다름 | 중 | 중 | 봉 수를 기록하고 최소 봉 수 미만은 판정하지 않음 |
| 급등 뒤 하락한 종목은 고점이 한 번의 급등에 좌우됨 | 중 | 중 | 고점 값을 기록해 표본에서 확인 |
| V 번호·비교 문서가 `ma-level-fill-outcome` 과 충돌 | 중 | 중 | 저쪽 V124, 이쪽 V125. 이쪽이 먼저 병합되면 배포 전 적용 순서를 다시 맞춤. 비교 문서는 고치는 줄을 나눔 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `judgement._gate_and_enter` | 코드 | 단계별 함수로 분리, 새 판정 연결 |
| `ma_setting` | DB (V125) | `high_position_mode` VARCHAR(8) 기본 shadow, `high_position_by_regime` JSON NULL(NULL 이면 기본값) |
| 설정 API | API | 요청·응답에 두 필드 추가 |
| `ma_decision.gate` | JSON | 새 키 `high_position` |
| `shadow_review.DEVICES` | 코드 | GATE 장치 하나 추가 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `_gate_and_enter` | 호출 | `judgement.__call__` | 인자와 결과 불변 |
| `ma_setting` | READ/WRITE | `repositories.py`, `market_analysis_router.py` | 필드 추가. V125 미적용이면 설정 조회 실패 |
| `ma_decision.gate` | READ | 미진입 사유 집계, 판단 근거 화면 | 새 사유 라벨 필요 |
| `DEVICES` | READ | 판단 장치 표, `outcome_stats._devices` | 행 추가. 장치 수를 고정한 테스트 갱신 |
| 설정 응답 타입 | READ | `types/marketAnalysis.ts`, `SettingsTab.tsx`, 목 데이터 | 타입 동기화 |

### 6.3 Verification

- [ ] 모델과 마이그레이션 일치 테스트에 V125 추가
- [ ] 기존 게이트·판단 장치 표·사후 추적 테스트 통과
- [ ] 프론트 사유·장치 라벨 확인

---

## 7. Architecture Considerations

### 7.1 Project Level

기존 구조(도메인 → 애플리케이션 → 인프라 → API)를 따른다. 새 외부 의존성은 없다.

### 7.2 Key Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 비율의 분자 | 마지막 봉 종가 / 판단 시점 현재가 | 판단 시점 현재가 | 다른 진입 게이트와 같은 가격. 과거 재현도 `price_at_decision` 을 씀 |
| 고점 | 종가 최고 / 장중 고가 최고 | 장중 고가 최고 | 이미 계산해 저장하는 `high_n` 과 같음 |
| 기준 저장 | `judgement_params` / 체제별 JSON | 체제별 JSON | 체제별 조정과 '판정 안 함' 표현이 필요 (사용자 결정) |
| 기존 `near_high_pct` 95 | 재사용 / 분리 | 분리 | 저쪽은 모멘텀 신호용 기준이라 뜻이 다름 |

### 7.3 예상 파일

```
idt/src/domain/market_analysis/high_position.py            (신규) 판정
idt/src/application/market_analysis/high_position_check.py (신규) 모드·기록 조립
idt/src/application/market_analysis/judgement.py           분리 + 연결
idt/src/domain/market_analysis/{setting,setting_validation,shadow_review}.py
idt/src/infrastructure/market_analysis/{models,repositories}.py
idt/src/api/routes/market_analysis_router.py
idt/db/migration/V125__ma_setting_high_position.sql
idt_front/src/{types,utils}/marketAnalysis.ts, pages/MarketAnalysisPage/SettingsTab.tsx
```

---

## 8. Convention Prerequisites

- [ ] 테스트 먼저 작성 (pytest, Vitest)
- [ ] 함수 40줄 이하, 기준값 하드코딩 금지
- [ ] 마이그레이션은 한 줄 COMMENT 형식
- [ ] 백엔드 스키마 변경 시 프론트 타입 동기화
- [ ] prism 문장·코드·수치표를 옮기지 않음
- 새 환경 변수 없음

---

## 9. Next Steps

1. [ ] `/pdca design ma-high-position` — 함수 분리 방식 3안 비교, 최소 봉 수 결정
2. [ ] 구현: 분리 커밋 → 판정·연결 → 설정·V125 → 프론트
3. [ ] 과거 재현 대조, 로컬 V125 적용
4. [x] 병합 뒤 평일 장중 회차와 화면 확인 (2026-12-29, 회차 #1590)

배포 순서: V125 → 백엔드 → 프론트. 매수 지침과 MCP 서버 변경은 없다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-25 | 최초 작성 — 과거 107건 재현, 사용자 결정 4건 반영 | 배상규 |
| 0.2 | 2026-12-26 | 봉 수 오기(100→120) 수정, 최소 200봉에 맞춰 SC-5 기준 변경 | 배상규 |
