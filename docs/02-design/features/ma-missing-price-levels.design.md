# ma-missing-price-levels Design Document

> **Summary**: 서버가 확정 일봉에서 저항·지지 후보(양쪽 3봉 기준)를 계산해 기록하고, live 에서는 매수 판단이 비운 목표가·손절가를 가장 가까운 후보로 채워 기존 가격 검사를 적용한다.
>
> **Project**: sangplusbot (idt · idt_front)
> **Author**: 배상규
> **Date**: 2026-12-23
> **Status**: Draft
> **Planning Doc**: [ma-missing-price-levels.plan.md](../../01-plan/features/ma-missing-price-levels.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 기술적 분석 섹션이 최근 고점·저점에서만 지지·저항을 골라, 현재가가 최근 고점에 있으면 목표가가 비고 손익비를 계산하지 못한다 |
| **WHO** | 시장 분석 기능을 운영하며 진입 기준을 조정하는 관리자 |
| **RISK** | 먼 고점이 목표가가 되면 손익비가 부풀어 진입이 늘어난다 — shadow 로 먼저 기록하고 사후 추적으로 확인한 뒤 전환한다 |
| **SUCCESS** | 12월 누락 12건을 저장된 일봉으로 다시 계산했을 때 목표가 누락 10건 모두에 후보가 나온다 · off 일 때 판단 결과가 지금과 같다 |
| **SCOPE** | 서버 후보 계산 → 매수 판단 기록·채움 → 설정(V123)·집계 표시. 신고가 목표가 규칙과 지침 문구 변경은 제외 |

---

## 1. Overview

### 1.1 Design Goals

- 후보 계산은 입력이 같으면 결과가 같은 순수 함수로 둔다.
- off 에서는 판단 입력·판정·기록이 지금과 같다. shadow 에서는 기록만 늘어난다.
- live 에서도 진입 여부는 기존 `EntryGatePolicy` 가 정한다. 서버는 비어 있는 값만 채운다.
- KIS 호출을 늘리지 않는다. 사전 수집한 250봉을 쓴다.

### 1.2 Design Principles

- 판단이 고른 값은 덮어쓰지 않는다.
- 후보 계산이 실패해도 판단 기록은 남는다.
- 다른 판단 장치와 같은 모양을 따른다 — `*_mode` 설정, `gate.<key>` 기록, 판단 장치 표 한 줄.

### 1.3 Design 단계 실측 (2026-12-23, 로컬 DB)

`ma_evidence` 에 저장된 판단 당시 일봉(`get_price_history`, 250봉)으로 12월 누락 12건을 다시 계산했다. 판정 기준은 §3.2 와 같다(양쪽 3봉, 1% 묶음).

| 판단 | 종목 | 점수 | 현재가 | 비운 쪽 | 가장 가까운 후보 | 채웠을 때 손익비 | 손절폭 | 가격 검사 결과 |
|---|---|---|---|---|---|---|---|---|
| 69 | 085620 | 5 | 23,400 | 목표가 | 31,000 (+32.5%) | 1.41 | 23.1% | 손절폭 초과 · 손익비 미달 |
| 70 | 053300 | 5 | 6,550 | 목표가 | 6,560 (+0.2%) | 0.02 | 8.4% | 손절폭 초과 · 손익비 미달 |
| 76 | 388050 | 5 | 8,770 | 목표가 | 9,340 (+6.5%) | 0.38 | 17.3% | 손절폭 초과 · 손익비 미달 |
| 78 | 053300 | 6 | 7,000 | 목표가 | 7,020 (+0.3%) | 0.02 | 14.3% | 손절폭 초과 · 손익비 미달 |
| 82 | 065350 | 6 | 42,500 | 목표가 | 43,900 (+3.3%) | 0.22 | 14.7% | 손절폭 초과 · 손익비 미달 |
| 84 | 050890 | 6 | 9,450 | 목표가 | 9,620 (+1.8%) | 0.74 | 2.4% | 손익비 미달 |
| 95 | 007700 | 7 | 16,300 | 목표가 | 17,340 (+6.4%) | 0.51 | 12.5% | 손절폭 초과 · 손익비 미달 |
| 96 | 025770 | 6 | 10,890 | 목표가 | 12,150 (+11.6%) | 0.79 | 14.6% | 손절폭 초과 · 손익비 미달 |
| 98 | 487570 | 7 | 55,100 | 목표가 | 55,300 (+0.4%) | 0.10 | 3.6% | 손익비 미달 |
| 103 | 093050 | 7 | 25,550 | 목표가 | 25,800 (+1.0%) | 0.23 | 4.3% | 손익비 미달 |
| 73 | 006340 | 4 | 11,020 | 손절가 | 10,690 (-3.0%) | 4.48 | 3.0% | 통과 (점수 미달로 보류) |
| 81 | 416180 | 6 | 25,400 | 손절가 | 25,100 (-1.2%) | 8.17 | 1.2% | 손절폭 너무 좁음 |

읽는 법:

- 목표가 누락 10건 모두 저항 후보가 나왔다. 손절가 누락 2건도 지지 후보가 나왔다 (Plan SC-1·SC-2 의 계산 부분은 이미 확인됨).
- 채워도 진입까지 가는 건은 **0건**이다. 이 기능은 진입을 늘리기보다 보류 사유를 `PRICE_LEVELS_MISSING` 에서 손익비 미달·손절폭 초과로 정확하게 바꾼다.
- 양쪽 5봉 기준으로 바꾸면 2건(96, 98)이 손익비 2 이상이 된다. 96번은 목표가가 +51.5%다. 먼 목표가 위험이 커서 3봉으로 정했다 (사용자 결정).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: shadow 기록만 | Option B: 계획서 그대로 | Option C: 서버 채움만 |
|----------|:-:|:-:|:-:|
| **Approach** | 후보 계산·기록·카드 표시 | C + live 에서 판단 입력 블록·지침 4번 수정 | 설정·기록·live 서버 채움. 판단 입력·지침 불변 |
| **New Files** | 2 | 4 | 4 |
| **Modified Files** | 약 5 | 약 15 | 약 12 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Medium | Medium (등록된 에이전트 지침을 따로 맞춰야 함) | High |
| **Effort** | Low | High | Medium |
| **Risk** | live 가 필요하면 재작업 | 입력이 바뀌어 점수·결정이 달라질 수 있음 | Low |

**Selected**: Option C — **Rationale**: 매수 판단 지침이 "가장 가까운 저항"이라 판단이 후보에서 골라도 서버가 채운 결과와 거의 같다. 서버 채움은 결과가 매번 같고, 이미 등록된 에이전트 지침(`ma_role_agent` 가 가리키는 에이전트)을 다시 맞출 필요가 없다. (사용자 결정 2026-12-23)

Plan 과 달라지는 점:

| Plan | Design | 이유 |
|---|---|---|
| FR-08 live 에서 판단 입력에 후보 블록 추가 · 지침 4번 수정 | 하지 않는다. 서버 채움만 | 위 Rationale |
| 기록 위치 `gate.levels.candidates` | `gate.level_candidates` | 판단 장치 표가 `gate.<key>` 를 읽는다. 다른 장치와 같은 자리에 둔다 |
| 누락 원인 "250봉에도 없음" 집계 | `no_resistance` · `no_support` 건수 | 같은 뜻, 필드 이름만 정함 |

### 2.1 Component Diagram

```
pipeline.py ── 일봉 payload ──▶ level_bars_from_payload ──▶ PipelineResult.level_bars
                                                              │
judgement.py (_gate_and_enter)                                ▼
   현재가 조회 ─▶ check_level_candidates(verdict, price, bars, mode)
                     │  domain.level_candidates.find_candidates / fill_levels
                     ├─ shadow: 기록만 (verdict 그대로)
                     └─ live  : 채운 verdict 반환
   EntryGatePolicy.check(verdict) ── 기존 검사 그대로
   gate["level_candidates"] = 기록
                     │
queries ─▶ summarize_gates(level_candidates 집계) · summarize_devices(장치 한 줄)
                     │
GateStatsCard · DeviceTable · DecisionEvidence · SettingsTab
```

### 2.2 Data Flow

1. 사전 수집 단계에서 일봉 payload 를 `(날짜, 고가, 저가)` 확정 봉 목록으로 바꿔 `PipelineResult.level_bars` 에 싣는다.
2. 매수 판단이 끝나고 현재가를 받은 뒤, 모드가 off 가 아니면 후보를 계산한다.
3. 판단이 비운 쪽이 있으면 가장 가까운 후보로 채운 값을 만든다.
4. shadow: 채운 값으로 게이트를 한 번 더 계산해 `would_pass` 만 기록한다. 실제 판정은 원래 verdict 로 한다.
5. live: 채운 verdict 로 실제 판정을 하고, 판단 기록·포지션의 목표가·손절가에도 채운 값을 쓴다.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `domain/level_candidates.py` | 표준 라이브러리 | 후보 계산·채움 규칙 |
| `application/level_candidates_check.py` | domain, `EntryGatePolicy` | 모드 적용·기록 조립 |
| `judgement.py` | check 모듈 | 호출·verdict 교체·기록 |
| `pipeline.py` | check 모듈의 payload 변환 | `level_bars` 싣기 |

---

## 3. Data Model

### 3.1 도메인 타입 (`idt/src/domain/market_analysis/level_candidates.py`)

```python
PIVOT_SPAN = 3          # 양쪽 비교 봉 수
MERGE_PCT = Decimal("1")  # 이 비율(%) 안의 후보는 하나로 본다
MAX_PER_SIDE = 3        # 방향별 후보 상한
MIN_BARS = PIVOT_SPAN + 2

class LevelCandidatesMode(StrEnum): OFF / SHADOW / LIVE

@dataclass(frozen=True)
class LevelBar:      day: str; high: Decimal; low: Decimal      # 확정 봉만
@dataclass(frozen=True)
class Candidate:     price: Decimal; day: str
@dataclass(frozen=True)
class LevelCandidates: resistances: tuple[Candidate, ...]; supports: tuple[Candidate, ...]
@dataclass(frozen=True)
class Filled:        target: Decimal | None; stop: Decimal | None   # 서버가 채운 쪽만 값이 있다
```

### 3.2 판정 규칙

`find_candidates(bars, price) -> LevelCandidates` — bars 는 오래된 순 확정 봉.

- **고점**: 봉 i 의 고가가 앞 3봉(있는 만큼, 1봉 이상)의 고가 이상이고, 뒤 3봉의 고가보다 높다. 뒤 3봉이 모두 있어야 한다. 그래서 가장 최근 확정 3봉은 고점이 될 수 없다.
- **저점**: 저가로 같은 규칙을 뒤집어 적용한다.
- **저항 후보**: 고점 중 현재가보다 높은 것. **지지 후보**: 저점 중 현재가보다 낮은 것.
- 현재가에서 가까운 순으로 정렬한다. 이미 고른 후보와 1% 안에 있으면 버린다. 방향별 3개까지.
- 봉이 5개 미만이거나 현재가가 없으면 후보는 비어 있다.

`fill_levels(target, stop, candidates) -> Filled`

- 목표가가 None 이고 저항 후보가 있으면 가장 가까운 저항 가격.
- 손절가가 None 이고 지지 후보가 있으면 가장 가까운 지지 가격 그대로. "바로 아래" 호가 계산은 하지 않는다. 너무 가까우면 기존 `STOP_TOO_TIGHT`(2% 미만)가 막는다.
- 판단이 준 값이 있는 쪽은 건드리지 않는다 (FR-10).

`no_candidate_reasons(target, stop, candidates) -> tuple[str, ...]`

- 목표가가 비었고 저항 후보가 없으면 `NO_RESISTANCE_ABOVE`, 손절가가 비었고 지지 후보가 없으면 `NO_SUPPORT_BELOW`.

### 3.3 기록 (`ma_decision.gate.level_candidates`)

```json
{
  "mode": "shadow",
  "resistances": [{"price": "17340", "date": "2026-06-16", "pct": "6.38"}],
  "supports":    [{"price": "15170", "date": "2026-06-08", "pct": "-6.93"}],
  "missing": "target_only",
  "fill": {"target": "17340", "stop": null},
  "no_candidate": [],
  "rr": "0.51",
  "stop_pct": "12.52",
  "reasons": ["STOP_TOO_WIDE", "RR_BELOW_MIN"],
  "price_ok": false,
  "would_pass": false,
  "applied": false
}
```

| 필드 | 뜻 |
|---|---|
| `missing` | 판단이 비운 쪽 (none·both·target_only·stop_only). live 에서 채워도 원래 값을 적는다 |
| `fill` | 서버가 채울(채운) 값. 채울 것이 없으면 null |
| `no_candidate` | 비었는데 후보도 없는 쪽의 코드 |
| `rr` · `stop_pct` · `reasons` | 채운 값으로 계산한 손익비·손절폭·가격 사유(괄호 앞 코드만). `fill` 이 null 이거나 채운 뒤에도 한쪽이 비면 null·빈 목록 |
| `price_ok` | 채운 값이 가격 검사(손익비·손절폭·위치)를 통과하는지. 계산할 수 없으면 null |
| `would_pass` | 채운 값으로 게이트 전체를 다시 계산한 통과 여부. 계산할 수 없으면 null |
| `applied` | live 에서 실제 판정에 썼으면 true. 채운 뒤에도 한쪽이 비면 판정에 쓸 수 없으므로 false 이고, 판단의 목표가·손절가도 바꾸지 않는다 |

- 기록 조건: 모드가 off 가 아닐 때 항상. 판단이 값을 다 채운 경우(`missing=none`)도 후보 목록은 남긴다 — 판단이 고른 값과 비교할 재료다.
- 일봉 변환: 미확정 봉과 고가·저가가 0 이하인 봉은 버린다.
- 사후 추적과의 관계: 사후 추적은 `ma_decision` 의 목표가·손절가 열을 읽는다. shadow 에서는 이 열이 비어 있어 "서버가 채웠을 목표가에 먼저 닿았는지"는 계산되지 않는다. live 전환 판단은 `price_ok` 건수와 보류 종목의 5·10·20거래일 수익률로 한다. `fill` 값을 사후 추적에 잇는 일은 후속 작업이다.
- 계산 실패: `{"mode": ..., "error": "판정 실패"}`. 정상 기록에는 `error` 키를 두지 않는다 (판단 장치 표 규칙).
- 현재가가 없으면(`QUOTE_UNAVAILABLE`) 기록하지 않는다.
- 기존 `gate.levels` 는 바꾸지 않는다. 판단의 원래 값 기준 진단으로 남는다.
- **`would_pass` 의 한계**: 매수 판단 지침은 가격을 못 정하면 skip 하라고 한다. 그래서 가격이 빈 판단은 대부분 `decision=skip` 이고, 서버가 채워도 `DECISION_SKIP` 사유가 남아 `would_pass` 는 false 다. 채운 가격 자체가 조건을 만족하는지는 `price_ok` 로 본다. live 에서도 같다 — 지침을 바꾸지 않는 C안에서 채움은 진입을 만들기보다 보류 사유를 정확히 한다.

### 3.4 Database Schema — `V123__ma_setting_level_candidates.sql`

```sql
-- ma-missing-price-levels §3.4 — 목표가·손절가 누락 시 서버 저항·지지 후보
ALTER TABLE ma_setting
    ADD COLUMN level_candidates_mode VARCHAR(8) NOT NULL DEFAULT 'shadow'
    COMMENT '가격 후보 모드 off|shadow|live';
```

`ma_decision` 은 바꾸지 않는다. live 에서 채운 값은 기존 `target_price` · `stop_loss` 열에 들어간다.

### 3.5 PipelineResult

`level_bars: tuple[LevelBar, ...] = ()` 를 추가한다. `daily_closes` 와 같은 자리에서 채운다.

---

## 4. API Specification

### 4.1 Endpoint List (새 엔드포인트 없음)

| Method | Path | 변경 |
|--------|------|------|
| GET·PUT | `/api/v1/market-analysis/settings` | `level_candidates_mode` 필드 추가 |
| GET | `/api/v1/market-analysis/decisions/gate-stats` | 응답에 `level_candidates` 추가 |
| GET | 판단 장치 표(shadow review) | 장치 한 줄 추가 |
| GET | `/decisions` | `gate.level_candidates` 가 그대로 내려간다 |

### 4.2 Detailed Specification

**설정**: `level_candidates_mode: "off" | "shadow" | "live"` (기본 `shadow`). 그 밖의 값은 422 (라우터 스키마 검증, 다른 모드 설정과 같음). 도메인 검증 문구 "off·shadow·live 중 하나여야 합니다"는 API 밖에서 설정을 만들 때 쓰인다.

**gate-stats 응답 추가 필드**

```json
"level_candidates": {
  "recorded": 18,
  "fillable": 4,
  "applied": 0,
  "price_ok": 0,
  "would_pass": 0,
  "no_resistance": 0,
  "no_support": 0,
  "errors": 0
}
```

| 필드 | 계산 |
|---|---|
| `recorded` | `gate.level_candidates` 가 있는 행 수 |
| `fillable` | `fill` 이 null 이 아닌 행 수 |
| `applied` | `applied=true` 행 수 |
| `price_ok` | `price_ok=true` 행 수 |
| `would_pass` | `would_pass=true` 행 수 |
| `no_resistance` · `no_support` | `no_candidate` 에 해당 코드가 있는 행 수 |
| `errors` | `error` 키가 있는 행 수 |

**판단 장치 표**: `Device("level_candidates", "buy", "level_candidates", DeviceKind.LEVELS, "level_candidates_mode")`

| 열 | 규칙 |
|---|---|
| hits (해당) | `fill` 이 null 이 아님 |
| extra (추가 차단) | None — 진입을 막는 장치가 아니다 |
| errors | `error` 키 존재 |
| detail | `price_ok`, `would_pass`, `no_resistance`, `no_support` 건수 |

---

## 5. UI/UX Design

### 5.1 Screen Layout

- **설정 탭**: 판단 장치 모드 묶음에 "가격 후보" 선택 1개.
- **관심종목 탭 · 미진입 사유 카드**: "가격 비움" 줄 아래에 한 줄.

```
가격 비움: 둘 다 0 · 목표가만 4 · 손절가만 0
서버 후보: 채울 수 있음 4 · 가격 조건 통과 0 · 위 저항 없음 0 · 아래 지지 없음 0
```

- **판단 장치 표**: "가격 후보" 한 줄.
- **판단 근거 펼침(DecisionEvidence)**: 기록이 있으면 한 묶음.

```
서버 가격 후보 (기록만) — 저항 17,340원(06-16, +6.4%) · 18,500원(05-26, +13.5%) / 지지 15,170원(06-08, -6.9%)
목표가를 17,340원으로 채우면 손익비 0.51 · 손절폭 12.5% → 손절폭 초과·손익비 미달
```

### 5.2 User Flow

설정에서 모드 확인 → 회차 실행 → 미진입 사유 카드에서 건수 확인 → 판단 근거에서 종목별 후보 확인 → 가격 조건 통과 건수와 보류 종목의 사후 수익률을 보고 live 전환 여부 결정.

### 5.3 Component List

| Component | Location | Responsibility |
|-----------|----------|----------------|
| `SettingsTab.tsx` | `pages/MarketAnalysisPage/` | 모드 선택 |
| `GateStatsCard.tsx` | 같음 | 서버 후보 한 줄 |
| `DeviceTable.tsx` | 같음 | 해당 칸에 "가격 조건 통과 n" 덧붙임 |
| `utils/marketAnalysis.ts` | `src/utils/` | 판단 근거 문장 조립 |
| `DecisionEvidence.tsx` | 같음 | 후보 묶음 |
| `types/marketAnalysis.ts` | `src/types/` | 타입·라벨 |

### 5.4 Page UI Checklist

#### 설정 탭

- [ ] Select: "가격 후보" 모드 (3 options: off · shadow · live), 기본 shadow
- [ ] 안내 문장: "판단이 목표가·손절가를 비우면 서버가 일봉 고점·저점에서 찾은 가장 가까운 가격으로 채운다. shadow 는 기록만 한다."
- [ ] 오류 표시: `errors.level_candidates_mode`

#### 관심종목 탭 — 미진입 사유 카드

- [ ] 한 줄: "서버 후보: 채울 수 있음 {fillable} · 가격 조건 통과 {price_ok} · 위 저항 없음 {no_resistance} · 아래 지지 없음 {no_support}"
- [ ] `recorded` 가 0 이면 이 줄을 숨긴다
- [ ] `applied` 가 1 이상이면 "실제 채움 {applied}" 을 덧붙인다

#### 판단 장치 표

- [ ] 행: "가격 후보" — 모드, 기록 수, 해당 수, 오류 수, 상세("가격 조건 통과 n")

#### 판단 근거 펼침

- [ ] 한 줄: "서버 가격 후보 ({모드 라벨}) — 저항 … / 지지 …". 항목마다 가격(원), 근거 봉 날짜, 현재가 대비 %. 없으면 "없음"
- [ ] 채움 문장: 채운 쪽·값·손익비·손절폭·사유 라벨. live 에서 적용됐으면 "…으로 채워 판정함". 손익비가 없을 때는 사유가 있으면 사유 라벨, 없으면 "다른 쪽 가격이 없어 손익비를 계산하지 못함"
- [ ] 후보 없음 문장: `NO_RESISTANCE_ABOVE` → "현재가 위 일봉 고점 없음", `NO_SUPPORT_BELOW` → "현재가 아래 일봉 저점 없음"
- [ ] 오류 기록이면 "후보 계산 실패"

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 일봉 payload 가 없거나 형식이 다름 | `level_bars=()` → 후보 없음. 비운 쪽이 있으면 `no_candidate` 에 코드 |
| 후보 계산 중 예외 | 경고 로그, `{"mode", "error": "판정 실패"}` 기록, verdict 는 그대로 |
| 현재가 없음 | 기록하지 않음 (기존 `QUOTE_UNAVAILABLE` 흐름 그대로) |
| 알 수 없는 모드 문자열 | off 로 취급 (다른 장치와 같음) |
| live 에서 후보 없음 (한쪽만 없는 경우 포함) | 어느 쪽도 채우지 않음. 게이트 사유에 `NO_RESISTANCE_ABOVE` / `NO_SUPPORT_BELOW` 를 덧붙인다 (`PRICE_LEVELS_MISSING` 과 함께 남는다) |
| 채운 값이 `stop < price < target` 을 어김 | 기존 `LEVELS_INVALID` 가 처리. 후보는 정의상 현재가 위·아래라 서버가 채운 쪽에서는 생기지 않는다. 판단이 준 쪽이 어긋난 경우 화면은 이 사유를 보인다 |

---

## 7. Security Considerations

- [x] 설정 변경은 기존 관리 권한 검사를 그대로 탄다.
- [x] 새 외부 호출·새 엔드포인트·새 입력 경로가 없다.
- [x] 모드 값은 서버에서 세 값으로 검증한다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | `domain/level_candidates.py` | pytest |
| 단위 | `level_candidates_check.py` | pytest |
| 통합 | `judgement.py` 매수 판단 (off·shadow·live) | pytest (`test_buy_judgement.py`) |
| 단위 | 집계·장치 표·설정 검증·저장소 | pytest |
| API | 설정·gate-stats | pytest (`test_market_analysis_api.py`) |
| 화면 | 설정·카드·판단 근거 | Vitest + MSW |
| 실측 | 12월 12건 재계산, 회차 1회 | 로컬 스크립트·화면 |

### 8.2 도메인 시나리오

| # | 상황 | 기대 |
|---|---|---|
| D1 | 앞뒤 3봉보다 높은 봉 1개, 현재가 그 아래 | 저항 후보 1개, 날짜 일치 |
| D2 | 가장 최근 3봉 안의 최고가 | 후보 아님 |
| D3 | 뒤 3봉 중 같은 고가가 있음 | 후보 아님 (뒤는 초과, 앞은 이상) |
| D4 | 1% 안에 붙은 고점 둘 | 가까운 쪽 하나만 |
| D5 | 고점 5개 | 가까운 순 3개 |
| D6 | 현재가가 모든 고점보다 높음 | 저항 없음 |
| D7 | 봉 4개 | 양쪽 다 없음 |
| D8 | `fill_levels` — 목표가만 비었음 | target 만 채움, stop 은 None |
| D9 | `fill_levels` — 둘 다 있음 | 둘 다 None (덮어쓰지 않음) |
| D10 | `no_candidate_reasons` — 목표가 비었고 저항 없음 | `NO_RESISTANCE_ABOVE` |
| D11 | 저점 규칙 대칭 | 지지 후보 |

### 8.3 판단 시나리오

| # | 모드 | 상황 | 기대 |
|---|---|---|---|
| J1 | off | 목표가 null | `gate` 에 `level_candidates` 없음, 사유 `PRICE_LEVELS_MISSING`, 저장 목표가 null |
| J2 | shadow | 목표가 null, 저항 후보 있음 | 결정·사유·저장 목표가는 J1 과 같음. 기록에 `fill.target`, `rr`, `would_pass`, `applied=false` |
| J3 | live | 목표가 null, 채우면 손익비 미달 | 사유 `RR_BELOW_MIN`, `PRICE_LEVELS_MISSING` 없음, 저장 목표가 = 후보, `applied=true` |
| J4 | live | 목표가 null, 채우면 전 조건 통과 | enter, 포지션 목표가 = 후보 |
| J5 | live | 판단이 목표가·손절가 모두 줌 | 값 그대로, `fill=null`, `applied=false` |
| J6 | live | 목표가 null, 저항 후보 없음 | 사유에 `PRICE_LEVELS_MISSING` 과 `NO_RESISTANCE_ABOVE` |
| J7 | shadow | 후보 계산 예외 주입 | 판단 기록 남음, `{"error": "판정 실패"}` |
| J8 | shadow | 현재가 조회 실패 | `level_candidates` 없음, `QUOTE_UNAVAILABLE` |
| J9 | off | 매수 판단 입력 문자열 | 변경 전과 같음 (모든 모드에서 같아야 한다 — 입력은 바꾸지 않는다) |

### 8.4 집계·API·화면 시나리오

| # | 대상 | 기대 |
|---|---|---|
| A1 | `summarize_gates` | `level_candidates` 8개 필드가 §4.2 계산과 일치 |
| A2 | `summarize_devices` | 장치 줄 hits·errors·detail |
| A3 | 설정 PUT 잘못된 모드 | 422 |
| A4 | 설정 저장·조회 왕복 | 값 유지, 열이 비면 기본 shadow |
| U1 | 설정 탭 | 선택 변경이 PUT 본문에 실림 |
| U2 | 미진입 사유 카드 | 줄 표시, `recorded=0` 이면 숨김 |
| U3 | 판단 근거 | 후보·채움 문장, 오류 기록 문장 |

### 8.5 실측 (module-4)

| # | 내용 | 기준 |
|---|---|---|
| E1 | 12월 12건을 구현된 도메인 함수로 재계산 | §1.3 표와 같은 후보 (SC-1·SC-2) |
| E2 | 로컬 V123 적용 후 회차 1회 | `gate.level_candidates` 가 남는다 (SC-7) |
| E3 | 설정 화면·카드·판단 근거 | 화면 확인 (SC-8) |

---

## 9. Clean Architecture

### 9.1 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `find_candidates` · `fill_levels` · `no_candidate_reasons` · 모드 | Domain | `idt/src/domain/market_analysis/level_candidates.py` |
| `level_candidates` 집계 | Domain | `entry_diagnostics.py` |
| 장치 정의 | Domain | `shadow_review.py` |
| `check_level_candidates` · `failed_check` · `level_bars_from_payload` | Application | `idt/src/application/market_analysis/level_candidates_check.py` |
| 호출·verdict 교체 | Application | `judgement.py` |
| 열·저장 | Infrastructure | `models.py` · `repositories.py` · V123 |
| 설정 스키마 | Presentation(API) | `market_analysis_router.py` |
| 화면 | Frontend | `idt_front/src/pages/MarketAnalysisPage/` |

### 9.2 Dependency Rules

- 도메인 모듈은 표준 라이브러리와 같은 도메인의 `account`(가격 검사)만 쓴다.
- 손익비·손절폭 계산은 새로 만들지 않는다. `EntryGatePolicy.check` 결과의 `rr` · `stop_pct` · `reasons` 를 읽는다.

---

## 10. Coding Convention Reference

| Item | Convention Applied |
|------|-------------------|
| 모드 | `LevelCandidatesMode(StrEnum)`, 설정 필드 `level_candidates_mode: str = "shadow"` |
| 상수 | 판정 기준 3개는 도메인 모듈 상수 (설정으로 빼지 않는다 — FR-04) |
| 기록 숫자 | 문자열 (`"17340"`, `"0.51"`) — 기존 `gate.levels` 와 같음 |
| 함수 길이 | 40줄 이하, if 2단계 이하 |
| 프론트 라벨 | `src/types/marketAnalysis.ts` (`SHADOW_DEVICE_LABELS`, `LEVEL_CANDIDATE_LABELS`) |
| 주석 | `Design Ref: ma-missing-price-levels §n` |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
├── db/migration/V123__ma_setting_level_candidates.sql          (new)
├── src/domain/market_analysis/
│   ├── level_candidates.py                                      (new)
│   ├── setting.py · setting_validation.py                       (mod)
│   ├── entry_diagnostics.py · shadow_review.py                  (mod)
├── src/application/market_analysis/
│   ├── level_candidates_check.py                                (new)
│   ├── pipeline.py · judgement.py                               (mod)
├── src/infrastructure/market_analysis/models.py · repositories.py (mod)
├── src/api/routes/market_analysis_router.py                     (mod)
└── tests/ … test_level_candidates.py · test_level_candidates_check.py (new) + 기존 7개 (mod)
idt_front/src/
├── types/marketAnalysis.ts                                      (mod)
├── pages/MarketAnalysisPage/SettingsTab.tsx · GateStatsCard.tsx
│   · DecisionEvidence.tsx                                       (mod)
├── pages/MarketAnalysisPage/levelCandidates.test.tsx            (new)
└── __tests__/mocks/marketAnalysisMocks.ts                       (mod)
```

### 11.2 Implementation Order

1. [ ] 도메인 테스트(D1~D11) → `level_candidates.py`
2. [ ] 설정 필드·검증·모델·저장소·라우터 스키마·V123 파일 (A3·A4)
3. [ ] `level_candidates_check.py` 테스트 → 구현
4. [ ] `pipeline.py` 에 `level_bars`, `judgement.py` 연결 (J1~J9)
5. [ ] `summarize_gates` · 장치 정의 (A1·A2)
6. [ ] 프론트 타입·라벨 → 설정·카드·판단 근거 (U1~U3)
7. [ ] 실측 E1~E3

`judgement.py` 연결 요령:

- `_gate_and_enter` 인자에 `level_bars` 를 추가하고, 현재가를 받은 뒤 `check_level_candidates(verdict, price, level_bars, setting, gate_fn)` 을 부른다. `gate_fn` 은 채운 verdict 로 `EntryGatePolicy.check` 를 부르는 함수다(shadow 의 `would_pass` 용).
- live 면 반환된 verdict 로 이후 흐름(판정·`draft.target_price/stop_loss`·포지션 생성)을 진행한다.
- `no_candidate` 코드는 live 일 때만 `extra_reasons` 에 넣는다.
- `self._levels(...)` 진단은 원래 verdict 로 먼저 계산한다.

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 도메인 후보 계산 | `module-1` | `level_candidates.py` + 테스트 | 15-20 |
| 설정·판단 연결 | `module-2` | V123 파일·설정 배선·check 모듈·pipeline·judgement + 테스트 | 35-45 |
| 집계·화면 | `module-3` | gate-stats·장치 표·프론트 3곳 + 테스트 | 30-40 |
| 실측 | `module-4` | 12건 재계산·로컬 V123 적용·회차 1회·화면 확인 | 15-25 |

#### Recommended Session Plan

| Session | Phase | Scope |
|---------|-------|-------|
| 1 | Plan + Design | 전체 (끝) |
| 2 | Do | `--scope module-1,module-2` |
| 3 | Do | `--scope module-3,module-4` |
| 4 | Check + Report | 전체 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-23 | 12건 실측과 사용자 결정(C안·양쪽 3봉)으로 초안 작성 | 배상규 |
| 0.2 | 2026-12-23 | module-2 구현 중 `price_ok` 추가 — 판단이 skip 이면 `would_pass` 가 늘 false 라 가격 검사 결과를 따로 남긴다 | 배상규 |
| 0.3 | 2026-12-23 | 분석 반영 — 한쪽만 채워지면 적용하지 않음, 0원 봉 제외, 화면 문구·경로·422 설명·파일 목록을 구현에 맞춤, 사후 추적 연결은 후속 작업으로 명시 | 배상규 |
