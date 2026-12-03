# ma-correlation-guard Completion Report

> **Feature**: ma-correlation-guard (prism 비교 문서 §4 후보 9 — 테마 맵을 가격 동반 등락으로 대체)
> **Date**: 2026-12-03
> **Author**: 배상규
> **Code**: worktree `wt/ma-correlation-guard` (미커밋, base 8988b0d)
> **Docs**: Plan v0.2 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 매수 대상이 보유 종목과 가격이 같이 움직이면(60거래일 일간 수익률 상관 ≥ 0.7) 같은 묶음으로 세고, 묶음 보유가 한도(1) 이상이면 진입 게이트 사유로 판정 |
| 기간 | 2026-12-03 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인 상관·판정, 응용 보유 일봉 회차 캐시·기록, 파이프라인 대상 일봉 전달, 매수 판단 연결, 설정·V114) + 프론트(설정 카드·판단 근거 줄·사유 라벨) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.6% → **100%** (Act-1, 정적) |
| Success Criteria | 6/7 충족, SC-7 장중 실측 이월 |
| 테스트 | 백엔드 시장 분석·DB 1201 passed, 프론트 MarketAnalysis·utils·types 549 passed |
| 커버리지 | `correlation.py` 100%, `correlation_check.py` 100% |
| 마이그레이션 | V114 (`ma_setting.correlation_mode`, 기본 shadow) — 로컬 적용됨 |
| 지침 | 변경 없음 (배포 후 초기화 불필요) |
| KIS 추가 호출 | 매수 대상 0, 보유 종목은 회차당 종목별 1회 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 보유 집중은 섹터 이름으로만 셌다. 섹터가 비어 있거나(로컬 포지션 2건 모두) 업종명이 다르면 같이 움직이는 종목을 겹쳐 사도 막지 못했다. prism 의 테마 맵은 뉴스 데이터 소스가 없어 보류였다 |
| **Solution** | 외부 소스 없이 KIS 일봉으로 보유 종목별 상관을 계산한다. 매수 대상 일봉은 사전 수집(250봉)을 다시 쓰고, 보유 일봉은 회차 캐시로 종목당 1회 조회. 기본 shadow 는 `gate.correlation` 에 상관·묶음·"live 였다면 막혔는지"만 남기고, live 는 `CORRELATION_LIMIT(006340 0.83)` 사유로 막는다 |
| **Function/UX Effect** | 리포트 근거 일봉 재현(31종목 465쌍): 상관 ≥ 0.7 은 28쌍(6%)이고 그중 22쌍이 **다른 섹터**(예: 대원전선 전기·전자 ~ 에스에이엠티 유통 0.81) — 섹터 한도가 못 잡는 집중. 대원전선 보유 가정 → 삼성전자 매수가 막힘 대상. 판단 근거에 `가격 동반 — 000660 0.82 (문턱 0.7, 한도 1) · 기록만 · 막힘 대상` |
| **Core Value** | 섹터 분류에 기대지 않고 실제 가격 움직임으로 보유 집중을 잰다. 같은 테마에 몰려 함께 손절되는 위험을 코드 규칙으로 막을 준비를 했다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 계산·판정 표 | ✅ | `test_correlation.py` C1·C2 (동조 1.0·반대 −1.0·날짜 맞춤·겹침 부족·분산 0·문턱 포함·한도 2·정렬) |
| SC-2 shadow 무영향 + 기록 | ✅ | cg_j2 — 판정·사유·포지션 수·LLM 입력이 off 와 같음 |
| SC-3 live 사유·would | ✅ | cg_j3·cg_j4 |
| SC-4 회차당 1회·실패 처리 | ✅ | cg_j6(같은 회차 먼저 진입한 종목 포함), K1, 실패 재조회·동시 get |
| SC-5 가상 보유 재현 | ✅ | 리포트 근거 일봉으로 재현(KIS 직접 조회 대신), 위 수치 |
| SC-6 회귀·계약 | ✅ | 백엔드 1201·프론트 549 |
| SC-7 장중 shadow 실측 | ⏸ | 이월 — 보유가 있는 회차 필요 |

**Success Rate: 6/7 (SC-7 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 테마 맵 대신 가격 동반 등락 | 뉴스 테마 데이터 소스 없음, 재현 가능·비용 0 | 일봉 상관으로 대체 |
| 보유 집중 게이트 | 섹터 한도의 빈틈을 바로 메움 | 후보 묶음 화면은 범위 밖 |
| 60거래일 상관 ≥ 0.7 | 최근 테마와 안정성의 중간 | `judgement_params` 3키로 조정(20~249·0.50~0.95·1~5) |
| 별도 한도 1 | 어느 규칙이 막았는지 분명 | 사유 `CORRELATION_LIMIT` · 라벨 '보유 종목과 동반 등락' |
| 회차당 보유 일봉 1회 | 호출 수 = 보유 수 | 판단 전 warm + entry_lock 안 보충 |
| Design C안 | 재진입·재무·과거 거래와 같은 모양 | 캐시는 DI 대신 `BuyJudgement` 안에서 생성(생성자 인자 공유 때문) |
| 실패는 막지 않음 (Act-1) | 조회·판정 실패로 매수가 멈추면 안 됨 | 실패 종목 제외·미캐시, 판정 예외는 오류 기록 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-correlation-guard.plan.md` |
| Design | `docs/02-design/features/ma-correlation-guard.design.md` |
| Analysis | `docs/03-analysis/ma-correlation-guard.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §4-9 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 같은 날짜 수익률·최근 60·겹침 40 미만 판정 안 함 | ✅ | `min_overlap = window*2//3` |
| FR-02 묶음(문턱 이상), 대상 자신 제외 | ✅ | `held_symbols` |
| FR-03 한도·사유 정렬 | ✅ | 상관 내림차순, 소수 2자리 |
| FR-04 모드·기록 | ✅ | off 조회 없음 · shadow 기록 · live 사유 |
| FR-05 회차 캐시·새 진입 보충·실패 `bars_unavailable` | ✅ | 실패는 캐시하지 않음 |
| FR-06 대상 일봉 없음 | ✅ | `{mode, error}` |
| FR-07 보유 0건 | ✅ | 조회 없이 빈 기록 |
| FR-08 시세 없음 경로 | ✅ | cg_j5 |
| FR-09 설정·V114·3키 | ✅ | |
| FR-10 판단 근거 한 줄·사유 라벨 | ✅ | |

### 3.2 Non-Functional

- off·shadow 진입 판정·LLM 입력 불변, 지침 불변.
- 도메인은 표준 라이브러리(`statistics.correlation`)만, 새 함수 40줄·if 2단계 이내.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/correlation.py`, `application/market_analysis/correlation_check.py`, `V114__ma_setting_correlation_mode.sql`, `test_correlation.py`, `test_correlation_check.py`, `correlationGuard.test.tsx` |
| 수정(백엔드) | `judgement_facts.py`(3키·범위 타입), `pipeline.py`(`daily_closes`), `judgement.py`(캐시·warm·판정·gate), 설정 4계층·라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`(`decisionCorrelationNote`), `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-7 장중 shadow 실측 | 보유가 있는 회차 필요 |
| live 전환·문턱 판단 | 재현에서 평균 상관이 다른 섹터끼리도 0.43 — 시장 동조가 커서 급락장에 묶임이 늘 수 있음. 표본에서 체제별 분포를 본 뒤 결정 |
| 시장 대비 초과수익 상관 | 시장 동조를 빼고 보는 방식 — 후속 후보 |
| 기존 긴 함수 리팩터 | `_gate_and_enter`·`__call__` 이 40줄 규칙을 넘은 채 더 길어짐(G-8) |

### 4.2 On Hold

- 회차 후보 묶음 화면(테마 맵 시각화), 매도 판단(보유 종목끼리 상관), 뉴스 테마, 섹터 한도 합산.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 조회 예외는 판정 제외, 판정 예외는 오류 기록(막지 않음) |
| G-2 | 조회 실패는 캐시하지 않음 |
| G-3 | 빈 봉 응답은 `bars_unavailable` |
| G-4·G-11 | 캐시 한계 Design 기록 |
| G-5 | 설정 카드 숫자를 '기본'으로 |
| G-6·G-10 | Design 문구·부동소수 여유 기록 |
| G-7 | Plan 키 이름·범위 정정 |
| G-9 | 테스트 3종 추가 |

## 6. Lessons Learned

### 6.1 Keep
- 외부 데이터 소스가 없을 때 이미 받고 있는 데이터(사전 수집 일봉)로 대체 방법을 찾아 호출 비용 0 으로 만들었다.
- 로컬 보유가 0건이어도 리포트 근거에 저장된 일봉으로 가상 보유 재현을 해 상관 분포를 먼저 봤다.

### 6.2 Problem
- 처음엔 조회 실패(None)까지 회차 캐시에 넣어 일시 실패가 회차 내내 고정됐다. 캐시는 성공한 값만 담는다.
- 프론트 회귀에서 부하로 설정 S1 이 5초 제한을 살짝 넘는 일이 회차마다 다른 파일에서 났다. 설정 탭이 길어질수록 잦아질 수 있다.

### 6.3 Try
- 캐시를 둘 때는 "실패도 캐시하는가"를 설계 문서에 먼저 적는다.
- 설정 탭 S1 류 테스트가 계속 경계에 걸리면 해당 테스트만 시간 제한을 늘리는 것을 검토한다.

## 7. Process Improvement Suggestions

- 판단 시점 게이트가 넷(재진입·재무·과거 거래 기록·동반 등락)이 됐다. `_gate_and_enter` 를 시세 없음 갈래와 게이트 조립으로 나누는 리팩터를 다음 게이트 추가 전에 한다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V114 → 백엔드 → 프론트** (지침 초기화 없음).

### 8.2 Next PDCA Cycle
- SC-7 실측 후 live 전환·문턱 결정.
- prism §4 후보는 이번으로 모두 처리(9번은 대체 방식). 비교 문서 §4 표 갱신이 남음.

## 9. Changelog

### v1.0.0 (2026-12-03)
- 추가: 보유 종목 가격 동반 등락 진입 게이트 — 모드 off/shadow/live(기본 shadow), `gate.correlation`, live 사유 `CORRELATION_LIMIT`, 설정 카드, 판단 근거 줄.
- 변경: `PipelineResult.daily_closes`(사전 수집 일봉 확정 종가) 추가, 매수 판단 entry_lock 안 보유 조회 1회로 정리.
- DB: V114 `ma_setting.correlation_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-03 | 완료 보고 — 100%, SC 6/7(SC-7 이월) | 배상규 |
