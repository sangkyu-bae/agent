# dart-latest-financials Design Document

> **Summary**: 정기보고서 선택 규칙을 idt domain 에 두고, 근거 미리 조회에 "비었을 때 다시 부를 인자"를 더해 최신 분기 재무를 동시 실행 안에서 가져온다. DART MCP 는 누적 금액 2필드만 추가한다. 증감 계산은 보고서 종류에 따라 누적 대 전년 동기 누적, 기말 대 전년 말로 나눈다.
>
> **Project**: sangplusbot (idt + agent_mcp/mcp-dart-server)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [dart-latest-financials.plan.md](../../01-plan/features/dart-latest-financials.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 재무 근거가 최대 1년 가까이 늦어 매번 판단을 보류하는 문장이 붙고, F1·F3 가 지난 실적으로 판정된다 |
| **WHO** | 시장 분석 운영자(P2) — 종목 분석 보고서와 매수 판단 기록을 보고 진입을 검토하는 사람 |
| **RISK** | 분기 손익을 연간 기준(ROE 5% 등)에 그대로 대면 판정이 틀어진다. 누적·3개월·전년 말 비교가 섞이면 증감 해석이 틀린다 |
| **SUCCESS** | 12월 회차에서 3분기보고서가 근거에 들어감 100%(정기보고서 제출 종목), "분기보고서에서 확인" 류 보류 문장 0건, F1·F3 note 에 기간 표기 100%, 종목당 DART 호출 +1(내려가기 시 +2) 이내 |
| **SCOPE** | DART MCP 누적 금액 필드 → 보고서 선택 규칙(domain) → 근거 prefetch·증감 계산 → 재무 섹션·매수 지침 → 장중 회차 실측 |

---

## 1. Overview

### 1.1 Design Goals

- 날짜 하나로 "연간 근거"와 "최신 근거"의 (연도, 보고서)와 내려갈 보고서를 정하는 순수 함수를 domain 에 둔다.
- 재조회를 동시 실행 안에서 처리해 회차 지연을 늘리지 않는다(재조회는 그 근거 하나만 순차).
- 증감 계산이 보고서 종류를 보고 비교 기준을 고르게 하고, 블록 제목에 기간을 적어 LLM 이 기간을 추측하지 않게 한다.
- DART MCP 변경은 필드 추가만(하위 호환).

### 1.2 Design Principles

- 규칙은 domain, 흐름은 application (idt Thin DDD)
- 증감은 코드가 계산한다(module-10 실측 결정 유지)
- 최신 근거 실패는 회차를 막지 않는다 — 값(ToolOutcome)으로 남기고 "데이터 없음"으로 렌더링

### 1.3 실호출 확인 (2026-12-01, OpenDART `fnlttSinglAcnt`, 삼성전자 CFS)

| 보고서 | 손익(IS) | 재무상태(BS) |
|---|---|---|
| 2026 3분기(11014) | `thstrm_amount` = 7~9월 3개월, `thstrm_add_amount` = 1~9월 누적, `frmtrm_amount` = 전년 7~9월, `frmtrm_add_amount` = 전년 1~9월 누적. `thstrm_dt` 는 "2026.01.01 ~ 2026.09.30" | `thstrm_amount` = 9월 말, `frmtrm_amount` = 전년 말(`frmtrm_dt` 2025.12.31). 누적 필드 없음 |
| 2026 반기(11012) | 같은 구조, 누적 = 1~6월 | 6월 말 vs 전년 말 |
| 2026 1분기(11013) | `thstrm_add_amount` = `thstrm_amount`, `frmtrm_add_amount` = `frmtrm_amount` (채워져 있음) | 3월 말 vs 전년 말 |
| 2025 사업보고서(11011) | 누적 필드 없음. 당기·전기·전전기 1년치 | 연말 3개 |

- 전년 동기 3개월 값은 별도 필드(`frmtrm_q_amount`)가 아니라 `frmtrm_amount` 에 들어 있다.
- 지금 코드가 분기보고서를 받으면 `current_amount`(3개월) 대 `previous_amount`(전년 같은 분기 3개월)로 계산한다 — 누적이 아니다. 이번 변경에서 누적으로 바꾼다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: MCP 가 최신 선택 | C: 절충 |
|----------|:-:|:-:|:-:|
| **Approach** | evidence.py 에 날짜 함수, pipeline 에서 prefetch 뒤 재조회 | `get_financials(report="latest")` 를 MCP 서버가 해석·재조회 | domain 규칙 + `PrefetchCall.fallback_args` 로 동시 실행 안 재조회 |
| **New Files** | 0 | 0 (MCP 쪽 규칙 추가) | 1 (`domain/market_analysis/filing_period.py`) |
| **Modified Files** | idt 3 · MCP 4 | idt 2 · MCP 6 | idt 4 · MCP 5 |
| **Complexity** | Low | Medium | Medium |
| **Maintainability** | Medium (규칙이 application 에 섞임) | Medium (규칙이 idt 밖) | High |
| **지연** | 재조회가 prefetch 전체 뒤 순차 | 동시 | 동시 |
| **Risk** | 지연 증가 | MCP 배포 결합, 다른 에이전트 동작 변경 | Low |

**Selected**: C — 규칙을 domain 에서 날짜 경계 테스트로 고정하고, 재조회가 동시 실행 안에서 끝나 지연이 늘지 않는다. MCP 는 필드 추가만이라 배포 순서가 어긋나도 동작한다. (Checkpoint 3, 사용자 선택)

### 2.1 Component Diagram

```
pipeline.analyze
  └─ plan_prefetch(today)
       └─ filing_targets(today) ── domain/filing_period.py
            → annual: FilingPeriod(2025, ANNUAL), fallback FilingPeriod(2024, ANNUAL)
            → latest: FilingPeriod(2026, Q3),     fallback FilingPeriod(2026, HALF)  (또는 None)
       → PrefetchCall(DART_FINANCIALS,        args=annual,  fallback_args=…)
       → PrefetchCall(DART_FINANCIALS_LATEST, args=latest,  fallback_args=…)   # latest == annual 이면 없음
  └─ run_prefetch  (asyncio.gather — 근거별 coroutine 안에서 비었으면 fallback_args 로 1회 재호출)
  └─ render_evidence(SECTION_EVIDENCE[SECTION_FINANCIAL])
       └─ _render_financial_changes(outcome) → financial_changes(payload)
            payload.report == "annual" → 당기 vs 전기 (지금 그대로)
            그 외 → IS: 누적 vs 전년 동기 누적, BS: 기말 vs 전년 말
```

### 2.2 Data Flow

```
trade_date(KST) → filing_targets → MCP get_financials(year, report)
  → [비었으면 fallback 1회] → ToolOutcome(payload: year·report·items[+누적 2필드])
  → 기간 검증(BS 기말 날짜가 기대값과 같은가, 아니면 결산월 불일치로 제외)
  → 계산 블록(기간 제목) + 원문 → 재무 섹션 에이전트 → F1·F3 (매수 지침)
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `evidence.plan_prefetch` | `filing_period.filing_targets` | 연간·최신 대상과 fallback |
| `evidence.run_prefetch` | `PrefetchCall.fallback_args` | 빈 결과 재조회 |
| `evidence.financial_changes` | `filing_period.FilingKind`, MCP 누적 필드 | 기준별 증감 |
| 재무 섹션 지침 | `[계산 …]` 블록 제목 | 기간 표기 |

---

## 3. Data Model

### 3.1 idt domain — `src/domain/market_analysis/filing_period.py` (신규)

```python
class FilingKind(StrEnum):
    ANNUAL = "annual"   # 사업보고서 11011
    Q1 = "q1"           # 1분기 11013
    HALF = "half"       # 반기 11012
    Q3 = "q3"           # 3분기 11014

@dataclass(frozen=True)
class FilingPeriod:
    year: int
    kind: FilingKind
    def previous(self) -> "FilingPeriod": ...      # Q3→HALF→Q1→전년 ANNUAL, ANNUAL→전년 ANNUAL
    def period_end(self) -> date: ...              # Q1 3/31, HALF 6/30, Q3 9/30, ANNUAL 12/31
    def label(self) -> str: ...                    # "2026 3분기 (1~9월 누적)", "2025 사업보고서 (연간)"
    def tool_args(self, symbol: str) -> dict: ...  # {"symbol", "year", "report"}

@dataclass(frozen=True)
class FilingTargets:
    annual: FilingPeriod
    annual_fallback: FilingPeriod
    latest: FilingPeriod | None            # annual 과 같으면 None
    latest_fallback: FilingPeriod | None   # 내려간 결과가 annual 과 같으면 None

def filing_targets(today: date) -> FilingTargets: ...
```

**기한 표 (12월 결산, 법정 제출 기한의 다음 날부터 사용)**

| today | 최신(latest) | 최신 fallback | 연간(annual) | 연간 fallback |
|---|---|---|---|---|
| 1/1 ~ 3/31 | 전년 Q3 | 전년 HALF | 전년 ANNUAL | 전전년 ANNUAL |
| 4/1 ~ 5/15 | 없음(= 전년 ANNUAL) | — | 전년 ANNUAL | 전전년 ANNUAL |
| 5/16 ~ 8/14 | 올해 Q1 | 없음(= 연간) | 전년 ANNUAL | 전전년 ANNUAL |
| 8/15 ~ 11/14 | 올해 HALF | 올해 Q1 | 전년 ANNUAL | 전전년 ANNUAL |
| 11/15 ~ 12/31 | 올해 Q3 | 올해 HALF | 전년 ANNUAL | 전전년 ANNUAL |

- 연간 근거에 fallback 을 두는 것은 **기존 결함 수정**이다. 지금은 1~3월에 아직 제출되지 않은 전년 사업보고서를 불러 빈 결과로 끝난다. 조기 제출 종목을 놓치지 않도록 전년 ANNUAL 을 먼저 부르고, 비면 전전년 ANNUAL 로 내려간다.
- 기한 날짜는 법정 기한이라 domain 상수로 둔다(설정값 아님).

### 3.2 idt — `PrefetchCall` 변경

```python
@dataclass(frozen=True)
class PrefetchCall:
    key: EvidenceKey
    source: ToolSource
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    fallback_args: dict[str, Any] | None = None   # 결과가 비었을 때 1회 재호출
```

- "비었다" = 오류 아님 + `payload["items"]` 가 빈 리스트. 오류(`is_error`)는 재호출하지 않는다.

### 3.3 idt — `EvidenceKey`

- `DART_FINANCIALS_LATEST = "dart_financials_latest"` 추가
- `SECTION_EVIDENCE[SECTION_FINANCIAL] = (DART_FINANCIALS_LATEST, DART_FINANCIALS, DART_DISCLOSURES)` — 최신을 먼저

### 3.4 agent_mcp — `FinancialItem` 필드 추가

| 필드 | OpenDART | 설명 |
|---|---|---|
| `current_cumulative_amount: int \| None` | `thstrm_add_amount` | 연초부터 당기 누적 (분기·반기 손익만) |
| `previous_cumulative_amount: int \| None` | `frmtrm_add_amount` | 전년 같은 기간 누적 |

- 변경 파일: `domain/models.py`, `infrastructure/dart_gateway.py`(`_financial_item`), `schemas/__init__.py`, `application/views.py`, `server.py`(도구 설명 한 줄).
- DB 변경 없음.

---

## 4. API Specification

HTTP API 변경 없음. MCP 도구 `get_financials` 응답 항목에 필드 2개 추가(하위 호환).

```json
{
  "symbol": "005930", "year": 2026, "report": "q3", "fs": "CFS",
  "items": [
    {"statement": "IS", "account": "매출액",
     "current_period": "2026.01.01 ~ 2026.09.30",
     "current_amount": 195253209000000,
     "current_cumulative_amount": 500626123000000,
     "previous_amount": 86061747000000,
     "previous_cumulative_amount": 239768567000000}
  ]
}
```

---

## 5. UI/UX Design

화면 변경 없음. 종목 분석 보고서의 재무 섹션 문장과 매수 판단 기록의 F1·F3 note 가 바뀐다.

### 5.1 근거 블록 형식 (재무 섹션 에이전트 입력)

```
[계산 dart_financials_latest · 2026 3분기] 손익은 1~9월 누적 vs 2025 1~9월 누적, 재무상태는 2026-09-30 vs 2025-12-31.
증감액·증감률은 아래 값을 그대로 쓰고 직접 계산하지 않는다. …
- IS 매출액: 2026 1~9월 누적 500,626,123 / 2025 1~9월 누적 239,768,567 / 증감 … / 증감률 …%
- BS 자산총계: 2026-09-30 791,841,881 / 2025-12-31 566,942,110 / …
[근거 dart_financials_latest · dart:get_financials]
{원문 JSON}

[계산 dart_financials · 2025 사업보고서] 당기(2025 연간) vs 전기(2024 연간). …
```

- 단위·숫자 표기는 기존 `_render_financial_changes` 형식을 따른다. 제목 문구만 기간을 넣어 바꾼다.

---

## 6. Error Handling

| 상황 | 처리 | 렌더링 |
|---|---|---|
| 최신 보고서 빈 결과 | fallback_args 로 1회 재호출 | fallback 결과 사용, 제목에 실제 보고서 표기(payload 의 year·report) |
| fallback 도 빈 결과 | 그대로 둠 | `[근거 {key}] 데이터 없음 (보고서 미제출)` — 최신·연간 근거 모두 (Check G-2 반영) |
| MCP 오류(`is_error`) | 재호출 안 함 | 기존처럼 `데이터 없음 (오류코드)` |
| 결산월 불일치(BS 기말이 `period_end` 와 다름) | 계산 블록 생략 | `[근거 dart_financials_latest] 결산월이 12월이 아니어서 제외` — 원문도 넣지 않음 |
| 분기·반기인데 IS 누적 값이 없음 | 그 항목만 계산 생략 | 1분기는 3개월 값을 누적으로 사용 |
| 누적 필드가 없는 구버전 MCP | IS 항목 계산 생략(BS 는 계산) | 원문은 그대로 |

---

## 7. Security Considerations

- DART API 키는 MCP 서버 설정 그대로. idt 쪽 새 비밀값 없음.
- 실호출 확인 스크립트는 키를 출력하지 않는다(scratch 위치, 커밋 안 함).

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| 단위 (agent_mcp) | `_financial_item` 누적 매핑, 뷰 직렬화, null 허용 | pytest | Do module-1 |
| 단위 (domain) | `filing_targets` 경계 날짜, `previous`, `period_end`, `label` | pytest | Do module-2 |
| 단위 (application) | `plan_prefetch` 인자·fallback, `run_prefetch` 재호출 조건 | pytest + fake tools | Do module-3 |
| 단위 (application) | `financial_changes` 보고서별 기준, 결산월 불일치, 렌더 제목 | pytest | Do module-4 |
| 지침 | 문구·길이 기대값 | `test_default_prompts.py` | Do module-5 |
| 실측 | 장중 회차 (SC-2~6) | 로컬 서버 + DB 조회 | Do module-6 |

### 8.2 domain 경계 테스트

| # | today | latest | latest_fallback | annual | annual_fallback |
|---|---|---|---|---|---|
| 1 | 2026-01-01 | 2025 Q3 | 2025 HALF | 2025 ANNUAL | 2024 ANNUAL |
| 2 | 2026-03-31 | 2025 Q3 | 2025 HALF | 2025 ANNUAL | 2024 ANNUAL |
| 3 | 2026-04-01 | None | None | 2025 ANNUAL | 2024 ANNUAL |
| 4 | 2026-05-15 | None | None | 2025 ANNUAL | 2024 ANNUAL |
| 5 | 2026-05-16 | 2026 Q1 | None | 2025 ANNUAL | 2024 ANNUAL |
| 6 | 2026-08-14 | 2026 Q1 | None | 2025 ANNUAL | 2024 ANNUAL |
| 7 | 2026-08-15 | 2026 HALF | 2026 Q1 | 2025 ANNUAL | 2024 ANNUAL |
| 8 | 2026-11-14 | 2026 HALF | 2026 Q1 | 2025 ANNUAL | 2024 ANNUAL |
| 9 | 2026-11-15 | 2026 Q3 | 2026 HALF | 2025 ANNUAL | 2024 ANNUAL |
| 10 | 2026-12-31 | 2026 Q3 | 2026 HALF | 2025 ANNUAL | 2024 ANNUAL |

- 1~3월(#1·#2): 최신 2025 Q3 와 연간 2025 ANNUAL 을 둘 다 부른다. 2025 ANNUAL 이 비면 2024 ANNUAL 로 내려간다.
- latest_fallback 이 annual 과 같아지는 경우(5/16~8/14 의 Q1 → 전년 ANNUAL)는 None.

### 8.3 application 테스트

| # | 대상 | 시나리오 | 기대 |
|---|---|---|---|
| 1 | plan_prefetch | today=2026-12-01 | DART_FINANCIALS args `{year:2025, report:"annual"}` fallback `{2024, annual}`, DART_FINANCIALS_LATEST args `{2026, "q3"}` fallback `{2026, "half"}` |
| 2 | plan_prefetch | today=2026-04-20 | DART_FINANCIALS_LATEST 호출 없음 |
| 3 | plan_prefetch | dart_server_id 없음 | DART 호출 없음 (기존) |
| 4 | run_prefetch | 첫 결과 items=[] | fallback_args 로 2번째 호출, 그 결과 저장 |
| 5 | run_prefetch | 첫 결과 is_error | 재호출 없음 |
| 6 | run_prefetch | fallback 없음 + items=[] | 재호출 없음 |
| 7 | financial_changes | report=annual | 지금과 같은 값 (회귀) |
| 8 | financial_changes | report=q3, IS | 누적 vs 전년 누적으로 증감·증감률 |
| 9 | financial_changes | report=q3, BS | 기말 vs 전년 말 |
| 10 | financial_changes | report=q1, 누적 None | 3개월 값을 누적으로 |
| 11 | financial_changes | report=half, IS 누적 None | 그 항목 생략 |
| 12 | render | 결산월 불일치(BS current_period 2026.06.30 인데 Q3) | "결산월이 12월이 아니어서 제외", 원문 없음 |
| 13 | render | 제목 | "2026 3분기", "1~9월 누적" 포함 |
| 14 | SECTION_EVIDENCE | 재무 섹션 | LATEST 가 FINANCIALS 보다 앞 |

### 8.4 실측 시나리오 (module-6, 평일 장중)

| # | 확인 | 방법 |
|---|---|---|
| 1 | SC-2 | 회차 종목별 `dart_financials_latest` 근거 report=q3 비율 |
| 2 | SC-3 | 재무 섹션·매수 판단 텍스트에서 "분기보고서에서 확인" 류 검색 |
| 3 | SC-4 | 매수 판단 F1·F3 note 기간 표기 |
| 4 | SC-5 | 회차 로그 DART 호출 수·prefetch 소요 |
| 5 | SC-6 | 2종목 증감 수기 대조 |

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `FilingKind`·`FilingPeriod`·`filing_targets` | Domain | `idt/src/domain/market_analysis/filing_period.py` |
| `EvidenceKey.DART_FINANCIALS_LATEST`·`SECTION_EVIDENCE` | Domain | `idt/src/domain/market_analysis/report.py` |
| `PrefetchCall.fallback_args`·`plan_prefetch`·`run_prefetch`·`financial_changes`·렌더 | Application | `idt/src/application/market_analysis/evidence.py` |
| 재무 섹션·매수 지침 | Application | `idt/src/application/market_analysis/default_prompts.py` |
| 누적 필드 매핑 | Infrastructure (MCP) | `agent_mcp/mcp-dart-server/src/mcp_dart_server/infrastructure/dart_gateway.py` 외 |

---

## 10. Coding Convention Reference

| Item | Convention Applied |
|------|-------------------|
| 함수 길이 | 40줄 이하 — `financial_changes` 는 행 계산을 `_change_row`·`_amount_pair(kind, item)` 로 분리 |
| 중첩 | 2단계 이하 |
| 상수 | 기한 날짜는 domain 모듈 상수 (`_AVAILABLE_FROM`) |
| 로깅 | 재호출 로그는 남기지 않는다 — `run_prefetch` 에 logger 가 주입돼 있지 않다. 실제로 받은 보고서는 블록 제목(payload year·report)과 MCP 서버 호출 로그로 확인한다 (Check G-1 반영). print 금지 |
| 지침 변경 | `test_default_prompts.py` 기대 길이 갱신, 로컬은 머지 후 '기본 지침으로 바꾸기' |

---

## 11. Implementation Guide

### 11.1 File Structure

```
agent_mcp/mcp-dart-server/
  src/mcp_dart_server/domain/models.py              (수정) 누적 2필드
  src/mcp_dart_server/infrastructure/dart_gateway.py (수정) 매핑
  src/mcp_dart_server/schemas/__init__.py            (수정)
  src/mcp_dart_server/application/views.py           (수정)
  src/mcp_dart_server/server.py                      (수정) 도구 설명
  tests/infrastructure/test_dart_gateway.py          (수정)

idt/
  src/domain/market_analysis/filing_period.py        (신규)
  src/domain/market_analysis/report.py               (수정)
  src/application/market_analysis/evidence.py        (수정)
  src/application/market_analysis/default_prompts.py (수정)
  tests/domain/market_analysis/test_filing_period.py (신규)
  tests/application/market_analysis/test_evidence.py (수정)
  tests/application/market_analysis/test_default_prompts.py (수정)
```

### 11.2 Implementation Order

1. [ ] agent_mcp 누적 필드 (테스트 → 구현), PR
2. [ ] domain `filing_period` (경계 테스트 10개 → 구현)
3. [ ] `PrefetchCall.fallback_args`·`plan_prefetch`·`run_prefetch` + EvidenceKey·SECTION_EVIDENCE
4. [ ] `financial_changes`·렌더 제목·결산월 불일치
5. [ ] 지침 (재무 섹션·매수 F1·F3) + 길이 테스트
6. [ ] MCP 재빌드(8011) → idt 서버 재시작 → 지침 초기화 → 장중 회차 실측

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| MCP 누적 필드 | `module-1` | agent_mcp 5파일 + 게이트웨이 테스트 | 10-15 |
| 보고서 선택 규칙 | `module-2` | domain `filing_period.py` + 경계 테스트 | 10-15 |
| 근거 미리 조회 | `module-3` | EvidenceKey·fallback_args·plan/run_prefetch | 15-20 |
| 증감 계산·렌더 | `module-4` | 보고서별 기준·제목·결산월 불일치 | 15-20 |
| 지침 | `module-5` | 재무 섹션·매수 F1·F3 문구 + 테스트 | 10 |
| 실측 | `module-6` | MCP 재빌드·지침 초기화·장중 회차·SC 집계 | 15-20 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 25-30 |
| Session 2 | Do | `--scope module-3,module-4` | 30-40 |
| Session 3 | Do | `--scope module-5` + PR | 15-20 |
| Session 4 | Do + Check | `--scope module-6` (평일 장중) + analyze | 30-40 |

- module-1(agent_mcp)과 module-2(idt domain)는 서로 의존이 없어 같은 세션에서 진행한다.
- module-4 는 module-1 의 필드 이름에 의존한다(테스트 픽스처는 dict 라 MCP 머지 전에도 진행 가능).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | Initial draft — 실호출 확인(§1.3), 설계안 C 선택 | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — §6 미제출 표시 범위, §10 로깅 | 배상규 |
