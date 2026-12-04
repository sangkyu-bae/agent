# ma-shadow-review Planning Document

> **Summary**: 기본 shadow 로 기록만 하는 판단 장치들(매수 7·매도 2)의 `gate.*` 기록을 기간·체제별로 모아, 장치마다 "live/on 으로 켜면 무엇이 달라지는지"를 숫자로 보여 준다. 관심종목 탭 미진입 사유 카드를 넓힌다. 새 규칙·마이그레이션 없음
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **출처**: ma-correlation-guard·ma-distribution-days 보고서 §7·§8 — shadow 장치 전환 판단표

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 재진입·재무·동반 등락·분산일·F2 판정·과거 거래·브리프 보정·매도 공시가 모두 shadow(또는 기록만)로 돌고 있다. 각 장치를 켜도 되는지 보려면 매수·매도 기록의 `gate` JSON 을 장치마다 직접 열어 세야 한다 |
| **Solution** | 기존 미진입 사유 집계(`entry_gate_stats`)에 장치별 요약을 더한다. 장치마다 기록 수·막힘 대상 수·**추가 차단 수**(막힘 대상인데 실제 게이트는 통과 — live 로 켜면 새로 막힐 건)·오류 수를 내고, 표본이 기준(20건) 미만이면 '표본 부족'으로 표시한다. 매도 기록(과거 거래·중대 공시)도 같이 |
| **Function/UX Effect** | 관심종목 탭 '미진입 사유' 카드에 '판단 장치' 표가 생긴다. 현재 모드(끔·기록만·적용)와 기간·체제 필터를 그대로 쓴다. 전환 권장 문구는 만들지 않는다 |
| **Core Value** | 일곱 개가 넘는 shadow 장치의 live/on 전환을 감이 아니라 같은 기간·같은 기록에서 센 숫자로 정할 수 있게 한다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 장치가 늘었는데 전환 근거를 보려면 gate JSON 을 장치마다 직접 세야 한다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 장치마다 기록 모양이 달라 "막힘 대상" 정의가 다름(F2·브리프·과거 거래), 이전 기록에는 키가 없음, 표본이 적어 숫자를 과신, 미진입 사유 카드가 길어짐 |
| **SUCCESS** | 장치별 집계 순수 함수 표 테스트, 추가 차단 정의 일치, 표본 부족 표시, 기존 집계 응답 불변 + 키 추가, 매도 포함, 로컬 기록 재현 |
| **SCOPE** | 집계·표시만. 전환 권장 문구·자동 전환·새 게이트·마이그레이션·장치별 상세 목록 화면은 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

shadow 장치들의 기록을 한곳에서 같은 기준으로 세어, 운영자가 live/on 전환을 숫자로 판단하게 한다.

### 1.2 Background — 코드·로컬 (2026-12-03)

| 항목 | 값 |
|---|---|
| 기존 집계 | `MarketAnalysisQueries.entry_gate_stats` → `summarize_gates`(도메인 `entry_diagnostics`) — 기간 today/7d/30d·체제·미확정 포함 필터, 관심종목 탭 `GateStatsCard` |
| 기존 행 조회 | `QueryRepository.buy_gate_rows` — 매수만, gate JSON 포함 |
| 로컬 기록 | 77건(2026-11-26~12-03), 매수 74(진입 1)·매도 3 |
| 로컬 장치 키 | reentry 9 · fundamental_server 11 · fundamental_gate 6 · journal_recall 3 · correlation 3 · macro 23 · distribution 0 · `would_block` 0 |

### 1.3 장치와 기록 모양

| 장치 | gate 키 | 종류 | "달라지는 것" |
|---|---|---|---|
| 재진입 냉각 | `reentry` | 매수 게이트 | `would_block` |
| 약세장 재무 게이트 | `fundamental_gate` | 매수 게이트 | `would_block`(applies 일 때) |
| 보유 동반 등락 | `correlation` | 매수 게이트 | `would_block` |
| 시장 분산일 | `distribution` | 매수 게이트 | `would_block` |
| F2 서버 판정 | `fundamental_server` | 매수 판정 교체 | 서버 F2 가 LLM F2 와 다름(`mismatch`) |
| 시장 브리프 보정 | `macro` | 매수 점수 보정 | `would_pass` ≠ `actual_pass` |
| 과거 거래(매수·매도) | `journal_recall` | 참고 자료 주입 | 고른 사례 ≥ 1 |
| 보유 중 공시(매도) | `disclosures` | 표시만(이미 on) | 중대 공시 ≥ 1 |

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 장치별 집계 순수 함수(행 목록 → 장치 요약)
- [ ] 행 조회: 매도 행도 읽기(기존 `buy_gate_rows` 를 kind 인자로 넓히거나 매도용 추가)
- [ ] 응답: `entry_gate_stats` 에 `devices` 키 추가(기존 키 불변), 현재 모드 포함
- [ ] 화면: 미진입 사유 카드에 '판단 장치' 표, 표본 부족 표시
- [ ] 로컬 기록으로 집계 재현

### 2.2 Out of Scope

- live/on 권장 문구, 자동 전환
- 장치별 상세 목록(어느 종목이 막힘 대상이었는지)
- 새 게이트·마이그레이션·설정 키
- 장치 기록 모양 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 매수 게이트 4종(reentry·fundamental_gate·correlation·distribution): 기록 수, 오류 수(`error` 키), 막힘 대상 수(`would_block`), **추가 차단 수**(막힘 대상이고 그 기록의 실제 게이트가 통과 = `gate.passed` true) | High |
| FR-02 | F2 서버 판정: 기록 수, 판정 불가 수(`f2` null), 서버·LLM 불일치 수, 서버 fail 수 | High |
| FR-03 | 브리프 보정: 기록 수, 보정으로 통과 여부가 달라질 수(`would_pass` ≠ `actual_pass`, 둘 다 값 있을 때) — 통과로 바뀜/막힘으로 바뀜 나눠서 | High |
| FR-04 | 과거 거래: 매수·매도 각각 기록 수, 사례를 고른 수(`picked` ≥ 1), 오류 수 | Medium |
| FR-05 | 보유 중 공시(매도): 기록 수, 중대 공시 있는 수(`critical` ≥ 1), 조회 오류 수 | Medium |
| FR-06 | 장치마다 현재 모드(설정값)를 같이 낸다 | Medium |
| FR-07 | 기록 수가 20건 미만이면 `sample_short: true` | Medium |
| FR-08 | 필터: 기존 기간·체제·미확정 포함을 그대로 적용(매도 행도 같은 기간·미확정 규칙, 체제는 매도 기록의 regime) | Medium |
| FR-09 | 기존 `entry_gate_stats` 응답 키는 바꾸지 않고 `devices` 만 더한다 | High |
| FR-10 | 화면: 카드 안 '판단 장치' 표 — 장치명·모드·기록 수·막힘 대상(비율)·추가 차단·오류, 표본 부족이면 행에 표시 | Medium |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | 판단·진입·청산 불변, 기존 집계 숫자 불변 |
| 비용 | 기존 조회 1회 + 매도 행 조회 1회 |
| 규칙 | 집계는 도메인 순수 함수, 함수 40줄·if 2단계 |

---

## 4. Success Criteria

- [ ] SC-1: 집계 표 테스트 — 장치마다 기록 없음·오류·막힘 대상·추가 차단(통과/미통과)·이전 기록(키 없음)·표본 부족 경계(19/20)
- [ ] SC-2: F2·브리프·과거 거래·공시 지표 정의 테스트
- [ ] SC-3: 응답 계약 — 기존 키 불변(기존 테스트 통과) + `devices` 모양, 필터가 매도 행에도 적용
- [ ] SC-4: 화면 — 표 렌더, 표본 부족 표시, 모드 라벨
- [ ] SC-5: 로컬 기록 재현 — 장치별 숫자를 로컬 77건으로 확인(스크립트 결과 = API 결과)
- [ ] SC-6: 시장 분석 테스트 묶음 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 장치마다 "달라지는 것" 정의가 다름 | Medium | High | 장치 종류별 지표를 나눠 정의(§1.3), 화면 열 이름을 종류에 맞춤 |
| 이전 기록에 키 없음 → 비율 왜곡 | Low | High | 비율의 분모는 그 장치 기록 수(키 있는 행)만 |
| 시세 없음 경로는 `gate.passed` 없음 | Low | Medium | 추가 차단은 `passed` 가 true 인 행만, 없는 행은 세지 않음 |
| 표본 과신 | Medium | Medium | 20건 미만 표본 부족 표시, 권장 문구 없음 |
| 카드가 길어짐 | Low | Medium | 표는 접기(기본 펼침 여부는 Design) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 장치 집계 (신규) | Domain | 순수 함수 |
| `QueryRepository` | Infrastructure | 매도 행 조회 |
| `entry_gate_stats` | Application | `devices` 키 추가 |
| `GateStatsCard` | Frontend | 판단 장치 표 |
| 타입 | Frontend | 응답 타입 확장 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `entry_gate_stats` 응답 | `GateStatsCard`, 테스트 | 키 추가만 |
| `buy_gate_rows` | `entry_gate_stats` | 그대로 또는 kind 인자 기본값 buy |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 위치 | 카드 확장 / 새 탭 / 설정 탭 | **미진입 사유 카드 확장** (사용자 결정) | 같은 필터·같은 API 재사용 |
| 지표 | 막힘·추가 차단·오류 / 막힘 비율만 | **막힘 대상 + 추가 차단 + 오류** (사용자 결정) | live 영향을 과대평가하지 않음 |
| 판단 도움 | 숫자+표본 부족 / 권장 문구 | **숫자 + 표본 부족 표시** (사용자 결정) | 새 기준값을 만들지 않음 |
| 범위 | 매수만 / 매수+매도 | **매수 + 매도** (사용자 결정) | 매도 과거 거래·공시 표시도 판단 대상 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-shadow-review`
- 마이그레이션 없음, 지침 변경 없음
- 프론트 변경 → node_modules junction (삭제 전 먼저 제거)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 장치 표(키·종류·지표) 상수 위치, 매도 행 조회 방식, 응답 모양, 카드 표 문구·접기
2. [ ] `/pdca design ma-shadow-review`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 로컬 77건(장치 키 분포·막힘 대상 0), 카드 확장·막힘+추가 차단+오류·숫자+표본 부족·매수+매도 (사용자 결정) | 배상규 |
