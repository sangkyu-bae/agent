# ma-level-fill-outcome Planning Document

> **Summary**: 서버가 채웠을 목표가·손절가에 실제로 닿았는지를 사후 추적에 넣어, 가격 후보 장치를 live 로 바꿀지 판단할 숫자를 만든다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-25
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 사후 추적은 `ma_decision` 의 목표가·손절가 열만 읽는다. shadow 에서 서버가 채웠을 값은 `gate.level_candidates.fill` 에만 있어, 그 값이 맞았는지 볼 방법이 없다. |
| **Solution** | 사후 추적 갱신이 채움 값을 읽어 "채운 가격 기준 도달"을 따로 측정해 저장한다. 12월에 가격이 비었던 12건은 저장된 일봉으로 채움 값을 계산해 같이 넣는다. |
| **Function/UX Effect** | 사후 추적 카드에 채운 가격 기준 도달 건수(목표가 먼저·손절가 먼저·둘 다·없음)와, 가격 조건 통과·미통과 그룹의 5·10·20거래일 수익률이 나란히 보인다. |
| **Core Value** | 가격 후보 장치의 live 전환을 추정이 아니라 기록으로 정한다. 판단 기록과 진입 규칙은 바꾸지 않는다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 로 남긴 채움 값이 사후 추적과 이어지지 않아 live 전환 근거가 없다 (ma-missing-price-levels 분석 G-2) |
| **WHO** | 시장 분석의 판단 장치를 shadow 에서 live 로 바꿀지 정하는 관리자 |
| **RISK** | 표본이 14건 안팎으로 작다 · 끝난 판단은 다시 측정하지 않아, 12건이 20거래일을 채우기 전에 넣지 않으면 빠진다 |
| **SUCCESS** | 채움 값이 있는 판단 전부에 채운 가격 기준 도달이 저장된다 · 기존 도달·수익률 값은 한 건도 바뀌지 않는다 |
| **SCOPE** | 채움 값 읽기 → 도달 측정·저장(V124) → 집계·카드 표시 → 과거 12건 소급. live 전환 결정과 판단 지침 수정은 제외 |

---

## 1. Overview

### 1.1 Purpose

가격 후보 장치(`level_candidates_mode`)가 채웠을 가격이 이후 주가에서 어떻게 됐는지를 측정한다. 측정만 한다. 진입·보류 판정과 판단 기록은 그대로 둔다.

### 1.2 Background

로컬 기록(2026-12-25 조회)이다.

| 구분 | 건수 | 상태 |
|---|---|---|
| `gate.level_candidates` 기록이 있는 매수 판단 | 3 (회차 #1524) | 채움 2건(목표가 1·손절가 1), 둘 다 가격 조건 미통과. 사후 추적 행은 아직 없음 |
| 12월 1~11일 가격 누락 판단 | 12 | 후보 기록 없음(기능 이전). 사후 추적은 모두 `tracking`, 도달 값 없음 |

- 사후 추적의 도달 판정(`outcome._reach`)은 목표가 > 판단가 > 손절가가 모두 있을 때만 한다. 가격이 빈 판단은 `no_levels` 로 세고 끝난다.
- shadow 에서는 판단 값을 바꾸지 않으므로 채움 값이 `ma_decision` 열에 들어가지 않는다. live 에서 실제로 적용된 판단은 열에 들어가 기존 도달 판정을 그대로 받는다.
- 12건은 ma-missing-price-levels Design 에서 판단 당시 일봉으로 다시 계산했다. 12건 모두 후보가 나왔고, 가격 조건을 통과한 것은 1건(73번)이었다. 이 계산 결과는 문서에만 있고 DB에는 없다.
- 12건의 기준일은 12월 1~11일이다. 20거래일은 12월 30일 무렵부터 차례로 찬다. 사후 추적은 끝난(`done`) 판단을 다시 측정하지 않는다.
- 12월 14일 이후 가격 누락은 회차 #1524 의 2건뿐이다. 새 표본은 천천히 쌓인다.

live 전환 판단 기준은 ma-missing-price-levels 이월 항목에 "`price_ok` 건수와 보류 종목의 5·10·20거래일 수익률"로 적혀 있다. 이번 작업이 그 두 숫자를 한 화면에 낸다.

### 1.3 Related Documents

- 이월 항목: `docs/archive/2026-12/_INDEX.md` (ma-missing-price-levels, 분석 G-2)
- 가격 후보: `docs/archive/2026-12/ma-missing-price-levels/`
- 사후 추적: `docs/archive/2026-12/ma-outcome-tracking/`
- 비교 문서: `docs/research/prism-insight-comparison.md` §4.3 (순서 3 의 선행)
- 코드: `idt/src/domain/market_analysis/outcome.py`, `outcome_stats.py`, `idt/src/application/market_analysis/outcome_updater.py`, `level_candidates_check.py`

---

## 2. Scope

### 2.1 In Scope

- [ ] 사후 추적 대상에 채움 값(`gate.level_candidates.fill`)을 같이 읽기
- [ ] 채운 쪽은 채움 값, 나머지 쪽은 판단 값으로 조합한 가격으로 도달을 따로 측정
- [ ] 측정 결과를 `ma_decision_outcome` 에 저장 (V124 — 채움 목표가·손절가·도달·도달일)
- [ ] 과거 12건: 판단 당시 저장된 일봉으로 채움 값을 계산해 사후 추적 쪽에만 저장
- [ ] 채움 값이 새로 생긴 판단은 이미 끝났어도 한 번 다시 측정
- [ ] 집계 API(`/decisions/outcome-stats`)에 채움 결과 추가 — 도달 건수, 가격 조건 통과·미통과 그룹 수익률
- [ ] 사후 추적 카드에 표시
- [ ] 비교 문서 §4.3 에 순서 1·2 완료와 이번 작업 반영

### 2.2 Out of Scope

- 가격 후보 장치의 live 전환 결정 — 이 작업의 결과를 보고 따로 정한다
- 매수 판단 지침 수정(가격을 못 정해도 skip 하지 않게) — 별도 후보
- `ma_decision` 의 목표가·손절가·`gate` 소급 수정 — 판단 기록은 건드리지 않는다
- 관심종목 목록 표에 줄마다 표시 (사용자 결정 2026-12-25: 카드까지만)
- 11월의 둘 다 없음 25건 — 원인 기록이 없고 판단 당시 일봉 저장 여부도 확인되지 않았다
- 후보 계산 규칙(양쪽 3봉·1% 묶음) 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 사후 추적 갱신은 판단마다 채움 값을 읽는다. 채움 값이 없거나 기록이 오류면 채움 측정을 하지 않는다 | High | Pending |
| FR-02 | 채움 측정에 쓰는 가격은 채운 쪽은 채움 값, 나머지 쪽은 판단이 정한 값이다. 조합한 뒤에도 한쪽이 비거나 목표가 > 판단가 > 손절가가 아니면 판정하지 않는다 | High | Pending |
| FR-03 | 도달 판정 규칙은 기존과 같다 — 기준일 다음 날부터, 먼저 닿은 쪽, 같은 날 둘 다면 `both`, 수정주가 보정 적용 | High | Pending |
| FR-04 | 채움 측정 결과(채움 목표가·손절가·도달·도달일)를 `ma_decision_outcome` 에 기존 열과 별도로 저장한다. 기존 `reach`·수익률 열은 바꾸지 않는다 | High | Pending |
| FR-05 | 과거 12건은 판단 당시 저장된 일봉(`ma_evidence`)으로 구현 함수(`find_candidates`·`fill_levels`)를 돌려 채움 값을 만든다. 결과는 사후 추적 쪽에만 저장하고 출처(소급)를 구분해 둔다 | High | Pending |
| FR-06 | 소급은 한 번 실행하는 명령으로 둔다. 다시 실행해도 값이 같고 행이 늘지 않는다 | High | Pending |
| FR-07 | 채움 값이 있는데 채움 측정이 아직 없는 판단은 `done` 이어도 다시 측정 대상에 넣는다. 측정이 끝나면 다시 넣지 않는다 | High | Pending |
| FR-08 | 집계 응답에 채움 블록을 추가한다 — 채움 판단 수, 도달 건수(목표가·손절가·둘 다·없음·대기·판정 불가), 가격 조건 통과·미통과 그룹의 고른 기간 수익률(평균·중앙값·상승 비율·표본 수) | High | Pending |
| FR-09 | 소급분의 가격 조건 통과 여부는 저장된 기록이 없으므로, 소급 때 구현된 가격 검사로 계산해 같이 저장한다 | Medium | Pending |
| FR-10 | 표본이 기준(20건) 미만이면 카드에 표본 부족을 표시한다 (기존 `sample_short` 와 같은 방식) | Medium | Pending |
| FR-11 | 사후 추적 카드에 "서버 후보로 채웠다면" 영역을 추가한다. 채움 판단이 0건이면 영역을 숨긴다 | Medium | Pending |
| FR-12 | live 에서 실제로 적용된 판단(`applied=true`)은 채움 측정과 기존 측정이 같은 값이다. 집계에서 두 번 세지 않는다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | 채움 측정은 이미 받은 일봉으로 한다. 종목당 KIS 호출 수가 늘지 않는다 | 호출 수 테스트 |
| Reliability | 채움 값이 이상해도(문자열 아님·음수·순서 어긋남) 기존 측정은 저장된다 | 예외·경계 테스트 |
| Compatibility | 채움 값이 없는 판단의 저장 값이 변경 전과 같다 | 로컬 109건 전후 대조 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 채움 값이 있는 판단(회차 #1524 의 2건 + 소급 12건)에 채움 측정이 저장된다. 판정하지 못한 건은 사유가 구분된다
- [ ] SC-2: 소급 12건의 채움 값이 ma-missing-price-levels Design §1.3 표와 같다
- [ ] SC-3: 채움 값이 없는 판단의 `reach`·수익률·상태가 변경 전과 한 건도 다르지 않다
- [ ] SC-4: 갱신과 소급을 다시 실행해도 값이 같다
- [ ] SC-5: 12건 중 2건 이상을 KIS 일봉과 손으로 대조해 도달·도달일이 맞다
- [ ] SC-6: `done` 이 된 판단에 채움 값을 뒤늦게 넣어도 한 번 측정되고, 그 뒤에는 대상에서 빠진다
- [ ] SC-7: 집계 응답의 채움 블록 숫자가 DB를 직접 센 값과 같다
- [ ] SC-8: 사후 추적 카드에서 도달 건수와 통과·미통과 수익률을 화면으로 확인한다

### 4.2 Quality Criteria

- [ ] 도메인 단위 테스트 (경계: 한쪽만 채움, 채운 뒤 순서 어긋남, 같은 날 둘 다, 거래정지, 20거래일 전)
- [ ] ruff·시장 분석 테스트 통과
- [ ] 프론트 eslint 통과, tsc 새 오류 없음

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 12건이 12월 30일 무렵부터 `done` 이 돼 측정 대상에서 빠진다 | High | High | FR-07 로 끝난 판단도 한 번 다시 측정한다. 일정이 늦어져도 표본을 잃지 않는다 |
| 표본이 14건 안팎이라 숫자가 우연일 수 있다 | High | High | 평균과 함께 건수·중앙값을 보이고 표본 부족을 표시한다. 문서에서 효과를 숫자로 약속하지 않는다 |
| 소급분은 판단 당시 서버가 실제로 남긴 값이 아니다 | Medium | High | 출처를 구분해 저장하고 카드에 소급 건수를 따로 적는다 |
| 판단 당시 일봉과 지금 일봉의 수정주가가 다르다 | Medium | Low | 채움 값은 판단 당시 가격이므로 기존 보정 계수를 그대로 곱한다. SC-5 대조에서 확인한다 |
| 채운 쪽과 판단 쪽을 섞으면 목표가 > 판단가 > 손절가가 깨질 수 있다 | Low | Low | 순서가 어긋나면 판정하지 않고 건수로 센다 (FR-02) |
| 끝난 판단을 다시 측정하면서 기존 값이 바뀐다 | Medium | Low | 확정 일봉만 쓰므로 값이 같아야 한다. SC-3 전후 대조로 확인한다 |
| `ma_evidence` 에 판단 당시 일봉이 없는 판단이 있다 | Low | Low | 그 판단은 소급하지 않고 건수로 보고한다 (12건은 Design 실측에서 모두 있었다) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `domain/market_analysis/outcome.py` | Domain | 채움 가격 조합과 도달 측정 (기존 `_reach` 재사용) |
| `domain/market_analysis/outcome_stats.py` | Domain | 채움 블록 집계 |
| `domain/market_analysis/outcome_run.py` | Domain | 대상·저장 초안에 채움 값 |
| `application/market_analysis/outcome_updater.py` | Application | 채움 측정 호출, 끝난 판단 재측정 대상 |
| `infrastructure/market_analysis/outcome_repository.py` | Infrastructure | 대상 조회에 `gate` 채움 값, 새 열 저장 |
| `ma_decision_outcome` 테이블 | DB (V124) | 채움 목표가·손절가·도달·도달일·출처·가격 조건 통과 열 |
| 소급 명령 | Script | 12건 채움 값 계산·저장 (한 번 실행) |
| `GET /decisions/outcome-stats` 응답 | API | 채움 블록 추가 |
| 사후 추적 카드 | Frontend | "서버 후보로 채웠다면" 영역 |
| `docs/research/prism-insight-comparison.md` | Docs | §4.3 진행 반영 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `ma_decision_outcome` | READ | `outcome_rows` → `summarize_outcomes` → 사후 추적 카드 | 열 추가. 기존 필드는 그대로 |
| `ma_decision_outcome` | READ | 관심종목 목록의 결과 열(`outcome_view`) | 영향 없음 |
| `ma_decision_outcome` | WRITE | `OutcomeUpdater` → `save` | 새 열을 같이 쓴다. 기존 열 값은 같아야 한다 |
| `OutcomeStore.targets` | READ | 갱신 대상 선정 | 조건 추가(끝났지만 채움 측정이 없는 판단). 대상 수가 한 번 늘었다 줄어든다 |
| `gate.level_candidates` | READ | 미진입 사유 카드·판단 장치 표·판단 근거 | 읽기만 추가. 기록 형식은 바꾸지 않는다 |
| `outcome-stats` 응답 | READ | 프론트 훅·타입(`src/types/marketAnalysis.ts`) | 필드 추가. 타입 동기화 필요 |

### 6.3 Verification

- [ ] 채움 값이 없는 109건의 저장 값 전후 대조
- [ ] 갱신 대상 수가 재측정 뒤 원래대로 돌아오는지 확인
- [ ] 모델과 마이그레이션 일치 테스트에 V124 추가
- [ ] 프론트 타입과 응답 필드 일치

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

기존 구조(DDD 계층, FastAPI + React)를 그대로 따른다. 새 계층이나 프레임워크는 없다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 과거 12건 | 포함 / 새 기록만 | 포함 | 새 기록만으로는 표본이 2건이다 (사용자 결정 2026-12-25) |
| 표시 범위 | 도달 건수만 / 도달 + 수익률 비교 / 목록 줄까지 | 도달 + 수익률 비교 | live 전환에 필요한 두 숫자가 다 나온다 (사용자 결정 2026-12-25) |
| 소급 값 저장 위치 | `ma_decision.gate` / 사후 추적 테이블 | 사후 추적 테이블 | 판단 기록은 당시 사실만 담는다. 나중에 계산한 값을 섞지 않는다 |
| 측정 시점 | 갱신 때 저장 / 조회 때 계산 | 갱신 때 저장 | 조회 때는 일봉이 없다. 기존 도달도 갱신 때 저장한다 |
| 끝난 판단 | 다시 측정 안 함 / 채움 측정이 없으면 한 번 | 한 번 다시 측정 | 일정과 무관하게 표본을 지킨다 |

저장 열 구성과 소급 명령의 형태(스크립트·관리 API)는 Design 에서 정한다.

### 7.3 Clean Architecture Approach

- 채움 가격 조합과 도달 판정은 도메인 순수 함수로 둔다. 기존 `_reach` 를 가격만 바꿔 다시 쓴다.
- 갱신 서비스는 이미 받은 일봉을 두 번 측정에 넘길 뿐, 새 조회를 하지 않는다.
- 집계는 저장된 값만 읽는다.

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `idt/CLAUDE.md`, `idt_front/CLAUDE.md`
- [x] TDD (pytest · Vitest), 함수 40줄·if 2단계, ruff
- [x] 모르는 값은 `None` — 0 으로 채우지 않는다 (사후 추적 원칙)
- [x] 프론트 상수·라벨은 `src/types/marketAnalysis.ts`
- [x] 마이그레이션은 한 줄 COMMENT 형식, 모델과 일치 테스트

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 채움 열 이름 | 없음 | `fill_*` 접두 등 열 이름과 출처 값 | High |
| 판정 불가 구분 | `no_levels` 한 가지 | 한쪽 비어 있음·순서 어긋남을 나눌지 | Medium |
| 카드 문구 | 없음 | "서버 후보로 채웠다면" 영역의 라벨 | Medium |

---

## 9. Next Steps

1. [ ] `/pdca design ma-level-fill-outcome` — 저장 구조와 소급 방식 3안 비교
2. [ ] 구현 (도메인 → 갱신·저장소·V124 → 소급 → 집계·화면)
3. [ ] 로컬 V124 적용, 소급 실행, 전후 대조

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-25 | 로컬 기록 조사와 사용자 결정 2건으로 초안 작성 | 배상규 |
