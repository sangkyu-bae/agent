# ma-entry-gate-diagnostics Design Document

> **Summary**: 매수 기록 gate 에 가격 조건 진단(`levels`)을 shadow 로 남기고, 미진입 사유 집계·what-if 를 API(`GET /decisions/gate-stats`)와 관심종목 탭 카드로 보여준다. 진입 판정은 바꾸지 않는다
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [ma-entry-gate-diagnostics.plan.md](../../01-plan/features/ma-entry-gate-diagnostics.plan.md)
> **선택 설계안**: C — 실용 균형 (도메인 순수 함수 1파일 + 기존 조회·라우터·관심종목 탭 확장)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·목표가 규칙이 진입을 막는지 판단할 데이터가 없다. 2026-12-01 로컬 57건에서는 점수 미달이 주 원인이고 손익비만 남은 차단은 0건, 가격 둘 다 비움이 21건 |
| **WHO** | 시장 분석 운영자(P2) — 기준값·규칙 조정을 결정하는 사람 |
| **RISK** | 진단 계산이 진입 판정을 바꾸는 것, 기존 gate 키·화면 회귀, 표본이 약세장에 치우친 상태로 결론을 내리는 것 |
| **SUCCESS** | 진입 결정 불변(기존 테스트·판정 동일), 새 매수 기록에 진단 필드, 집계 API·화면이 로컬 57건 수치(점수 미달 49·손익비 단독 0 등)를 재현, what-if 계산이 저장된 rr·stop_pct 로 맞음 |
| **SCOPE** | 백엔드: 진단 계산(도메인) + gate 기록 + 집계 쿼리·API. 프론트: 집계 카드 1개. 규칙·기준값·지침 변경 없음, 마이그레이션 없음 |

---

## 1. Overview

### 1.1 Design Goals

1. 매수 기록마다 "가격 조건이 어떤 상태였는가"를 재현 가능한 값으로 남긴다.
2. 운영자가 기간·체제별로 무엇이 진입을 막는지, 기준값을 바꾸면 무엇이 달라지는지 본다.
3. 진입 판정·기존 gate 키·기존 화면은 그대로다.

### 1.2 Design Principles

- 진단은 저장된 값과 판단 시점 입력으로만 계산한다(추가 외부 호출 없음).
- 진단 실패는 기록을 막지 않는다 — `levels: null` + 경고 로그.
- what-if 는 "가격 조건만 바꾼 근사"다. 판정 재실행이 아님을 응답·화면에 밝힌다.
- 규칙(역산·돌파·what-if·사유 정규화)은 도메인, 조회·라우팅은 위임만.

### 1.3 사전 확인

| 항목 | 결과 | 근거 |
|---|---|---|
| 매수 gate 기록 위치 | `JudgementService._gate_and_enter` 두 곳 — 시세 없음(QUOTE_UNAVAILABLE)·정상 판정 | `judgement.py:327`, `:367` |
| 진단 재료 | `result.technical`(기술적 분석 섹션 본문 ≤ `FUNDAMENTAL_SECTION_MAX`), `result.facts.high_n`·`high_n_bars`·`near_high_pct` | `pipeline._technical`, `judgement_facts.py` |
| 신고가 근접 기준 | 이미 있는 `JudgementParams.near_high_pct`(기본 95) 재사용 | `judgement_facts.py:61` |
| 섹션의 지지·저항 형식 | `- 지지: 5,740원(…), 5,580원(…)` / `- **저항:** 2,200원(…)` 처럼 한 줄에 가격 나열 | 로컬 `ma_report_section` 357·350 |
| gate 기본 키 | `passed`·`reasons`·`price`·`rr`·`stop_pct` (`GateResult.to_dict`) | `account.py` |
| 관심종목 탭 | 이미 기간 선택(`today`·`7d`·`30d`)과 보류 사유 한글 라벨(`SKIP_REASON_LABELS`)이 있다 — 클라이언트 필터 | `WatchlistTab.tsx`, `types/marketAnalysis.ts:567` |
| 조회 서비스 | `MarketQueries` 가 `settings: SettingReader` 를 갖고 있다 → what-if 기본값 = 현재 `min_rr`·`max_stop_pct` | `queries.py:50` |

---

## 2. Architecture

### 2.0 Comparison (선택: C)

| | A 최소 | B 클린 | **C 실용** |
|---|:-:|:-:|:-:|
| 규칙 위치 | application | domain 2파일 | domain 1파일 |
| 새 파일 | 프론트 1 | 6 | 도메인 1 + 프론트 1 |
| DI·탭 구성 변경 | 없음 | 있음 | 없음 |

### 2.1 Component Diagram

```
매수 판단 (회차 ⑥)
  _judge ── result.technical, result.facts ──┐
  _gate_and_enter ── price, verdict, setting ─┤
                                              ▼
                     domain.entry_diagnostics.diagnose_levels(...)  ──► gate["levels"]

조회
  GET /api/v1/market-analysis/decisions/gate-stats?period&regime&include_provisional&min_rr&max_stop_pct
    → MarketQueries.entry_gate_stats
        → QueryStore.buy_gate_rows(since_utc)        (ma_decision kind='buy', 필요한 컬럼만)
        → domain.entry_diagnostics.summarize_gates(rows, ...)
  WatchlistTab ─ GateStatsCard (기간은 탭의 period 를 공유)
```

### 2.2 Data Flow — 진단

`_judge` 에서 `checked` 를 만든 뒤 `_gate_and_enter` 에 진단 입력(`LevelInputs`: technical 텍스트, facts, near_high 기준)을 넘긴다. `_gate_and_enter` 는 현재가를 얻은 뒤(없으면 None) `diagnose_levels` 를 호출해 두 gate dict 모두에 `"levels"` 로 넣는다. `EntryGatePolicy.check` 호출·인자·결과는 그대로다.

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/entry_diagnostics.py` (신규)

```python
PRICE_RULE_REASONS = frozenset({"RR_BELOW_MIN", "STOP_TOO_WIDE"})  # what-if 대상

@dataclass(frozen=True)
class Material:
    present: bool               # 섹션 본문이 있었는가
    supports: int | None        # 지지 줄의 가격 개수 (못 세면 None)
    resistances: int | None

def read_material(text: str | None) -> Material: ...
    # 줄에 '지지' 또는 '저항' 과 ':' 가 있으면 그 줄의 `\d[\d,]*원` 개수.
    # 그런 줄이 없으면 present=True, supports/resistances=None

def diagnose_levels(
    *, target: Decimal | None, stop: Decimal | None, price: Decimal | None,
    min_rr: Decimal, high_n: Decimal | None, near_high_pct: Decimal | None,
    near_high_threshold: Decimal, material: Material,
) -> dict: ...                  # §3.2

@dataclass(frozen=True)
class GateRow:
    created_at: datetime
    regime: str | None
    provisional: bool
    decision: str
    skip_reason: str | None
    gate: dict | None

def normalize_reason(code: str) -> str      # "RR_BELOW_MIN(0.6<2.00)" → "RR_BELOW_MIN"

def summarize_gates(
    rows: Sequence[GateRow], *, min_rr: Decimal, max_stop_pct: Decimal,
    whatif_min_rr: Decimal, whatif_max_stop_pct: Decimal,
) -> dict: ...                  # §4.2
```

### 3.2 `gate.levels` (buy 행)

```json
{
  "missing": "none | both | target_only | stop_only",
  "material": {"present": true, "supports": 2, "resistances": 2},
  "required_target": "6900",          // price 6020 + min_rr 2 × (6020 − stop 5580). stop 없거나 stop ≥ price 면 null
  "required_target_pct": "14.62",     // (required − price) / price × 100
  "target_gap_pct": "-11.63",         // (target 6200 − required) / price × 100. target 없으면 null
  "high_n": "6450", "high_n_bars": 250,
  "breakout_needed": true,            // required_target > high_n. high_n 없으면 null
  "near_high": false,                 // near_high_pct ≥ 기준. 없으면 null
  "min_rr": "2.00"                    // 역산에 쓴 하한 (나중에 기준이 바뀌어도 해석 가능)
}
```

- 숫자는 기존 gate 와 같이 문자열(Decimal, `_q2` 소수 2자리, 가격은 원 단위 정수 반올림).
- 시세 없음 경로: `price=None` → 역산·돌파는 null, `missing`·`material` 만.
- 진단 예외: `levels: null`, `logger.warning("market_analysis level diagnosis failed", exception=e, symbol, request_id)`.

### 3.3 저장소 읽기 — `QueryStore.buy_gate_rows`

```python
async def buy_gate_rows(self, *, since: datetime, request_id: str) -> list[GateRow]
# SELECT created_at, regime, provisional, decision, skip_reason, gate
#   FROM ma_decision WHERE kind='buy' AND created_at >= :since ORDER BY created_at
```

인덱스: 기존 `created_at` 정렬 쿼리와 같은 범위. 기간 최대 30일 → 수백 행 규모.

---

## 4. API Specification

### 4.1 Endpoint

| Method | Path | 권한 | 설명 |
|---|---|---|---|
| GET | `/api/v1/market-analysis/decisions/gate-stats` | `require_view` | 매수 미진입 사유 집계·what-if |

`/decisions` 와 같은 라우터. 경로 충돌 없음(`/decisions` 뒤에 path param 라우트 없음 — Do 에서 확인).

Query: `period`: `today`·`7d`·`30d` (기본 `7d`, `today` 는 서울 오늘 00:00 부터) · `regime`: 선택 · `include_provisional`: bool(기본 true) · `min_rr`·`max_stop_pct`: what-if 후보(선택, 없으면 현재 설정값, 범위 0 초과·100 이하 아니면 422).

### 4.2 Response

```json
{
  "period": "7d", "since": "2026-11-24T15:00:00+00:00",
  "total": 57, "entered": 1,
  "with_gate": 53, "with_levels": 0,
  "by_regime": {"strong_bear": 45, "neutral": 12},
  "no_gate": {"JUDGE_FAILED": 0, "PARSE_FAILED": 0, "QUOTE_UNAVAILABLE": 0, "OTHER": 4},
  "reasons": [{"code": "DECISION_SKIP", "count": 50}, {"code": "SCORE_BELOW_MIN", "count": 49}],
  "score_passed": 4,
  "after_score": [{"codes": ["RR_BELOW_MIN", "STOP_TOO_WIDE"], "count": 2}, {"codes": [], "count": 1}],
  "missing": {"none": 30, "both": 21, "target_only": 1, "stop_only": 1},
  "missing_both_cause": {"material_absent": 0, "material_present": 0, "unknown": 21},
  "rr": {"n": 30, "p25": 0.15, "median": 0.64, "p75": 1.46, "at_or_above_min": 4},
  "thresholds": {"min_rr": 2.0, "max_stop_pct": 7.0},
  "whatif": {"min_rr": 1.5, "max_stop_pct": 10.0, "price_cleared": 3, "would_enter": 0, "approximate": true}
}
```

| 필드 | 계산 |
|---|---|
| `reasons` | gate 가 있는 행마다 `normalize_reason` 후 집합으로 1번씩 센다. 많은 순 |
| `score_passed` / `after_score` | `SCORE_BELOW_MIN` 이 없는 행의 나머지 사유(`DECISION_SKIP` 제외) 조합. 진입 행은 `[]` |
| `missing` | `levels.missing` 이 있으면 그 값, 없으면(과거 행) gate 의 `PRICE_LEVELS_MISSING` 여부 + 행의 target/stop — 저장소가 target/stop 도 읽는다 |
| `missing_both_cause` | `missing=both` 중 `levels.material.present` false/true, 진단 없으면 unknown |
| `rr` | gate `rr` 이 있는 행. 분위수는 정렬 후 인덱스 방식(스크립트와 같은 값) |
| `whatif.price_cleared` | 원래 사유에 RR_BELOW_MIN·STOP_TOO_WIDE 가 있었고, 저장된 `rr`·`stop_pct` 로 다시 비교하면 둘 다 사라지는 행 |
| `whatif.would_enter` | `price_cleared` 중 다른 사유(DECISION_SKIP 포함)가 하나도 없는 행 |

`missing` 을 과거 행에서도 세려면 저장소가 `target_price`·`stop_loss` 도 읽는다 → `GateRow` 에 `target`·`stop` 추가.

---

## 5. UI — 관심종목 탭 `GateStatsCard`

```
[관심종목]  기간: (오늘)(7일)(30일)                 ← 기존
┌ 미진입 사유 (7일 · 매수 판단 57 · 진입 1) ─────────────────┐
│ 체제: 강한 약세 45 · 중립 12   [체제 선택 ▾]                │
│ 사유            건수  ▇▇▇▇▇▇                                 │
│ 점수 미달        49   ▇▇▇▇▇▇▇▇▇▇                             │
│ 손익비 미달      26   ▇▇▇▇▇                                  │
│ …                                                            │
│ 점수 통과 4건 뒤 남은 사유: 손익비+손절폭 2 · 없음(진입) 1 …   │
│ 가격 비움: 둘 다 21 (재료 없음 0 · 재료 있음 0 · 진단 전 21)   │
│ 손익비 중앙값 0.64 (기준 2.0 이상 4건)                         │
│ what-if  손익비 [1.5]  손절폭 [10]%  → 가격 조건 해소 3 · 진입 0 │
│ ※ 가격 조건만 바꾼 근사치. 점수·섹터·추세 조건은 그대로        │
└──────────────────────────────────────────────────────────────┘
[기존 보류 목록 표]
```

- 기간은 탭의 `period` state 를 카드에 넘겨 같은 기간을 본다.
- 사유 라벨은 기존 `SKIP_REASON_LABELS`(없으면 코드 그대로), 체제 라벨은 `REGIME_LABELS`.
- what-if 입력은 디바운스 없이 "적용" 버튼으로 쿼리 키 갱신.
- 빈 상태: total 0 → "이 기간 매수 판단이 없습니다".
- 새 런타임 상수(`GATE_STATS_*`)는 `src/types/marketAnalysis.ts` 에 둔다(컴포넌트 파일 export 금지 규칙).

### 5.1 Frontend files

| 파일 | 변경 |
|---|---|
| `src/types/marketAnalysis.ts` | `GateStats`, `GateStatsParams`, `LevelsGateRecord`, `MarketDecision.gate.levels?` |
| `src/constants/api.ts` | `MARKET_ANALYSIS_GATE_STATS` |
| `src/services/marketAnalysisService.ts` | `getGateStats(params)` |
| `src/hooks/useMarketAnalysis.ts` | `useMarketGateStats(params)` (queryKey 에 params) |
| `src/pages/MarketAnalysisPage/GateStatsCard.tsx` (신규) | 카드 |
| `src/pages/MarketAnalysisPage/WatchlistTab.tsx` | 카드 배치, period 전달 |

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 진단 계산 예외 | `levels: null`, 경고 로그(스택 포함), 판정·기록 계속 |
| 과거 행(levels 없음) | 집계에서 `with_levels` 로 구분, `missing_both_cause.unknown` |
| gate 가 dict 아님·reasons 없음 | `no_gate` 로 분류(skip_reason 접두어로 JUDGE_FAILED·PARSE_FAILED·QUOTE_UNAVAILABLE·OTHER) |
| what-if 값 범위 밖 | 422 (FastAPI Query `gt=0, le=100`) |
| 프론트 조회 실패 | 기존 `ErrorBox`, 카드만 실패하고 아래 목록은 그대로 |

---

## 7. Security

- 기존 `require_view` 권한. 새 쓰기 없음.
- 응답은 집계 수치·사유 코드뿐 — 종목·근거 문장 없음.

---

## 8. Test Plan

### 8.1 Backend

`tests/domain/market_analysis/test_entry_diagnostics.py`
- D1 `read_material`: None → present False · 지지/저항 줄 가격 개수(굵은 글씨·괄호 날짜 포함 2개 샘플) · 줄 없음 → None
- D2 `diagnose_levels` missing 4종
- D3 역산: price 6020, stop 5580, min_rr 2 → required 6900, pct 14.62, target 6200 → gap −11.63
- D4 돌파: required > high_n → true, ≤ → false, high_n None → null · near_high 경계(=95 → true)
- D5 stop ≥ price·price None → 역산 null
- D6 `normalize_reason`
- D7 `summarize_gates` — 로컬 57건 형태 픽스처(사유 조합 그대로)로 reasons·score_passed·after_score·rr 분위수
- D8 what-if: rr 1.6·stop 8 행이 (1.5, 10)에서 cleared, DECISION_SKIP 이 남으면 would_enter 0, 사유가 가격뿐이면 1
- D9 과거 행: levels 없음 → missing 은 target/stop 으로, cause unknown · gate 없음 → no_gate 분류

`tests/application/market_analysis/test_judgement*.py` (추가)
- J1 정상 경로 gate 에 `levels` 가 있고 `passed`·`reasons` 는 진단 없을 때와 같다 (SC-1)
- J2 시세 없음 경로 gate 에 `levels` (역산 null)
- J3 진단 예외(재료 파서 몽키패치) → `levels: null`, 기록 저장됨, 경고 로그
- J4 기존 judgement 테스트 무수정 통과

`tests/application/market_analysis/test_queries*.py` (추가)
- Q1 `entry_gate_stats` period → since 계산(today = 서울 00:00 의 UTC), 체제·provisional 필터, what-if 기본값 = 설정값

`tests/api/test_market_analysis_api.py` (추가)
- A1 200 응답 모양, A2 범위 밖 what-if 422, A3 권한 없음 403 (기존 패턴)

`tests/infrastructure/market_analysis/` (추가)
- R1 `buy_gate_rows` since 필터·kind='buy'·정렬 (기존 저장소 테스트 방식)

### 8.2 Frontend (Vitest + MSW)

- F1 카드 렌더: 합계·사유 라벨·체제 건수
- F2 기간 버튼이 카드 쿼리 params 를 바꾼다
- F3 what-if 입력 → 적용 → 새 요청 params, 근사 안내 문구
- F4 빈 상태·에러 상태(아래 목록은 계속 보임)
- F5 기존 WatchlistTab 테스트 통과

### 8.3 실측

- SC-4: 로컬 DB 로 API 호출 → 2026-12-01 스크립트 수치와 대조 (기간 30d)
- SC-7: 장중 회차 1회 뒤 새 매수 기록 `gate.levels`

---

## 9. Clean Architecture

| Layer | 파일 | 내용 |
|---|---|---|
| domain | `entry_diagnostics.py` (신규) | 재료 판독·진단·사유 정규화·집계·what-if |
| application | `judgement.py` | 진단 입력 전달, gate 병합 |
| application | `queries.py`, `ports.py` | `entry_gate_stats`, `QueryStore.buy_gate_rows` |
| infrastructure | `query_repository.py` | 읽기 쿼리 |
| interfaces | `market_analysis_router.py` | GET 1개 (검증·위임만) |
| frontend | 위 §5.1 | |

---

## 10. Implementation Guide

### 10.1 Order

1. [ ] module-1 도메인 `entry_diagnostics.py` + D1~D9
2. [ ] module-2 `judgement.py` 진단 기록 + J1~J4
3. [ ] module-3 조회: 저장소·포트·`entry_gate_stats`·라우터 + R1·Q1·A1~A3, 로컬 DB 로 SC-4 대조
4. [ ] module-4 프론트: 타입·상수·서비스·훅·카드·탭 + F1~F5, tsc·eslint
5. [ ] 회귀: 시장 분석 묶음 + 프론트 MarketAnalysisPage

### 10.2 Session Guide

| Module | Scope Key | 예상 |
|---|---|---|
| 도메인 진단·집계 | `module-1` | ~220줄 + 테스트 ~250 |
| 매수 기록 연결 | `module-2` | ~40줄 수정 + 테스트 ~100 |
| 조회 API | `module-3` | ~80줄 + 테스트 ~120 |
| 화면 카드 | `module-4` | ~200줄 + 테스트 ~150 |

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3,module-4` + SC-4 대조 |
| 3 | SC-7 장중 실측 + `/pdca analyze` |

작업 위치: worktree `wt/ma-entry-gate-diagnostics`, 브랜치 `feat/ma-entry-gate-diagnostics`. 마이그레이션 없음.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — C안, gate.levels 모양, gate-stats API·응답, 관심종목 카드, 테스트 D1~F5 | 배상규 |
| 0.3 | 2026-12-01 | Check Act-1 반영 — `after_score` 는 DECISION_SKIP 을 다른 사유가 있을 때만 빼고 혼자 남으면 `["DECISION_SKIP"]` 로 센다, 체제 필터의 None = "unknown", 카드는 체제·what-if 컨트롤을 상태와 무관하게 표시·what-if 0<x≤100 클라이언트 검증·"진단 있는 기록 N/M" 표시, 진단 실패 로그에 symbol, 재료 판독도 진단 try 안 | 배상규 |
| 0.2 | 2026-12-01 | Do 반영 — (1) 기간은 관심종목 탭과 같게 `today`=서울 오늘 00:00, `7d`·`30d`=지금부터 7·30일(§4.1 의 "서울 00:00 부터"는 today 만) (2) 응답에 `filters` 추가, `by_regime` 은 체제 필터 전 기간 전체 기준(선택지용) (3) 신고가 근접 기준은 `judgement_params(setting).near_high_pct` (4) `gate.levels` 에 `high_n_bars` 포함 (5) 카드가 사유 라벨을 함께 보여 기존 관심종목 테스트 1건을 표 안으로 범위를 좁힘 (6) SC-4: 같은 시점 로컬 62건으로 원 스크립트와 전 항목 일치(점수 미달 52·점수 통과 6·손익비 단독 1·둘 다 비움 21) | 배상규 |
