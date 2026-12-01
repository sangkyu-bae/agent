# ma-industry-f2 Planning Document

> **Summary**: 재무 건전성(F2)을 서버가 판정한다 — 금융업은 DART 업종코드·재무 구조로 코드가 판별해 부채비율 기준을 적용하지 않고, 그 밖 종목은 DART 부채총계·자본총계로 부채비율을 계산한다. 기본 shadow(기록만), live 에서 [판단 사실]로 넣는다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 6 (업종별 F 기준), §4.1 단계 4

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | F1~F4 재무 확인은 매수 판단 LLM 이 재무 섹션 본문을 읽고 정한다. 지침의 금융업 예외는 "(금융업은 no_data)" 한 줄뿐이라, LLM 이 KIS 업종 이름만 보고 금융 여부를 그때그때 다르게 판단한다. 로컬 36건에서 증권사 연결 지주(다우기술)는 부채비율 1007% 로 F2 fail, KIS 업종이 '금융'인 지주사(유비쿼스홀딩스)는 금융으로 보고 제외, 같은 종목도 회차마다 no_data·fail 이 갈렸다 |
| **Solution** | F2 를 코드가 판정한다. 금융업 판별은 DART 업종코드(KSIC 은행·증권·보험 세분류, 지주회사 64992 제외)와 재무상태표 구조(유동/비유동 구분 없음)로 하고 근거 문자열을 남긴다. 금융업은 F2 를 기준 적용 제외(no_data)로, 그 밖은 최신 재무상태표의 부채총계/자본총계로 부채비율을 계산해 기준(기본 200%)과 비교한다. 결과는 `gate.fundamental_server` 에 기록하고, live 모드에서 [판단 사실]에 넣어 LLM 이 그대로 옮기게 한다 |
| **Function/UX Effect** | 같은 종목·같은 재무면 F2 가 늘 같다. 매수 판단 기록에서 서버 F2 와 LLM F2 가 다른 경우를 셀 수 있고, live 전환 뒤에는 점수 구간(재무 확인 통과·미달 개수)이 업종을 반영한다 |
| **Core Value** | 재무 판정 중 계산 가능한 부분을 코드로 옮겨 재현성을 높인다(모멘텀 신호 수와 같은 원칙). 진입 게이트는 바꾸지 않는다 — F 는 LLM 점수 기준표에만 쓰인다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | F2(부채비율)를 LLM 이 KIS 업종 이름만 보고 판단해 금융업·지주사에서 오판하고, 같은 종목도 회차마다 결과가 갈린다 |
| **WHO** | 시장 분석 운영자(P2) — 매수 판단 근거·점수를 보는 사람 |
| **RISK** | 금융업 오판별(지주회사·금융 연결 지주), DART 재무 누락 시 판정 공백, live 전환 시 점수 분포 변화, 설정 컬럼 추가(마이그레이션) 배포 순서 |
| **SUCCESS** | 판별·부채비율 표 테스트, 로컬 오판 사례(다우기술·유비쿼스홀딩스·키움증권) 재판정이 기대와 일치, shadow 에서 LLM 입력 불변, live 에서 판단 사실·LLM F2 일치, 진입 게이트 불변 |
| **SCOPE** | 금융업 판별 + 전 종목 F2 서버 판정, 모드 off/shadow/live(기본 shadow). 지주회사 별도 재무·수주산업·적자 바이오는 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

재무 건전성(F2) 판정을 코드로 옮겨, 금융업에 부채비율 기준을 잘못 적용하거나 빼먹는 일을 없애고 같은 입력에 같은 결과를 낸다.

### 1.2 Background — 로컬 매수 판단 재무 확인 (2026-12-01, 63건 중 F 기록 36건)

| 항목 | 값 |
|---|---|
| F2 결과 | pass 18 · fail 10 · no_data 8 |
| 금융 예외 판단 | 키움증권(증권): 금융업으로 보고 제외 ✅ / 유비쿼스홀딩스(KIS '금융', 실제 지주사): 금융으로 보고 제외 ⚠️ / 다우기술(KIS 'IT 서비스', 키움증권 연결 지주): 연결 부채비율 1007% 로 fail, note "금융업 여부는 자료에 없음" ⚠️ |
| 같은 종목 갈림 | 모베이스전자 no_data(2회) → fail 208.6%(3회), 삼성전자 "부채비율 데이터 없음" no_data(2회) |
| 수주산업 | 삼성중공업 fail 265.1% — 이번 범위 밖(사용자 결정), 기록만 |

F 결과는 진입 게이트에 쓰이지 않는다. LLM 이 점수 기준표("재무 확인 통과 → 7~8", "미달 2개 이상 → 1~2")를 적용할 때만 쓰인다.

### 1.3 사용 가능한 재료 (코드 확인)

| 재료 | 위치 |
|---|---|
| DART 업종코드(KSIC) | `find_corp` → `industry_code` (프리페치 `DART_CORP`) |
| 재무상태표 계정(부채총계·자본총계·유동/비유동) | `get_financials`(주요계정 `fnlttSinglAcnt`, 기본 연결 CFS) — 프리페치 `DART_FINANCIALS`(연간)·`DART_FINANCIALS_LATEST`(최신 정기보고서) |
| 판단 사실 계산 진입점 | `facts.compute_facts(outcomes, …)` — 프리페치 결과 전체를 받는다 |
| 모멘텀처럼 서버 값 덮어쓰기 선례 | `judgement.reconcile` (서버 신호 수로 덮어씀, `gate.momentum`) |

### 1.4 Related Documents

- 비교·순서: `docs/research/prism-insight-comparison.md` §4·§4.1
- 판단 기준·판단 사실: `docs/archive/2026-11/ma-judgement-criteria/`
- DART 최신 재무: dart-latest-financials (PR #180)
- shadow/live 선례: `docs/archive/2026-11/macro-sector-brief/` (`macro_mode`)

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 금융업 판별(업종코드 + 재무상태표 구조, 근거 문자열), F2 판정(부채비율 계산·기준 비교·no_data 사유)
- [ ] 판단 사실 계산에 서버 F2 추가 (재무 기준 기간 = 최신 정기보고서, 없으면 연간)
- [ ] 매수 기록 `gate.fundamental_server` (업종 판별·F2 결과·LLM F2 와의 일치 여부)
- [ ] 모드 설정 off/shadow/live (기본 shadow), 부채비율 기준(기본 200%) 설정
- [ ] live: [판단 사실]에 서버 F2 를 넣고, `reconcile` 이 LLM F2 를 서버 값으로 덮어씀 (모멘텀 신호와 같은 방식)
- [ ] 매수 지침: "F2 는 [판단 사실]에 서버 판정이 있으면 그대로 옮기고, 없으면 직접 판정" (두 모드 공통 문장)
- [ ] 설정 화면·API 에 모드·기준 (API 계약 동기화)

### 2.2 Out of Scope

- 지주회사 별도(OFS) 재무로 F2 (DART 호출 추가) — 별도 사이클 후보
- 수주산업(조선·건설) F2 기준 — 주요계정에 계약부채가 없어 판별 근거 약함, 별도 사이클
- 적자 바이오 F1 대체 기준
- F1·F3·F4 의 서버 판정 (계속 LLM)
- 진입 게이트에 F 결과 반영(§4 후보 7)
- 과거 기록 소급

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 금융업 판별: KSIC 은행·저축(641), 신탁·여신 등 기타 금융(649, **단 지주회사 64992 제외**), 보험·연금(65), 증권·자산운용 등 금융 서비스(66)이면 금융. 세부 표는 Design | High |
| FR-02 | 업종코드가 없거나 표에 없으면 재무상태표 구조로 보충: 자산총계·부채총계는 있는데 유동자산·비유동자산·유동부채·비유동부채가 모두 없으면 금융 구조로 본다 | High |
| FR-03 | 판별 결과에 근거 문자열(예: `KSIC 66121 증권`, `재무상태표 유동/비유동 구분 없음`)과 근거 출처를 남긴다. 판별 불가면 일반으로 본다 | High |
| FR-04 | F2 판정: 금융업 → `no_data`(사유: 금융업 부채비율 기준 미적용). 그 밖 → 최신 재무상태표 부채총계/자본총계×100 을 기준(기본 200%)과 비교해 pass/fail. 자본총계 ≤ 0 → fail(자본잠식). 값 없음 → `no_data`(사유: 재무 누락) | High |
| FR-05 | 재무 기준 기간은 최신 정기보고서(`DART_FINANCIALS_LATEST`)가 있으면 그것, 없으면 연간. 기간·출처를 기록 | High |
| FR-06 | `gate.fundamental_server`: 평평한 한 단계 `{mode, financial, basis, debt_ratio, threshold, period, f2, reason, llm_f2, mismatch}` (Design §3.4) — 모든 매수 기록(시세 없음 포함, gate 있는 경로) | High |
| FR-07 | 모드 off: gate·LLM 입력에 싣지 않음(리포트 머리의 판단 사실 `health` 기록은 모드와 무관). shadow: 계산·기록만, LLM 입력·판정 불변. live: [판단 사실]에 서버 F2 줄 추가 + `reconcile` 이 `fundamental_check.F2` 를 서버 값으로 덮어씀 | High |
| FR-08 | 매수 지침 F2 문장을 "[판단 사실]에 F2 서버 판정이 있으면 그대로 옮긴다. 없으면 부채비율 200% 미만이면 pass" 로 바꾼다(모드와 무관하게 성립). 금융업 문구는 서버 판정으로 옮긴다 | Medium |
| FR-09 | 설정: `industry_f2_mode`(off/shadow/live, 기본 shadow), 부채비율 기준은 `judgement_params.max_debt_ratio_pct`(기본 200, JSON — 마이그레이션 불필요). 모드는 설정 API·화면에 노출, 기준값은 기존 `judgement_params` JSON 경로로만 바꾼다(전용 입력 칸 없음) | Medium |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | shadow·off 에서 LLM 참고 자료·판정·점수 불변, 모든 모드에서 진입 게이트(EntryGatePolicy) 불변 |
| 재현성 | 같은 DART 입력이면 같은 판별·F2 |
| 호출 수 | DART 추가 호출 없음 (기존 프리페치 결과 사용) |
| 규칙 | 판별·판정은 도메인 순수 함수, 함수 40줄·if 2단계 |

---

## 4. Success Criteria

- [ ] SC-1: 금융업 판별 표 테스트 — 은행·증권·보험 KSIC, 지주회사 64992 → 일반, 업종코드 없음 + 유동/비유동 없음 → 금융, 둘 다 없음 → 일반
- [ ] SC-2: F2 판정 표 테스트 — 199.99 pass / 200 fail / 자본잠식 fail / 값 없음 no_data / 금융 no_data, 최신 vs 연간 기간 선택
- [ ] SC-3: 로컬 오판 사례 재판정(DART 실데이터 또는 저장된 근거) — 키움증권 금융 no_data, 유비쿼스홀딩스 일반(부채비율로 판정), 다우기술: 업종코드·구조 판별 결과를 기록(금융 구조면 no_data, 아니면 한계로 이월)
- [ ] SC-4: shadow — 참고 자료·판정·점수가 off 와 같고 `gate.fundamental_server` 만 추가 (단위 테스트)
- [ ] SC-5: live — [판단 사실]에 F2 줄, `reconcile` 후 `fundamental_check.F2` = 서버 값, LLM 과 다르면 `mismatch` (단위 테스트)
- [ ] SC-6: 진입 게이트 불변, 시장 분석 테스트 묶음 통과, 설정 API·화면 계약 일치
- [ ] SC-7: 장중 회차 1회 shadow 실측 — 서버 F2 vs LLM F2 불일치 수 (이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 금융 연결 지주(다우기술)를 금융으로 못 잡음 — 업종코드는 IT, 연결 재무상태표가 금융 구조인지 불확실 | Medium | Medium | SC-3 에서 실데이터로 확인. 못 잡으면 한계로 기록하고 지주회사 OFS 사이클로 이월 |
| 지주회사 KSIC 64992 를 금융으로 잘못 넣음 | Medium | Low | 판별 표에서 명시 제외 + 테스트 |
| DART 재무 누락으로 no_data 증가 | Low | Medium | 사유를 `재무 누락`으로 구분 기록, 기존 LLM 판정과 비교 |
| live 전환 시 점수 분포 변화 | Medium | Medium | 기본 shadow, 불일치 표본 확인 후 전환(운영자 결정) |
| 설정 컬럼 추가 → 마이그레이션(V110) 배포 순서 | Medium | Medium | V 번호 예약, 배포 순서를 archive 이월 항목에 기록 |
| 지침 문장 변경 → 기존 매수 에이전트 지침 reset 필요 | Low | High | prompt_chars 기대값 갱신, 배포 후 "기본 지침으로 바꾸기" 이월 항목 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 도메인 금융업 판별·F2 판정 (신규) | Domain | 순수 함수 |
| `JudgementFacts` / `facts.compute_facts` | Domain/Application | 서버 F2 필드 |
| `judgement.reconcile`, 매수 gate | Application | live 덮어쓰기, `gate.fundamental_server` |
| `criteria_block` / 판단 사실 렌더 | Application | live 에서 F2 줄 |
| 매수 지침(BUY_JUDGE) | Prompt | F2 문장 |
| `ma_setting` | DB | `industry_f2_mode` 컬럼 (V110) |
| 설정 API·화면 | API/Frontend | 모드 필드 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `JudgementFacts` | `momentum_signals`·`trend_gate`·`render` 판단 사실 블록 | 필드 추가 — 기존 계산 불변 확인 |
| `fundamental_check` | 점수 기준표(LLM), `gate.fundamental_check`, 판단 근거 화면 | live 에서 F2 값이 서버 값으로 바뀜 |
| `ma_setting` ORM | 설정 조회 전 경로 | V110 미적용 시 조회 실패 — 배포 순서 |
| 매수 지침 길이 | `test_default_prompts` `prompt_chars` | 기대값 갱신 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 대상 업종 | 금융·지주·수주·바이오 | **금융만** (사용자 결정) | 오판 사례 대부분이 금융 판별 문제 |
| 판정 주체 | 코드 / 문장만 전달 | **코드가 F2 판정 → 판단 사실** (사용자 결정) | 모멘텀 신호 수와 같은 원칙, 재현성 |
| 모드 | off/shadow/live / 바로 / shadow 만 | **설정 off/shadow/live, 기본 shadow** (사용자 결정) | 불일치 표본 확인 후 live |
| F2 적용 범위 | 금융만 / 전 종목 | **전 종목 서버 판정** | 금융 예외만 코드로 두면 일반 종목 F2 는 여전히 LLM 이 갈린다(모베이스전자·삼성전자 사례) |
| 기준값 위치 | 컬럼 / judgement_params JSON | **JSON**(`max_debt_ratio_pct`) | 다른 판단 임계값과 같은 곳, 마이그레이션 불필요 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-industry-f2`
- **마이그레이션 V110 예약** (`ma_setting.industry_f2_mode`, COMMENT 필수)
- 지침 변경 → `prompt_chars` 기대값 갱신, 배포 후 매수 지침 reset
- 프론트 설정 화면 변경 시 node_modules junction

---

## 9. Next Steps

1. [ ] Design: KSIC 세분류 표, 재무상태표 구조 판별 계정명, 판단 사실 F2 줄 문구, `gate.fundamental_server` 모양, 설정 화면 위치, 다우기술 실데이터 확인(연결 재무상태표 구조)
2. [ ] `/pdca design ma-industry-f2`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — 로컬 36건 F 기록 근거, 금융만·코드 F2(전 종목)·off/shadow/live 기본 shadow (사용자 결정) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — FR-06 gate 를 평평한 구조로(Design §3.4), FR-07 off 의 health 기록 범위, FR-09 기준값 노출 경로 명시 | 배상규 |
