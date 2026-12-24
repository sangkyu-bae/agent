# ma-outcome-tracking Completion Report

> **Status**: 완료 (PR #293 병합, 병합 뒤 화면 확인 통과)
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Author**: 배상규
> **Completion Date**: 2026-12-22
> **PDCA Cycle**: Plan(2026-12-17) → Design → Do(module-1~5) → Check → Act-1

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 매수 판단(보류·진입)의 5·10·20거래일 사후 성과 추적 |
| Start Date | 2026-12-17 |
| End Date | 2026-12-22 |
| Duration | 6일 (작업 세션 4회) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| 일치율 | 정적 100% · 실행 포함 91.3% (Act-1 뒤) |
| Plan 요구사항 | FR 15개 중 15개 구현 |
| Plan 성공 기준 | 8개 중 8개 충족 (SC-8 화면 확인은 병합 뒤 2026-12-23) |
| 테스트 | 백엔드 시장 분석 관련 1,641 passed · 프론트 카드 13 passed |
| 변경 규모 | 수정 22개 파일(+976/-19), 새 파일 19개. 마이그레이션 V122 1개 |
| 커밋 | PR #293 병합 (2026-12-22) |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 매수 판단 113건 중 진입 1건인데 보류한 종목의 뒤 결과가 없어 기준을 조정할 근거가 없었다 |
| **Solution** | 평일 19:00(KST) 하루 한 번, LLM 없이 확정 일봉만으로 판단 1건당 결과를 별도 테이블에 저장하고 저장된 값만으로 집계한다. 로컬 109건을 약 90초에 채웠다 |
| **Function/UX Effect** | 관심종목 탭에 판단 후 성과 카드(사유·신호·손익비·점수·장치별 표, 놓친 기회·회피한 손실)와 목록의 손익비·판단 후 열. 병합 뒤 실제 화면에서 확인했다 |
| **Core Value** | 처음으로 보류 판단의 결과가 숫자로 나왔다 — 로컬 기준 5거래일 91건 중앙값 -4.51%·상승 35.2%, 10거래일 73건 중앙값 +1.77%·상승 53.4% |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 측정 정의 표 테스트 | ✅ | `tests/domain/market_analysis/test_outcome.py`, 장중 봉 제외는 `test_outcome_updater.py` U5 |
| SC-2 액면분할 보정 | ✅ | `test_outcome.py` 1→5 분할 사례. 로컬 실데이터에 분할 사례가 없어 실측은 없다 |
| SC-3 재실행 불변·부분 실패 | ✅ | U2·U3·R4 테스트, 실측 2회차 저장 0건·값 합계 동일 |
| SC-4 자동 분석 꺼져도 실행·중복 시작 없음 | ✅ | C1·C2(Act-1 추가)·R1 테스트 |
| SC-5 과거분 채우기·5건 대조 | ✅ | 109건 저장·실패 0, 종목이 다른 5건의 값 40개가 KIS 일봉 직접 계산과 일치 |
| SC-6 집계 테스트 | ✅ | `test_outcome_stats.py` S1~S7 |
| SC-7 기존 계약·판단 불변 | ✅ | 시장 분석 관련 1,641 passed, 목록 기존 키 불변(A4) |
| SC-8 실제 화면 확인 | ✅ | 병합 뒤 2026-12-23 — 카드·기간 전환·구분 표·20거래일 빈 상태·목록의 손익비/판단 후 열·지금 갱신(갱신 중 → 자동 반영) |

**8/8 충족.**

## 1.5 Decision Record Summary

| 출처 | 결정 | 지켰는가 | 결과 |
|---|---|:-:|---|
| Plan | 5·10·20거래일, 지수 대비·최고·최저 포함 | ✅ | 20거래일 값은 2026-12-24 무렵부터 생긴다 |
| Plan | 장 마감 후 별도 작업 + 수동 실행, 자동 분석 스위치와 무관 | ✅ | 스케줄러가 설정을 읽지 않는다 |
| Plan | 판단 규칙·기준값은 바꾸지 않는다 | ✅ | 화면에 권장 문구도 넣지 않았다 |
| Design | C안 — 새 작업 클래스를 기존 30초 틱이 호출, 테이블 2개, 조회 API 1개 + 수동 실행 1개 | ✅ | 회차 코드 변경은 틱 한 곳 |
| Design D-1 | 09:00 전 판단은 직전 거래일이 기준일 | ✅ | 실측 대조에서 기준일·기준 종가 일치 |
| Design D-2 | 같은 종목·같은 기준일은 1건 | ✅ | 109건 → 100건 |
| Design D-3 | 장치 비교는 기존 표가 아니라 새 카드 안에 | ✅ | 관심종목 기간 선택과 분리 |
| Design D-4 | 기준일 원주가 종가를 저장해 분할 보정 | ✅ | 실데이터 보정 사례 0건 |
| Do | 조회 포트 `OutcomeReader` 분리, 목록에 `halted` 추가 | — | Design v0.3 에 기록 |
| Act-1 | 시장 모르면 20거래일 뒤 5거래일 더 찾기, `run.as_of` 추가 | — | Design v0.5 에 기록 |

---

## 2. Related Documents

| Phase | Document |
|---|---|
| Plan | [ma-outcome-tracking.plan.md](ma-outcome-tracking.plan.md) (PR #292 머지) |
| Design | [ma-outcome-tracking.design.md](ma-outcome-tracking.design.md) v0.5 |
| Check | [ma-outcome-tracking.analysis.md](ma-outcome-tracking.analysis.md) v0.2 |
| 출처 | `docs/research/prism-insight-comparison.md` §4.3 1번 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 요구사항 | 상태 |
|---|---|:-:|
| FR-01 | 판단 1건당 5·10·20거래일 수익률·지수 대비·최고·최저·도달 결과 저장 | ✅ |
| FR-02 | 확정 일봉만 사용 | ✅ |
| FR-03 | 거래일은 지수 일봉 날짜, 거래정지는 값을 비우고 상태로 구분 | ✅ |
| FR-04 | 수정주가 보정과 보정 기록 | ✅ |
| FR-05 | 자동 분석 스위치와 무관하게 하루 한 번, 여러 서버에서도 한 번 | ✅ |
| FR-06 | 재실행 불변, 실패 종목 재시도, 한 종목 실패가 나머지를 막지 않음 | ✅ |
| FR-07 | 20거래일 확정 판단은 대상에서 제외 | ✅ (시장 모름은 5거래일 유예) |
| FR-08 | 같은 종목 일봉은 한 번만 조회 | ✅ |
| FR-09 | 관리 권한 수동 실행, 실행 중이면 409 | ✅ |
| FR-10 | 표본 수·평균·중앙값·상승 비율·지수 대비, 20건 미만 표본 부족 | ✅ |
| FR-11 | 중복 판단 묶기와 원래 건수 | ✅ (묶기 키는 기준일, D-2) |
| FR-12 | 사유별 집계와 '이 사유만' 건수 | ✅ |
| FR-13 | 판단 장치별 막힘 대상·해당 없음 비교 | ✅ |
| FR-14 | 놓친 기회·회피한 손실 상·하위 5건 | ✅ |
| FR-15 | 목록의 손익비·판단 후 열, 결과 없으면 '대기' | ✅ |

### 3.2 Non-Functional

| 항목 | 결과 |
|---|---|
| 실행 시간 | 로컬 109건 첫 실행 약 90초(상한 900초), 재실행 10초 이내 |
| 회차와의 격리 | 틱의 try 분리, 회차 실행 중이면 갱신 시작 안 함 |
| 계층 규칙 | domain·application·infrastructure import 위반 없음 |
| 기존 동작 | `ma_decision` 무변경, 기존 API 키 불변 |

### 3.3 Deliverables

| 구분 | 위치 |
|---|---|
| 마이그레이션 | `idt/db/migration/V122__create_ma_decision_outcome.sql` (테이블 `ma_decision_outcome`, `ma_outcome_run`) |
| 도메인 | `idt/src/domain/market_analysis/outcome.py`, `outcome_run.py`, `outcome_stats.py` |
| 애플리케이션 | `outcome_updater.py`, `outcome_scheduler.py`, `outcome_queries.py`, `ports.py`, `index_chart.py`, `queries.py` |
| 인프라·API | `outcome_repository.py`, `models.py`, `ticker.py`, `market_analysis_router.py`, `market_analysis_di.py`, `config.py` |
| API | `GET /api/v1/market-analysis/decisions/outcome-stats`, `POST /api/v1/market-analysis/outcomes/run-now`, `GET /decisions` 항목의 `outcome` |
| 프론트 | `OutcomeCard.tsx`, `OutcomeTables.tsx`, `WatchlistTab.tsx`, 타입·훅·서비스·상수 |
| 테스트 | 백엔드 7개 파일(신규 6), 프론트 `outcomeCard.test.tsx` |

---

## 4. Incomplete Items

### 4.1 이월

| 항목 | 이유 | 우선순위 |
|---|---|---|
| 목록 표가 1536px 폭에서 오른쪽 '체제' 열이 잘림(가로 스크롤) | 화면 확인 중 발견, 수정 여부 미정 | 낮음 |
| 20거래일 값과 `done` 전환 실데이터 확인 | 2026-12-24 무렵부터 생김 | 중간 |
| 평일 19:00 자동 실행이 실서버에서 한 번만 도는지 | 테스트로만 확인 | 중간 |
| 실데이터의 액면분할·거래정지 사례 | 로컬에 없음 | 낮음 |
| `index_chart._load` 61줄(40줄 규칙 초과) | 기존 본문을 옮긴 것, 나누지 않음 | 낮음 |
| 갱신 중 회차가 시작될 때의 KIS 한도 | 설계 범위 밖, 확인 안 함 | 낮음 |

### 4.2 범위 밖(계획대로)

새 게이트, 기준값 변경, 장치 자동 전환, 매도 판단 추적.

---

## 5. Quality Metrics

### 5.1 최종 분석 결과

| 축 | 처음 | Act-1 뒤 |
|---|:-:|:-:|
| 구조 | 100% | 100% |
| 기능 | 98.9% | 100% |
| 계약 | 97.5% | 100% |
| 실행 | 75% | 75% |
| 종합(정적 / 실행 포함) | 98.6% / 90.4% | 100% / 91.3% |

### 5.2 해결한 차이

| # | 내용 | 조치 |
|---|---|---|
| G-1 | 마지막 측정에서 시장 조회가 실패하면 지수 대비 값이 계속 빔 | 시장을 모르면 5거래일 더 찾는다 |
| G-5 | 카드 날짜가 마지막 실행의 성패에 따라 사라지거나 어긋남 | `run.as_of` 추가 |
| G-8 | 자동 분석 꺼짐에서의 실행 테스트 없음 | 테스트 추가 |
| G-2·3·4·6·7·9 | 문서와 코드의 표기 차이 | Design v0.5 반영 |

---

## 6. Lessons Learned

### 6.1 Keep

- 수익률 정의를 순수 함수 한 곳에 두어, 실측 대조 스크립트를 앱 코드와 따로 짜도 값이 그대로 맞았다.
- 실측을 서버 없이 프로세스 안에서 돌렸다. 틱을 끄면 회차가 실행될 걱정이 없다.
- 거래정지 봉 모양을 과거 구간으로 먼저 확인해 규칙의 전제를 실데이터로 받쳤다.

### 6.2 Problem

- 차이 분석 에이전트가 읽기 한도에 걸려 보고 없이 멈췄다. 파일 28개를 한 번에 맡긴 탓이다.
- 대조 스크립트에서 도구 호출 상한(200)과 지수 봉의 날짜 키(`date`)를 틀려 세 번 다시 돌렸다.
- 워크트리 `node_modules` 가 junction 이라 폴더 전체 프론트 테스트가 12분 걸려, Act-1 뒤에는 카드 파일만 다시 돌렸다.

### 6.3 Try

- 분석은 백엔드와 프론트로 나눠 맡긴다.
- 실측 스크립트는 앱의 호출 인자를 그대로 복사해 시작한다.

---

## 7. Process Improvement

| 대상 | 제안 |
|---|---|
| Check | 읽을 파일이 20개를 넘으면 범위를 나눠 맡긴다 |
| Do | 화면이 있는 기능은 실측 모듈에 들어가기 전에 서버 기동 시점을 정해 둔다 |

---

## 8. Next Steps

### 8.1 바로 할 일

- [x] 화면 확인(SC-8) — 2026-12-23
- [x] 커밋·PR — #293 병합
- [ ] 배포 순서: V122 → 백엔드 → 프론트 → '지금 갱신' 1회. MCP 서버 변경 없음

### 8.2 다음 사이클 후보

- 20거래일 값이 쌓인 뒤 사유·장치별 결과로 기준 조정 여부 검토(비교 문서 §4.3 다음 항목)

---

## 9. Changelog

### 2026-12-22

**Added**
- 매수 판단 사후 성과 테이블 2개(V122)와 하루 한 번 갱신 작업
- 집계 조회·수동 실행 API, 판단 목록의 `outcome`
- 관심종목 탭 판단 후 성과 카드와 목록 열

**Changed**
- 30초 틱이 갱신 작업도 호출한다
- `IndexChartService.ensure_confirmed` 추가(기존 적재 본문을 `_load` 로 옮김)

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-22 | 완료 보고서 — SC 7/8, 정적 100% · 실행 포함 91.3%, 화면 확인 이월 | 배상규 |
| 1.1 | 2026-12-24 | 병합 뒤 화면 확인 반영 — SC 8/8, PR #293 | 배상규 |
