# ma-missing-price-levels Completion Report

> **Status**: 완료 (PR #294 병합, 병합 뒤 실측 2건 통과)
>
> **Project**: sangplusbot (idt · idt_front)
> **Author**: 배상규
> **Completion Date**: 2026-12-23
> **PDCA Cycle**: Plan → Design(v0.3) → Do(module-1~4) → Check → Act-1

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 매수 판단이 목표가·손절가를 비웠을 때 서버가 일봉 고점·저점에서 후보를 계산해 기록하고(shadow), 설정에 따라 채운다(live) |
| 기간 | 2026-12-23 (하루) |
| 브랜치 | `feat/ma-missing-price-levels` (worktree `wt/ma-missing-price-levels`, 미커밋) |

### 1.2 Results Summary

```
정적 일치율 98.8%  (Structural 100 · Functional 97 · Contract 100)
성공 기준 8 / 8 충족 (2건은 병합 뒤 실측)
백엔드 시장 분석 테스트 1,618건 통과 · 프론트 150건 통과
마이그레이션 1개 (V123, 로컬 적용됨)
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 12월 판단 중 12건이 목표가나 손절가가 비어 `PRICE_LEVELS_MISSING` 으로 보류됐다. 손익비를 계산하지 못해 "가격이 나빠서"인지 "값이 없어서"인지 구분되지 않았다 |
| **Solution** | 서버가 확정 일봉 250봉에서 양쪽 3봉 기준 고점·저점을 찾아 현재가 위·아래 가까운 순으로 3개씩 후보를 만든다. 판단이 준 값은 덮어쓰지 않는다. 설정 `level_candidates_mode`(off·shadow·live, 기본 shadow) |
| **Function/UX Effect** | 설정 탭에 "가격 후보" 선택, 미진입 사유 카드에 건수 한 줄, 판단 장치 표에 한 줄, 판단 근거에 후보 목록과 "채우면 손익비·손절폭이 얼마인지" 문장이 나온다 |
| **Core Value** | 12건 재계산에서 12건 모두 후보가 나왔다. 채워도 진입되는 건은 0건이다 — 10건은 손익비 미달·손절폭 초과, 1건은 손절폭이 너무 좁고, 1건은 가격은 통과하지만 점수가 낮다. 보류 사유를 "가격 없음"에서 구체적인 가격 사유로 바꿔 준다 |

---

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 목표가 누락 10건 모두 저항 후보 1개 이상 | ✅ | 구현 함수 재계산 10/10 |
| SC-2 | 손절가 누락 2건은 지지 후보 또는 `NO_SUPPORT_BELOW` | ✅ | 2건 모두 지지 후보 |
| SC-3 | off 에서 입력·판정이 변경 전과 같다 | ✅ | `test_lc_j1`·`j9`, 기존 테스트 통과 |
| SC-4 | shadow 에서 결정 불변, 기록만 추가 | ✅ | `test_lc_j2` |
| SC-5 | live 에서 채운 값에도 가격 검사 적용 | ✅ | `test_lc_j3` |
| SC-6 | 판단이 고른 값 유지 | ✅ | `test_lc_j5`, D9 |
| SC-7 | 로컬 회차 1회로 shadow 기록 확인 | ✅ | 회차 #1524 판단 3건 모두 `gate.level_candidates` 기록 (2026-12-23) |
| SC-8 | 설정 화면·카드 화면 확인 | ✅ | 설정 카드, 미진입 사유 카드 줄, 판단 장치 표, 판단 근거 문장 확인 (2026-12-23) |

**8/8 충족.** SC-7·SC-8 은 PR #294 병합 뒤 실측했다.

## 1.5 Decision Record Summary

| 단계 | 결정 | 지켰는가 | 결과 |
|---|---|:-:|---|
| Plan | 서버가 저항 후보를 계산해 전달, 후보가 없으면 지금처럼 보류, off·shadow·live 기본 shadow | 일부 변경 | "판단 입력에 전달"은 Design 에서 뺐다 |
| Design | C안 — 서버 채움만. 판단 입력·지침은 건드리지 않는다 | ✅ | 세 모드의 판단 입력이 같음을 테스트로 고정 |
| Design | 양쪽 3봉 | ✅ | 12건 모두 후보. 5봉이면 2건이 통과하지만 목표가가 +51% 등 멀다 |
| Design | 기록 위치 `gate.level_candidates` | ✅ | 판단 장치 표·집계가 기존 방식 그대로 읽는다 |
| Do | `price_ok` 필드 추가 (v0.2) | ✅ | 판단이 skip 이면 `would_pass` 가 늘 false 라 가격 검사 결과를 따로 남김 |
| Act | 한쪽만 채워지면 적용하지 않음 (v0.3) | ✅ | 판정에 못 쓰는 값이 판단 기록에 들어가지 않는다 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | [ma-missing-price-levels.plan.md](ma-missing-price-levels.plan.md) |
| Design | [ma-missing-price-levels.design.md](ma-missing-price-levels.design.md) (v0.3) |
| Check | [ma-missing-price-levels.analysis.md](ma-missing-price-levels.analysis.md) (v0.2) |

Plan 문서는 v0.1 그대로다. 달라진 점(판단 입력 미전달, 기록 위치)은 Design §2.0 에 있다.

---

## 3. Completed Items

### 3.1 기능

| 항목 | 상태 |
|---|:-:|
| 후보 계산 (고점·저점, 1% 묶음, 방향별 3개, 0원 봉·미확정 봉 제외) | ✅ |
| 매수 판단 연결 — shadow 기록, live 채움, 오류 시 판단 유지 | ✅ |
| 설정 `level_candidates_mode` (V123, API, 검증) | ✅ |
| 미진입 사유 집계 `level_candidates` 8개 필드 | ✅ |
| 판단 장치 표 "가격 후보" 줄 | ✅ |
| 화면 — 설정 카드, 카드 한 줄, 판단 근거 문장, 사유 라벨 2개 | ✅ |

### 3.2 Deliverables

| 구분 | 파일 |
|---|---|
| 새 파일 | `level_candidates.py`, `level_candidates_check.py`, `V123__ma_setting_level_candidates.sql`, 테스트 3개(`test_level_candidates.py`, `test_level_candidates_check.py`, `levelCandidates.test.tsx`) |
| 백엔드 수정 | `setting.py`, `setting_validation.py`, `entry_diagnostics.py`, `shadow_review.py`, `pipeline.py`, `judgement.py`, `models.py`, `repositories.py`, `market_analysis_router.py` |
| 프론트 수정 | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`, `SettingsTab.tsx`, `GateStatsCard.tsx`, `DecisionEvidence.tsx`, `DeviceTable.tsx`, 목 데이터 |

---

## 4. Incomplete Items

### 4.1 이월

| 항목 | 이유 | 언제 |
|---|---|---|
| 채움 값을 사후 추적에 잇기 (분석 G-2) | 사후 추적은 판단 기록의 목표가·손절가 열만 읽어 shadow 의 `fill` 을 보지 못한다. 사용자 결정으로 이번 범위에서 뺌 | 후속 작업 |
| 실제 KIS 일봉에 0원 봉이 오는지 확인 | 예방 처리만 함 | 회차 실행 때 |

### 4.2 범위 밖 (계획대로)

- 신고가 종목의 목표가 규칙
- 매수 판단 지침 문구 변경 — 가격이 빈 판단은 `decision=skip` 이라 live 로 채워도 `DECISION_SKIP` 이 남는다. 진입까지 이으려면 지침을 고쳐야 한다

---

## 5. Quality Metrics

| Metric | 처음 | Act-1 뒤 |
|---|:-:|:-:|
| Structural | 98% | 100% |
| Functional | 94% | 97% |
| Contract | 97% | 100% |
| Overall (정적) | 95% | 98.8% |

런타임 검증은 하지 않았다.

| 검사 | 결과 |
|---|---|
| 백엔드 시장 분석 테스트 | 1,618건 통과 |
| 프론트 MarketAnalysisPage 테스트 | 150건 통과 |
| ruff · eslint | 통과 |
| tsc | 새 오류 없음 (`index.test.tsx` 131행 1건은 master 에도 있음) |

해결한 차이: G-1 화면 사유 문장, G-3 한쪽만 채움, G-4 0원 봉, G-5~G-8 문서 정합, G-9 테스트 보강.

---

## 6. Lessons Learned

### 6.1 Keep

- Design 전에 저장된 일봉으로 12건을 실측했다. "채워도 진입 0건"을 구현 전에 알아 범위를 C안으로 줄였다.
- 구현한 함수로 같은 12건을 다시 계산해 실측 표와 대조했다.

### 6.2 Problem

- Plan 의 위험 대응("사후 추적으로 확인한 뒤 전환")이 shadow 기록 위치와 맞지 않는다는 점을 분석 단계에서야 알았다.
- 분석 에이전트가 읽기 한도에 걸려 보고 없이 멈췄다. 다시 요청해 받았다.

### 6.3 Try

- shadow 장치를 설계할 때 "이 기록을 어느 집계가 읽는가"를 Design 표에 한 줄로 적는다.
- 분석 에이전트에는 읽을 범위를 좁혀 주고 보고를 먼저 쓰게 한다.

---

## 7. Next Steps

### 7.1 바로 할 일

1. 커밋·PR (사용자 요청 시)
2. 병합 → 배포 순서: V123 → 백엔드 → 프론트
3. 서버 재시작 뒤 회차 1회(SC-7), 화면 확인(SC-8)
4. worktree 삭제 전 `idt_front/node_modules` junction 먼저 제거

### 7.2 다음 사이클 후보

- 채움 값을 사후 추적에 잇기 — live 전환 근거를 만든다
- 매수 판단 지침 수정(B안) — 서버 후보를 판단 입력에 주고, 가격을 못 정해도 skip 하지 않게 한다

---

## 8. Changelog

### 2026-12-23

- Added: 서버 가격 후보 계산, `level_candidates_mode` 설정(V123), 집계·판단 장치 표·화면 표시
- Changed: live 에서 양쪽이 갖춰질 때만 채운 값을 적용
- Fixed: 손익비가 없을 때 화면이 실제 사유를 가리던 문장

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-23 | 완료 보고서 작성 | 배상규 |
| 1.1 | 2026-12-23 | 병합 뒤 실측 반영 — SC-7·SC-8 통과, 8/8 | 배상규 |
