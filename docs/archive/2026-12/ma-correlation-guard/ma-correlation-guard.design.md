# ma-correlation-guard Design Document

> **Summary**: 매수 대상과 보유 종목의 60거래일 일간 수익률 상관으로 보유 집중을 재는 진입 게이트. 도메인 순수 계산 + 응용 회차 캐시, 기본 shadow
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **Planning Doc**: [ma-correlation-guard.plan.md](../../01-plan/features/ma-correlation-guard.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터 한도는 이름으로만 센다 — 섹터 없음·업종명 차이로 같은 테마 동시 보유를 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 로컬 보유 0건(실표본 없음), 우연 상관(시장 전체 동조 국면에 다수 종목 상관 상승), 일봉 조회 비용·실패, 상장 기간 짧은 종목, V114 배포 순서 |
| **SUCCESS** | 상관 계산·판정 표 테스트, shadow 무영향 + 기록, live 사유, 회차당 보유 일봉 1회 조회, 가상 보유 재현 |
| **SCOPE** | 보유 종목 대상 상관 게이트(매수). 회차 후보 묶음 화면(테마 맵 시각화)·매도 판단·뉴스 테마는 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 상관 계산·판정은 도메인 순수 함수(표준 라이브러리 `statistics.correlation`)로 재현 가능하게.
- 매수 대상 일봉은 사전 수집 결과를 다시 쓴다 — 추가 KIS 호출 0.
- 보유 종목 일봉은 회차 단위 캐시로 종목당 1회.
- off·shadow 에서 진입 판정·LLM 입력 불변. live 사유는 기존 `extra_reasons` 로 — `EntryGatePolicy` 인자 변경 없음.

### 1.2 Design Principles

- 재진입·재무·과거 거래와 같은 모양: 도메인 계산 + 응용 `*_check.py` 의 `.gate()`·`.reasons`.
- 판단을 막지 않는 실패: 조회 실패·데이터 부족 종목은 판정에서 빼고 기록만.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 분리 우선 | **C 실용 균형 (선택)** |
|---|---|---|---|
| 파일 | judgement.py 안에 계산·캐시 | 새 포트·어댑터·정책·서비스 | 도메인 1 + 응용 1 신규 |
| 40줄 규칙 | 부담 | 쉬움 | 쉬움 |
| 일봉 조회 | `positions._held_bars` 재사용 | 새 어댑터(얇은 껍데기) | 기존 `MarketTools.call` |
| 선례 | — | — | 재진입·재무·과거 거래와 같음 |

### 2.1 데이터 흐름

```
pipeline.run ── 사전 수집 DAILY(250봉) ──▶ PipelineResult.daily_closes (신규 필드)
                                                     │
BuyJudgement.__call__                                │
  ├ held = open_positions()                          │
  ├ (mode≠off) await self._held_bars.warm(round_id, held)   ← 회차 캐시, 없는 종목만 조회
  ├ LLM 판단 (입력 불변)                                │
  └ _gate_and_enter (entry_lock 안)                    │
       held = open_positions()  (최신)                  ▼
       corr = await check_correlation(result.daily_closes, held, cache, setting)
         └ 캐시에 없는 보유(회차 중 새 진입)만 이때 조회
       gate: **corr.gate()   extra_reasons=(*reentry, *fund, *corr.reasons)
```

### 2.2 Dependencies

| 모듈 | 의존 |
|---|---|
| `domain/market_analysis/correlation.py` | 표준 라이브러리만 (`statistics`, `math`) |
| `application/market_analysis/correlation_check.py` | 도메인 `correlation`, `ports.MarketTools`, `facts.judgement_params` |
| `judgement.py` | `correlation_check` |
| `pipeline.py` | `correlation_check.closes_from_payload` |

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/correlation.py` (신규)

```python
class CorrelationMode(StrEnum):  OFF / SHADOW / LIVE

Closes = tuple[tuple[str, float], ...]   # (YYYY-MM-DD, 종가), 날짜 오름차순, 확정 봉만

@dataclass(frozen=True)
class PairCorrelation:
    symbol: str
    corr: float | None        # 소수 2자리, 판정 불가면 None
    overlap: int              # 겹치는 수익률 수
    note: str | None          # None | "insufficient" | "bars_unavailable"

@dataclass(frozen=True)
class CorrelationAssessment:
    pairs: tuple[PairCorrelation, ...]   # 상관 내림차순, None 은 뒤
    correlated: tuple[str, ...]          # corr ≥ threshold 인 보유 종목
    would_block: bool                    # len(correlated) ≥ max_held
    reason: str | None                   # "CORRELATION_LIMIT(005930 0.82, 000660 0.75)"

def daily_returns(closes: Closes) -> dict[str, float]          # 날짜 → 전일 대비 수익률
def pair_correlation(target: Closes, held: Closes | None, *, window, min_overlap) -> tuple[float|None, int, str|None]
def assess_correlation(target, held: Mapping[str, Closes | None], *, window, threshold, max_held) -> CorrelationAssessment
```

- 겹침: 두 종목 수익률의 공통 날짜 중 최근 `window` 개. `min_overlap = window * 2 // 3`(60 → 40). 미만이면 `insufficient`.
- 보유 일봉이 None(조회 실패) → `bars_unavailable`.
- 분산 0(거래정지 등)이면 `statistics.correlation` 이 StatisticsError → `insufficient` 로 처리.
- 판정 문턱 비교는 반올림 전 값으로, 기록·사유는 소수 2자리. 문턱 포함 비교에 부동소수 여유 `1e-9` (1.0 이 0.9999… 로 계산돼 빠지지 않게).

### 3.2 `JudgementParams` 추가

| 키 | 기본 | 범위 |
|---|---|---|
| `correlation_window` | 60 (int) | 20~249 (대상 사전 수집 250봉 안) |
| `correlation_threshold` | 0.70 (Decimal) | 0.50~0.95 |
| `correlation_max_held` | 1 (int) | 1~5 |

`_RANGES` 타입을 `dict[str, tuple[Decimal | int, Decimal | int]]` 로 넓히고 threshold 범위는 `Decimal("0.50")`~`Decimal("0.95")`.

### 3.3 설정 `ma_setting.correlation_mode` (V114)

```sql
ALTER TABLE ma_setting ADD COLUMN correlation_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '보유 종목 가격 동반 등락 게이트 모드 off|shadow|live';
```

설정 4계층(`setting.py`·`setting_validation.py`·ORM·저장소 2매핑) + 라우터 `Literal["off","shadow","live"]`. 검증 문구 "off·shadow·live 중 하나여야 합니다".

### 3.4 `gate.correlation` (mode ≠ off, 매수 기록)

```json
{"mode": "shadow", "window": 60, "threshold": 0.7, "max_held": 1,
 "pairs": [{"symbol": "000660", "corr": 0.82, "overlap": 60, "note": null},
           {"symbol": "035720", "corr": null, "overlap": 12, "note": "insufficient"}],
 "correlated": ["000660"], "would_block": true}
```

- 보유 0건: `pairs: []`, `correlated: []`, `would_block: false` (조회 없음).
- 대상 일봉 없음: `{"mode", "error": "대상 일봉 없음"}`.
- 같은 종목(이미 보유)은 pairs 에서 제외 — `already_held` 가 막는다.

### 3.5 응용 — `src/application/market_analysis/correlation_check.py` (신규)

```python
HELD_BAR_EXTRA = 10            # limit = window + 1 + 여유
TARGET_MISSING = "대상 일봉 없음"

def closes_from_payload(payload: Any) -> Closes          # bars[].ts·close, provisional 봉 제외, 날짜 오름차순
def correlation_mode(setting) -> CorrelationMode         # 모르는 값은 OFF

class HeldBarsCache:
    """회차 id 단위 보유 종목 일봉. 회차가 바뀌면 비운다. asyncio.Lock 으로 같은 종목 중복 조회 방지."""
    def __init__(self, tools: MarketTools, logger): ...
    async def get(self, round_id: int | None, symbols: Iterable[str], setting, request_id) -> dict[str, Closes | None]
        # 캐시에 없는 종목만 asyncio.gather 로 get_price_history(D, limit) — 실패는 None(경고 로그)

@dataclass(frozen=True)
class CorrelationCheck:
    reasons: tuple[str, ...] = ()
    record: dict | None = None
    def gate(self) -> dict: return {"correlation": self.record} if self.record is not None else {}

async def check_correlation(target_closes, target_symbol, held: list[Position], cache, setting, round_id, request_id) -> CorrelationCheck
    # off → CorrelationCheck()
    # 대상 일봉 없음 → record {mode, error}
    # 보유(대상 제외) 0 → 조회 없이 빈 기록
    # assess → record; live 이고 would_block 이면 reasons=(reason,)
```

- `round_id` 가 None(수동 단건 분석 등)이면 캐시에 남기지 않고 그 호출에서만 조회.
- 매수 판단 시작 시 `warm`(= `get` 호출, 결과 버림)으로 미리 채워, entry_lock 안에서는 대부분 캐시 적중.
- 조회 실패(오류·예외·빈 봉)는 None 으로 돌려주되 캐시에 남기지 않는다 — 같은 회차 다음 판단에서 다시 조회.
- 한계: 회차 도중 `correlation_window` 를 키우면 이미 캐시한 일봉(이전 limit)이 짧아 그 회차는 `insufficient` 가 늘 수 있다. 회차가 겹쳐 돌면(수동 run-now + 예약) 회차가 바뀔 때마다 캐시를 비워 조회가 늘어난다(결과는 일관).

### 3.6 `PipelineResult.daily_closes` (신규 필드, 기본 `()`)

`pipeline.run` 에서 `closes_from_payload(outcomes[DAILY].payload)` (에러·없음이면 `()`). 리포트·근거 저장은 변경 없음.

---

## 4. API Specification

| Endpoint | 변경 |
|---|---|
| `GET/PUT /api/v1/market-analysis/settings` | `correlation_mode: "off"|"shadow"|"live"` 추가 |
| 판단 목록 | `gate.correlation` 키가 생길 수 있음(JSON 그대로) |

---

## 5. UI/UX Design

- 설정 탭 카드 "보유 종목 동반 등락" — 설명 "최근 60거래일 가격이 함께 움직인 보유 종목이 한도 이상이면 매수를 막습니다. 기록만이면 판정 결과만 판단 근거에 남깁니다." 셀렉트 aria "동반 등락 게이트 모드", 라벨 끔·기록만·적용(기존 `GATE_MODE_LABELS` 재사용 가능 여부는 Do 에서 확인).
- 판단 근거 한 줄 `decisionCorrelationNote`:
  - 묶임: `가격 동반 — 000660 0.82 (문턱 0.7, 한도 1) · 기록만 · 막힘 대상`
  - 묶임 없음: `가격 동반 — 최고 0.41 000660 (문턱 0.7) · 기록만`
  - 보유 0: 줄 없음
  - 오류: `가격 동반 — 대상 일봉 없음 · 기록만` (판정 예외면 `동반 등락 판정 실패`)
  - 모든 쌍이 판정 불가: `가격 동반 — 판정 불가 1종목 (문턱 0.7) · 기록만`
- 미진입 사유 라벨 `CORRELATION_LIMIT` = '보유 종목과 동반 등락'.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 보유 종목 일봉 조회 실패(오류·예외·빈 봉) | 경고 로그, 그 종목 `bars_unavailable`, 캐시하지 않음, 판단 계속 |
| 판정 중 예상 밖 예외 | 경고 로그, `{mode, error: "동반 등락 판정 실패"}`, 사유 없음(막지 않음) |
| 대상 일봉 없음 | `{mode, error}`, 사유 없음 |
| 겹치는 날 부족·분산 0 | `insufficient`, 판정 제외 |
| 설정 모드 값 깨짐 | OFF 로 간주 |

---

## 7. Security Considerations

- 외부 입력 없음. KIS 호출은 기존 `run_as_user_id`·서버 설정 그대로.

---

## 8. Test Plan

| 층 | 범위 |
|---|---|
| 도메인 | `test_correlation.py` C1(계산)·C2(판정) |
| 응용 | `test_correlation_check.py` K1(캐시·조회 수·실패)·K2(기록 모양) |
| 매수 판단 | `test_buy_judgement.py` cg_j1~j7 |
| 파이프라인 | `daily_closes` 채움 |
| 설정·API·DDL | 기존 묶음 갱신 |
| 프론트 | `correlationGuard.test.tsx` S1·E1~E3, 라벨 |

### 8.1 Test Cases

- C1: 완전 동조 → 1.0, 반대 → −1.0, 날짜 어긋남은 공통 날만, window 보다 길면 최근 window, 겹침 39 → insufficient(60), 분산 0 → insufficient, provisional 제외는 응용 `closes_from_payload` 에서
- C2: 문턱 경계 0.70 포함, max_held 1·2, 사유 정렬(상관 내림차순), None 은 correlated 아님
- K1: 같은 회차 두 번 `get` → 종목당 1회 조회, 새 종목만 추가 조회, 회차 바뀌면 다시 조회, 실패 → None + 경고, round_id None → 캐시 안 함
- K2: off → 빈, 보유 0 → 빈 기록·조회 0, 대상 없음 → error, live+막힘 → reasons
- cg_j1 off: gate 에 키 없음, 조회 0
- cg_j2 shadow: 진입 판정·사유가 off 와 같고 `gate.correlation` 만 추가
- cg_j3 live: `CORRELATION_LIMIT` 사유로 미진입
- cg_j4 live 사유가 브리프 가정 게이트(would)에도 반영
- cg_j5 시세 없음 경로 기록
- cg_j6 회차 안 매수 판단 2건 → 보유 일봉 조회 종목당 1회 (SC-4)
- cg_j7 이미 보유한 종목 매수 → pairs 에서 제외

---

## 9. Clean Architecture

| 층 | 파일 | 규칙 |
|---|---|---|
| Domain | `correlation.py`, `judgement_facts.py` | 표준 라이브러리만 |
| Application | `correlation_check.py`, `judgement.py`, `pipeline.py` | 포트(`MarketTools`)로만 조회 |
| Infrastructure | ORM·저장소 매핑 | 규칙 없음 |
| Interface | 라우터 Literal | 로직 없음 |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, Design Ref 주석 `ma-correlation-guard §n`.
- DDL COMMENT 한 줄, `_ALTERS` 에 V114.
- 프론트 상수는 `src/types/marketAnalysis.ts`, prettier 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V114__ma_setting_correlation_mode.sql             (신규)
  src/domain/market_analysis/correlation.py                      (신규)
  src/domain/market_analysis/judgement_facts.py                  (3키·_RANGES 타입)
  src/domain/market_analysis/setting.py · setting_validation.py
  src/application/market_analysis/correlation_check.py           (신규)
  src/application/market_analysis/pipeline.py                    (daily_closes)
  src/application/market_analysis/judgement.py                   (캐시 주입·warm·check·gate)
  src/api/market_analysis_di.py                                  (HeldBarsCache 주입)
  src/infrastructure/market_analysis/models.py · repositories.py
  src/api/routes/market_analysis_router.py
  tests/...
idt_front/
  src/types/marketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/SettingsTab.tsx · DecisionEvidence.tsx
  src/pages/MarketAnalysisPage/correlationGuard.test.tsx         (신규)
  src/__tests__/mocks/marketAnalysisMocks.ts
```

### 11.2 Implementation Order

1. [ ] 도메인 `correlation.py` + 3키 (C1·C2)
2. [ ] 설정 `correlation_mode` 4계층 + V114 + 라우터
3. [ ] `correlation_check.py` (K1·K2) + `PipelineResult.daily_closes`
4. [ ] `judgement.py` 연결 + DI (cg_j1~j7)
5. [ ] 프론트 (S1·E1~E3·라벨)
6. [ ] 로컬 V114 적용, SC-5 가상 보유 재현 스크립트

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | `correlation.py`, 3키·범위 | 8 |
| 설정 | `module-2` | `correlation_mode` 4계층·V114·라우터 | 8 |
| 매수 판단 연결 | `module-3` | `correlation_check.py`·`pipeline`·`judgement`·DI, SC-5 재현 | 12 |
| 프론트 | `module-4` | 타입·유틸·설정 카드·판단 근거 줄·라벨 | 8 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` (+ 로컬 V114 적용) |
| 2 | `--scope module-3,module-4` |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-03 | 초안 — C안(사용자 결정), 도메인 `statistics.correlation`, 대상 일봉은 `PipelineResult.daily_closes` 재사용, 보유 일봉 회차 캐시(warm + entry_lock 안 보충), gate.correlation 모양, V114, params 3키 | 배상규 |
| 0.2 | 2026-12-03 | Do 반영 — (1) `HeldBarsCache` 는 DI 대신 `BuyJudgement` 안에서 기존 `tools` 로 만든다(`judge_deps` 를 `PositionManager` 와 공유해 생성자 인자를 늘리지 않음, §11.1 의 DI 변경 없음) (2) entry_lock 안에서 보유를 한 번만 읽어 시세 없음·일반 두 갈래가 같이 쓴다(이전엔 갈래마다 읽음) (3) 모드 값이 깨지면 OFF, `held_symbols` 로 대상 자신 제외 공용 (4) SC-5 는 KIS 직접 조회 대신 리포트 근거(`ma_evidence`, get_price_history 250봉)로 재현: 31종목 465쌍, 평균 상관 같은 섹터 0.54·다른 섹터 0.43, ≥0.7 은 28쌍(6%) 중 같은 섹터 6쌍, 최고 0.83 대원전선~삼성전자, 가상 보유 대원전선 → 삼성전자 매수 `CORRELATION_LIMIT(006340 0.83)` (5) 백엔드 1193 passed(새 모듈 100%), 프론트 MarketAnalysis·utils·types 548 passed + 1 부하 시간 초과(설정 S1, 회차마다 다른 파일·단독 재실행 통과) | 배상규 |
| 0.3 | 2026-12-03 | Act-1 — (1) 조회 실패(오류·예외·빈 봉)는 `bars_unavailable` 이고 캐시하지 않음 (2) `judgement._correlation` 이 판정 예외를 잡아 `failed_check`(오류 기록, 막지 않음) (3) §3.1 부동소수 여유, §3.5 한계 2건(회차 중 window 변경·회차 겹침), §5 '판정 불가 N종목'·판정 실패 문구, 설정 카드 설명은 숫자를 '기본'으로 표기 (4) 테스트: 실패 재조회·빈 봉·동시 get·같은 회차 먼저 진입한 종목 조회·예외 2건·여러 종목 사유 번역 | 배상규 |
