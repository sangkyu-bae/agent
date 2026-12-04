# dart-latest-financials Completion Report

> **Summary**: 종목 분석의 DART 재무 근거에 최신 정기보고서를 추가하고, 증감 계산과 지침이 기간을 구분하게 했다. 구현·정적 분석은 끝났고 장중 실측(module-6)은 PR 머지 후로 이월한다.
>
> **Project**: sangplusbot (idt + agent_mcp/mcp-dart-server)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: 구현 완료 · 근거 조회 실측 완료(2026-12-03) · Act-1(연결재무제표 없는 회사) · 실회차 536(2026-12-04)으로 SC-3·4 확인 — 완료
> **PR**: idt #180 · agent_mcp #7 · #198 머지, Act-1 PR (이 문서와 함께)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 시작·종료 | 2026-12-01 (plan → design → do module-1~5 → check, 같은 날) |
| 출처 | 사용자 질문: 재무 섹션마다 "2026년 분기보고서에서 이를 확인해야 합니다"가 붙는 이유 |
| 변경 범위 | idt 10파일(+1,396 / −42, 문서 포함), agent_mcp 7파일(+40 / −1) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| Match Rate (정적) | 98.8% — Structural 100 · Functional 97 · Contract 100 |
| 요구사항 | FR 11/11 구현 |
| 성공 기준 | 7/7 충족 (SC-3·SC-4 는 실회차 536 으로 확인) |
| 갭 | Critical 0 · Important 0 · Minor 3(문서 보정으로 종결) |
| 테스트 | idt 시장 분석 353 · domain 390 · DART MCP 74 통과 |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| **Problem** | 근거 조회가 `year=today.year-1, report="annual"` 로 고정돼 12월에도 11개월 지난 재무로 판단했고, 지침의 "연간 자료 기준임을 밝힌다"가 매번 보류 문장을 만들었다. 1~3월에는 아직 제출되지 않은 사업보고서를 불러 재무가 비었다. |
| **Solution** | 날짜 규칙(`filing_period.py`)으로 최신 정기보고서를 골라 별도 근거로 조회하고, 비면 바로 앞 보고서로 한 번 내려간다. 분기·반기 손익은 연초 누적 대 전년 같은 기간 누적으로 계산하고, 블록 제목과 지침에 기간을 명시한다. |
| **Function/UX Effect** | 12월 회차부터 재무 섹션이 2026 1~9월 누적 실적을 받는다(테스트로 보장, 실측 대기). 보류 문장의 원인 문장을 지웠고 다른 보고서 확인 문장을 금지했다. F1·F3 는 최신 기간으로 판정하고 note 에 기간을 남긴다. |
| **Core Value** | 재무 판단 시점을 시세와 맞추고, 보고서 선택·비교 기준을 코드가 정해 LLM 이 기간을 추측하지 않는다. 후보 6(업종별 F 기준)의 입력이 정리됐다. |

## 1.4 Success Criteria Final Status

| ID | 기준 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 경계 날짜 기대값 | ✅ | `test_filing_period.py` 경계 10건 + 연간 4건 |
| SC-2 | 12월 회차 3분기보고서 반영 100% | ✅ | 실측(2026-12-03, 실제 DART MCP + idt 근거 조회 코드, 20종목): Act-1 전 19/20 → **Act-1 후 20/20** (§8) |
| SC-3 | 보류 문장 0건 | ✅ | 실회차 536(2026-12-04 장중) 3종목 재무 섹션에 "분기보고서에서 확인" 류 0건 (§8.4) | 원인 문장 제거·금지 문장 추가(`test_financial_section_uses_latest_filing_and_states_periods`) |
| SC-4 | F1·F3 note 기간 표기 100% | ✅ | 회차 536 매수 판단 3건 모두 "2026 1~9월 누적" 표기, ROE 는 연간 근거로만(§8.4) |
| SC-5 | 종목당 DART 재무 호출 ≤ 4, prefetch +1초 이내 | ✅ | 19종목 2회·1종목 4회(연결재무제표 없음), 연간·최신 동시 조회 평균 0.19초·최대 0.59초 |
| SC-6 | 기간별 증감 기준·직접 계산 일치 | ✅ | 수기 대조: 삼성전자 매출 누적 500,626,123백만 − 239,768,567백만 = 260,857,556백만, 108.80% (블록 값 일치). KB금융 금융업 계정도 같은 기준 |
| SC-7 | 회귀 없음 | ✅ | 환경 실패 1건(worktree `.env` 없음, master 통과) 제외 |

**Success Rate**: 7/7 충족

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|---|---|:-:|---|
| Plan | 최신 정기보고서 + 전년 사업보고서 둘 다 | ✅ | 연간 흐름 유지, 최신 근거 추가(호출 +1) |
| Plan | 분기 손익 = 누적 vs 전년 같은 기간 누적 | ✅ | MCP 누적 2필드 추가 필요 → agent_mcp #7 |
| Plan | 날짜 규칙 + 미제출 시 1단계 앞 | ✅ | 연간에도 적용해 1~3월 결함 수정(FR-11) |
| Plan | F1·F3 최신 기간, ROE 는 연간만 | ✅ | 매수 지침 반영 |
| Design | 설계안 C — domain 규칙 + `PrefetchCall.fallback_args` | ✅ | 재조회가 동시 실행 안에서 끝남 |
| Design | 결산월 판별은 `find_corp` 대신 재무상태 기준일 대조 | ✅ | prefetch 를 순차로 바꾸지 않음 |
| Check | Minor 3건은 코드 유지, 문서 보정 | ✅ | 재조회 로그 생략, 미제출 표시 범위, 호출 수 4 |

---

## 2. Related Documents

| 문서 | 위치 |
|---|---|
| Plan | `docs/01-plan/features/dart-latest-financials.plan.md` (v0.2) |
| Design | `docs/02-design/features/dart-latest-financials.design.md` (v0.2) |
| Analysis | `docs/03-analysis/dart-latest-financials.analysis.md` (v0.2) |
| 비교 문서 | `docs/research/prism-insight-comparison.md` §4 후보 6 (선행 작업) |

---

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|---|---|:-:|
| FR-01 | MCP 누적 금액 2필드(하위 호환) | ✅ |
| FR-02 | 날짜 규칙 | ✅ |
| FR-03 | 빈 결과 1단계 내려가기 | ✅ |
| FR-04 | 최신 = 연간이면 추가 호출 없음 | ✅ |
| FR-05 | 기간별 증감·블록 제목 | ✅ |
| FR-06 | 연간 블록 유지 + 제목 표기 | ✅ |
| FR-07 | 재무 섹션 두 근거·기간 표기 | ✅ |
| FR-08 | F1·F3 최신 기간, ROE 연간 | ✅ |
| FR-09 | 최신 실패가 회차를 막지 않음 | ✅ |
| FR-10 | 12월 결산 아닌 종목 제외(기준일 대조) | ✅ |
| FR-11 | 연간도 1단계 내려가기 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 기준 | 상태 |
|---|---|:-:|
| 호출 수 | 종목당 ≤ 4 (평시 2~3) | ⏳ 실측 |
| 지연 | prefetch +1초 이내 | ⏳ 실측 (구조상 재조회는 해당 근거 coroutine 안에서만 순차) |
| 근거 길이 | 클리핑 한도 안 | ⏳ 실측 |
| 하위 호환 | MCP 필드 추가만 | ✅ (기본 null, 서버 페이로드 테스트) |

### 3.3 Deliverables

| 산출물 | 위치 | 커밋 |
|---|---|---|
| MCP 누적 필드 | `agent_mcp/mcp-dart-server/src/mcp_dart_server/{domain/models.py, infrastructure/dart_gateway.py, schemas/__init__.py, application/views.py, server.py}` | 0a43b7e |
| 보고서 선택 규칙 | `idt/src/domain/market_analysis/filing_period.py` | ea98032 |
| 근거 조회·증감·표시 | `idt/src/application/market_analysis/evidence.py`, `idt/src/domain/market_analysis/report.py` | 9e536e9 |
| 지침 | `idt/src/application/market_analysis/default_prompts.py` (재무 1,237자 · 매수 2,903자) | 5273132 |
| PDCA 문서 | plan · design · analysis · report | ea98032 · 6cc11ed · 이 커밋 |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 내용 | 선행 |
|---|---|---|
| 회차 멈춤 결함 2건 | §8.2 — ma-round-stall-guard(#224)로 수정·실회차 536 확인 | 완료 |
| 배포 | 운영은 DART MCP 먼저, 이후 백엔드, 이후 지침 초기화 | 위와 같음 |

### 4.2 Cancelled/On Hold Items

| 항목 | 이유 |
|---|---|
| 12월 결산이 아닌 법인의 최신 보고서 | 범위 밖 — 기준일 대조로 제외만 함 |
| 최근 4분기 합(TTM) | 사용자 결정으로 제외 |
| 업종별 F 기준(후보 6) | 별도 사이클 — 이번 작업이 입력을 정리 |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 지표 | 값 |
|---|---|
| Match Rate (정적) | 98.8% |
| 새 테스트 | filing_period 19 · evidence 12 · prompts 2 · MCP 3 |
| 함수 길이 | 새 함수 모두 40줄 이하. `plan_prefetch` 67줄은 기존(master 72줄)이며 5줄 줄었다 |

### 5.2 Resolved Issues

| 문제 | 해결 |
|---|---|
| 1~3월 전년 사업보고서 미제출로 재무가 빔(기존 결함) | 연간 근거 fallback(전전년 사업보고서) |
| 분기보고서를 받으면 3개월 vs 전년 같은 분기로 계산되는 구조 | 누적 vs 전년 누적, 재무상태는 전년 말 |
| G-1~G-3 (Check) | 문서를 실제 동작에 맞춤 |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- Design 전에 OpenDART 를 실호출해 필드 뜻(3개월·누적·전년 말)을 확인했다. 계획 단계 가정("1분기 누적이 빌 수 있음")이 틀렸음을 미리 알았고, 기존 코드의 분기 증감 해석 오류도 함께 찾았다.
- 날짜 규칙을 domain 순수 함수로 두어 경계 날짜를 표 그대로 테스트했다. 이 과정에서 1~3월 결함이 드러났다.
- MCP 변경을 필드 추가로만 제한해 배포 순서가 어긋나도 동작하게 했다.

### 6.2 What Needs Improvement (Problem)

- gap-detector 에이전트가 훅 메시지에 끌려 30턴을 쓰고 분석 문서를 남기지 못했다. 분석은 직접 수행했다.
- plan NFR(호출 ≤3)과 design 경계 표(연간·최신 모두 fallback)가 서로 어긋난 채 넘어갔다 — Check 에서야 잡았다.

### 6.3 What to Try Next (Try)

- 서브에이전트 분석은 범위를 좁히고 "먼저 파일을 쓰고 보강" 순서로 지시한다.
- NFR 수치는 design 경계 표를 쓴 뒤 다시 계산해 plan 에 반영한다.

---

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 실측이 장중에만 가능한 기능은 report 를 "구현 완료 · 런타임 이월"로 먼저 쓰고, 실측 후 §1.4 만 갱신하는 흐름이 맞다(이번 방식).

### 7.2 Tools/Environment

- 새 worktree 는 `uv sync --extra dev` 후에야 pytest 가 있고, `.env` 가 없어 OpenAI 키 의존 테스트 1건이 실패한다. 회귀 비교는 master 체크아웃과 대조한다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 구현·정적 분석 완료, 런타임 이월 | 배상규 |
| 0.3 | 2026-12-04 | 실회차 536 으로 SC-3·4 충족(7/7), archive | 배상규 |
| 0.2 | 2026-12-03 | 근거 조회 실측(SC-2·5·6), Act-1 연결재무제표 없는 회사 OFS 재조회, 회차 멈춤 결함 2건 기록 | 배상규 |

---

## 8. 실측 기록 (2026-12-03)

### 8.1 근거 조회 실측 (회차 없이, LLM 없음)

지침 초기화(재무 1,237자 · 매수 3,081자 — 매수는 이후 기능들로 2,903→3,081) 뒤, 회차가 두 번 멈춰(§8.2) 근거 조회만 따로 실측했다. idt `plan_prefetch`·`run_prefetch`·`render_evidence` 를 그대로 쓰고 도구 자리에 실제 DART MCP(8011, SSE)를 연결했다. 대상 20종목(대형주·금융·지주·바이오 섞음), 기준일 2026-12-03.

| 항목 | Act-1 전 | Act-1 후 |
|---|---|---|
| 최신 근거 = 2026 3분기보고서 | 19/20 | **20/20** |
| 연간 근거 = 2025 사업보고서 | 19/20 | 20/20 |
| 종목당 DART 재무 호출 | 2회 19 · 4회 1 | 2회 19 · 4회 1 |
| 연간·최신 동시 조회 시간 | 평균 0.19초 · 최대 0.59초 | 평균 비슷 · 카카오뱅크 0.31초 |

### 8.2 회차가 멈춘 결함 2건 (이 기능과 별개, 이월)

| 회차 | 멈춘 곳 | 원인 |
|---|---|---|
| 451 (장중 12:23) | 후보 신호 스캔 | KIS MCP `scan_signals` 두 번째 묶음이 응답하지 않음(직전 `kis.rate_throttled`). `market_tools` 어댑터에 호출 시간 제한이 없어 1시간 넘게 대기. KIS 컨테이너 재시작으로도 풀리지 않아 백엔드 재시작 → abandoned |
| 474 (장마감 16:38) | 시장 브리프 직후 | 브리프 에이전트가 90초 시간 제한(`MACRO_TIMEOUT_S`)으로 취소(`CancelledError`, 16:39:52)된 뒤 회차가 다음 단계로 넘어가지 않음 — 취소가 끝나지 않아 `wait_for` 가 계속 기다리는 것으로 추정 |

### 8.3 Act-1 — 연결재무제표가 없는 회사

- 실측 카카오뱅크(323410): CFS 요청은 `items=[]`·`available_fs=["OFS"]`. 변경 전에는 연간 근거도 비어 재무가 없었다(기존 결함). 이번 변경은 이를 "미제출"로 보고 앞 보고서로 내려가 쓸모없는 호출 2회와 틀린 "보고서 미제출" 문구를 더했다.
- 수정(`evidence.py`): 비었는데 요청한 재무제표 구분이 없고 OFS 만 있으면 같은 보고서를 `fs="OFS"` 로 다시 부른다. 그래도 비면(미제출) 앞 보고서로 내려가되 OFS 를 유지한다. 한 줄 표시는 "데이터 없음 (연결재무제표 없음)"과 "보고서 미제출"을 구분한다.
- 테스트 3개 추가(TDD), 시장 분석·domain 1,024 통과. 실제 DART 재실측 20/20.

### 8.4 실회차 536 (2026-12-04 11:32 KST, 장중 수동)

ma-round-stall-guard 머지 뒤 회차가 4분 18초에 done 으로 끝났다. 3종목 모두 최신 근거 2026 3분기보고서(15항목)·연간 2025 사업보고서.

| 종목 | 재무 섹션 보류 문장 | F1 note | F3 note |
|---|---|---|---|
| 신성에스티 | 0 | 2026 1~9월 누적 영업이익 흑자 | 1~9월 누적 매출 전년 같은 기간 대비 +115.49%, 연간 ROE 데이터 없음 |
| 신성델타테크 | 0 | 2026 1~9월 누적 영업이익 337억원 흑자 | +23.16% |
| 비츠로테크 | 0 | 2026 1~9월 누적 영업이익 430.8억원 흑자 | +12.46% |
