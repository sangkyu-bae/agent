# ma-round-stall-guard Planning Document

> **Summary**: 시장 분석 회차가 외부 호출의 취소가 끝나지 않아 무한히 멈추는 문제를 고친다. 취소가 멈추는 지점을 재현 테스트로 찾아 고치고, 취소 뒤에도 정해진 유예 시간만 기다리는 공통 헬퍼와 회차 단계별 상한을 둔다. 상한에 걸린 단계는 건너뛸 수 있으면 건너뛰고 회차를 계속한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **출처**: dart-latest-financials 실측(2026-12-03) 중 회차 451·474 가 멈춤 — `docs/04-report/dart-latest-financials.report.md` §8.2

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 2026-12-03 수동 회차 두 개가 끝나지 않았다. 451 은 KIS `scan_signals` 가 응답하지 않아 1시간 넘게 대기했다 — 호출에 300초 전체 상한(`MCPCallClient`, #143)이 있는데도 풀리지 않았다. 474 는 시장 브리프가 90초 상한으로 취소된 뒤(에이전트 실행은 FAILED 기록) 회차가 다음 단계로 넘어가지 않았다. 둘 다 백엔드 재시작으로만 풀렸고 그동안 다른 회차를 돌릴 수 없었다. |
| **Solution** | ① 상한이 발동한 뒤 취소가 끝나지 않는 지점을 재현 테스트로 찾아 고친다. ② 취소 뒤 정해진 유예 시간만 기다리고 결과를 버리는 공통 헬퍼를 MCP 호출·브리프에 적용한다. ③ 회차 단계별 상한과 회차 전체 상한을 두고, 걸린 단계는 건너뛰거나(브리프·스캔 묶음·종목) 회차를 실패로 닫는다. |
| **Function/UX Effect** | 외부 서버가 응답하지 않아도 회차는 상한 안에 끝난다. 멈춘 단계와 이유가 회차 기록·로그에 남고, 백엔드 재시작 없이 다음 회차를 돌릴 수 있다. |
| **Core Value** | 자동·수동 회차가 사람 개입 없이 끝나는 것을 코드가 보장한다. 이후 실측(dart-latest-financials SC-3·4 등)이 외부 서버 상태에 막히지 않는다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 외부 호출의 취소가 끝나지 않으면 회차가 무한히 멈추고, 재시작 전까지 다음 회차도 막힌다 |
| **WHO** | 시장 분석 운영자(P2) — 수동·자동 회차를 돌리고 결과를 보는 사람 |
| **RISK** | 유예 뒤 버린 작업이 뒤에서 계속 돌며 연결·DB 세션을 잡고 있을 수 있다. 상한이 너무 짧으면 정상 회차의 느린 단계(스캔 95초, 브리프 장중 90초 초과 사례)까지 잘린다 |
| **SUCCESS** | 응답 없는 MCP 서버·취소를 무시하는 작업 재현 테스트에서 회차가 상한+유예 안에 끝남, 실회차 1회 정상 완료(단계 시간 기록), 기존 회차 시간 회귀 없음 |
| **SCOPE** | 원인 재현·수정(MCP 호출 코어, 브리프 취소 경로) → 유예 헬퍼 → 회차 단계·전체 상한과 건너뛰기 → 기록·로그 → 실회차 확인 |

---

## 1. Overview

### 1.1 Purpose

시장 분석 회차가 외부 서버 상태와 관계없이 정해진 시간 안에 끝나게 한다.

### 1.2 Background

**사례 1 — 회차 451 (2026-12-03 12:23 KST, 수동 장중)**

- 브리프(12:24) 뒤 후보 신호 스캔 단계. KIS `scan_signals` 첫 묶음은 24.5초에 응답, 두 번째 묶음(12:25:02)은 KIS 서버 로그에 응답이 없다. 직전에 `kis.rate_throttled`(초당 4.75→2.4회) 경고.
- idt 의 MCP 호출은 `MCPCallClient` 에서 `asyncio.timeout(total=300초)` 로 감싸져 있다(`src/infrastructure/mcp/call_client.py:155`, #143). 그런데 1시간 넘게 회차가 진행되지 않았다.
- KIS 컨테이너를 재시작해도 회차는 그대로였고, 백엔드 재시작 후 `abandoned` 로 회수됐다.
- 추정: 300초 상한은 발동했지만, 취소를 받은 SSE 세션 정리(`MCPClientFactory.create_session` 의 `__aexit__`, anyio 태스크 그룹)가 끝나지 않아 `asyncio.timeout` 블록을 빠져나오지 못했다.

**사례 2 — 회차 474 (같은 날 16:38 KST, 수동 장마감)**

- 지수 조회·Perplexity 검색은 정상. 브리프 에이전트 실행이 16:39:15 시작, 16:39:52 `CancelledError` 로 FAILED 기록(`run_agent_use_case.py:554` 에서 `fail_run` 후 재전파).
- 브리프는 `asyncio.wait_for(self._build(...), timeout=90)` 로 감싸져 있고 시간 초과·예외 시 빈 브리프로 회차를 계속하게 설계됐다(`macro_brief.py:120`). 그런데 그 뒤 5분 넘게 KIS·DART 호출이 하나도 없었다.
- 추정: `_build` 안쪽(에이전트 스트림 정리·추적·다른 await)이 취소 뒤에도 끝나지 않아 `wait_for` 가 반환하지 않았다.

> **Design 정정(2026-12-04)**: 재현 실험에서 `MCPCallClient` 는 응답 없는 서버에도 상한에 정확히 돌아왔다(시장 분석 실제 상한은 60초). 유력 원인은 회차 안전망 `_run_guarded` 가 `except Exception` 만 잡아 `CancelledError` 가 빠져나가 회차가 `running` 으로 남는 것 — Design §1.1·§1.2.

**공통점**: 상한은 있지만 "상한 발동 → 취소 → 취소 완료 대기"의 마지막 단계에 상한이 없다. Python 의 `asyncio.timeout`·`wait_for` 는 취소된 작업이 끝날 때까지 기다린다.

**기존 장치**: 스케줄러 `recover()` 가 마지막 활동이 오래된 running 회차를 abandoned 로 회수한다(`scheduler.py:9`) — 백엔드 재시작이나 다음 tick 에서만 동작하고, 멈춘 태스크 자체는 끝내지 못한다.

### 1.3 Related Documents

- `docs/04-report/dart-latest-financials.report.md` §8.2 (사례 기록)
- 이전 사이클: MCP 호출 멈춤 수정 #143 (total 을 호출 전체에 적용), 메모 `mcp-call-timeout-fix-progress`
- `docs/archive/2026-12/` macro-brief-high-scope 이월 "장중 90초 초과"

---

## 2. Scope

### 2.1 In Scope

- [ ] 재현 테스트: (a) 응답하지 않는 MCP 서버(SSE 연결은 열고 결과를 안 보냄), (b) 취소를 받고도 정리가 끝나지 않는 세션·에이전트 스트림
- [ ] 원인 수정: 재현으로 찾은 지점(MCP 세션 정리, 브리프 `_build` 취소 경로)
- [ ] 유예 헬퍼(domain 규칙은 없음 → application 공용 유틸): 상한 → 취소 → 유예 시간만 대기 → 버리고 타임아웃 결과 반환. 버린 작업은 로그로 남긴다
- [ ] 적용: `MCPCallClient.call` 경로(시장 분석이 쓰는 경로), 브리프 `wait_for`
- [ ] 회차 단계별 상한과 회차 전체 상한(설정값), 걸린 단계 처리:
  - 브리프 → 빈 브리프로 계속(지금 의도 유지)
  - 신호 스캔 묶음 → 그 묶음만 실패로 두고 계속
  - 종목 분석 → 그 종목만 실패(round item failed)로 두고 계속
  - 회차 전체 상한 초과 → 회차를 실패로 닫고 사유 기록
- [ ] 회차 기록에 단계별 소요·상한 발동 여부 남기기(기존 컬럼·로그 우선, 새 컬럼은 Design 에서 판단)
- [ ] 실회차 1회로 확인(장중이면 좋음)

### 2.2 Out of Scope

- KIS MCP 서버 쪽 속도 제한·`scan_signals` 처리 변경(이번엔 idt 만, 사용자 결정) — 무응답 원인은 로그를 남겨 다음 사이클에서 본다
- 브리프 자체 속도 개선(장중 90초 초과)
- 회차 동시 실행 정책 변경
- Tavily 뉴스 검색 타임아웃(기존 이월 후보 — Design 에서 같은 헬퍼로 덮을 수 있으면 포함 여부 판단)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 응답 없는 MCP 서버 재현 테스트: 호출이 `total` + 유예 안에 `TOOL_TIMEOUT` 결과로 돌아온다 | High | Pending |
| FR-02 | 취소를 무시하는 작업 재현 테스트: 유예 헬퍼가 유예 시간 뒤 반환하고, 버린 작업을 로그에 남긴다 | High | Pending |
| FR-03 | 원인 지점 수정: MCP 세션 정리가 취소 뒤 끝나지 않는 경로를 고친다(재현으로 확인된 경우) | High | Pending |
| FR-04 | 브리프: 90초 상한 발동 시 유예 뒤 반드시 빈 브리프로 반환하고 회차가 다음 단계로 간다 | High | Pending |
| FR-05 | 신호 스캔: 묶음 하나가 상한에 걸리면 그 묶음만 실패로 두고 나머지로 계속 | High | Pending |
| FR-06 | 종목 분석: 종목 하나가 상한에 걸리면 그 종목만 failed, 회차는 계속 | Medium | Pending |
| FR-07 | 회차 전체 상한: 넘으면 회차를 failed 로 닫고 사유(어느 단계에서)를 남긴다 | High | Pending |
| FR-08 | 상한·유예 값은 설정(config)으로 둔다. 기본값은 실측 기준(스캔 묶음 최대 32초, 회차 정상 5~8분)에 여유를 둔다 | Medium | Pending |
| FR-09 | 단계별 소요와 상한 발동이 로그(request_id·round_id·단계·초)에 남는다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 회귀 | 정상 회차 소요 시간 변화 없음(±10%) | 실회차 1회 vs 회차 450(5분) |
| 자원 | 버린 작업이 남겨도 다음 회차가 시작 가능 | 재현 테스트 + 실회차 연속 2회 |
| 범위 | 시장 분석 경로 밖 MCP 호출(에이전트 채팅 도구)의 동작 불변 — 헬퍼 적용은 공용 코어지만 기본값은 지금과 같게 | 기존 MCP 테스트 회귀 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~09 구현, TDD
- [ ] 재현 테스트가 수정 전 실패·수정 후 통과(무한 대기는 테스트 자체 시간 제한으로 실패 확인)
- [ ] 실회차 1회 정상 완료, 단계 시간 로그 확인
- [ ] PR 머지, 백엔드 재시작

### 4.2 Quality Criteria

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | 응답 없는 MCP 서버: 호출이 total + 유예(기본 합 ≤ 330초 — Design 확정) 안에 반환 | 재현 테스트(짧은 값으로) |
| SC-2 | 취소 무시 작업: 유예 헬퍼가 유예 시간 + 0.5초 안에 반환 | 단위 테스트 |
| SC-3 | 브리프 상한 발동 뒤 회차가 다음 단계(후보 수집)로 진행 | 재현 테스트(가짜 브리프가 취소 무시) |
| SC-4 | 스캔 묶음·종목 하나가 멈춰도 회차는 끝나고 나머지 결과가 저장됨 | 재현 테스트 |
| SC-5 | 회차 전체 상한 초과 시 failed + 사유 | 재현 테스트 |
| SC-6 | 실회차 정상 완료, 소요 회귀 ±10% 이내 | 실회차 |
| SC-7 | 기존 테스트 회귀 없음(master 상시 실패 제외) | pytest |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 원인 지점을 재현하지 못함(실제 KIS SSE 와 다른 동작) | Medium | Medium | 유예 헬퍼·단계 상한이 원인과 무관하게 무한 대기를 막는다. 재현 실패 시 사실대로 기록하고 실측 로그 보강 |
| 버린 작업이 SSE 연결·DB 세션을 계속 잡음 | Medium | Medium | 버린 작업 수·이름을 로그로 남기고, 서버당 동시 세션 상한(3)과의 관계를 Design 에서 확인 |
| 상한이 짧아 정상 단계가 잘림 | Medium | Low | 실측 기반 기본값 + 설정값, 실회차로 회귀 확인 |
| 공용 MCP 코어 변경이 채팅 에이전트 도구 호출에 영향 | High | Low | 기본 동작 불변(유예만 추가), 기존 MCP 테스트 전체 회귀 |
| 스케줄러 `recover()` 와 회차 전체 상한이 겹쳐 두 번 닫힘 | Low | Medium | 상태 전이를 running 일 때만(기존 `abandon_rounds` 방식) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `src/infrastructure/mcp/call_client.py` `MCPCallClient.call` | 공용 코어 | 상한 뒤 취소 대기에 유예 상한 |
| `src/application/market_analysis/macro_brief.py` | 코드 | `wait_for` → 유예 헬퍼 |
| `src/application/market_analysis/round_runner.py` | 코드 | 단계 상한·전체 상한·건너뛰기 |
| `src/application/market_analysis/candidates.py` | 코드 | 스캔 묶음 상한 |
| 설정(`MarketAnalysisSetting` 또는 config) | 설정 | 상한·유예 값 |
| 유예 헬퍼(신규) | 코드 | application 공용 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `MCPCallClient` | 호출 | 시장 분석 `PlatformMarketTools`, 승인 집행기(`approval/mcp_executor.py`), 에이전트 도구 | 기본값 불변 — Needs verification |
| 브리프 | 호출 | `round_runner._build_brief` | 반환 보장만 추가 |
| 회차 상태 | UPDATE | `abandon_rounds`, `_fail` | 상태 전이 경쟁 확인 |

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

idt Thin DDD. 유예 헬퍼는 외부 의존 없는 순수 asyncio 유틸이라 application 공용(또는 `src/common`) — Design 에서 위치 결정. 상한 값은 config, 규칙(어느 단계를 건너뛰나)은 round_runner 흐름.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 범위 | 원인+안전장치 / 안전장치만 / 원인만 | **원인+안전장치** | 원인을 못 찾아도 무한 대기를 막고, 찾으면 근본 수정 (사용자 선택) |
| 멈춘 단계 처리 | 건너뛰기 / 회차 실패 | **건너뛸 수 있으면 건너뛰기** | 스캔 묶음 하나로 회차 전체를 잃지 않음 (사용자 선택) |
| KIS 서버 | idt 만 / KIS 도 | **idt 만** | 범위를 한 저장소로 (사용자 선택) |

---

## 8. Convention Prerequisites

- [x] `idt/CLAUDE.md` (함수 40줄·중첩 2단계·config 하드코딩 금지·TDD·스택 트레이스 있는 에러 처리)
- [x] `idt/docs/rules/logging.md` (request_id 전파)
- [x] `idt/docs/rules/tool-and-mcp.md` (MCP 호출 코어 변경 시)
- 무한 대기 재현 테스트는 pytest 쪽 시간 제한(`asyncio.timeout` in test)으로 실패를 확인한다 — pytest-timeout 미설치 여부 Design 에서 확인

---

## 9. Next Steps

1. [ ] `/pdca design ma-round-stall-guard` — 재현 실험(응답 없는 SSE 서버로 `MCPCallClient` 실제 동작 확인)부터
2. [ ] worktree `wt/ma-round-stall-guard`
3. [ ] 구현 → 실회차 1회(가능하면 장중) → dart-latest-financials SC-3·4 도 그 회차로 확인

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | Initial draft (Checkpoint 1·2 답변 반영) | 배상규 |
| 0.2 | 2026-12-04 | Design 재현 결과로 원인 가설 정정 메모 | 배상규 |
