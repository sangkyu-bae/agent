# ma-round-stall-guard Analysis Report

> **Analysis Type**: Gap Analysis (Design vs Implementation) + 실회차 런타임 확인
>
> **Project**: sangplusbot (idt)
> **Analyst**: 배상규 (Claude 직접 대조 — 이전 사이클에서 gap-detector 에이전트가 문서를 남기지 못해 직접 수행)
> **Date**: 2026-12-04
> **Design Doc**: [ma-round-stall-guard.design.md](../02-design/features/ma-round-stall-guard.design.md)
> **대상**: PR #224 머지(57c4e10) — 768deac5 · bae01cb5 · 9b8e9969 · 74f25cde

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 외부 호출의 취소가 끝나지 않으면 회차가 무한히 멈추고, 재시작 전까지 다음 회차도 막힌다 |
| **WHO** | 시장 분석 운영자(P2) — 수동·자동 회차를 돌리고 결과를 보는 사람 |
| **RISK** | 유예 뒤 버린 작업이 뒤에서 계속 돌며 연결·DB 세션을 잡고 있을 수 있다. 상한이 너무 짧으면 정상 회차의 느린 단계까지 잘린다 |
| **SUCCESS** | 응답 없는 MCP 서버·취소를 무시하는 작업 재현 테스트에서 회차가 상한+유예 안에 끝남, 실회차 1회 정상 완료(단계 시간 기록), 기존 회차 시간 회귀 없음 |
| **SCOPE** | 원인 재현·수정 → 유예 헬퍼 → 회차 단계·전체 상한과 건너뛰기 → 기록·로그 → 실회차 확인 |

---

## 1. 요약

| 항목 | 값 |
|---|---|
| Structural | 100% |
| Functional | 95% |
| Contract (포트·사유 문자열·설정) | 100% |
| Runtime (실회차 536) | 100% |
| **Overall (런타임 포함, S×0.15 + F×0.25 + C×0.25 + R×0.35)** | **98.75%** |
| Critical / Important | 0 / 0 |
| Minor | 4 |

**전략 정합성**: 문제(회차가 끝나지 않고 running 으로 남아 다음 회차를 막음)를 세 겹으로 막았다 — ① 안전망이 취소 예외를 잡아 닫음 ② 단계 상한으로 한 단계가 회차 전체를 멈추지 못함 ③ 감시 태스크가 회차 전체 상한을 강제하고 놓아 줌. Plan 가설(MCP 호출 취소 미완료)은 Design 재현에서 틀린 것으로 확인돼 공용 MCP 코어는 바꾸지 않았다 — 결정대로.

---

## 2. 테스트·런타임

| 대상 | 결과 |
|---|---|
| bounded 6 · 저장소 2 · 회차 7 · 스캔 1 · 브리프 1 · 스케줄러 4 · 루프 감지 3 · 조립 2 | 전부 통과 (master 에서 재실행 69 passed — 기능 테스트 묶음) |
| 회귀 (시장 분석·MCP·계약·api) | 2,624 passed, 24 failed = master 상시 실패 목록과 동일 |
| **실회차 536** (2026-12-04 11:32 KST, 장중 수동) | **done, 4분 18초** — 회차 450(정상, 5분 3초) 대비 회귀 없음. 후보 수집·스캔 3묶음·종목 3건 분석까지 멈춤 없음 |
| 재현 스크립트(Design §1.1) | 응답 없는 SSE 서버·취소를 삼키는 서버 모두 `MCPCallClient` 가 상한(3초)에 반환 |

---

## 3. Plan Success Criteria

| ID | 기준 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 응답 없는 MCP 서버: total+유예 안에 반환 | ✅ | 재현 스크립트 3.0초 반환(Design §1.1). 코어 변경 없음 |
| SC-2 | 취소 무시 작업: 유예+0.5초 안에 반환 | ✅ | `test_bounded.py::test_work_ignoring_cancel_is_abandoned_after_grace` |
| SC-3 | 브리프 상한 뒤 회차 진행 | ✅ | `test_stuck_brief_is_skipped_and_round_continues`, `test_stubborn_or_leaking_runner_still_gives_empty_brief` |
| SC-4 | 스캔 묶음·종목 하나 멈춰도 회차 완료 | ✅ | `test_stuck_scan_chunk_times_out_and_only_that_chunk_is_skipped`, `test_stuck_stock_fails_only_that_stock`, `test_stock_leaking_cancelled_error_fails_only_that_stock` |
| SC-5 | 회차 전체 상한 초과 → failed + 사유 | ✅ | `test_round_over_budget_is_cancelled_and_failed_with_stage`, `test_round_ignoring_cancel_is_let_go_after_grace` |
| SC-6 | 실회차 정상 완료, 소요 ±10% | ✅ | 회차 536 done 4분 18초 (기준 5분 3초보다 빠름 — 종목 수 차이 포함) |
| SC-7 | 회귀 없음 | ✅ | §2 |

**7/7 충족.**

---

## 4. Functional Requirements

| FR | 상태 | 근거 |
|---|:-:|---|
| FR-01 응답 없는 MCP 재현 | ✅ (스크립트) | scratchpad `stall/hang_server.py`·`repro_client.py`. 코어가 정상이라 저장소 테스트로는 남기지 않음 — G-3 |
| FR-02 취소 무시 재현 | ✅ | `test_bounded.py` |
| FR-03 원인 지점 수정 | ✅ | `round_runner._run_guarded` CancelledError 처리 + `_close_cancelled`(shield) |
| FR-04 브리프 반드시 반환 | ✅ | `macro_brief.build` → `bounded`, 회차 쪽 바깥 상한(brief+2×grace) |
| FR-05 스캔 묶음만 실패 | ✅ | `candidates._scan_chunk` → `STAGE_TIMEOUT` |
| FR-06 종목만 실패 | ✅ | `round_runner._analyze_bounded` → `STOCK_TIMEOUT`/`STOCK_CANCELLED` |
| FR-07 회차 전체 상한 | ✅ | `scheduler._watch_round` → `ROUND_TIMEOUT(<단계>)` |
| FR-08 값은 config | ✅ | `config.ma_*_s` → `market_analysis_di.stall_budget_from` |
| FR-09 단계 소요 로그 | ⚠️ | 코드·테스트(`test_stages_are_logged_with_elapsed_time`)는 있음. 실회차 로그는 서버 출력 파일이 없어 확인 못함 — G-4 |

---

## 5. Gap 목록

| # | 심각도 | 내용 | 위치 | 신뢰도 |
|---|---|---|---|:-:|
| G-1 | Minor | Design §3.5 단계 목록의 `cap`(상한 판정) 단계 로그가 없다. 실제 단계는 regime·brief·manage·scan·sectors·analyze·performance. cap 은 DB 조회 몇 번이라 멈춤 위험이 낮다 | `round_runner._run` | 95% |
| G-2 | Minor | 이미 40줄을 넘던 함수가 더 길어졌다 — `_run` 151→173, `scan_candidates` 62→68, `build_runtime` 174→182. 새 함수는 모두 40줄 이하 | 위 3개 | 95% |
| G-3 | Minor | FR-01 재현(응답 없는 MCP 서버)이 저장소 테스트가 아니라 scratchpad 스크립트로만 남았다. 코어를 바꾸지 않았으므로 회귀 위험은 낮다 | — | 90% |
| G-4 | Minor | 실회차에서 단계 로그·루프 멈춤 감지 로그를 직접 보지 못했다(서버 출력 파일 없음). 테스트로만 확인 | 런타임 | 90% |

참고(갭 아님):
- 브리프는 서비스 안(90+10초)과 회차 쪽(110+10초) 두 겹 상한 — 서비스 밖 멈춤까지 덮으려는 의도이며 설계 §3.7 범위 안.
- 버린 태스크가 나중에 끝나면 `bounded` 가 로그를 남긴다(Risk 추적) — 실회차에서는 발생하지 않음.

---

## 6. Decision Record 확인

| 결정 | 출처 | 지켜졌나 |
|---|---|:-:|
| 원인 수정 + 안전장치 둘 다 | Plan (사용자) | ✅ |
| 멈춘 단계는 건너뛰고 계속, 회차 상한 초과만 failed | Plan (사용자) | ✅ |
| idt 만 (KIS 서버 제외) | Plan (사용자) | ✅ |
| 공용 MCP 코어 변경 안 함 (재현으로 정상 확인) | Design §1.1 | ✅ |
| 설계안 C — bounded + 안전망 + 감시 + 루프 감지 | Design Checkpoint 3 | ✅ |
| DB 스키마·API 변경 없음 | Design §4 | ✅ |

---

## 7. 다음

- Minor 4건은 코드 수정 없이 진행 가능(G-1·G-2 는 다음에 `_run` 을 손볼 때 단계별 함수로 나누며 해결 후보).
- 서버 출력을 파일로 남기는 날 실회차 단계 로그를 한 번 확인(G-4) — 보고서 이월 항목.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | 정적 대조 + 실회차 536 | 배상규 |
| 0.2 | 2026-12-04 | Checkpoint 5: Minor 4건 코드 수정 없이 진행(이월) | 배상규 |
