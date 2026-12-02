# ma-fundamental-gate Completion Report

> **Feature**: ma-fundamental-gate (prism 비교 문서 §4 후보 7 — 약세장 펀더 하드 게이트)
> **Date**: 2026-12-02
> **Author**: 배상규
> **Code**: worktree `wt/ma-fundamental-gate` (미커밋, base 3b5836b)
> **Docs**: Plan v0.2 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 하락·강한 하락 체제에서 재무 확인(F1~F4) 미달 매수를 진입 게이트 사유로 판정 |
| 기간 | 2026-12-01 ~ 02 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인 판정·게이트 인자·설정·V112·매수 판단 연결) + 프론트(설정 모드·판단 근거 줄·사유 라벨) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 98.8% → **100%** (Act-1, 정적) |
| Success Criteria | 5/6 충족, SC-6 장중 실측 이월 |
| 테스트 | 백엔드 관련 1113 passed, 프론트 MarketAnalysis·utils·types 537 passed |
| 커버리지 | `fundamental_gate.py` 100%, `fundamental_gate_check.py` 100% |
| 마이그레이션 | V112 (`ma_setting.fundamental_gate_mode`, 기본 shadow) — 로컬 적용됨 |
| 매수 지침 | 변경 없음 (배포 후 초기화 불필요) |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 재무 확인 결과는 LLM 점수표에만 쓰였다. 약세장에서 재무 미달 종목도 점수만 넘으면 진입할 수 있었다 |
| **Solution** | 하락·강한 하락 체제에서 reconcile 후 재무 확인의 fail 수가 체제별 허용 수(기본 0)를 넘으면 `FUNDAMENTAL_GATE(F2, strong_bear)` 로 판정한다. 기본 shadow 는 `gate.fundamental_gate` 에 "live 였다면 막혔는지"만 남기고, live 는 진입을 막는다 |
| **Function/UX Effect** | 로컬 기록 재판정: 강한 하락 45건 중 8건이 막힘 대상(드림시큐리티 4·모베이스전자 2·삼현·다우기술, 대부분 F2), 그중 점수 통과 0건 — 지금까지는 점수표가 이미 걸러 냈음을 확인. 판단 근거에 `약세장 재무 게이트 — 미달 F2 (허용 0) · 강한 하락 · 기록만 · 막힘 대상` 한 줄 |
| **Core Value** | 약세장 재무 필터를 LLM 점수에만 맡기지 않고 코드 규칙으로 보장할 준비를 했다. F2 서버 판정을 live 로 켜면 서버 값으로 세므로 LLM 판정 흔들림이 게이트로 번지지 않는다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판정 표 | ✅ | `test_fundamental_gate.py` U1·U2 (체제·no_data·허용 수·판정 불가·형식 오류·정렬) |
| SC-2 shadow 무영향 + 기록 | ✅ | fg_j2 |
| SC-3 live 사유·would 반영 | ✅ | fg_j3·fg_j6(재진입과 함께)·fg_j8(브리프 가정 게이트) |
| SC-4 로컬 기록 재판정 | ✅ | 위 8건, 점수 통과 0, 중립 23건 대상 아님 |
| SC-5 회귀·계약 | ✅ | API·설정 저장소·모델↔DDL·프론트 S1·E1~E3·라벨·번역 |
| SC-6 장중 shadow 실측 | ⏸ | 이월 — 하락·강한 하락 체제 회차 필요 |

**Success Rate: 5/6 (SC-6 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| shadow 로 만들기 | 막을 사례 0건(점수표가 이미 걸러 냄) | 기본 shadow, 표본으로 live 결정 |
| 하락·강한 하락, fail 1개 이상 | 약세장 재무 필터 목적, no_data 제외 | 체제별 허용 수 JSON(0~4) |
| 모드는 설정 컬럼 V112 | 다른 모드와 같은 운영 | 설정 카드 + 라우터 Literal |
| Design C안 + 게이트 인자 `extra_reasons` | `check()` 40줄 유지, 재진입과 같은 모양 | 머지된 코드 변경은 인자 이름 1곳·테스트 2건 |
| 사유 코드 `FUNDAMENTAL_GATE` | LLM 미진입 코드 `FUNDAMENTAL_FAIL` 과 구분 | 라벨 '약세장 재무 미달' |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-fundamental-gate.plan.md` |
| Design | `docs/02-design/features/ma-fundamental-gate.design.md` |
| Analysis | `docs/03-analysis/ma-fundamental-gate.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §4-7 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 대상 체제 | ✅ | bear·strong_bear, 그 밖은 `applies: false` |
| FR-02 미달 정의 | ✅ | `result == "fail"` 만, no_data·형식 오류 제외 |
| FR-03 허용 수·사유 | ✅ | `FUNDAMENTAL_GATE(F2·F3, strong_bear)` |
| FR-04 모드 동작 | ✅ | off 없음 · shadow 기록 · live 사유 |
| FR-05 재무 확인 없음 | ✅ | `fails: null`, 판정 안 함 |
| FR-06 시세 없음 경로 | ✅ | fg_j5 |
| FR-07 설정 | ✅ | V112 + `judgement_params` 2키 |
| FR-08 판단 근거·라벨 | ✅ | 대상 체제 아니면 줄 없음 |

### 3.2 Non-Functional

- off·shadow 진입 판정 불변, LLM 입력·지침 불변. DB 추가 조회 없음.
- `EntryGatePolicy.check` 40줄 유지, 새 함수 40줄·if 2단계 이내, 도메인은 도메인만 import.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/fundamental_gate.py`, `application/market_analysis/fundamental_gate_check.py`, `V112__ma_setting_fundamental_gate_mode.sql`, `test_fundamental_gate.py`, `fundamentalGate.test.tsx` |
| 수정(백엔드) | `account.py`(`extra_reasons`), `judgement_facts.py`(허용 수·범위), `judgement.py`(+3줄), 설정 4계층·라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`(`decisionFundamentalGateNote`), `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-6 장중 shadow 실측 | 하락·강한 하락 체제 회차 필요 |
| live 전환 판단 | `would_block` 이면서 점수 통과인 건수를 본 뒤 운영자 결정 |
| F1·F3·F4 서버 판정 | LLM 판정 흔들림이 live 게이트로 번질 수 있음 — F2 처럼 서버 판정할지 후속 후보 |

### 4.2 On Hold

- 중립·강세 체제 게이트, no_data 를 미달로 세기, 점수표·지침 변경.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 브리프 가정 게이트 확인 테스트(fg_j8) |
| G-2 | Plan 사유 코드·라벨 정정 |
| G-3 | Design 체제 표기 |
| G-4 | 보류 사유 번역 확인 |
| G-5 | Design 시그니처 |

## 6. Lessons Learned

### 6.1 Keep
- 로컬 기록을 먼저 세어(fail≥1 17건 모두 점수 미달) "추가 차단 0"을 Plan 에 남기고 shadow 로 시작했다.
- 게이트 인자를 새로 늘리지 않고 이름만 일반화해 40줄 규칙을 지켰다.

### 6.2 Problem
- 프론트 회귀 재실행이 시스템 부하로 시간 초과(9건 실패, 30분 중단) — 같은 묶음 재실행은 0 실패. 부하 중 실패를 결함으로 오인하기 쉽다.
- Design 이력에 재판정 건수를 잘못 옮겨 적었다(37 → 45). 수치는 스크립트 출력에서 바로 옮긴다.

### 6.3 Try
- 프론트 회귀가 평소보다 크게 느리면 결과를 판정하기 전에 같은 묶음을 한 번 더 돌리고, 실패 목록은 JSON 리포트로 남긴다.

## 7. Process Improvement Suggestions

- 판단 시점 게이트 규칙이 둘(재진입·재무)이 됐다. 세 번째 규칙이 생기면 `extra_reasons` 를 만드는 쪽을 목록으로 묶는 리팩터를 검토한다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V112 → 백엔드 → 프론트** (지침 초기화 없음).

### 8.2 Next PDCA Cycle
- SC-6 실측 후 live 전환 여부 결정.
- prism §4 남은 후보: 8(매매일지 기억) — 청산 거래 표본이 쌓인 뒤.

## 9. Changelog

### v1.0.0 (2026-12-02)
- 추가: 약세장 재무 미달 진입 게이트 — 모드 off/shadow/live(기본 shadow), `gate.fundamental_gate`, live 사유 `FUNDAMENTAL_GATE`, 설정 카드, 판단 근거 줄.
- 변경: 진입 게이트 인자 `reentry_reasons` → `extra_reasons`(동작 불변).
- DB: V112 `ma_setting.fundamental_gate_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-02 | 완료 보고 — 100%, SC 5/6(SC-6 이월) | 배상규 |
