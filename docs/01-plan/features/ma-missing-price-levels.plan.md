# ma-missing-price-levels Planning Document

> **Summary**: 현재가가 최근 고점에 있을 때 목표가가 비는 문제를, 서버가 250봉 일봉에서 저항·지지 후보를 계산해 매수 판단에 넘기는 방식으로 고친다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-23
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 12월 1일 이후 매수 판단 62건 중 12건이 목표가나 손절가가 비어 `PRICE_LEVELS_MISSING` 으로 보류됐다. 그중 7건은 점수 6~7점이었다. |
| **Solution** | 서버가 250봉 일봉에서 현재가 위 고점·아래 저점을 코드로 뽑아 매수 판단의 가격 재료로 넘긴다. off/shadow/live 설정을 두고 shadow 로 시작한다. |
| **Function/UX Effect** | shadow 에서는 "후보를 줬다면 목표가·손익비가 얼마였을지"가 `gate.levels` 에 남고 미진입 사유 카드에 건수가 보인다. live 에서는 그 값으로 손익비·손절폭 조건을 실제로 검사한다. |
| **Core Value** | 가격을 못 정해서 탈락한 종목을 손익비로 평가할 수 있게 된다. 진입 여부는 여전히 손익비·손절폭 기준이 정한다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 기술적 분석 섹션이 최근 고점·저점에서만 지지·저항을 골라, 현재가가 최근 고점에 있으면 목표가가 비고 손익비를 계산하지 못한다 |
| **WHO** | 시장 분석 기능을 운영하며 진입 기준을 조정하는 관리자 |
| **RISK** | 먼 고점이 목표가가 되면 손익비가 부풀어 진입이 늘어난다 — shadow 로 먼저 기록하고 사후 추적으로 확인한 뒤 전환한다 |
| **SUCCESS** | 12월 누락 12건을 저장된 일봉으로 다시 계산했을 때 목표가 누락 10건 모두에 후보가 나온다 · off 일 때 판단 결과가 지금과 같다 |
| **SCOPE** | 서버 후보 계산 → 매수 판단 입력·기록 → 설정(V123)·집계 표시. 신고가 목표가 규칙과 지침 문구 재작성은 제외 |

---

## 1. Overview

### 1.1 Purpose

매수 판단이 목표가·손절가를 정하지 못해 손익비 검사 자체를 건너뛰는 경우를 줄인다. 진입 기준(손익비·손절폭)은 바꾸지 않는다.

### 1.2 Background

로컬 기록(2026-11-26~12-23, 매수 판단 116건)을 조회한 결과다.

| 구간 | 매수 판단 | 둘 다 없음 | 목표가만 없음 | 손절가만 없음 |
|---|---|---|---|---|
| 11-26~11-30 | 54 | 25 | 1 | 1 |
| 12-01 이후 | 62 | 0 | 10 | 2 |
| (그중 12-14 이후) | 18 | 0 | 0 | 0 |

- **둘 다 없음 25건**은 모두 11월 기록이다. `gate.levels` 진단이 생기기 전이라 원인 기록이 없고, 12월 1일 이후 다시 나오지 않았다. 이번 범위에서 다루지 않는다.
- **목표가만 없음 10건**은 원인이 같다. 판단 근거에 "현재가가 최근 고가이고 그 위 일봉 저항 가격이 없다"고 적혀 있다. 10건 모두 가격 재료는 있었고(`material.present=true`, 저항 2~4개), 서버가 아는 250봉 고점(`levels.high_n`)은 10건 모두 현재가보다 높았다.
  - 예: 007700(12-08, 7점) 현재가 16,300원 · 250봉 고점 23,350원 · 손익비 2.0에 필요한 목표가 20,380원.
- **손절가만 없음 2건**(006340, 416180)은 급등 뒤라 현재가 가까이에 확정 지지가 없어서 비웠다.
- 점수 분포: 12건 중 7점 3건, 6점 5건(목표가 누락 4·손절가 누락 1), 5점 이하 4건.

원인은 기술적 분석 섹션 지침이다. "일봉 근거의 최근 고점·저점에서 가까운 지지 2개·저항 2개"만 적게 돼 있어, 현재가가 그 구간의 꼭대기에 있으면 위쪽 저항이 남지 않는다. 매수 판단은 "섹션에 적힌 가격에서만 고른다 · 근거 가격이 없으면 null" 규칙을 그대로 따랐다.

누락 종목의 이후 결과는 엇갈린다. 10거래일 값이 있는 9건은 +40.46%, +40.14%, +23.93%, +9.21%, -0.73%, -10.15%, -10.90%, -16.14%, -17.76%다. 이 숫자로는 "놓친 기회"라고 말할 수 없다. 그래서 shadow 로 시작한다.

### 1.3 Related Documents

- 비교 문서: `docs/research/prism-insight-comparison.md` §4.3 순서 2
- 진단 기록: `idt/src/domain/market_analysis/entry_diagnostics.py` (`gate.levels`)
- 사후 추적: `docs/04-report/ma-outcome-tracking.report.md`
- 지침: `idt/src/application/market_analysis/default_prompts.py` (기술적 분석 섹션, 매수 판단 4번)

---

## 2. Scope

### 2.1 In Scope

- [ ] 250봉 일봉에서 현재가 위 저항 후보·아래 지지 후보를 계산하는 도메인 함수
- [ ] 매수 판단 입력에 서버 후보 블록 추가, 지침 4번에 "섹션에 없으면 서버 후보에서 고른다" 추가
- [ ] 설정 `level_candidates_mode` (off/shadow/live, 기본 shadow) — V123
- [ ] shadow: 후보와 "후보로 채웠을 때의 목표가·손절가·손익비·손절폭"을 `gate.levels` 에 기록
- [ ] live: 누락된 쪽을 서버 후보로 채워 기존 손익비·손절폭 검사를 그대로 적용
- [ ] 후보가 하나도 없을 때 사유 구분(`NO_RESISTANCE_ABOVE` · `NO_SUPPORT_BELOW`)
- [ ] 미진입 사유 카드에 누락 원인별 건수와 shadow 결과 표시
- [ ] 12월 누락 12건을 다시 계산하는 실측

### 2.2 Out of Scope

- 250봉 신고가(위에 고점이 없음)의 목표가 규칙 — 지금처럼 비우고 보류한다 (사용자 결정 2026-12-23)
- 손익비·손절폭 기준값 변경
- 기술적 분석 섹션 지침 재작성 — 서버 후보로 해결하고 섹션은 그대로 둔다 (사용자 결정)
- 11월의 둘 다 없음 25건 원인 조사 — 기록이 없고 재발하지 않았다
- 과거 판단의 가격 소급 수정

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 확정 일봉(최대 250봉)에서 현재가보다 높은 고점을 가까운 순으로 저항 후보로 뽑는다. 각 후보에 근거 봉 날짜를 붙인다 | High | Pending |
| FR-02 | 같은 방식으로 현재가보다 낮은 저점을 지지 후보로 뽑는다 | High | Pending |
| FR-03 | 장중 미확정 봉은 후보 계산에서 뺀다 (기존 지침과 같은 원칙) | High | Pending |
| FR-04 | 후보 개수 상한과 고점·저점 판정 방식은 Design 에서 정하고 설정이 아닌 상수로 둔다 | Medium | Pending |
| FR-05 | 설정 `level_candidates_mode` off/shadow/live. 기본 shadow | High | Pending |
| FR-06 | off: 매수 판단 입력·기록·판정이 지금과 같다 | High | Pending |
| FR-07 | shadow: 매수 판단 입력은 그대로 두고, 후보와 "채웠을 때" 값(목표가·손절가·손익비·손절폭·통과 여부)만 `gate.levels.candidates` 에 남긴다 | High | Pending |
| FR-08 | live: 매수 판단 입력에 서버 후보 블록을 넣고, 판단이 그래도 비운 쪽은 서버가 가장 가까운 후보로 채워 기존 검사를 적용한다. 채운 사실을 기록한다 | High | Pending |
| FR-09 | 후보가 없으면 채우지 않고 사유를 `NO_RESISTANCE_ABOVE` / `NO_SUPPORT_BELOW` 로 남긴다 | High | Pending |
| FR-10 | 판단이 이미 고른 목표가·손절가는 서버가 덮어쓰지 않는다 | High | Pending |
| FR-11 | 미진입 사유 집계에 누락 원인(섹션에 없음·250봉에도 없음)과 shadow 통과 건수를 추가한다 | Medium | Pending |
| FR-12 | 설정 화면에 모드 선택을 추가하고 판단 장치 표에 한 줄로 나온다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | 후보 계산은 이미 받아 둔 일봉으로만 한다. KIS 호출을 늘리지 않는다 | 호출 수 테스트 |
| Reliability | 후보 계산이 실패해도 판단 기록은 남는다 (기존 `_levels` 와 같은 원칙) | 예외 주입 테스트 |
| Compatibility | off 에서 기존 테스트가 그대로 통과한다 | 시장 분석 테스트 전체 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 12월 목표가 누락 10건을 판단일 기준 일봉으로 다시 계산하면 10건 모두 저항 후보가 1개 이상 나온다
- [ ] SC-2: 손절가 누락 2건은 지지 후보가 나오거나 `NO_SUPPORT_BELOW` 로 구분된다
- [ ] SC-3: off 에서 매수 판단 입력 문자열과 판정 결과가 변경 전과 같다
- [ ] SC-4: shadow 에서 진입·보류 결정이 off 와 같고 `gate.levels.candidates` 만 추가된다
- [ ] SC-5: live 에서 서버가 채운 값에도 손익비·손절폭 검사가 적용돼, 기준 미달이면 보류된다
- [ ] SC-6: 판단이 고른 값이 있으면 live 에서도 그 값이 유지된다
- [ ] SC-7: 로컬 회차를 1회 돌려 shadow 기록이 실제로 남는 것을 확인한다
- [ ] SC-8: 설정 화면과 미진입 사유 카드를 화면에서 확인한다

### 4.2 Quality Criteria

- [ ] 새 도메인 함수 단위 테스트 (경계: 후보 없음, 미확정 봉, 같은 가격 중복, 봉 부족)
- [ ] ruff·시장 분석 테스트 통과
- [ ] 프론트 eslint·tsc 새 오류 없음

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 먼 고점이 목표가가 돼 손익비가 부풀고 진입이 늘어난다 | High | Medium | shadow 로 시작. 사후 추적(목표가 먼저 닿았는지)으로 확인한 뒤 live 전환. 가까운 순으로만 고른다 |
| 고점·저점 판정 기준에 따라 후보가 너무 많거나 적다 | Medium | Medium | Design 에서 12월 12건으로 기준을 비교해 정한다 |
| 손절가를 먼 지지로 채우면 손절폭 초과로 어차피 보류된다 | Low | High | 의도한 동작이다. 사유가 `PRICE_LEVELS_MISSING` 에서 `STOP_TOO_WIDE` 로 바뀌어 원인이 정확해진다 |
| live 에서 판단 입력이 바뀌어 점수나 결정이 달라진다 | Medium | Low | shadow 에서는 입력을 바꾸지 않는다. live 전환은 별도 결정 |
| 표본이 작다 (12건, 최근 18건은 0건) | Medium | High | 효과를 숫자로 약속하지 않는다. shadow 기록과 사후 추적으로 판단한다 |
| 과거 기록의 판단일 기준 일봉을 다시 받을 때 수정주가가 달라졌을 수 있다 | Low | Low | SC-1 실측은 원주가·수정주가 차이를 확인하고 기록한다 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `domain/market_analysis/` 새 모듈 | Domain | 일봉 → 저항·지지 후보 계산 |
| `domain/market_analysis/entry_diagnostics.py` | Domain | `gate.levels.candidates`, 누락 원인 집계 |
| `domain/market_analysis/setting.py` | Domain | `level_candidates_mode` |
| `application/market_analysis/judgement.py` | Application | 후보 블록 입력(live), shadow 기록, 누락 채움 |
| `application/market_analysis/default_prompts.py` | Prompt | 매수 판단 4번에 서버 후보 문장 |
| `ma_setting` 테이블 | DB (V123) | `level_candidates_mode` 열 |
| `GET /decisions/gate-stats` 응답 | API | 누락 원인·shadow 건수 필드 추가 |
| 설정·관심종목 화면 | Frontend | 모드 선택, 카드 표시 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `gate.levels` | READ | `summarize_gates` → 미진입 사유 카드 | 필드 추가만. 기존 필드는 그대로 |
| `gate.levels` | READ | `outcome_stats` (손익비 구간) | 영향 없음. 저장된 목표가·손절가를 읽는다 |
| `ma_decision.target_price/stop_loss` | READ | 사후 추적 `reach` 계산 | live 에서 채워진 값이 들어간다. 검증 필요 |
| `ma_setting` | READ/UPDATE | 설정 API·화면 | 열 추가. 기본값 shadow |
| 매수 판단 지침 | READ | 사용자가 고친 지침(DB 저장분) | 기본 지침만 바뀐다. 저장된 지침이 있으면 반영되지 않으므로 확인 필요 |

### 6.3 Verification

- [ ] off 에서 기존 테스트 전체 통과
- [ ] 사후 추적 `reach` 가 서버가 채운 목표가로도 계산되는지 확인
- [ ] 로컬 DB에 사용자 수정 지침이 저장돼 있는지 확인

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

기존 구조(DDD 계층, FastAPI + React)를 그대로 따른다. 새 계층이나 프레임워크는 없다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 후보를 누가 만드나 | 서버 코드 / 지침 문구 / 둘 다 | 서버 코드 | 결과가 매번 같고 테스트할 수 있다 (사용자 결정) |
| 신고가 처리 | 비움 / 규칙 계산(shadow) / 규칙 계산(live) | 비움 | 손익비 조건이 무력해지는 것을 피한다 (사용자 결정) |
| 적용 방식 | off·shadow·live / 바로 적용 | off·shadow·live, 기본 shadow | 다른 장치 10개와 같다 (사용자 결정) |
| 덮어쓰기 | 서버 우선 / 판단 우선 | 판단 우선 | 판단이 근거를 갖고 고른 값을 유지한다 |
| 일봉 출처 | 새로 조회 / 이미 받은 250봉 | 이미 받은 250봉 | 호출을 늘리지 않는다 (`evidence.DAILY_BARS = 250`) |

### 7.3 Clean Architecture Approach

- 후보 계산은 도메인의 순수 함수로 둔다 (입력: 봉 목록·현재가·미확정 여부).
- 판단 서비스(`judgement.py`)가 모드에 따라 입력 블록·shadow 기록·채움을 조합한다.
- 집계는 저장된 `gate` 만 읽는다 (기존 원칙).

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `idt/CLAUDE.md`, `idt_front/CLAUDE.md`
- [x] TDD (pytest · Vitest), 함수 40줄·if 2단계, ruff
- [x] 모드 설정은 `*_mode` 문자열 열, 기본 shadow
- [x] 프론트 상수·라벨은 `src/types/marketAnalysis.ts`

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 고점·저점 판정 | 없음 | 좌우 몇 봉 기준인지, 같은 가격 묶음 | High |
| 후보 개수 | 없음 | 방향별 상한 | Medium |
| 사유 코드 | `NO_PRICE_LEVEL`(판단) · `PRICE_LEVELS_MISSING`(서버) | 새 코드 이름과 화면 라벨 | Medium |

---

## 9. Next Steps

1. [ ] `/pdca design ma-missing-price-levels` — 고점·저점 판정 방식 3안 비교
2. [ ] 12월 12건으로 판정 기준 실측
3. [ ] 구현 (도메인 → 판단 서비스 → 설정·집계 → 화면)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-23 | 로컬 기록 조사와 사용자 결정 4건으로 초안 작성 | 배상규 |
