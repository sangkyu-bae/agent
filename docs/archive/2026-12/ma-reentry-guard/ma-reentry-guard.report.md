# ma-reentry-guard Completion Report

> **Feature**: ma-reentry-guard (prism 비교 문서 §4 후보 4 — 같은 종목 반복 손절 차단 + 최근 청산 이력)
> **Date**: 2026-12-01
> **Author**: 배상규
> **Code**: worktree `wt/ma-reentry-guard` (미커밋, base c238ec9)
> **Docs**: Plan v0.2 · Design v0.4 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 손실 청산 후 같은 종목 재진입 냉각(진입 게이트 사유) + 매수 참고 자료에 최근 청산 이력 |
| 기간 | 2026-12-01 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인·조회·게이트·참고 자료·지침·설정·V111) + 프론트(설정 모드·판단 근거 줄·사유 라벨) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.6% → **100%** (Act-1, 정적) |
| Success Criteria | 6/7 충족, SC-7 장중 실측 이월 |
| 테스트 | 백엔드 관련 1082 passed, 프론트 MarketAnalysis·utils·types 531 passed |
| 커버리지 | `reentry.py` 100%, `reentry_check.py` 100% |
| 마이그레이션 | V111 (`ma_setting.reentry_mode`, 기본 shadow) — 로컬 적용됨 |
| 매수 지침 | 2957 → 3024자 (한 문장 추가) |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 매수 판단은 같은 종목을 얼마 전에 손실로 청산했는지 몰랐고, 진입 게이트는 보유 여부만 봤다. 같은 이유로 다시 들어가 다시 잃는 것을 막을 장치가 없었다 |
| **Solution** | 손실 청산(사유 무관, 수익률 < 0) 후 14일 안 재진입을 `RECENT_LOSS_EXIT` 로 판정한다. 기본 shadow 는 `gate.reentry` 에 "live 였다면 막혔는지"만 남기고, live 는 진입을 막는다. 매수 참고 자료에는 같은 종목의 최근 청산 이력(최대 3건)을 모드와 무관하게 넣는다 |
| **Function/UX Effect** | 로컬 실데이터 재현: HC홈센타(11-26 11:15 손절 −9.42%)는 11-29·11-30 판단 시각에 "11일 남음"으로 막힘 대상, 12-10 11:00 "1일 남음", 12-11 통과. 판단 근거에 `재진입 냉각 — 손실 청산 1회 (마지막 2026-11-26) · 11일 남음 · 기록만 · 막힘 대상` 한 줄 |
| **Core Value** | 반복 손실을 코드 규칙으로 막을 준비를 하되, 막을 사례가 아직 0건이라 기록부터 쌓는다(§4.1 "게이트를 늘리는 항목은 shadow 부터"). 표본이 쌓이면 운영자가 화면에서 live 로 바꾼다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 냉각 판정 표 | ✅ | `test_reentry.py` R1·R2 (경계 14일, 올림, 이익 청산, 가격 손실, max_losses=2, KST 날짜) |
| SC-2 shadow 무영향 + 기록 | ✅ | J2 — 참고 자료·판정·사유·포지션 수가 off 와 같고 `gate.reentry` 만 추가 |
| SC-3 live 사유·미진입 | ✅ | J3 (손실 막힘·이익 통과), J6 (브리프 가정 게이트도 막힘) |
| SC-4 이력 블록·지침 | ✅ | J4 (3건·최근 순·위치·생략), J7 (KST), P1 |
| SC-5 로컬 실데이터 재현 | ✅ | 위 HC홈센타·[E2E] 삼성전자 재현 결과 |
| SC-6 회귀·계약·사유 라벨 | ✅ | API·설정 저장소·모델↔DDL·프론트 S1·S2·E1·E2·사유 카드 |
| SC-7 장중 shadow 실측 | ⏸ | 이월 — 손실 청산 종목이 다시 후보에 올라야 기록이 생김 |

**Success Rate: 6/7 (SC-7 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 후보 4를 shadow 로 먼저 | 로컬 포지션 2건·재진입 0건 — 효과 미검증 | 기본 shadow, `would_block` 표본으로 live 결정 |
| 손실 = 실현 손실 전부(사유 무관) | "같은 이유로 또 잃는다"는 청산 사유와 무관 | trail·trend·judge 손실도 포함 |
| 14일 안 1회 | 일반적인 냉각 기간 방식 | `judgement_params` 로 1~90일·1~5회 조정 |
| 모드는 설정 컬럼(V111) | `macro_mode`·`industry_f2_mode` 와 같게 화면에서 전환 | 설정 카드 + 라우터 Literal |
| 이력 + 지침 한 문장, 모드 무관 | 진입 판정에 쓰이지 않음, 근거에 차이가 남음 | 참고 자료 블록, '반대 근거' 줄 지시 |
| Design C안 | 규칙은 도메인 순수 함수, 조립은 작은 응용 모듈 | `reentry.py` + `reentry_check.py`, 기존 긴 함수 증가 최소화 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-reentry-guard.plan.md` |
| Design | `docs/02-design/features/ma-reentry-guard.design.md` |
| Analysis | `docs/03-analysis/ma-reentry-guard.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §4-4 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 손실 정의 | ✅ | `RecentExit.is_loss` |
| FR-02 냉각 판정·사유 | ✅ | 24시간×N 창(경계 포함), 날짜 KST, 남은 일수 올림 |
| FR-03 모드 동작 | ✅ | off 없음 · shadow 기록 · live 사유 |
| FR-04 시세 없음 경로 기록 | ✅ | J4 |
| FR-05 참고 자료 이력 블록 | ✅ | 판단 기준 다음·리포트 요약 앞, 최대 3건 |
| FR-06 지침 한 문장 | ✅ | 3024자 |
| FR-07 설정 | ✅ | `reentry_mode` + `judgement_params` 2키(범위 검증) |
| FR-08 판단 근거 줄 | ✅ | 막힘 대상·기준 미만·없음·조회 실패 |
| FR-09 미진입 사유 집계 | ✅ | 라벨 "최근 손실 청산 종목", 카드 렌더 확인 |

### 3.2 Non-Functional

- off·shadow 진입 판정 불변(J2). 매수 판단당 조회 1회, 종목 인덱스 사용.
- 조회 실패는 경고 로그 + `gate.reentry.error`, 판단은 계속(J5).
- 새 함수 40줄·if 2단계 이내, domain 은 표준 라이브러리 + 같은 도메인(`round.KST_OFFSET`)만 import.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/reentry.py`, `application/market_analysis/reentry_check.py`, `V111__ma_setting_reentry_mode.sql`, `test_reentry.py`, `reentryGuard.test.tsx` |
| 수정(백엔드) | `account.py`(게이트 인자), `judgement_facts.py`(기준값·범위), `ports.py`·`account_repository.py`(recent_exits), `judgement.py`(조회·블록·gate), `default_prompts.py`, 설정 4계층·라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`(`decisionReentryNote`·`kstDay`·`reentryDays`), `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-7 장중 shadow 실측 | 손실 청산 종목이 후보에 다시 올라야 기록이 생김 |
| live 전환 판단 | `would_block` 표본을 본 뒤 운영자 결정 |
| `_gate_and_enter` 147줄·`__call__` 92줄 | 기존 부채(40줄 초과), 분리 리팩터 후보 |

### 4.2 On Hold

- 섹터 단위 냉각, 이익 청산 후 재진입 제한, 매매일지 기억(후보 8), 약세장 펀더 게이트(후보 7).

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 표시 날짜 UTC → KST (사유·참고 자료·판단 근거) |
| G-2 | Plan FR-02·FR-03 문구 |
| G-3 | 설정 카드에 실제 냉각 일수 |
| G-4 | Design §5 판단 근거 문구 |
| G-5 | 테스트 보강(J6·J7·R2-KST·FE S2·E1·사유 카드) |

## 6. Lessons Learned

### 6.1 Keep
- 로컬 실데이터를 먼저 세어(포지션 2·재진입 0) shadow 로 시작하는 판단 근거를 Plan 에 남겼다.
- 조회 결과 하나로 LLM 입력과 게이트 기록을 함께 만들어 둘이 어긋나지 않게 했다.

### 6.2 Problem
- 저장 시각이 naive UTC 인 것을 알고도 표시 날짜 변환을 처음에 놓쳤다(Check 에서 발견).
- 한 줄 치환 스크립트가 들여쓰기만 다른 같은 문자열을 두 번 세어 중간에 멈췄다.

### 6.3 Try
- 날짜를 사람에게 보이는 문자열로 만들 때는 KST 변환 여부를 Design §10 에 먼저 적는다.
- 치환 스크립트는 들여쓰기가 다른 같은 줄이 있는지 먼저 세고, 실패 시 이미 적용된 단계를 확인한다.

## 7. Process Improvement Suggestions

- Design 템플릿의 "UI 문구" 표에 날짜 표기 기준(UTC/KST) 칸을 두면 G-1 같은 누락을 줄일 수 있다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V111 → 백엔드 → 프론트 → 매수 지침 초기화**(reset 응답 `prompt_chars` 3024 대조).

### 8.2 Next PDCA Cycle
- SC-7 장중 실측 후 live 전환 여부 결정.
- prism §4 남은 후보: 7(약세장 펀더 게이트), 8(매매일지 기억) — 표본 확인 후.

## 9. Changelog

### v1.0.0 (2026-12-01)
- 추가: 손실 청산 후 재진입 냉각 — 모드 off/shadow/live(기본 shadow), `gate.reentry`, live 사유 `RECENT_LOSS_EXIT`, 매수 참고 자료 최근 청산 이력, 설정 카드, 판단 근거 줄.
- 변경: 매수 지침 — 최근 청산 이력이 있으면 지난번과 다른 점을 '반대 근거'에 적는다.
- DB: V111 `ma_setting.reentry_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-01 | 완료 보고 — 100%, SC 6/7(SC-7 이월) | 배상규 |
