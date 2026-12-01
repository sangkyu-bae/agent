# ma-entry-gate-diagnostics Completion Report

> **Feature**: 매수 미진입 사유 집계 · 가격 조건 진단 (prism 비교 §4 후보 3 — 목표가·손익비 점검)
> **Project**: sangplusbot — idt·idt_front 시장 분석
> **Period**: 2026-12-01
> **Author**: 배상규
> **Status**: 구현·Check 완료, 미커밋. SC-7 장중 실측 이월

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 출처 | `docs/research/prism-insight-comparison.md` §4 후보 3, §4.1 단계 2 (4·7 진행 여부의 근거) |
| 작업 위치 | worktree `../wt/ma-entry-gate-diagnostics`, 브랜치 `feat/ma-entry-gate-diagnostics` (base master 01ab2dc) |
| 설계안 | C — 도메인 `entry_diagnostics.py` 1파일 + 기존 조회·라우터·관심종목 탭 확장 |
| 마이그레이션 | 없음 (`ma_decision.gate` JSON 에 `levels` 키 추가) |

### 1.2 Results Summary

| 지표 | 결과 |
|---|---|
| 정적 매치율 | 96.8% (S 100 / F 92 / C 100) → Act-1 후 갭 해소 |
| 요구사항 | FR-01~FR-09 9/9 |
| 성공 기준 | SC 6/7, SC-7(장중 실측) 이월 |
| 테스트 | 백엔드 시장 분석 묶음 923 passed, 프론트 MarketAnalysisPage·hooks·services 375 passed |
| 커버리지 | `entry_diagnostics.py` 98%, `judgement.py` 98%, `queries.py` 신규 코드 100% |
| 변경 | 17 파일 수정(+504/−6), 신규 4 파일(도메인·카드와 각 테스트) |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| **Problem** | "신고가 근처 종목이 손익비 규칙에 구조적으로 막힌다"는 가설이 있었지만 미진입 사유를 모아 볼 방법이 없었고, 기록만으로는 손익비 탓인지·저항이 없어서인지·가격을 안 냈는지 구분할 수 없었다. |
| **Solution** | 새 매수 기록마다 `gate.levels` 에 가격 조건 진단(비움 유형, 가격 재료 유무·지지/저항 개수, 손익비 하한을 맞추는 필요 목표가와 % 거리, 돌파 필요, 신고가 근접)을 남긴다. `GET /decisions/gate-stats` 와 관심종목 탭 카드로 기간·체제별 사유 분포, 점수 통과 뒤 남은 사유, 가격 비움 원인, what-if(손익비·손절폭 기준 변경 근사)를 보인다. |
| **Function/UX Effect** | 운영자가 화면에서 "무엇이 진입을 막는가"를 숫자로 본다. 2026-12-01 로컬 62건: 점수 미달 52, 점수 통과 6, 그중 손익비 단독 차단 1(첫 사례), 가격 둘 다 비움 21. what-if 1.5/10% 로 가격 조건 해소 4건·추가 진입 0건. |
| **Core Value** | 규칙을 감으로 바꾸지 않는다. 진입 판정은 그대로 두고(테스트로 확인), 4·7·목표가 규칙 변경을 판단할 데이터를 쌓는다. |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 진입 판정 불변 | ✅ | J1 — 진단 있음/예외 두 경우 passed·reasons·price·rr·stop_pct·decision·skip_reason·포지션 동일, 기존 판단 테스트 무수정 |
| SC-2 진단 표 테스트 | ✅ | D1~D6 (비움 4종, 역산 6900/14.62/−11.63, 돌파·근접 경계, null 경로) |
| SC-3 새 기록에 levels | ✅ | J1(정상), J2(시세 없음) |
| SC-4 로컬 수치 재현 | ✅ | 같은 시점 62건, 원 집계 스크립트와 전 항목 일치 |
| SC-5 what-if 단위 | ✅ | D8 |
| SC-6 화면·타입 | ✅ | F1~F4 + 상태 처리 4건, 응답 17키·levels 10키 양방향 일치 |
| SC-7 장중 실측 | ⏸ 이월 | 새 매수 기록의 `gate.levels` 확인 |

**성공률: 6/7 (SC-7 이월)**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐는가 | 결과 |
|---|---|:-:|---|
| Plan | 규칙 변경 대신 shadow 진단 + 집계 | ✅ | 로컬 데이터에서 손익비 단독 차단은 1건뿐 — 규칙 변경 근거 부족을 그대로 보여줌 |
| Plan | 대안 목표가는 역산 측정만 | ✅ | 새 파라미터 없이 `required_target`·`breakout_needed` 로 판단 재료 확보 |
| Plan | 가격 비움 원인 진단 포함 | ✅ | 과거 21건은 "진단 전", 다음 회차부터 재료 있음/없음으로 나뉨 |
| Plan | API + 관심종목 카드 | ✅ | 탭의 기간 선택을 공유 |
| Design | C안 | ✅ | 도메인 1파일, DI·탭 구성 변경 없음 |
| Do | 기간 규칙을 관심종목 탭과 같게(today=서울 오늘, 7d·30d=지금부터) | (변경) | 카드와 목록이 같은 범위를 본다 |
| Do | `by_regime` 은 체제 필터 전 기준, `filters` 추가 | (변경) | 체제 선택지가 필터로 줄지 않음 |
| Check | 갭 모두 수정 | ✅ | §5.2 |

---

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-entry-gate-diagnostics.plan.md` (v0.1) |
| Design | `docs/02-design/features/ma-entry-gate-diagnostics.design.md` (v0.3) |
| Analysis | `docs/03-analysis/ma-entry-gate-diagnostics.analysis.md` (v0.2) |
| 출처 | `docs/research/prism-insight-comparison.md` §4 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|:-:|
| FR-01 | 가격 비움 유형 none·both·target_only·stop_only | ✅ |
| FR-02 | 가격 재료 진단 — 섹션 유무, 지지·저항 가격 개수 | ✅ |
| FR-03 | 손익비 역산 — 필요 목표가·% 거리·실제 목표가와 차이 | ✅ |
| FR-04 | 돌파 필요(필요 목표가 > N봉 최고가)·신고가 근접(설정 기준) | ✅ |
| FR-05 | `gate.levels` 기록, 판정 불변 | ✅ |
| FR-06 | 집계 API — 기간·체제·미확정 필터, 사유·점수 통과 뒤 사유·비움·손익비 분포 | ✅ |
| FR-07 | what-if — 저장된 rr·stop_pct 로 근사, `approximate: true` | ✅ |
| FR-08 | 관심종목 탭 카드 — 체제·what-if 컨트롤, 상태 처리 | ✅ |
| FR-09 | 조회 권한 `require_view` | ✅ |

### 3.2 Deliverables

| 구분 | 파일 |
|---|---|
| 도메인 (신규) | `idt/src/domain/market_analysis/entry_diagnostics.py` |
| application | `judgement.py`(levels 병합, `_levels`), `queries.py`(`entry_gate_stats`), `ports.py`(`buy_gate_rows`) |
| infrastructure | `query_repository.py`(`buy_gate_rows`) |
| API | `market_analysis_router.py` `GET /decisions/gate-stats` |
| 프론트 | `GateStatsCard.tsx`(신규), `WatchlistTab.tsx`, 타입·상수·queryKeys·서비스·훅·목 |
| 테스트 | 도메인 D1~D9·M-3, 매수 J1~J2·M-1, 조회 Q1·M-2, API A1~A3, 저장소 R1, 카드 F1~F4·상태 4건 |

---

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 다음 |
|---|---|
| SC-7 장중 실측 | 머지 후 회차 1회 → 새 매수 기록 `gate.levels`, 카드의 "진단 있는 기록" 증가 확인 |
| 규칙 결정 (4 반복 손절·7 펀더 게이트·목표가·손익비 기준) | 강세장·점수 통과 표본이 쌓인 뒤 카드 수치로 판단 |
| 가격 둘 다 비움 원인 | 진단이 쌓이면 "재료 있음"이 많을 때 매수 지침, "재료 없음"이 많을 때 기술적 섹션을 별도 사이클로 |
| `_gate_and_enter` 139줄 | 이번 변경 전부터 규칙 초과 — 분리 리팩터링은 별도 |

### 4.2 Out of Scope

- 진입 규칙·기준값 변경, 대안 목표가 규칙(ATR 등), 과거 기록 백필, 마이그레이션

---

## 5. Quality Metrics

### 5.1 Final Analysis

| 축 | Check | Act-1 후 |
|---|:-:|:-:|
| Structural | 100% | 100% |
| Functional | 92% | 100% |
| Contract | 100% | 100% |
| 종합 | 96.8% | 100% |

### 5.2 Resolved Issues (Act-1)

| # | 문제 | 조치 |
|---|---|---|
| I-1 | what-if >100 → 422 에러 화면이 입력 폼까지 숨김 | 클라이언트 0<x≤100 검증·안내, 컨트롤을 상태 밖으로 |
| I-2 | 체제 결과 0건이면 선택을 풀 수 없음 | 고른 체제를 선택지에 유지 |
| M-1 | 재료 판독이 try 밖 | 진단 try 안으로 |
| M-2 | "unknown" 체제 매칭 안 됨 | None = "unknown" |
| M-3 | 에이전트 보류만 남은 행도 "없음(진입)" | `["DECISION_SKIP"]` 로 따로 세고 `[]` 은 "남은 사유 없음" |
| M-4 | 로그에 symbol 없음 | 추가 |
| M-6 | 진단 있는 기록 수 미표시 | 카드에 표시 |
| M-7 | 목 주석·합계 | 정리 |

---

## 6. Lessons Learned

### 6.1 Keep

- **계획 전에 데이터를 먼저 본다.** 원래 후보는 "목표가 규칙 수정"이었는데, 57건 집계에서 손익비 단독 차단이 0건이어서 규칙 변경 대신 측정으로 방향을 바꿨다.
- **SC 를 "원 스크립트 수치 재현"으로 둔다.** 같은 DB 를 다른 경로(스크립트 vs 저장소+도메인)로 계산해 전 항목을 대조했다.
- **판정 불변은 "진단 있음 vs 진단 예외" 비교 테스트로 증명한다.**

### 6.2 Problem

- 카드 상태 처리(에러·빈 상태에서 컨트롤이 사라짐)는 테스트 명세에 없어서 독립 검토에서야 잡혔다.
- "점수 통과 뒤 남은 사유 없음"의 의미(진입 vs 에이전트 보류)를 Design 에서 구분하지 않았다.

### 6.3 Try

- 필터·입력이 있는 화면은 Design 테스트에 "실패·빈 결과에서 되돌릴 수 있는가"를 기본 항목으로 넣는다.
- 집계 응답의 빈 조합(`[]`)이 무엇을 뜻하는지 Design 에 정의한다.

---

## 7. Process Improvement

| 영역 | 제안 |
|---|---|
| Check | gap-detector 는 30턴 제한·훅 응답으로 본문이 끝 메시지에 없을 수 있다 — transcript 가장 긴 text 블록을 바로 추출 |
| Do | worktree 백엔드는 메인 `.venv` + `PYTHONPATH=.`, 로컬 DB 대조는 메인 `.env` 를 읽는 scratchpad 스크립트 |

---

## 8. Next Steps

1. 커밋·PR (`feat/ma-entry-gate-diagnostics`)
2. 머지 후 SC-7 장중 실측
3. `prism-insight-comparison.md` §4 3번 상태 갱신, `/pdca archive ma-entry-gate-diagnostics`
4. 표본이 쌓이면 §4.1 단계 3(4 반복 손절 → 7 펀더 게이트) 진행 여부 판단

## 9. Changelog

### 2026-12-01

- 추가: 매수 기록 `gate.levels` 가격 조건 진단, `GET /api/v1/market-analysis/decisions/gate-stats`, 관심종목 탭 '미진입 사유' 카드
- 변경 없음: 진입 판정·기준값·지침·DB 스키마

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-01 | 완료 보고서 — Check 96.8% → Act-1 후 해소, SC-7 이월 | 배상규 |
