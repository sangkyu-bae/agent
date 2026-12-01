# ma-entry-gate-diagnostics Planning Document

> **Summary**: 매수 미진입 사유를 체제·기간별로 집계해 화면에서 보고, 매수 기록 gate 에 가격 조건 진단(손익비 역산·돌파 필요·가격 비움 원인)을 shadow 로 남긴다. 진입 결정은 바꾸지 않는다
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 3 (§4.1 단계 2 — 4·7 진행 여부가 이 결과에 달림)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 목표가 = 가장 가까운 저항, 손익비 하한 2.0, 가격 없으면 미진입이라 신고가 근처 종목이 구조적으로 막힐 수 있다는 가설이 있다. 그러나 미진입 사유를 모아 볼 방법이 없고, 기록만으로는 "손익비 때문에 막혔는지", "저항이 없어서인지", "가격을 아예 안 냈는지"를 구분할 수 없다 |
| **Solution** | (1) 매수 기록 gate 에 가격 조건 진단을 남긴다 — 가격 비움 유형, 가격 재료 블록 유무·지지/저항 개수, 손익비 하한을 맞추는 데 필요한 목표가와 그 % 거리, 그 목표가가 N봉 최고가를 넘는지(돌파 필요), 신고가 근접 여부. (2) 기간·체제별 미진입 사유 분포와 "점수 통과 뒤 남은 사유", 손익비·손절폭 하한을 바꿨을 때 달라지는 판단 수(what-if)를 API 와 화면으로 보여준다 |
| **Function/UX Effect** | 운영자가 시장 분석 화면에서 "무엇이 진입을 막는가"를 숫자로 본다. 기준값(손익비 2.0·손절폭 7%)을 바꿀지, 목표가 규칙을 바꿀지, 가격을 비우는 지침 문제를 고칠지를 표본으로 판단한다 |
| **Core Value** | 규칙을 감으로 바꾸지 않는다. 진입 수를 줄이거나 늘리는 후속 항목(4 반복 손절·7 펀더 게이트·목표가 규칙)의 근거 데이터를 만든다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·목표가 규칙이 진입을 막는지 판단할 데이터가 없다. 2026-12-01 로컬 57건에서는 점수 미달이 주 원인이고 손익비만 남은 차단은 0건, 가격 둘 다 비움이 21건 |
| **WHO** | 시장 분석 운영자(P2) — 기준값·규칙 조정을 결정하는 사람 |
| **RISK** | 진단 계산이 진입 판정을 바꾸는 것, 기존 gate 키·화면 회귀, 표본이 약세장에 치우친 상태로 결론을 내리는 것 |
| **SUCCESS** | 진입 결정 불변(기존 테스트·판정 동일), 새 매수 기록에 진단 필드, 집계 API·화면이 로컬 57건 수치(점수 미달 49·손익비 단독 0 등)를 재현, what-if 계산이 저장된 rr·stop_pct 로 맞음 |
| **SCOPE** | 백엔드: 진단 계산(도메인) + gate 기록 + 집계 쿼리·API. 프론트: 집계 카드 1개. 규칙·기준값·지침 변경 없음, 마이그레이션 없음 |

---

## 1. Overview

### 1.1 Purpose

매수 미진입이 어떤 조건 때문인지 운영자가 직접 확인하고, 손익비·목표가 규칙을 바꿀지 판단할 근거를 쌓는다.

### 1.2 Background — 2026-12-01 로컬 집계 (읽기 전용 스크립트)

| 항목 | 값 |
|---|---|
| 매수 판단 | 57건 (2026-11-26 ~ 12-01), 진입 1 |
| 체제 | strong_bear 45, neutral 12 — 강세장 표본 없음 |
| SCORE_BELOW_MIN | 49 — 주 차단 요인 |
| 점수 통과 | 4건: 진입 1, RR_BELOW_MIN+STOP_TOO_WIDE 2, PRICE_LEVELS_MISSING 1 |
| 손익비만 남은 차단 | 0 |
| RR_BELOW_MIN / STOP_TOO_WIDE | 26 / 17 (모두 다른 사유와 겹침) |
| PRICE_LEVELS_MISSING | 23 — 목표가·손절가 둘 다 비움 21, 목표가만 비움 1, 손절가만 비움 1. #162(skip 이어도 가격 채우기) 이후 11-30 에도 9건 |
| 손익비 분포 (30건) | 중앙값 0.64, ≥2.0 4건 |

결론: 지금 표본으로는 가설을 확인할 수 없다. 가격 조건의 원인을 구분해 기록하고 집계 화면을 둬서, 강세장·점수 통과 표본이 쌓이면 판단한다.

### 1.3 Related Documents

- 비교·순서: `docs/research/prism-insight-comparison.md` §4·§4.1
- 진입 게이트·판단 기준: `docs/archive/2026-11/ma-judgement-criteria/`
- 시장 브리프 shadow 기록 선례(`gate.macro`): `docs/archive/2026-11/macro-sector-brief/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 가격 조건 진단 계산 (도메인, 순수 함수) — 저장된 판단 사실(`high_n`·`near_high_pct`)과 판단 가격(진입가·목표가·손절가)만 사용
- [ ] 매수 기록 `gate.levels` 에 진단 기록 (모든 매수 기록 — 진입·보류 모두)
- [ ] 집계 쿼리·API: 기간·체제 필터, 사유 분포, 점수 통과 뒤 남은 사유, 가격 비움 유형·원인, 손익비·손절폭 what-if
- [ ] 화면: 시장 분석 페이지에 "미진입 사유" 카드 (위치는 Design 에서 인사이트·관심종목 탭 중 결정)
- [ ] 프론트 타입·훅 (API 계약 동기화)

### 2.2 Out of Scope

- 진입 규칙·기준값(`min_rr`·`max_stop_pct`)·목표가 규칙 변경 — 이 데이터를 본 뒤 별도 사이클
- 대안 목표가 규칙(ATR 배수 등) — 역산 측정만 한다 (사용자 결정)
- 매수 지침 수정 — 가격 비움 원인이 "재료 있는데 비움"으로 나오면 별도 사이클
- 과거 기록 소급 진단(백필) — 집계는 과거 행에 진단 필드가 없으면 "진단 없음"으로 센다. 기존 필드(reasons·rr·stop_pct)로 계산 가능한 집계는 과거 행도 포함
- DB 마이그레이션 (gate JSON 키 추가)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 가격 비움 유형: `none`(둘 다 있음) · `both` · `target_only`(목표가만 비움) · `stop_only` | High |
| FR-02 | 가격 재료 진단: 매수 판단 입력의 `[기술적 분석 섹션 — 가격 수준 재료]` 블록이 "데이터 없음"인지, 그 안의 지지·저항 가격 개수(추출 가능한 범위) | High |
| FR-03 | 손익비 역산: 손절가가 있으면 `required_target = price + min_rr × (price − stop)` 과 현재가 대비 % 를 기록. 목표가가 있으면 실제 목표가와의 차이 % | High |
| FR-04 | 돌파 필요: `required_target > high_n` 이면 `breakout_needed=true`. 신고가 근접(`near_high_pct ≥ 설정 기준`) 여부도 함께. 판단 사실이 없으면 null | High |
| FR-05 | `gate.levels` 에 FR-01~04 를 기록. 진입 판정(`EntryGatePolicy.check`) 결과·사유는 바꾸지 않는다 | High |
| FR-06 | 집계 API — 기간(기본 최근 14일)·체제·장중 미확정 포함 여부 필터. 반환: 매수 판단 수·진입 수, 사유별 건수(사유 정규화 — 괄호 수치 제거), 점수 통과 뒤 남은 사유 조합, 가격 비움 유형·원인 분포, 손익비 분포(중앙값·사분위·하한 이상 수) | High |
| FR-07 | what-if — 요청의 `min_rr`·`max_stop_pct` 후보값으로 "그 기준이면 가격 조건 사유가 사라지는 판단 수"와 "다른 사유가 없어 진입했을 판단 수"를 저장된 rr·stop_pct 로 계산 (실제 판정 재실행 아님, 근사임을 응답에 표시) | Medium |
| FR-08 | 화면 카드: 기간·체제 선택, 사유 분포 막대/표, 점수 통과 뒤 남은 사유, 가격 비움 원인, what-if 입력(손익비·손절폭) | Medium |
| FR-09 | 조회 권한은 기존 시장 분석 조회 권한(`require_view`)과 같다 | High |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | 진입 판정·사유·기존 gate 키 불변 — 기존 판단 테스트 수정 없이 통과 |
| 성능 | 집계 API 는 기간 내 매수 행(수백 건 규모)을 한 번 읽어 메모리에서 계산, 1초 이내 |
| 재현성 | 진단은 저장된 값으로만 계산(추가 외부 호출 없음) |
| 규칙 | 진단·집계 계산은 도메인/application, 라우터는 위임만. 함수 40줄·if 2단계 |

---

## 4. Success Criteria

- [ ] SC-1: 진입 판정 불변 — 기존 `test_judgement*`·`test_entry_gate*` 수정 없이 통과, 진단 유무와 무관하게 `gate.passed`·`reasons` 동일 (단위 테스트)
- [ ] SC-2: 진단 계산 표 테스트 — 비움 유형 4종, 역산 목표가·%, 돌파 필요 경계, 판단 사실 없음 → null
- [ ] SC-3: 새 매수 기록(진입·보류·skip)에 `gate.levels` 가 있다
- [ ] SC-4: 집계 API 가 로컬 57건 기준 2026-12-01 스크립트 수치를 재현 (점수 미달 49, 점수 통과 4, 손익비 단독 0, 가격 둘 다 비움 21)
- [ ] SC-5: what-if — 손익비 1.5 처럼 하한을 바꾼 요청이 저장된 rr 로 계산한 기대값과 같다 (단위 테스트)
- [ ] SC-6: 화면 카드 렌더·필터·what-if 입력 (Vitest + MSW), 프론트 타입이 API 와 같다
- [ ] SC-7: 장중 회차 1회 후 새 기록의 `gate.levels` 확인 (실측, 이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 진단 계산 예외가 매수 기록 저장을 막음 | High | Low | 진단은 예외를 삼키고 `levels: null` + 경고 로그, 판정과 분리 |
| what-if 가 실제 판정과 다르게 읽힘 (점수 보정·섹터·추세 게이트 상호작용) | Medium | Medium | "가격 조건만 바꾼 근사"라고 응답·화면에 표시, 다른 사유가 남은 판단은 "진입했을 판단"에 넣지 않음 |
| 약세장 표본으로 결론 | Medium | High | 화면에 체제별 건수를 같이 보이고, 결정 기록에 "강세장 표본 N건 이상 뒤 규칙 검토" 조건을 남김 |
| 가격 재료 블록 파싱이 형식 변화에 약함 | Low | Medium | "데이터 없음" 여부는 확실히, 가격 개수는 best-effort(못 세면 null) |
| 집계가 과거 행(진단 없음)과 섞여 오해 | Low | Medium | 응답에 "진단 있는 행 수"를 별도 표시 |
| 다른 갈래와 `judgement.py`·시장 분석 화면 충돌 | Medium | Medium | 머지 순서 확인 후 rebase(§4.1). 4·6 번은 이 항목 뒤 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 도메인 진단 계산 (신규) | Domain | 비움 유형·역산·돌파 필요 |
| `application/market_analysis/judgement.py` | Application | 매수 gate 에 `levels` 병합 |
| `application/market_analysis/queries.py` (+ store 쿼리) | Application/Infra | 미진입 사유 집계 |
| `api/routes/market_analysis_router.py` | API | `GET` 집계 엔드포인트 1개 (이름은 Design) |
| `ma_decision.gate` (JSON) | Data | `levels` 키 추가 (buy 행) |
| `idt_front` 타입·서비스·훅·카드 | Frontend | 집계 카드 1개, `gate.levels?` 타입 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| 매수 gate | WRITE | `judgement.py` 매수 기록 2곳(보류·진입) | 키 추가만 — 판정 불변 확인 필요 |
| 매수 gate | READ | `query_repository.py` → `/decisions`·관심종목·판단 상세(`DecisionEvidence.tsx`) | 선택 키 — None |
| 매수 gate | READ | 매매 복기 입력 | `DecisionSummary` 에 gate 없음 — None |
| `/insights` 응답 | READ | `InsightsTab.tsx` | 별도 엔드포인트면 영향 없음 |
| 시장 분석 페이지 | UI | 탭 구성(`index.tsx`) | 카드 추가 위치에 따라 테스트 갱신 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 판정 영향 | 규칙 변경 / shadow 진단 | **shadow 진단** (사용자 결정) | 표본 부족 — 규칙은 데이터로 정한다 |
| 대안 목표가 | 역산 / ATR 배수 / 둘 다 | **역산 측정만** (사용자 결정) | 새 규칙·파라미터를 지금 만들지 않음 |
| 가격 비움 원인 | 포함 / 제외 | **포함** (사용자 결정) | 21건이 가장 큰 가격 관련 원인 |
| 집계 위치 | 스크립트 / API / API+화면 | **API + 화면 카드** (사용자 결정) | 운영자가 직접 확인 |
| what-if 방식 | 판정 재실행 / 저장값 근사 | **저장값 근사** | 외부 호출 없음, 근사임을 표시 |

---

## 8. Convention Prerequisites

- TDD (pytest / Vitest+MSW), worktree `wt/ma-entry-gate-diagnostics`
- worktree 테스트: 메인 `idt/.venv` python + `PYTHONPATH=.`, API 테스트는 `OPENAI_API_KEY=dummy`, 프론트는 `node_modules` junction(삭제 전 먼저 제거)
- 마이그레이션 없음
- 프론트 런타임 상수 export 는 `src/types/*.ts` (idt_front 규칙)

---

## 9. Next Steps

1. [ ] Design: 집계 엔드포인트 이름·응답 모양, 화면 카드 위치(인사이트 vs 관심종목), 가격 재료 블록 파싱 범위, 신고가 근접 기준(기존 `near_high_pct` 파라미터 재사용 여부)
2. [ ] `/pdca design ma-entry-gate-diagnostics`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — 로컬 57건 집계 근거, shadow 진단 + API·화면 집계, 역산 측정만, 가격 비움 원인 포함 (사용자 결정) | 배상규 |
