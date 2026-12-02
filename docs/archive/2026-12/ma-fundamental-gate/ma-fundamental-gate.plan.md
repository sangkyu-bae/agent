# ma-fundamental-gate Planning Document

> **Summary**: 약세·강한 하락 체제에서 재무 확인(F1~F4) 미달이 있는 매수를 진입 게이트 사유 `FUNDAMENTAL_GATE` 로 판정한다. 기본 shadow — 기록만 남기고 진입 판정은 바꾸지 않는다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 7 (펀더 하드 게이트, 약세장), §4.1 단계 3

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 재무 확인(F1~F4)은 LLM 점수 기준표에만 쓰인다. 약세장에서 재무 미달 종목이라도 점수만 기준을 넘으면 진입 게이트를 통과한다. 지금 표본에서는 점수표가 걸러 냈지만(재무 미달 17건 모두 점수 4~6점), 이를 보장하는 규칙은 없다 |
| **Solution** | 진입 게이트에 재무 조건을 더한다. 약세(bear)·강한 하락(strong_bear) 체제에서 reconcile 후 `fundamental_check` 의 fail 수가 체제별 허용 수(기본 0)를 넘으면 사유 `FUNDAMENTAL_GATE(…)`. 모드 off/shadow/live(기본 shadow, V112): shadow 는 `gate.fundamental_gate` 에 "live 였다면 막혔는지"만 남긴다 |
| **Function/UX Effect** | "점수는 통과했지만 재무 미달" 진입이 생기면 매수 기록과 판단 근거에 보인다. live 로 바꾸면 약세장에서 그런 진입이 막힌다 |
| **Core Value** | 약세장의 재무 필터를 LLM 점수에만 맡기지 않고 코드 규칙으로 보장할 준비를 한다. 막을 사례가 아직 0건이라 기록부터 쌓는다(§4.1 "게이트를 늘리는 항목은 shadow 부터") |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 재무 미달 종목이 점수만 넘으면 진입할 수 있다 — 재무 필터가 LLM 점수표에만 있다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 약세장 진입 감소, LLM 재무 판정 흔들림이 게이트로 번짐, V112 배포 순서 |
| **SUCCESS** | 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.fundamental_gate` 기록, live 에서 사유 추가, 로컬 기록 재판정(17건 모두 이미 점수 미달 → 추가 차단 0) |
| **SCOPE** | 약세·강한 하락 체제, fail 1개 이상(체제별 허용 수 JSON 조정), 모드 off/shadow/live. 점수표·지침·F 판정 방식은 바꾸지 않음 |

---

## 1. Overview

### 1.1 Purpose

재무 확인 미달을 약세장 진입 게이트 조건으로 판정해 기록(shadow)하고, live 면 막는다.

### 1.2 Background — 로컬 매수 판단 (2026-12-01)

| 항목 | 값 |
|---|---|
| 매수 판단 | 68건 — 강한 하락 45 · 중립 23 (약세·강세 0) |
| 재무 확인 기록 | 41건 — fail 0개 24 · 1개 16 · 2개 1 |
| 항목별 fail | F1 2 · F2 11 · F3 5 · F4 0 (no_data F1 9 · F2 10 · F3 11 · F4 15) |
| fail ≥1 인 17건 | 모두 점수 4~6점, 점수 미달로 skip — **게이트가 추가로 막았을 진입 0건** |
| 강한 하락 체제 fail ≥1 | 8건 (드림시큐리티 4·모베이스전자 2·삼현·다우기술) |

prism 은 약세장에서 펀더 미달을 하드 게이트로 둔다. 우리는 점수표("재무 확인 미달 2개 이상 → 1~2점")에만 있다.

### 1.3 사용 가능한 재료 (코드 확인)

| 재료 | 위치 |
|---|---|
| 재무 확인 결과 | reconcile 후 `verdict.fundamental_check` (`{F1..F4: {result, note}}`) — live F2 는 서버 값(ma-industry-f2) |
| 진입 게이트 | `account.EntryGatePolicy.check` → `_criteria_reasons`(모멘텀·추세 게이트) |
| 체제 | `Regime` (strong_bull·bull·neutral·bear·strong_bear) |
| shadow/live 선례 | `reentry_mode`(V111) — 사유 튜플을 게이트 인자로, `gate.reentry` 기록 |

### 1.4 Related Documents

- 비교·순서: `docs/research/prism-insight-comparison.md` §4·§4.1
- 미진입 사유 집계: `docs/archive/2026-12/ma-entry-gate-diagnostics/`
- F2 서버 판정: `docs/archive/2026-12/ma-industry-f2/`
- 재진입 냉각(같은 패턴): `docs/archive/2026-12/ma-reentry-guard/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 재무 게이트 판정(체제·fundamental_check·허용 수 → 막힘 여부·사유·fail 항목) — 순수 함수
- [ ] 게이트: live 에서 `FUNDAMENTAL_GATE(…)` 사유, shadow 는 실제 게이트 불변 + `gate.fundamental_gate`
- [ ] 설정: `fundamental_gate_mode` off/shadow/live(기본 shadow, **V112**), 허용 수 `judgement_params` (`fundamental_max_fails_bear`·`fundamental_max_fails_strong_bear`, 기본 0, 0~4)
- [ ] 설정 화면·API·판단 근거 화면(gate.fundamental_gate 한 줄)·미진입 사유 라벨
- [ ] 로컬 기록 재판정 스크립트

### 2.2 Out of Scope

- 점수 기준표·매수 지침 변경 (지침 문장 변경 없음 → reset 불필요)
- 중립·강세 체제 게이트
- no_data 를 미달로 세기
- F1·F3·F4 서버 판정(계속 LLM)
- 과거 기록 소급

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 대상 체제: bear·strong_bear. 그 밖 체제는 판정하지 않음(기록에 `applies: false`) | High |
| FR-02 | 미달 = reconcile 후 `fundamental_check` 에서 result 가 `fail` 인 항목. no_data·없음은 세지 않음 | High |
| FR-03 | 체제별 허용 수(기본 0)를 넘으면 막힘. 사유 `FUNDAMENTAL_GATE(F2·F3, strong_bear)` (fail 항목·체제) | High |
| FR-04 | 모드 off: 판정·기록 없음. shadow: 실제 게이트 불변, `gate.fundamental_gate` = `{mode, regime, applies, fails, max_fails, would_block}`. live: 같은 기록 + 사유 | High |
| FR-05 | `fundamental_check` 가 없으면(파싱 실패·구 기록) 판정하지 않음(`fails: null`, `would_block: false`) | Medium |
| FR-06 | 시세 없음 경로도 기록 | Medium |
| FR-07 | 설정: `fundamental_gate_mode` 컬럼(V112), 허용 수는 `judgement_params` 2키(0~4). 설정 API·화면에 모드 | Medium |
| FR-08 | 판단 근거 화면에 한 줄, 미진입 사유 라벨 `FUNDAMENTAL_GATE` = '약세장 재무 미달' — LLM 미진입 코드 `FUNDAMENTAL_FAIL`('재무 확인 미달')과 이름을 나눔(Design 사용자 결정) | Low |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | off·shadow 에서 진입 판정 불변, LLM 입력·지침 불변 |
| 재현성 | 같은 fundamental_check·체제·기준이면 같은 판정 |
| 규칙 | 판정은 도메인 순수 함수, 함수 40줄·if 2단계 |

---

## 4. Success Criteria

- [ ] SC-1: 판정 표 테스트 — 강한 하락 fail 1 → 막힘, 약세 fail 1 → 막힘, 중립 fail 2 → 판정 안 함, no_data 만 → 통과, 허용 1 에서 fail 1 → 통과·fail 2 → 막힘, fundamental_check 없음 → 판정 안 함
- [ ] SC-2: shadow — 진입 판정·사유·포지션 수가 off 와 같고 `gate.fundamental_gate` 만 추가
- [ ] SC-3: live — 사유 추가로 미진입, 브리프 가정 게이트(would)에도 반영
- [ ] SC-4: 로컬 기록 재판정 — 강한 하락 fail ≥1 8건이 `would_block`, 그러나 모두 이미 점수 미달(추가 차단 0) 확인
- [ ] SC-5: 시장 분석 테스트 묶음 통과, 설정 API·화면 계약 일치
- [ ] SC-6: 장중 회차 shadow 실측 — 약세·강한 하락 체제 매수 기록에 `gate.fundamental_gate` (이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 표본 0건 — 효과 미검증 | Medium | High | 기본 shadow, `would_block` 이면서 점수 통과인 건수를 보고 live 결정 |
| LLM 의 F 판정 흔들림이 게이트로 번짐(같은 종목 회차마다 다름) | Medium | Medium | shadow 기간 동안 회차별 불일치 확인, F2 는 서버 판정 live 로 안정화 가능 |
| live 전환 시 약세장 진입 감소 | Medium | Medium | 체제별 허용 수 JSON 조정(0~4) |
| V112 배포 순서 | Medium | Medium | archive 이월 항목에 기록 |
| 미진입 코드 이름 겹침(LLM `FUNDAMENTAL_FAIL` vs 게이트 사유) | Low | High | 게이트 사유를 `FUNDAMENTAL_GATE` 로 나눔(Design 확정) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 재무 게이트 판정 (신규) | Domain | 순수 함수 + 모드 enum |
| `EntryGatePolicy.check` | Domain | 재무 사유 인자(기본 없음) |
| `JudgementParams` | Domain | 허용 수 2키 |
| `judgement._gate_and_enter` | Application | 판정·기록 (헬퍼 호출만) |
| `ma_setting` | DB | `fundamental_gate_mode` (V112) |
| 설정 API·화면, 판단 근거 화면 | API/Frontend | 모드 필드, 한 줄 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `EntryGatePolicy.check` | `_gate_and_enter`(실제·would), 테스트 | 기본값으로 기존 호출 무수정 |
| 매수 gate JSON | 판단 근거, 미진입 사유 집계 | 키 추가 |
| `ma_setting` ORM | 설정 조회 전 경로 | V112 미적용 시 조회 실패 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 진행 방식 | shadow / 측정만 / 보류 | **shadow** (사용자 결정) | 재진입 냉각과 같은 방식, 약세장 대비 |
| 기준 | 약세 fail1 / fail2 / 중립 포함 | **약세·강한 하락, fail 1개 이상** (사용자 결정) | 약세장 필터 목적, no_data 제외 |
| 모드 위치 | 컬럼 / JSON | **설정 컬럼 V112** (사용자 결정) | 다른 모드와 같은 운영 |
| 허용 수 위치 | 컬럼 / JSON | JSON 2키 | 다른 임계값과 같은 곳, 마이그레이션 최소 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-fundamental-gate`
- **마이그레이션 V112 예약** (`ma_setting.fundamental_gate_mode`, COMMENT 한 줄, `_ALTERS` 추가)
- 지침 변경 없음
- 프론트 변경 → node_modules junction (삭제 전 먼저 제거)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 판정 함수·사유 문자열, gate 모양, 게이트 인자 위치(재진입과 합칠지), 설정·판단 근거 문구, 미진입 코드 겹침 처리
2. [ ] `/pdca design ma-fundamental-gate`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — 로컬 68건(fail≥1 17건 모두 점수 미달), shadow·약세/강한 하락 fail≥1·V112 (사용자 결정) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — 사유 코드 `FUNDAMENTAL_GATE`·라벨 '약세장 재무 미달'(Design 결정)로 정정 | 배상규 |
