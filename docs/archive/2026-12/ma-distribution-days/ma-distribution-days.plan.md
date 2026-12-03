# ma-distribution-days Planning Document

> **Summary**: 시장 지수의 분산일(전일 대비 0.2% 이상 하락 + 거래량 증가)을 최근 25거래일에서 세고, 기준(기본 5) 이상이면 신규 매수를 진입 게이트 사유 `DISTRIBUTION_DAYS` 로 판정한다. 종목 시장별(KOSPI·KOSDAQ) 지수로 센다. 기본 shadow
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §1 매수 게이트 — prism 에 있고 우리에게 없는 "분산일 kill switch"

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 시장 체제는 KOSPI 종가(MA20·MA60·20일 수익률)로만 정한다. 지수가 아직 이평선 위에 있어도 기관 매도(거래량을 동반한 하락)가 쌓이는 고점 국면을 놓치고, 그때도 신규 매수가 계속된다 |
| **Solution** | 회차의 체제 단계에서 이미 받는 지수 일봉(거래량 포함)으로 분산일을 센다. 종가가 전일보다 0.2% 이상 내리고 거래량이 전일보다 많은 날을 최근 25거래일에서 세어, 기준(5) 이상이면 매수 게이트 사유 `DISTRIBUTION_DAYS(KOSPI 6/25)`. 모드 off/shadow/live(기본 shadow, V115) |
| **Function/UX Effect** | shadow 는 매수 기록 `gate.distribution` 에 시장·분산일 수·날짜·기준·"live 였다면 막혔는지"만 남긴다. 판단 근거 화면 한 줄, 설정 탭 모드 카드, 미진입 사유 라벨 |
| **Core Value** | 이평선이 꺾이기 전에 나타나는 매도 압력을 거래량으로 읽어, 시장이 나빠지는 구간의 신규 진입을 코드 규칙으로 멈출 준비를 한다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 체제가 종가 이평선으로만 정해져 거래량 동반 하락(분산)이 쌓이는 고점 국면을 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 거래량 미확정(장중 잠정 봉), 지수 거래량 단위·결측, 하락장에서는 체제 게이트와 겹침, 강세장 조정마다 진입이 멈출 수 있음, V115 배포 순서 |
| **SUCCESS** | 분산일 판정 표 테스트, 종목 시장별 지수 선택, shadow 무영향 + 기록, live 사유, 추가 KIS 호출 0, 과거 지수 재현 |
| **SCOPE** | 신규 매수 게이트만. 보유 포지션 청산·체제 강등·분산일 소멸(반등 5%) 규칙은 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

지수의 거래량 동반 하락일을 세어, 매도 압력이 쌓인 시장에서 신규 매수를 멈추는 진입 게이트를 shadow 로 만든다.

### 1.2 Background — 코드·로컬 (2026-12-03)

| 항목 | 값 |
|---|---|
| 체제 판정 | `RegimePolicy.decide` — KOSPI 종가 80봉으로 5단계(C·MA20·MA60·R20). 거래량은 쓰지 않음 |
| 지수 일봉 | `MarketRegimeService.snapshot` 이 회차마다 `get_index_history` 로 KOSPI 80봉·**KOSDAQ 5봉** 조회 |
| 응답 거래량 | KIS 지수 일봉에 `volume` 있음(예: KOSDAQ 470174), 마지막 봉은 `provisional: true`(장중) |
| 저장 | `ma_index_daily` 에 종가만(KOSPI·KOSDAQ 각 225일, 거래량 컬럼 없음) |
| 종목 시장 | `SectorInfo.board` = 'kospi'·'kosdaq' (업종을 몰라도 알 수 있음) |
| 회차 | 로컬 38회차 |
| shadow/live 선례 | 재진입·재무·동반 등락 게이트 — `extra_reasons`, `gate.<key>` 기록 |

### 1.3 Related Documents

- 비교: `docs/research/prism-insight-comparison.md` §1·§2.2
- 같은 패턴: `docs/archive/2026-12/ma-reentry-guard/`, `ma-fundamental-gate/`, `ma-correlation-guard/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 분산일 판정(종가·거래량 봉 목록 → 날짜 목록·수), 기준 비교·사유 — 순수 함수
- [ ] 체제 단계: 이미 받는 KOSPI·KOSDAQ 봉으로 회차당 1회 계산(KOSDAQ 봉 수를 25+1 이상으로 늘림, 추가 호출 없음), 매수 대상에 전달
- [ ] 게이트: live 에서 `DISTRIBUTION_DAYS(…)` 사유, shadow 는 실제 게이트 불변 + `gate.distribution`
- [ ] 설정: `distribution_mode` off/shadow/live(기본 shadow, **V115**), 기준 `judgement_params` 3키(하락률 0.2%·기간 25·기준 5)
- [ ] 설정 화면·API·판단 근거 한 줄·미진입 사유 라벨
- [ ] 과거 지수 재현 스크립트(KIS 지수 일봉으로 날짜별 분산일 수)

### 2.2 Out of Scope

- 보유 포지션 청산·축소
- 체제 한 단계 강등
- 분산일 소멸 규칙(이후 지수 5% 반등 시 지움)
- 업종 지수 분산일
- `ma_index_daily` 에 거래량 저장
- 매수 지침·점수표 변경(지침 문장 변경 없음)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 분산일: 확정 봉끼리 비교해 종가가 전일 대비 −0.2% 이하(하락률 기준 포함)이고 거래량이 전일보다 큰 날. 거래량이 없거나 0 이면 그 날은 판정 안 함 | High |
| FR-02 | 기간: 최근 확정 봉 25개(기간) 안의 분산일 수. 장중 잠정 봉은 넣지 않음(거래량 미확정) | High |
| FR-03 | 지수 선택: 매수 대상 `SectorInfo.board` 가 kosdaq 이면 KOSDAQ, 그 밖(kospi·모름)은 KOSPI | High |
| FR-04 | 기준(기본 5) 이상이면 막힘. 사유 `DISTRIBUTION_DAYS(KOSPI 6/25)` | High |
| FR-05 | 모드 off: 판정·기록 없음. shadow: 실제 게이트 불변, `gate.distribution` = `{mode, index, count, window, threshold, days:[YYYY-MM-DD…], would_block}`. live: 같은 기록 + 사유 | High |
| FR-06 | 지수 봉이 기간+1 개보다 적거나 조회 실패면 판정 안 함 — 기록 `{mode, index, error}`, 막지 않음 | High |
| FR-07 | 추가 KIS 호출 0 — 체제 단계의 지수 봉(KOSDAQ 조회 봉 수만 늘림)을 매수 대상에 넘기고, 판정은 매수 판단 시점에 한다(Design §1.1 — 회차 도중 기준 변경 반영) | Medium |
| FR-08 | 시세 없음 경로도 기록 | Medium |
| FR-09 | 설정: `distribution_mode` 컬럼(V115), 기준은 `judgement_params` 3키(하락률 0.1~1.0%·기간 10~60·기준 1~15). 설정 API·화면에 모드 | Medium |
| FR-10 | 판단 근거 화면 한 줄(`분산일 — KOSPI 6/25 (기준 5) · 기록만 · 막힘 대상`), 미진입 사유 라벨 `DISTRIBUTION_DAYS` = '시장 분산일 과다' | Low |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | off·shadow 에서 진입 판정 불변, LLM 입력·지침 불변 |
| 비용 | KIS 추가 호출 0 (KOSDAQ 조회 limit 5 → 기간+1 이상) |
| 재현성 | 같은 지수 봉·기준이면 같은 판정 |
| 규칙 | 판정은 도메인 순수 함수, 함수 40줄·if 2단계, 도메인은 도메인만 import |

---

## 4. Success Criteria

- [ ] SC-1: 판정 표 테스트 — 하락+거래량 증가 → 분산일, 하락+거래량 감소 → 아님, −0.19% → 아님, −0.2% 정확히 → 분산일, 거래량 없음 → 판정 안 함, 잠정 봉 제외, 기간 밖 제외, 기준 경계(5 포함)
- [ ] SC-2: 지수 선택 — kosdaq 종목은 KOSDAQ, kospi·모름은 KOSPI
- [ ] SC-3: shadow — 진입 판정·사유·포지션 수가 off 와 같고 `gate.distribution` 만 추가
- [ ] SC-4: live — 사유 추가로 미진입, 브리프 가정 게이트(would)에도 반영
- [ ] SC-5: 추가 호출 0 — 회차 체제 단계 지수 조회 2회 그대로(KOSDAQ limit 만 변경)
- [ ] SC-6: 과거 재현 — KIS 지수 일봉(최근 약 120거래일)으로 날짜별 분산일 수와 기준 이상인 날 수를 KOSPI·KOSDAQ 각각 기록
- [ ] SC-7: 시장 분석 테스트 묶음 통과, 설정 API·화면 계약 일치
- [ ] SC-8: 장중 shadow 실측 — 매수 기록 `gate.distribution` (이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 장중 잠정 봉 거래량 미확정 | Medium | High | 잠정 봉 제외(전일까지 확정 봉만) |
| 강세장 조정마다 진입이 멈춤 | Medium | Medium | 기본 shadow, SC-6 재현으로 기준 이상인 날 비율 확인 후 기준 조정 |
| 하락장에서 체제·재무 게이트와 겹침 | Low | High | 사유를 나눠 기록 — 표본에서 단독 차단 수 확인 |
| 지수 거래량 결측·0 | Low | Low | 그 날 판정 제외, 봉 부족이면 error 기록 |
| V115 배포 순서 | Medium | Medium | archive 이월 항목에 기록 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 분산일 판정 (신규) | Domain | 순수 함수 + 모드 enum |
| `JudgementParams` | Domain | 3키 |
| `MarketRegimeService.snapshot` | Application | KOSDAQ 봉 수 증가, 시장별 분산일 계산 |
| 회차 → 매수 대상 전달 | Application | `AnalysisTarget.index_daily` 에 시장별 지수 봉 |
| `judgement._gate_and_enter` | Application | 판정·기록(헬퍼 호출), `extra_reasons` 에 사유 |
| `ma_setting` | DB | `distribution_mode` (V115) |
| 설정 API·화면, 판단 근거 화면 | API/Frontend | 모드 필드, 한 줄, 사유 라벨 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| KOSDAQ 지수 봉 | 체제 문단 `[지수]` 줄(마지막 봉만 사용), `kosdaq_close` 저장 | 마지막 봉만 쓰므로 봉 수 증가 영향 없음 |
| `EntryGatePolicy.check` | `extra_reasons` (재진입·재무·동반 등락과 공유) | 인자 변경 없음 |
| 매수 gate JSON | 판단 근거, 미진입 사유 집계 | 키 추가 |
| `ma_setting` ORM | 설정 조회 전 경로 | V115 미적용 시 조회 실패 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 정의 | −0.2%+거래량 증가 25일 / 위 + 5% 반등 소멸 | **−0.2% 하락 + 거래량 증가, 25거래일** (사용자 결정) | 널리 쓰는 단순 정의, 값은 설정 |
| 지수 | 종목 시장별 / KOSPI 만 | **종목 시장별** (사용자 결정) | 코스닥 종목의 시장 상태 반영, 모르면 KOSPI |
| 효과 | 진입 중단 / 체제 강등 / 기록만 | **신규 진입 중단 사유** (사용자 결정) | kill switch 본래 목적, 청산 없음 |
| 모드 | V115 shadow / 기록만 | **V115 모드, 기본 shadow** (사용자 결정) | 다른 게이트와 같은 운영 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-distribution-days`
- **마이그레이션 V115 예약** (`ma_setting.distribution_mode`, COMMENT 한 줄, `_ALTERS` 추가)
- 지침 변경 없음
- 프론트 변경 → node_modules junction (삭제 전 먼저 제거)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 분산일 결과를 회차에서 매수 대상으로 넘기는 방법(`AnalysisTarget` 필드), 게이트 기록 모양, 설정·판단 근거 문구
2. [ ] `/pdca design ma-distribution-days`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 지수 일봉에 거래량 있음·KOSDAQ 5봉만 조회 확인, −0.2%+거래량 증가 25일·종목 시장별·진입 중단 사유·V115 shadow (사용자 결정) | 배상규 |
| 0.2 | 2026-12-03 | Check 반영 — FR-07·§6.1 을 Design 결정(봉 전달·판단 시점 계산)에 맞춤 | 배상규 |
