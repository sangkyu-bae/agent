# ma-correlation-guard Planning Document

> **Summary**: 매수 대상이 지금 보유 종목과 가격이 같이 움직이면(최근 60거래일 일간 수익률 상관 ≥ 0.7) 같은 묶음으로 세고, 같은 묶음 보유가 한도(기본 1) 이상이면 진입 게이트 사유로 판정한다. 기본 shadow — 기록만 남긴다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 9 (테마 맵 — 데이터 소스 없이 가격 동반 등락으로 대체)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 보유 집중은 섹터 이름으로만 센다. 섹터가 비어 있거나(로컬 포지션 2건 모두 없음) 업종명이 달라도 실제로는 같이 움직이는 종목(같은 테마)을 여러 개 들고 있을 수 있다. prism 의 테마 맵은 뉴스 데이터 소스가 필요해 보류였다 |
| **Solution** | 외부 소스 없이 KIS 일봉으로 매수 대상과 각 보유 종목의 최근 60거래일 일간 수익률 상관계수를 계산한다. 0.7 이상이면 같은 묶음이고, 같은 묶음 보유 수가 한도(기본 1) 이상이면 `CORRELATION_LIMIT(…)` 사유. 모드 off/shadow/live(기본 shadow, V114) |
| **Function/UX Effect** | shadow 는 매수 기록 `gate.correlation` 에 보유 종목별 상관·묶음 여부·"live 였다면 막혔는지"를 남긴다. 판단 근거 화면에 한 줄, 설정 탭에 모드 카드 |
| **Core Value** | 섹터 분류에 기대지 않고 실제 가격 움직임으로 보유 집중을 잰다. 같은 테마에 몰려 함께 손절되는 위험을 코드 규칙으로 막을 준비를 한다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터 한도는 이름으로만 센다 — 섹터 없음·업종명 차이로 같은 테마 동시 보유를 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 로컬 보유 0건(실표본 없음), 우연 상관(시장 전체 동조 국면에 다수 종목 상관 상승), 일봉 조회 비용·실패, 상장 기간 짧은 종목, V114 배포 순서 |
| **SUCCESS** | 상관 계산·판정 표 테스트, shadow 무영향 + 기록, live 사유, 회차당 보유 일봉 1회 조회, 가상 보유 재현 |
| **SCOPE** | 보유 종목 대상 상관 게이트(매수). 회차 후보 묶음 화면(테마 맵 시각화)·매도 판단·뉴스 테마는 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

매수할 때 이미 보유한 종목과 같이 움직이는 종목을 겹쳐 사지 않도록, 가격 상관으로 보유 집중을 재는 진입 게이트를 shadow 로 만든다.

### 1.2 Background — 코드·로컬 (2026-12-03)

| 항목 | 값 |
|---|---|
| 섹터 한도 | `SectorConcentrationPolicy.check` — 섹터 이름 겹침으로 `SECTOR_LIMIT`·`SECTOR_RATIO`. 섹터를 모르면 막지 않음(`SECTOR_UNKNOWN` 기록) |
| 로컬 포지션 | 청산 2건([E2E] 삼성전자·HC홈센타), 두 건 모두 섹터 없음. **보유 중 0건** |
| 매수 판단 | 71건, 섹터 사유 5건 |
| 매수 대상 일봉 | 사전 수집 `get_price_history` interval D, limit 250 (`evidence.DAILY_BARS`) |
| 보유 종목 일봉 | 매도 경로만 limit 30 (`positions.HELD_BARS`), 매수 판단에서는 받지 않음 |
| shadow/live 선례 | `reentry_mode`(V111)·`fundamental_gate_mode`(V112) — 게이트 인자 `extra_reasons`, `gate.<key>` 기록 |

### 1.3 Related Documents

- 비교: `docs/research/prism-insight-comparison.md` §4-9
- 섹터 겹침: `docs/archive/2026-12/sector-broad-overlap/`
- 같은 패턴: `docs/archive/2026-12/ma-reentry-guard/`, `docs/archive/2026-12/ma-fundamental-gate/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 일간 수익률 계산(날짜 맞춤), 피어슨 상관, 묶음 판정·사유 — 순수 함수
- [ ] 보유 종목 일봉: 회차당 1회 조회(보유 종목만), 회차 중 새로 진입한 종목은 처음 필요할 때 조회해 같은 캐시에 넣음
- [ ] 매수 대상 일봉: 사전 수집 결과(250개) 재사용 — 추가 호출 없음
- [ ] 게이트: live 에서 `CORRELATION_LIMIT(…)` 사유, shadow 는 실제 게이트 불변 + `gate.correlation`
- [ ] 설정: `correlation_mode` off/shadow/live(기본 shadow, **V114**), 기준 `judgement_params` 3키(기간 60·문턱 0.7·한도 1)
- [ ] 설정 화면·API·판단 근거 한 줄·미진입 사유 라벨
- [ ] 가상 보유 재현 스크립트(로컬 보유 0건 대체)

### 2.2 Out of Scope

- 회차 후보끼리 묶어 보여 주는 테마 맵 화면
- 매도 판단(보유 종목끼리 상관)
- 뉴스·검색 기반 테마
- 섹터 한도와 합산
- 매수 지침·점수표 변경(지침 문장 변경 없음)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 상관: 매수 대상과 보유 종목의 **같은 날짜** 종가로 일간 수익률을 만들고 최근 60개(기간) 겹치는 날로 피어슨 상관. 겹치는 수익률이 40개 미만이면 판정 안 함(`corr: null`, 사유 `insufficient`) | High |
| FR-02 | 묶음: 상관 ≥ 0.7(문턱)인 보유 종목. 같은 종목 재매수는 기존 `already_held` 가 막으므로 제외 | High |
| FR-03 | 같은 묶음 보유 수 ≥ 한도(기본 1)면 막힘. 사유 `CORRELATION_LIMIT(005930 0.82, 000660 0.75)` (종목·상관, 상관 내림차순) | High |
| FR-04 | 모드 off: 조회·판정·기록 없음. shadow: 실제 게이트 불변, `gate.correlation` = `{mode, window, threshold, max_held, pairs:[{symbol, corr, overlap, note}], correlated, would_block}`. live: 같은 기록 + 사유 | High |
| FR-05 | 보유 종목 일봉: 회차당 1회(보유 종목만, limit = 기간+α). 회차 중 새로 진입한 종목은 처음 필요할 때 조회. 조회 실패 종목은 `corr: null`, 사유 `bars_unavailable` — 판단은 계속 | High |
| FR-06 | 매수 대상 일봉이 없으면(사전 수집 실패) 판정 안 함, 기록 `{mode, error}` | Medium |
| FR-07 | 보유 0건이면 조회·판정 없이 `pairs: []`, `would_block: false` | Medium |
| FR-08 | 시세 없음 경로도 기록 | Medium |
| FR-09 | 설정: `correlation_mode` 컬럼(V114), 기준은 `judgement_params` 3키(기간 20~249·문턱 0.5~0.95·한도 1~5). 설정 API·화면에 모드 | Medium |
| FR-10 | 판단 근거 화면 한 줄(`가격 동반 — 005930 0.82 (문턱 0.7, 한도 1) · 기록만 · 막힘 대상`), 미진입 사유 라벨 `CORRELATION_LIMIT` = '보유 종목과 동반 등락' | Low |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | off·shadow 에서 진입 판정 불변, LLM 입력·지침 불변 |
| 비용 | KIS 추가 호출 = 회차당 보유 종목 수(+ 회차 중 새 진입 수). 매수 대상은 0 |
| 재현성 | 같은 일봉·기준이면 같은 판정(Decimal/float 반올림 소수 2자리 기록) |
| 규칙 | 계산·판정은 도메인 순수 함수, 함수 40줄·if 2단계, 도메인은 도메인만 import |

---

## 4. Success Criteria

- [ ] SC-1: 계산·판정 표 테스트 — 완전 동조 1.0, 반대 −1.0, 겹치는 날 부족 → 판정 안 함, 날짜 어긋남 맞춤, 문턱 경계(0.7 포함), 한도 1·2, 사유 정렬
- [ ] SC-2: shadow — 진입 판정·사유·포지션 수가 off 와 같고 `gate.correlation` 만 추가
- [ ] SC-3: live — 사유 추가로 미진입, 브리프 가정 게이트(would)에도 반영
- [ ] SC-4: 조회 — 회차 안 여러 매수 판단에서 보유 종목 일봉 조회가 종목당 1회, 실패 종목은 `bars_unavailable`
- [ ] SC-5: 가상 보유 재현 — 로컬 KIS 일봉으로 같은 업종 대형주 쌍(예: 반도체 2종목)은 묶이고 다른 업종 쌍은 안 묶이는지 확인, 상관 분포 기록
- [ ] SC-6: 시장 분석 테스트 묶음 통과, 설정 API·화면 계약 일치
- [ ] SC-7: 장중 shadow 실측 — 보유가 있는 회차의 매수 기록 `gate.correlation` (이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 실표본 없음(보유 0건) | Medium | High | 기본 shadow, SC-5 가상 보유 재현으로 상관 분포 확인 후 문턱 검토 |
| 시장 전체 동조 국면(급락장)에서 상관이 모두 높아짐 | Medium | Medium | 문턱·기간 JSON 조정, shadow 표본에서 체제별 상관 분포 확인. 시장 대비 초과수익 상관은 후속 후보 |
| 보유 일봉 조회 실패·지연 | Low | Medium | 회차당 1회 캐시, 실패 종목은 판정 제외(막지 않음) |
| 상장 기간 짧은 종목 | Low | Medium | 겹치는 날 40개 미만이면 판정 안 함 |
| V114 배포 순서 | Medium | Medium | archive 이월 항목에 기록 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 상관 계산·묶음 판정 (신규) | Domain | 순수 함수 + 모드 enum |
| `JudgementParams` | Domain | 3키 |
| 보유 일봉 캐시 (신규) | Application | 회차 단위 캐시, 조회는 기존 `MarketTools.call` |
| `judgement._gate_and_enter` | Application | 판정·기록 (헬퍼 호출만), `extra_reasons` 에 사유 추가 |
| `ma_setting` | DB | `correlation_mode` (V114) |
| 설정 API·화면, 판단 근거 화면 | API/Frontend | 모드 필드, 한 줄, 사유 라벨 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `EntryGatePolicy.check` | `extra_reasons` (재진입·재무와 공유) | 인자 변경 없음 |
| 매수 gate JSON | 판단 근거, 미진입 사유 집계 | 키 추가 |
| `ma_setting` ORM | 설정 조회 전 경로 | V114 미적용 시 조회 실패 |
| 매수 대상 일봉(사전 수집) | 리포트 근거·facts | 읽기만 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 용도 | 보유 집중 게이트 / 후보 묶음 표시 / 둘 다 | **보유 집중 게이트** (사용자 결정) | 섹터 한도의 빈틈을 바로 메움, 화면 범위 최소 |
| 기준 | 60일 ≥0.7 / 120일 ≥0.6 / 20일 ≥0.8 | **60거래일 상관 ≥ 0.7** (사용자 결정) | 최근 테마 반영과 안정성의 중간, JSON 조정 |
| 막는 규칙 | 별도 한도 / 섹터 합산 / 기록만 | **별도 한도, 기본 1** (사용자 결정) | 어느 규칙이 막았는지 분명 |
| 보유 일봉 조회 | 회차당 1회 / 판단마다 | **회차당 1회, 보유 종목만** (사용자 결정) | 호출 수 = 보유 수, 회차 중 새 진입은 첫 필요 시 조회 |
| 모드 위치 | 컬럼 / JSON | 설정 컬럼 V114 | 다른 모드와 같은 운영 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-correlation-guard`
- **마이그레이션 V114 예약** (`ma_setting.correlation_mode`, COMMENT 한 줄, `_ALTERS` 추가)
- 지침 변경 없음
- 프론트 변경 → node_modules junction (삭제 전 먼저 제거)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 상관 계산 위치(도메인 float vs Decimal), 캐시 수명(회차 id 키), 사유·gate 모양, 게이트 인자 연결, 설정·판단 근거 문구
2. [ ] `/pdca design ma-correlation-guard`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 로컬 보유 0·청산 2(섹터 없음), 보유 집중 게이트·60일 ≥0.7·별도 한도 1·회차당 1회 조회·V114 shadow (사용자 결정) | 배상규 |
| 0.2 | 2026-12-03 | Check 반영 — FR-04 기록 키 `max_held`·`note`, FR-09 기간 범위 20~249(대상 사전 수집 250봉의 수익률 수) | 배상규 |
