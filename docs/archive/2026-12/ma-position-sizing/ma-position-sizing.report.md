# ma-position-sizing Completion Report

> **Summary**: 가상 계좌 진입 비중을 조건에 따라 줄이는 기능. 약세·강한 약세 체제 또는 경계 점수 진입은 설정 비중(기본 0.5슬롯)으로 정하고, 기본 shadow 로 기록만 한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Completed (미커밋, worktree `../wt/ma-position-sizing`)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 시작 계기 | "자동매매에 실제 얼마가 들어가 있고, 종목별로 나눠서 하게 되어 있는지" 확인 요청 (2026-12-05) |
| 확인 결과 | 가상 계좌(주문 도구 없음, 원 단위 금액 없음), 슬롯 10개 균등 배분, 모든 진입 1슬롯 고정 |
| 비교 | prism-insight: 10슬롯 모의 장부, 약세 반등 시험 매수만 0.5슬롯(거래 227건 중 211건 1.0) |
| 기간 | 2026-12-05 (Plan → Design → Do module-1~4 → Check → Act-1 → Report) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| 일치율 | Check 97.8% → Act-1 99.6% |
| Success Criteria | 5/7 Met, 2 Partial, Not Met 0 |
| 결함 | Critical·Important 0, Minor 6 (5 처리, 1 이월) |
| 테스트 | 백엔드 대상 110 passed · 백엔드 전체 15,789 passed(63 failed 모두 시장 분석 밖) · 프론트 시장 분석·훅·서비스 430 passed |
| DB | V118 (ma_setting 컬럼 3개), 로컬 적용 |

### 1.3 Value Delivered

| Perspective | Content |
|---|---|
| **Problem** | 모든 진입이 1슬롯(10%)이라 약세장·경계 점수 진입도 확신 높은 종목과 같은 크기로 위험을 졌다. 비중 반영 계산식은 있었지만 비중이 늘 1.000 이었다. |
| **Solution** | domain 순수 함수 `decide_slot_weight` 가 비중을 정하고, 매수 판단은 게이트 통과 뒤 `_sized()` 로 기록·적용한다. 게이트와 같은 최소 점수(`setting.min_score()`)·같은 보정 점수를 쓴다. 모드 off/shadow/live, 기본 shadow. |
| **Function/UX Effect** | shadow: 진입마다 `gate.sizing` 에 비중·사유가 남고 판단표에 "진입 비중 축소" 행이 생긴다(실제 진입은 1슬롯). live: 포지션이 축소 비중으로 저장돼 누적 수익률·사용 슬롯에 반영된다. 설정 탭에서 모드·비중(0.1~1)·여유(0~2)를 바꾸고, 보유 표에 "0.5슬롯" 배지가 붙는다. |
| **Core Value** | 불리한 조건의 진입 크기를 줄일 수단과, 켜기 전에 효과를 기록으로 확인하는 경로를 갖췄다. 로컬 재계산 1건에서 1슬롯 -0.94% → 0.5슬롯 -0.47% (표본 부족, 효과 판단 근거 아님). |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 근거 |
|---|---|---|---|
| SC-1 | 정책 단위 테스트 | ✅ Met | `test_position_sizing.py`, T-11, `test_min_score_contract.py` |
| SC-2 | off·shadow 불변·기록 100% | ✅ Met | T-7·T-9 |
| SC-3 | live 비중 저장 → 누적 수익률 반영 | ✅ Met | T-8·T-14 + 기존 비중 반영 계산 테스트 |
| SC-4 | 설정·V118 왕복 | ✅ Met | 저장소·API·마이그레이션 대조 테스트, 실제 MySQL 조회(shadow·0.50·0) |
| SC-5 | 판단표 행·보유 배지 | ⚠️ Partial | Vitest F-3·F-4 통과, 실제 화면 미확인 |
| SC-6 | 과거 청산 거래 재계산 | ⚠️ Partial | 스크립트 실행, 판단 있는 청산 1건뿐 — 비교 근거 부족 |
| SC-7 | 회귀 없음 | ✅ Met | 백엔드 전체 실패 63건 모두 시장 분석 밖(경계 검사 3건은 변경 전 코드에서도 실패), 프론트 430 passed |

**Overall Success Rate**: 5/7 (71%), Partial 2 는 화면 확인·표본 축적 이월

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|---|---|---|---|
| Plan | 축소 조건 = 약세·강한 약세 체제 + 경계 점수 | ✅ | 사유 코드 `REGIME_WEAK`·`SCORE_BOUNDARY` |
| Plan | 비중은 설정값 하나(기본 0.5), 여러 사유여도 더 안 줄임 | ✅ | T-4 |
| Plan | shadow 먼저 | ✅ | V118 기본 shadow, 로컬 설정 shadow |
| Plan | 보유 한도는 종목 수 | ✅ | `NO_SLOT` 변경 없음 |
| Plan | 실계좌 주문·원금 표시·손절폭/브리프 기준 제외 | ✅ | 범위 밖 |
| Design | C안: domain 순수 함수 + `_sized()` 헬퍼 + 판단표 새 종류 | ✅ | application 에 규칙 없음, 게이트 결과 불변 |
| Design | 게이트·정책이 `setting.min_score()` 공유 | ✅ | 계약 테스트가 `min_score_by_regime` 직접 읽기 금지 — `criteria_block`·`_macro_gate` 도 교체 |
| Design | 점수는 게이트가 쓴 보정 점수 | ✅ | T-11 (live 브리프 +1 → 7 = bear 최소 → 경계) |

## 2. Related Documents

| 문서 | 경로 |
|---|---|
| Plan | `docs/01-plan/features/ma-position-sizing.plan.md` |
| Design (v0.2) | `docs/02-design/features/ma-position-sizing.design.md` |
| Analysis | `docs/03-analysis/ma-position-sizing.analysis.md` |
| prism 비교 | `docs/research/prism-insight-comparison.md` (이번 기능은 §4 후보 밖) |

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|---|
| FR-01 | 약세 체제 → `REGIME_WEAK` | ✅ |
| FR-02 | 보정 점수 ≤ 최소 + 여유 → `SCORE_BOUNDARY` | ✅ |
| FR-03 | 사유 있으면 설정 비중, 더 줄이지 않음 | ✅ |
| FR-04 | off/shadow/live 처리 | ✅ |
| FR-05 | 보유 한도는 종목 수 | ✅ |
| FR-06 | 설정 검증(비중 0.10~1.00·소수 둘째 자리, 여유 0~2) | ✅ |
| FR-07 | 설정 API·프론트·타입 동기화 | ✅ |
| FR-08 | 판단표 비중 장치 행 | ✅ |
| FR-09 | 보유 비중 배지 | ✅ |
| FR-10 | 계산 실패 시 오류 기록·1슬롯 진입 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 추가 LLM·MCP 호출 | 0 |
| off·shadow 하위 호환 | 진입 여부·저장 비중 불변 (테스트) |
| 계산식 | 누적 수익률·used_slots 식 그대로 |
| 배포 순서 | V118 → 백엔드 → 프론트 (기록) |

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 마이그레이션 | `idt/db/migration/V118__ma_setting_position_sizing.sql` |
| domain | `position_sizing.py`(신규), `setting.py`, `setting_validation.py`, `account.py`, `shadow_review.py` |
| application | `judgement.py`(`_sized`·`_with_gate`), `ports.py`, `criteria_block.py` |
| infrastructure | `models.py`, `repositories.py`, `account_repository.py` |
| interface | `market_analysis_router.py` |
| frontend | `types/marketAnalysis.ts`, `SettingsTab.tsx`, `DeviceTable.tsx`, `PositionsTab.tsx`, MSW mock |
| 테스트 | 백엔드 신규 3파일 + 기존 7파일 보강, 프론트 `positionSizing.test.tsx` |
| 실측 스크립트 | scratchpad `apply_v118.py`·`sizing_replay.py`·`sizing_entries.py`·`dbconn.py` |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 | 조건 |
|---|---|---|
| SC-5 화면 확인 | 서버 기동 후 확인 안 함 | 백엔드·프론트 기동 시 |
| SC-6 live 판단 | 로컬 청산 표본 1건 | shadow 기록 20건 이상 → 판단표 + `sizing_replay.py` |
| G-6 `_gate_and_enter` 분리 | 기존 40줄 초과(약 170줄), 기능 밖 리팩터링 | 별도 사이클 |
| 운영 배포 | — | V118 → 백엔드 → 프론트 |

### 4.2 Cancelled/On Hold Items

- 실계좌·모의투자 주문 연동, 원 단위 원금 표시 (사용자 선택으로 제외)
- 손절폭·시장 브리프 기준 축소, 조건별 곱하기 (제외)

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 97% | 100% |
| Functional | 96% | 99% |
| Contract | 100% | 100% |
| 종합(정적) | 97.8% | 99.6% |

### 5.2 Resolved Issues

| # | 내용 | 처리 |
|---|---|---|
| G-1 | 배지 null 미검사 | F-4 에 null 행 추가 |
| G-2 | 실패 로그 미검사 | warning 1회·exception·symbol 테스트 |
| G-3 | 입력 간격 0.05 ↔ 설계 0.1 | 설계 갱신(0.05 가 검증과 맞음) |
| G-4 | 소수 셋째 자리 거부 미검사 | 테스트 추가 |
| G-5 | 판단표 "축소" 뜻 없음 | 설명 문장 추가 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 기존 shadow 장치(모드 Enum + gate 기록 + 판단표 종류) 패턴을 그대로 따라 설계·테스트가 빨랐다.
- 최소 점수 읽기를 한 메서드로 모으고 계약 테스트로 막아, 게이트와 비중 정책이 어긋날 여지를 없앴다.
- 비중 반영 계산식이 이미 있어서 live 반영은 저장 인자 하나로 끝났다.

### 6.2 What Needs Improvement (Problem)

- 로컬 DB 접속을 `MYSQL_*` 변수로 시도해 3306 연결 거부를 "MySQL 꺼짐"으로 두 번 잘못 보고했다. 실제 접속은 `DATABASE_URL`(localhost:3308).
- 백엔드 전체 pytest 를 580초 제한으로 돌려 첫 실행 결과를 잃었다(약 12분 소요).
- gap-detector 보고 본문이 유실돼 파일 출력으로 다시 받았다.

### 6.3 What to Try Next (Try)

- 로컬 DB 스크립트는 처음부터 `DATABASE_URL` 파싱(`dbconn.py`)을 쓴다.
- 전체 pytest 는 처음부터 `run_in_background`.
- 분석 에이전트에는 처음부터 결과 파일 경로를 지정한다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 실측 SC 가 표본 축적에 의존하면 Plan 단계에서 "구현 완료"와 "효과 판단"을 다른 SC 로 나눈다(이번 SC-6 처럼 Partial 이 구조적으로 남지 않게).

### 7.2 Tools/Environment

- 새 worktree 첫 `uv run` 은 새 venv 를 만든다 — `uv sync --all-extras --all-groups` 필요.

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR (사용자 요청 시)
- [ ] 화면 확인(SC-5)

### 8.2 Next PDCA Cycle

- shadow 기록 20건 이상 쌓이면 판단표·재계산으로 live 결정
- `_gate_and_enter` 분리 리팩터링
- prism 비교 문서에 이번 기능 반영(PR 로)

## 9. Changelog

### v1.0.0 (2026-12-05)

- Added: 진입 비중 정책(`position_sizing.py`), `gate.sizing` 기록, live 비중 저장
- Added: 설정 `position_sizing_mode`·`reduced_slot_weight`·`sizing_score_margin` (V118)
- Added: 판단표 "진입 비중 축소" 장치, 설정 카드, 보유 비중 배지
- Changed: 최소 점수 읽기를 `MarketAnalysisSetting.min_score()` 로 통일 (게이트·판단 기준 블록·브리프 기록)

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-05 | 완료 보고서 | 배상규 |
