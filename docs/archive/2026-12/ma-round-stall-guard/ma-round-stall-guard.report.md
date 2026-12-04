# ma-round-stall-guard Completion Report

> **Summary**: 시장 분석 회차가 취소 예외·멈춘 단계 때문에 `running` 으로 남아 다음 회차까지 막던 문제를 고쳤다. 회차는 이제 어떤 이유로든 정해진 시간 안에 `done` 또는 `failed` 로 닫힌다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: 완료 (PR #224 머지 57c4e10, 실회차 536 정상 완료)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기간 | 2026-12-03 ~ 2026-12-04 (plan → design → do module-1~6 → check) |
| 출처 | dart-latest-financials 실측 중 회차 451·474 멈춤 |
| 변경 범위 | idt 22파일 (+1,207 / −60), DB 스키마·HTTP API 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| Match Rate | 98.75% (실회차 포함) |
| 성공 기준 | 7/7 |
| 갭 | Critical 0 · Important 0 · Minor 4 (이월) |
| 새 테스트 | 26개 (bounded 6·저장소 2·회차 7·스캔 1·브리프 1·스케줄러 4·루프 감지 3·조립 2) |
| 실회차 536 | done 4분 18초 (회차 450 5분 3초 대비 회귀 없음) |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| **Problem** | 2026-12-03 수동 회차 451(KIS 스캔 무응답 뒤)·474(브리프 취소 뒤)가 끝나지 않고 `running` 으로 남았다. 둘 다 백엔드를 다시 켜야 풀렸고 그동안 다음 회차를 돌릴 수 없었으며, 원인을 알려 줄 로그도 없었다. |
| **Solution** | 재현 실험으로 MCP 호출 코어는 정상임을 확인하고(가설 정정), 회차 안전망이 놓치던 `CancelledError` 를 잡아 닫게 했다. 공용 `bounded()` 로 브리프·보유 관리·스캔 묶음·종목에 단계 상한을 두고, 스케줄러 감시 태스크가 회차 전체 상한(3600초)을 강제한다. 단계 로그와 이벤트 루프 멈춤 감지로 다음 멈춤의 위치를 남긴다. |
| **Function/UX Effect** | 한 단계가 멈추면 그 단계만 건너뛰고(빈 브리프·묶음 실패·종목 실패) 회차는 끝난다. 회차가 상한을 넘으면 `ROUND_TIMEOUT(<단계>)` 로 닫혀 다음 회차가 바로 가능하다. 회차 `error` 에 멈춘 단계 이름이 남는다. |
| **Core Value** | 회차가 사람 개입 없이 끝나는 것을 코드가 보장한다. 그 덕에 미뤄 두었던 dart-latest-financials SC-3·SC-4 를 같은 날 실회차 536 으로 확인했다. |

## 1.4 Success Criteria Final Status

| ID | 기준 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 응답 없는 MCP: total+유예 안에 반환 | ✅ | 재현 스크립트 — 무응답·취소 무시 서버 모두 3.0초 반환 |
| SC-2 | 취소 무시 작업: 유예+0.5초 안에 반환 | ✅ | `test_bounded.py` |
| SC-3 | 브리프 상한 뒤 회차 진행 | ✅ | 회차·브리프 테스트 |
| SC-4 | 스캔 묶음·종목 하나 멈춰도 회차 완료 | ✅ | 회차·스캔 테스트 |
| SC-5 | 회차 전체 상한 초과 → failed + 사유 | ✅ | 스케줄러 테스트 |
| SC-6 | 실회차 정상 완료, 소요 ±10% | ✅ | 회차 536 done 4분 18초 |
| SC-7 | 회귀 없음 | ✅ | 2,624 passed, 실패 24 = master 상시 실패 |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|---|---|:-:|---|
| Plan | 원인 수정 + 안전장치 둘 다 | ✅ | 원인이 확정되지 않았어도 세 겹 장치로 무한 대기를 막음 |
| Plan | 멈춘 단계는 건너뛰고 계속 | ✅ | 종목·묶음 하나 때문에 회차를 잃지 않음 |
| Plan | idt 만 (KIS 서버 제외) | ✅ | KIS 무응답 원인은 이월 |
| Design | 재현 결과로 가설 정정 — 공용 MCP 코어 변경 안 함 | ✅ | 채팅·승인 경로 영향 없음 |
| Design | 설계안 C (bounded + 안전망 + 감시 + 루프 감지) | ✅ | 4커밋으로 나눠 구현 |
| Check | Minor 4건 코드 수정 없이 이월 | ✅ | §4.1 |

---

## 2. Related Documents

| 문서 | 위치 |
|---|---|
| Plan | `docs/01-plan/features/ma-round-stall-guard.plan.md` (v0.2 — Design 정정 메모) |
| Design | `docs/02-design/features/ma-round-stall-guard.design.md` (§1.1 재현 결과) |
| Analysis | `docs/03-analysis/ma-round-stall-guard.analysis.md` (v0.2) |
| 출처 사례 | `docs/04-report/dart-latest-financials.report.md` §8.2 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|---|---|:-:|
| FR-01 | 응답 없는 MCP 재현 | ✅ (스크립트) |
| FR-02 | 취소 무시 재현 | ✅ |
| FR-03 | 원인 지점 수정 (안전망 CancelledError) | ✅ |
| FR-04 | 브리프 반드시 반환 | ✅ |
| FR-05 | 스캔 묶음만 실패 | ✅ |
| FR-06 | 종목만 실패 | ✅ |
| FR-07 | 회차 전체 상한 | ✅ |
| FR-08 | 상한·유예는 설정값 | ✅ |
| FR-09 | 단계 소요 로그 | ⚠️ 코드·테스트 있음, 실회차 로그 미확인 |

### 3.2 Deliverables

| 산출물 | 위치 | 커밋 |
|---|---|---|
| `bounded()`·`StallBudget`·`fail_if_running` | `idt/src/application/market_analysis/bounded.py`, `round_repository.py`, `ports.py` | 768deac5 |
| 회차 안전망·단계 로그·단계 상한 | `round_runner.py`, `candidates.py`, `macro_brief.py` | bae01cb5 |
| 감시 태스크·루프 멈춤 감지 | `scheduler.py`, `src/infrastructure/runtime/loop_lag_monitor.py`, `main.py` lifespan | 9b8e9969 |
| 설정·조립 | `config.py` (`ma_*_s`, `loop_lag_*`), `market_analysis_di.py` | 74f25cde |

### 3.3 회차 `error` 새 사유

`ROUND_CANCELLED(<단계>)` · `ROUND_INNER_CANCELLED(<단계>)` · `ROUND_TIMEOUT(<단계>)` · 종목 `STOCK_TIMEOUT`·`STOCK_CANCELLED` · 스캔 묶음 `STAGE_TIMEOUT`

---

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 |
|---|---|
| G-1 | 단계 로그에 상한 판정(`cap`) 단계 없음 |
| G-2 | 이미 40줄 넘던 `_run`(151→173)·`scan_candidates`(62→68)·`build_runtime`(174→182)이 더 길어짐 — `_run` 을 단계별 함수로 나눌 때 G-1 과 함께 |
| G-3 | 응답 없는 MCP 재현은 scratchpad 스크립트로만 (코어 미변경) |
| G-4 | 실회차 단계 로그·루프 멈춤 로그 확인 — 서버 출력을 파일로 남기는 날 |
| 원인 | 451 의 KIS `scan_signals` 무응답·474 의 취소가 어디서 새어 나왔는지는 미확정 — 다음 발생 시 단계 로그·루프 스택·`ROUND_INNER_CANCELLED(<단계>)` 로 좁힌다 |
| 배포 | 운영 반영 시 `.env` 에 별도 값이 필요 없음(기본값). 필요하면 `MA_ROUND_MAX_S` 등으로 조정 |

---

## 5. Quality Metrics

| 지표 | 값 |
|---|---|
| Match Rate | 98.75% |
| 새 테스트 | 26 |
| 회귀 | 2,624 passed / 24 failed(상시) |
| 실회차 | 536 done 4분 18초 |

---

## 6. Lessons Learned

### 6.1 Keep

- **가설을 먼저 재현으로 확인했다.** Plan 은 "MCP 호출의 취소가 안 끝난다"고 봤지만, 응답 없는 SSE 서버를 띄워 실제 호출 코어를 부르자 상한에 정확히 돌아왔다. 그 덕에 채팅·승인 경로까지 쓰는 공용 코어를 건드리지 않았다.
- 취소를 삼키는 작업·새어 나온 취소를 테스트로 만들어, 수정 전에는 무한 대기(테스트 시간 제한으로 실패)·수정 후에는 상한 안 반환을 확인했다.

### 6.2 Problem

- `except Exception` 이 `CancelledError` 를 잡지 못한다는 점(Python 3.8+ `BaseException`)이 회차 안전망의 빈틈이었다. 같은 패턴(`except Exception` 로 "running 으로 남지 않게")이 다른 백그라운드 작업에도 있을 수 있다.
- 서버 로그가 파일로 남지 않아 사고 원인을 확정하지 못했다.

### 6.3 Try

- 백그라운드 태스크를 띄우는 곳은 끝 확인 콜백을 기본으로 붙인다.
- 실측하는 날은 서버 출력을 파일로 남긴다(`Tee-Object`).

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | 완료 보고서 | 배상규 |
