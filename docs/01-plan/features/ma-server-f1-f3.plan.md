# ma-server-f1-f3 Planning Document

> **Summary**: 매수 판단의 재무 확인 F1(수익성)·F3(성장성)을 서버가 판정한다. F2 서버 판정(ma-industry-f2)과 같은 구조로, 최신 정기보고서·연간 재무에서 코드가 pass·fail·no_data 와 근거를 내고, 새 모드(off/shadow/live, 기본 shadow)로 켠다. shadow 는 LLM 판정과의 불일치만 기록하고, live 는 F1·F3 를 서버 값으로 덮어쓴다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4.2 후보 A

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 재무 확인 4항목 중 F2 만 서버가 판정하고 F1·F3 는 LLM 이 재무 섹션 글을 읽고 판정한다. 같은 숫자에도 판정이 흔들릴 수 있고, 약세장 재무 게이트(`FUNDAMENTAL_GATE`)가 이 LLM 판정의 fail 수를 그대로 쓴다. 최신 분기 누적 실적과 전년 같은 기간 증감은 이제 코드가 계산한다(dart-latest-financials). |
| **Solution** | F2 와 같은 경로로 F1·F3 를 서버가 판정한다. F1 = 최신 보고 기간 영업이익 > 0(없으면 연간). F3 = 최신 누적 매출 > 전년 같은 기간 누적 OR 연간 ROE(당기순이익 ÷ 기말 자본총계) ≥ 문턱(기본 5%, 판단 기준 설정값). 금융업은 F1 은 영업이익, F3 는 ROE 로만. 새 모드 `fundamental_server_mode`(V117, 기본 shadow). |
| **Function/UX Effect** | shadow: 매수 기록 `gate.fundamental_server` 에 F1·F3 서버 값·근거·LLM 값·불일치가 쌓이고, shadow 장치 판단표에 행이 생긴다. live: [판단 사실]에 서버 판정 줄이 들어가고 F1·F3 가 서버 값으로 바뀐다 — 재무 게이트도 이 값을 쓴다. 설정 탭에서 모드를 고른다. |
| **Core Value** | 재무 확인 네 항목 중 숫자로 정해지는 세 항목(F1·F2·F3)을 코드가 판정해 재현성을 맞춘다. prism 은 펀더 게이트를 코드로 판정한다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 숫자로 정해지는 F1·F3 를 LLM 이 판정해 흔들릴 수 있고, 재무 게이트가 그 값을 쓴다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | 계정 이름이 회사마다 달라(매출액·영업수익·수익(매출액) 등) 서버가 no_data 를 많이 내거나, 3개월 값·누적 값을 섞어 판정이 틀어진다 |
| **SUCCESS** | 실측 표본(로컬 회차·DART 20종목 재현)에서 서버 판정 가능 비율 ≥ 90%, 수기 대조 불일치 0, shadow 기록 100%, live 에서 F1·F3 덮어쓰기와 [판단 사실] 줄 확인 |
| **SCOPE** | 도메인 판정 → 판단 사실(손익 계정 수집) → 매수 판단 기록·live 덮어쓰기 → 설정·V117·API·프론트 모드 → 판단표 장치 행 → 실측 |

---

## 1. Overview

### 1.1 Purpose

재무 확인 F1·F3 를 F2 처럼 서버가 판정하고, 모드로 기록만 하거나 실제 판정을 바꾼다.

### 1.2 Background

- F2(재무 건전성, ma-industry-f2 PR #188): `financial_health.py` 가 금융업 판별·부채비율을 계산하고 `judgement._server_f2` 가 off/shadow/live 로 기록·덮어쓴다. `facts._health` 는 최신 정기보고서 재무상태표 → 연간 순으로 쓴다. live 면 `criteria_block.f2_line` 이 [판단 사실]에 서버 판정 줄을 넣는다.
- F1·F3 는 매수 지침의 판정 순서대로 LLM 이 `fundamental_check` 에 낸다(dart-latest-financials 이후 "최근 보고 기간"·"전년 같은 기간"·"ROE 는 연간만").
- 약세장 재무 게이트(ma-fundamental-gate PR #195)는 `fundamental_check` 의 fail 수를 쓴다 → live 면 서버 값이 게이트까지 간다.
- 근거 데이터: 최신 근거 `dart_financials_latest`(분기·반기 손익 누적·전년 같은 기간 누적, 1분기는 3개월=누적)와 연간 `dart_financials`. 연결재무제표가 없으면 별도재무제표(PR #217). 추가 DART 호출은 필요 없다.
- 실회차 536(2026-12-04) LLM F1·F3 note: 3종목 모두 "2026 1~9월 누적 영업이익 … 흑자", "누적 매출 전년 같은 기간 대비 +N%", "연간 ROE 데이터 없음" — ROE 를 LLM 이 계산하지 못하고 있다.

### 1.3 Related Documents

- 비교 문서 §4.2: `docs/research/prism-insight-comparison.md`
- F2: `docs/archive/2026-12/ma-industry-f2/`
- 최신 재무: `docs/archive/2026-12/dart-latest-financials/`
- 재무 게이트: `docs/archive/2026-12/ma-fundamental-gate/`
- 판단표: `docs/archive/2026-12/ma-shadow-review/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: F1·F3 서버 판정 (pass·fail·no_data + 근거 문장), 금융업 분기
- [ ] 판단 사실: 손익 계정(영업이익·매출·당기순이익)과 연간 자본총계를 최신·연간 근거에서 모음
- [ ] 판단 기준 설정값 `min_roe_pct`(기본 5)
- [ ] 매수 판단: shadow 기록 `gate.fundamental_server.f1/f3`(서버 값·근거·LLM 값·불일치), live 덮어쓰기
- [ ] live 에서 [판단 사실]에 F1·F3 서버 판정 줄
- [ ] 설정: `fundamental_server_mode`(off/shadow/live, 기본 shadow), V117, API 스키마, 프론트 설정 카드·타입
- [ ] shadow 장치 판단표에 F1·F3 장치 행(불일치·새로 fail·판정 불가)
- [ ] 실측: 로컬 회차 + DART 20종목 재현

### 2.2 Out of Scope

- F4(사업 명확성) 서버 판정 — 숫자 기준이 없음
- F2 기준 변경, 모드 통합(F2 는 기존 `industry_f2_mode` 그대로)
- 매수 지침 문장 변경 (live 에서도 LLM 은 계속 F1~F4 를 내고 서버가 덮어씀 — F2 와 같은 방식). 지침 수정이 필요하면 Design 에서 판단
- 매도 판단
- 12월 결산이 아닌 법인(최신 근거가 제외되면 연간으로)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | F1 = 최신 근거 손익 영업이익 > 0 → pass, ≤ 0 → fail. 최신 근거에 없으면 연간. 둘 다 없으면 no_data. 근거 문장에 보고서·기간·금액 | High | Pending |
| FR-02 | F3 = 최신 누적 매출 > 전년 같은 기간 누적 → pass. 아니면 연간 ROE(당기순이익 ÷ 기말 자본총계 × 100) ≥ `min_roe_pct` → pass. 둘 다 판정 가능한데 미달 → fail. 둘 다 계산 불가 → no_data | High | Pending |
| FR-03 | 금융업(F2 판별과 같은 기준): F1 은 같은 규칙, F3 는 ROE 로만. 근거에 "금융업" 표시 | High | Pending |
| FR-04 | 계정 이름 대응: 영업이익·매출·당기순이익의 회사별 이름 변형을 domain 별칭 표로 (예: 영업이익(손실), 매출액·수익(매출액)·영업수익). 별칭은 실측으로 확정 | High | Pending |
| FR-05 | 분기·반기 손익은 누적 값만 쓴다(1분기는 3개월=누적). 누적이 없으면 그 근거로는 판정하지 않고 연간으로 | High | Pending |
| FR-06 | 모드 `fundamental_server_mode`: off(아무것도 안 함)·shadow(기록만)·live(F1·F3 덮어쓰기 + [판단 사실] 줄). V117, 기본 shadow | High | Pending |
| FR-07 | 매수 기록 새 키 `gate.fundamental_f13` 에 `f1`·`f3`(서버 값·근거·기간·LLM 값·mismatch). F2 의 `gate.fundamental_server` 형식은 그대로 (Design 에서 키 분리) | High | Pending |
| FR-08 | 판단 기준 설정 `min_roe_pct`(기본 5, 검증 범위는 Design) | Medium | Pending |
| FR-09 | 설정 API·프론트: 모드 선택(F2 옆), 저장·조회, 타입 동기화 | Medium | Pending |
| FR-10 | shadow 장치 판단표에 F1·F3 장치 행 — 불일치 수, live 였다면 새로 fail 이 되는 수, 판정 불가 수 | Medium | Pending |
| FR-11 | 판정 실패(예외)는 판단을 막지 않는다 — 기록에 오류만 남기고 LLM 값 유지 | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement |
|----------|----------|-------------|
| 호출 | 추가 DART·LLM 호출 0 | 코드·회차 로그 |
| 하위 호환 | off·shadow 에서 매수 판단 입력·결과 불변 | 테스트(F2 처럼 입력 불변 대조) |
| 배포 | V117 미적용 시 설정 조회 실패 — 배포 순서 V117 → 백엔드 → 프론트 | 이월 표 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~11, TDD (백엔드 pytest, 프론트 Vitest)
- [ ] 로컬 V117 적용, 실측
- [ ] PR 머지, 배포 순서 기록

### 4.2 Quality Criteria

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | 판정 규칙 단위 테스트(흑자·적자·누적 없음·금융업·ROE 경계·계정 별칭) | pytest |
| SC-2 | DART 20종목 재현에서 서버 판정 가능(pass·fail) 비율 F1 ≥ 95%, F3 ≥ 90% | 재현 스크립트 |
| SC-3 | 재현 결과 수기 대조 불일치 0 (5종목 이상) | 수기 |
| SC-4 | off·shadow 에서 매수 판단 결과 불변, shadow 기록 100% | 테스트 + 실회차 |
| SC-5 | live 에서 F1·F3 덮어쓰기·[판단 사실] 줄·재무 게이트 반영 | 테스트 |
| SC-6 | 판단표에 F1·F3 행 표시 | 프론트 테스트 + 화면 |
| SC-7 | 실회차 1회 shadow 기록 확인(불일치 수) | 실회차 |
| SC-8 | 회귀 없음 | pytest·vitest |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 계정 이름 변형으로 no_data 가 많음 | High | Medium | 20종목 재현으로 별칭 표 확정(SC-2), no_data 는 기록에 계정 목록 남김 |
| 3개월 값과 누적 값 혼동 | High | Low | 누적만 사용(FR-05), dart-latest-financials 의 계산 함수 재사용 |
| ROE 정의(기말 자본·지배주주 순이익 여부)가 LLM·운영자 기대와 다름 | Medium | Medium | 근거 문장에 계산식·값 표시, 문턱은 설정값 |
| live 전환 시 재무 게이트 차단이 늘어남 | Medium | Medium | 기본 shadow, 판단표의 '새로 fail' 수로 판단 |
| F2 경로와 코드 중복 | Low | Medium | 공통 기록 형식·모드 처리 함수로 묶을지 Design 에서 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| `ma_setting` | DB | `fundamental_server_mode` 컬럼 (V117) |
| `MarketAnalysisSetting`, 설정 검증 | 도메인 | 모드 필드 |
| `JudgementParams` | 도메인 | `min_roe_pct` |
| 재무 판정(신규 또는 `financial_health.py` 확장) | 도메인 | F1·F3 판정 |
| `facts.py` | 응용 | 손익·자본 수집 |
| `judgement.py` | 응용 | shadow 기록·live 덮어쓰기 |
| `criteria_block.py` | 응용 | live [판단 사실] 줄 |
| `shadow_review.py` | 도메인 | 장치 행 |
| 설정 API 스키마·라우터, models | 인터페이스·인프라 | 필드 |
| `idt_front` 설정 카드·타입·판단표 | 프론트 | 모드 선택, 장치 행 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|---|---|---|---|
| `fundamental_check` | READ | 재무 게이트 `fundamental_gate.py`, 판단 기록, 화면 | live 에서 값 바뀜 — 의도 |
| `gate.fundamental_server` | READ | 판단표 F2 규칙, 판단 근거 줄(프론트) | 키 추가 — 기존 F2 키 불변 |
| 설정 조회·저장 | READ/WRITE | 설정 API·프론트 | V117 필요 |

---

## 7. Architecture Considerations

### 7.1 Project Level

기존 idt Thin DDD + idt_front. F2 와 같은 위치·흐름.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|---|---|---|---|
| 모드 | F1·F3 전용 하나 / F2 에 합침 / 각각 | **전용 하나 (V117)** | F2 와 독립적으로 표본을 보고 결정 (사용자) |
| F1 | 최신 영업이익 > 0 / 순이익까지 / 최신·연간 둘 다 | **최신 기간 영업이익 > 0, 없으면 연간** | 지침과 같은 기준 (사용자) |
| F3 | 지침과 같게 / 매출만 / 증가율 문턱 | **매출 증가 OR 연간 ROE ≥ 5%** | 지침과 같은 기준 (사용자) |
| 금융업 | F1 영업이익·F3 ROE / no_data / 구분 없음 | **F1 영업이익, F3 ROE 만** | 금융업은 매출 계정 없음 (사용자) |

---

## 8. Convention Prerequisites

- [x] `idt/CLAUDE.md` (TDD·40줄·config 하드코딩 금지·DDL COMMENT 필수 — V117 컬럼 COMMENT)
- [x] `idt_front/CLAUDE.md`, 상수 export 규칙, 프론트 회귀는 `--no-file-parallelism`
- [x] 루트 §4-1 API 계약 동기화 (스키마 ↔ `src/types/marketAnalysis.ts`)
- 마이그레이션 V117 예약 (마지막 V116)

---

## 9. Next Steps

1. [ ] `/pdca design ma-server-f1-f3` — DART 20종목 계정 이름 실측부터
2. [ ] worktree `../wt/ma-server-f1-f3` (브랜치 feature/ma-server-f1-f3, base 24f6b1f, idt/.env 복사함)

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | Initial draft (Checkpoint 1·2 답변 반영) | 배상규 |
| 0.2 | 2026-12-04 | Design 반영 — 기록 키 분리(FR-07) | 배상규 |
