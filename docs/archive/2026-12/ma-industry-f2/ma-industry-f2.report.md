# ma-industry-f2 Completion Report

> **Feature**: ma-industry-f2 (prism 비교 문서 §4 후보 6 — 업종별 F 기준)
> **Date**: 2026-12-01
> **Author**: 배상규
> **Code**: worktree `wt/ma-industry-f2` (미커밋, base 6841ab4)
> **Docs**: Plan v0.2 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 재무 건전성(F2)을 서버가 판정 — 금융업 판별 + 부채비율 |
| 기간 | 2026-12-01 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인·사실 계산·판단·설정·V110) + 프론트(설정 모드·판단 근거 줄) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.6% → **100%** (Act-1, 정적) |
| Success Criteria | 6/7 충족, SC-7 장중 실측 이월 |
| 테스트 | 관련 백엔드 1029 passed, 프론트 831 passed |
| 커버리지 | `financial_health.py` 100%, `judgement.py` 98%, `facts.py` 95% |
| 마이그레이션 | V110 (`ma_setting.industry_f2_mode`, 기본 shadow) — 로컬 적용됨 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | F2 를 LLM 이 KIS 업종 이름만 보고 정해 지주사·금융업에서 오판했고, 같은 종목도 회차마다 결과가 갈렸다 |
| **Solution** | DART 업종코드(KSIC 앞자리, 지주회사 64992 제외)와 재무상태표 구조로 금융업을 판별하고, 그 밖은 최신 재무상태표 부채총계/자본총계로 부채비율을 계산해 기준(기본 200%)과 비교한다 |
| **Function/UX Effect** | 저장된 근거 8종목 재판정에서 유비쿼스홀딩스(지주 → 8.67% 통과)·삼성전자(LLM 은 자료 없음 → 29.94% 통과)가 바로잡혔다. 매수 판단 근거에 서버 F2·LLM F2·불일치가 한 줄로 보인다 |
| **Core Value** | 계산 가능한 재무 판정을 코드로 옮겨 같은 재무면 같은 F2 가 나온다. 기본 shadow 로 판정에는 영향 없이 불일치부터 잰 뒤 live 로 바꿀 수 있다. 진입 게이트는 바꾸지 않았다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 금융업 판별 표 | ✅ | `test_financial_health.py` H1 (은행·증권·보험, 64992, 구조 판별) |
| SC-2 F2 판정 표·기간 선택 | ✅ | H3, `test_facts.py` F1 + 최신 총계 누락 시 연간 재시도 |
| SC-3 로컬 오판 사례 재판정 | ✅ | 8종목: 키움증권 금융 no_data, 유비쿼스 일반 pass, 다우기술 631·유동/비유동 있음 → 1006.86% fail(한계로 이월) |
| SC-4 shadow 무영향 | ✅ | J2 — 참고 자료·재무 확인·점수·판정이 off 와 같고 gate 만 추가 |
| SC-5 live 덮어쓰기·F2 줄 | ✅ | J3 — [판단 사실] F2 줄, `fundamental_check.F2` 서버 값, mismatch |
| SC-6 게이트 불변·계약 | ✅ | J3, API·설정 저장소·모델↔DDL·프론트 S1/E1 |
| SC-7 장중 shadow 실측 | ⏸ | 이월 — 평일 장중 회차 1회 |

**Success Rate: 6/7 (SC-7 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 업종 범위는 금융(은행·증권·보험)만 | 로컬 36건 오판이 금융·지주에 몰림 | 수주산업·적자 바이오는 범위 밖으로 유지 |
| 코드가 F2 판정 → [판단 사실] | 모멘텀 신호 수와 같은 원칙 | `reconcile` 이 live 에서 덮어씀, shadow 는 기록만 |
| 모드 off/shadow/live, 기본 shadow | `macro_mode` 와 같은 단계 전환 | V110 기본값 shadow, 판정 영향 없이 배포 가능 |
| Design C안(실용 균형) | 도메인 순수 함수 1파일 + 기존 흐름에 끼우기 | 새 포트·DART 추가 호출 없음 |
| 기준값은 `judgement_params` JSON | 마이그레이션 불필요 | NaN·무한대는 설정 검증에서 거절(Act-1) |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-industry-f2.plan.md` |
| Design | `docs/02-design/features/ma-industry-f2.design.md` |
| Analysis | `docs/03-analysis/ma-industry-f2.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §4-6 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 금융업 KSIC 판별 | ✅ | `FINANCIAL_KSIC_PREFIXES`, `HOLDING_KSIC` |
| FR-02 재무상태표 구조 보충 | ✅ | 유동/비유동 4계정 모두 없으면 금융 |
| FR-03 판별 근거 문자열 | ✅ | `basis` |
| FR-04 F2 판정 | ✅ | 금융 no_data, 자본잠식 fail, 누락 no_data, 기준 비교 |
| FR-05 최신 정기보고서 우선 | ✅ | 최신 오류·빈 BS·총계 누락 → 연간 |
| FR-06 `gate.fundamental_server` | ✅ | 평평한 10키 |
| FR-07 모드 동작 | ✅ | off 는 gate·LLM 입력 없음(리포트 머리 health 기록은 유지) |
| FR-08 매수 지침 F2 문장 | ✅ | 지침 2957자 |
| FR-09 설정 | ✅ | 모드 API·화면, 기준값은 JSON 경로 |

### 3.2 Non-Functional

- 레이어: 도메인 순수 함수(`financial_health.py`), 응용은 조립만. 함수 40줄·if 2단계 이내.
- DDL COMMENT 포함, V110 은 모델↔DDL 테스트 파서 형식(한 줄).
- 재무 판정이 실패해도 다른 판단 사실 계산은 계속(`health=None`).

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `financial_health.py`, `V110__ma_setting_industry_f2_mode.sql`, `test_financial_health.py`, `industryF2.test.tsx` |
| 수정(백엔드) | `judgement_facts.py`, `facts.py`, `evidence.py`(`amount` 공개), `judgement.py`, `criteria_block.py`, `default_prompts.py`, 설정 4계층(setting·validation·models·repositories), 라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`, `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-7 장중 shadow 실측(서버 F2 vs LLM F2 불일치 수) | 평일 장중 회차 필요 |
| 금융 연결 지주(다우기술) | 업종코드 IT·재무상태표 유동/비유동 있음 → 지주회사 OFS 사이클 후보 |
| live 전환 판단 | SC-7 불일치 수를 본 뒤 결정 |

### 4.2 On Hold

- 수주산업(삼성중공업 265%)·적자 바이오 업종 기준 — Plan 범위 밖.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| I-1 | 금액이 쉼표 문자열이면 F2 판정이 조용히 사라지던 문제 — `evidence.amount` 재사용 |
| M-1 | 자본잠식 근거 `자본총계 0 이하` 명시 |
| M-3 | gate threshold 표기를 reason 과 통일 |
| M-4 | 최신 BS 총계 누락 시 연간 재시도 |
| M-5 | 연도 없는 기간 `None` 표기 제거 |
| M-6 | NaN·무한대 임계값 거절 |
| M-2·M-7 | Plan·Design 문구 정정 |

## 6. Lessons Learned

### 6.1 Keep
- 저장된 근거(`ma_evidence`)로 실데이터 재판정을 먼저 돌려 판별 규칙(KSIC 3~5자리 앞자리 판정, 지주 예외)을 Design 전에 확정했다.
- shadow 기본값 + gate 기록으로 판정 변화 없이 배포할 수 있게 했다.

### 6.2 Problem
- 금액 형식(정수 vs 쉼표 문자열)을 새 코드에서 다시 가정했다 — 같은 레이어에 이미 있던 변환 함수를 놓쳤다(Check 에서 발견).
- worktree 에서 `uv run` 이 `.venv` 를 새로 만들었다.

### 6.3 Try
- 외부 도구 payload 값을 읽을 때는 같은 키를 읽는 기존 함수를 먼저 검색한다.
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --` 으로 돌린다.

## 7. Process Improvement Suggestions

- Design §3.3 에 "입력 값 형식(정수·문자열)" 항목을 두면 I-1 같은 누락을 설계 단계에서 잡을 수 있다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V110 → 백엔드 → 프론트 → 매수 지침 초기화**(reset 응답 prompt_chars 2957 대조).

### 8.2 Next PDCA Cycle
- SC-7 장중 shadow 실측 후 live 전환 여부 결정.
- 지주회사 OFS 재무(다우기술류) 사이클 검토.

## 9. Changelog

### v1.0.0 (2026-12-01)
- 추가: 재무 건전성(F2) 서버 판정 — 금융업 판별·부채비율, 모드 off/shadow/live(기본 shadow), `gate.fundamental_server`, 설정 화면 모드 선택, 판단 근거 서버 F2 줄.
- 변경: 매수 지침 F2 문장 — 서버 판정 줄이 있으면 그대로 옮긴다.
- DB: V110 `ma_setting.industry_f2_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-01 | 완료 보고 — 100%, SC 6/7(SC-7 이월) | 배상규 |
