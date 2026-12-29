# ma-level-fill-outcome Design Document

> **Summary**: 사후 추적 표에 채움 열을 더하고, 갱신이 이미 받은 일봉으로 "채운 가격 기준 도달"을 같이 측정한다. 과거 12건은 한 번 실행하는 명령이 채움 값만 넣는다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-25
> **Status**: Draft
> **Planning Doc**: [ma-level-fill-outcome.plan.md](../../01-plan/features/ma-level-fill-outcome.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 로 남긴 채움 값이 사후 추적과 이어지지 않아 live 전환 근거가 없다 (ma-missing-price-levels 분석 G-2) |
| **WHO** | 시장 분석의 판단 장치를 shadow 에서 live 로 바꿀지 정하는 관리자 |
| **RISK** | 표본이 14건 안팎으로 작다 · 끝난 판단은 다시 측정하지 않아, 12건이 20거래일을 채우기 전에 넣지 않으면 빠진다 |
| **SUCCESS** | 채움 값이 있는 판단 전부에 채운 가격 기준 도달이 저장된다 · 기존 도달·수익률 값은 한 건도 바뀌지 않는다 |
| **SCOPE** | 채움 값 읽기 → 도달 측정·저장(V124) → 집계·카드 표시 → 과거 12건 소급. live 전환 결정과 판단 지침 수정은 제외 |

---

## 1. Overview

### 1.1 Design Goals

- 기존 측정(수익률·도달)의 값과 호출 수를 바꾸지 않는다.
- 채움 측정은 기존 도달 판정 함수를 가격만 바꿔 다시 쓴다. 규칙을 두 벌 만들지 않는다.
- 판단 기록(`ma_decision`)은 읽기만 한다.

### 1.2 Design Principles

- 모르는 값은 `None` 이다. 판정하지 못한 건은 0 이 아니라 따로 센다.
- 소급 값은 출처를 표시한다. 판단 당시 서버가 남긴 값과 섞어 보이지 않는다.
- 소급 명령은 값을 넣기만 한다. 측정은 갱신 작업 한 곳에서만 한다.

### 1.3 Plan 에서 달라진 점

| 항목 | Plan | Design | 이유 |
|---|---|---|---|
| FR-07 끝난 판단 재측정 | 채움 값이 있는데 채움 측정이 없는 모든 판단 | **소급분만** (`fill_source='backfill'` 이고 `fill_last_day` 가 비어 있음) | 판단 당시 기록된 채움 값은 추적 중에 항상 측정된다. 끝난 뒤에 채움 값이 생기는 경우는 소급뿐이다. 조건이 SQL 한 줄로 끝난다 |
| FR-12 live 적용 판단 | 두 번 세지 않는다 | 채움 블록은 기존 도달 줄과 따로 센다. 적용된 판단은 두 값이 같다 | 채움 블록은 장치의 결과를 보는 곳이라 live 판단도 들어가야 한다 |
| 소급 대상 범위 | 12건 | 명령에 `--since` 를 필수로 받는다. 로컬은 `2026-12-01` | 11월의 둘 다 없음 25건이 같은 조건에 걸린다. 범위를 실행하는 사람이 정한다 |
| 도달 표시 | 도달 건수 | 전체와 "가격 조건 통과" 두 줄 | 목표가가 판단가에서 1% 안쪽인 건이 5건이다. 이런 건은 쉽게 닿아 전체 건수만 보면 좋아 보인다 |

### 1.4 지금 표본으로 볼 수 있는 것

| 구분 | 건수 | 가격 조건 통과 |
|---|---|---|
| 판단 당시 기록 (회차 #1524) | 2 | 0 |
| 소급 (12월 1~11일) | 12 | 1 (73번) |

통과 그룹이 1건이라 수익률 비교는 당분간 "표본 부족"으로 나온다. 이 작업은 숫자가 쌓일 자리를 만드는 것이고, live 전환을 바로 정할 수 있게 해 주지는 않는다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 판단 기록에 소급 | B 별도 표 + 별도 단계 | **C 같은 표 + 소급 명령** |
|---|---|---|---|
| 소급 값 위치 | `ma_decision.gate` | 새 표 `ma_decision_fill_outcome` | `ma_decision_outcome` 의 새 열 |
| 새 파일 | 1 | 6 안팎 | 4 |
| 마이그레이션 | 열 3개 | 새 표 | 열 7개 |
| 판단 기록 수정 | 있음 | 없음 | 없음 |
| 다른 화면 숫자 변화 | 미진입 사유 카드·장치 표가 2건 → 14건 | 없음 | 없음 |
| KIS 호출 | 그대로 | 종목당 1회 추가 또는 단계 간 전달 | 그대로 |
| 기존 측정 코드 변경 | 작음 | 거의 없음 | 중간 (`measure` 에 인자 1개) |

**Selected: C** — 판단 기록을 건드리지 않고(Plan 결정), 일봉을 다시 받지 않으며, 표본 14건에 맞는 크기다 (사용자 결정 2026-12-25).

### 2.1 Component Diagram

```
┌─ domain ────────────────────────────────────────────────┐
│ level_fill.py   FillLevels · fill_from_record · combine │
│ outcome.py      measure(..., fill=) → Outcome.fill_reach│
│ outcome_stats.py  level_fill 블록                        │
└──────────▲──────────────────────────▲───────────────────┘
           │                          │
┌─ application ───────────┐  ┌─ application ─────────────┐
│ outcome_updater.py      │  │ level_fill_backfill.py    │
│  (채움 값 전달, 대상)    │  │  (저장 일봉 → 채움 값)     │
└──────────▲──────────────┘  └──────────▲────────────────┘
           │                            │
┌─ infrastructure ────────────────────────────────────────┐
│ outcome_repository.py  targets · save · outcome_rows    │
│ level_fill_backfill_repository.py  후보 조회 · 값 저장   │
│ models.py (V124 열 7개)                                  │
└─────────────────────────────────────────────────────────┘
scripts/backfill_level_fills.py  ──▶ level_fill_backfill
```

### 2.2 갱신 흐름 (바뀌는 부분만)

```
targets()         tracking · 행 없음 · [새] done 이면서 소급분이고 채움 측정 전
   │              각 대상에 FillLevels(없으면 None) · fill_last_day 를 붙인다
_pending()        최근 거래일까지 반영된 종목은 뺀다
   │              [새] 채움 값이 있고 fill_last_day 가 최근 거래일이 아니면 남긴다
_measure_stock()  일봉 조회는 그대로 종목당 1회
   │
measure(fill=)    기존 값 계산 → [새] 조합 가격으로 _reach 한 번 더
   │
save()            기존 열 + [새] 채움 열. fill_last_day = last_day
```

### 2.3 소급 흐름

```
backfill_level_fills --since 2026-12-01 [--apply]
   │
후보 조회    매수 판단 · 판단가 있음 · 목표가나 손절가가 빔 · gate.level_candidates 없음
   │        · created_at >= since
   │        판단의 사후 추적 행과, 같은 리포트의 get_price_history 근거를 같이 읽는다
계산        level_bars_from_payload → check_level_candidates(모드만 shadow 로 바꾼 현재 설정)
   │        → record.fill · record.price_ok
결과 표     판단별 채움 값·가격 조건·건너뛴 사유를 출력 (기본은 여기서 끝)
   │
--apply     사후 추적 행에 fill_target·fill_stop·fill_price_ok·fill_source='backfill' 저장,
            fill_last_day·fill_reach·fill_reach_date 는 비운다 (다음 갱신이 측정)
```

건너뛰는 경우와 사유 코드:

| 코드 | 뜻 |
|---|---|
| `NO_OUTCOME_ROW` | 사후 추적 행이 아직 없다. 갱신을 먼저 돌린다 |
| `NO_BARS` | 판단 당시 일봉 근거가 없거나 읽을 수 없다 |
| `NO_FILL` | 후보가 없어 채울 값이 없다 |
| `ALREADY_FILLED` | 이미 소급 값이 있다. 다시 쓰지 않는다 |

### 2.4 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `level_fill.py` | (없음, 표준 라이브러리) | 채움 값 타입과 조합 |
| `outcome.py` | `level_fill.py` | 조합 가격으로 도달 판정 |
| `level_fill_backfill.py` | `level_candidates_check`, `EntryGatePolicy`, 포트 | 구현된 후보 계산을 그대로 사용 |
| `outcome_repository.py` | `level_fill.fill_from_record` | `gate` 에서 채움 값 읽기 |

---

## 3. Data Model

### 3.1 채움 값 — `src/domain/market_analysis/level_fill.py` (새 파일)

```python
class FillSource(StrEnum):
    GATE = "gate"          # 판단 당시 서버가 남긴 기록
    BACKFILL = "backfill"  # 나중에 저장된 일봉으로 계산


@dataclass(frozen=True)
class FillLevels:
    """서버가 채웠을 가격. 채우지 않은 쪽은 None."""
    target: Decimal | None
    stop: Decimal | None
    price_ok: bool | None
    source: FillSource


def fill_from_record(record: object) -> FillLevels | None:
    """gate.level_candidates → 채움 값. 기록이 없거나 오류거나 fill 이 비면 None."""


def combine(
    target: Decimal | None, stop: Decimal | None, fill: FillLevels
) -> tuple[Decimal | None, Decimal | None]:
    """채운 쪽은 채움 값, 나머지는 판단 값 (Plan FR-02)."""
```

`fill_from_record` 규칙:

- `record` 가 dict 가 아니거나 `error` 키가 있으면 `None`.
- `fill` 이 dict 가 아니면 `None`. `fill.target`·`fill.stop` 은 문자열 숫자다. 양수가 아니거나 숫자가 아니면 그쪽은 `None`.
- 두 쪽이 모두 `None` 이면 `None`.
- `price_ok` 는 bool 일 때만 읽는다.

### 3.2 측정 — `src/domain/market_analysis/outcome.py`

```python
@dataclass(frozen=True)
class Outcome:
    ...
    fill_reach: Reach | None = None
    fill_reach_date: date | None = None


def measure(subject, *, base, factor, bars, index_closes, trading_days,
            fill: FillLevels | None = None) -> Outcome:
```

- `_reach` 가 `Subject` 대신 `(price, target, stop)` 를 받게 바꾼다. 기존 호출은 `subject.price, subject.target, subject.stop` 을 넘긴다. 판정 본문은 그대로다.
- `fill` 이 있으면 `combine` 한 가격으로 `_reach` 를 한 번 더 부른다. 없으면 `fill_reach` 는 `None`.
- 조합한 뒤 `has_levels` 가 거짓이면 `fill_reach` 는 `None` 으로 남는다 (집계에서 "판정 불가").
- 보정 계수는 기존과 같이 곱한다. 채움 값도 판단 당시 가격이다.

### 3.3 Database Schema — V124

`idt/db/migration/V124__ma_decision_outcome_level_fill.sql`

```sql
-- ma-level-fill-outcome §3.3 — 서버 가격 후보로 채웠을 때의 도달 (판단 기록은 바꾸지 않는다)
ALTER TABLE ma_decision_outcome
    ADD COLUMN fill_target DECIMAL(14,2) NULL COMMENT '서버가 채웠을 목표가 (채우지 않았으면 NULL)',
    ADD COLUMN fill_stop DECIMAL(14,2) NULL COMMENT '서버가 채웠을 손절가 (채우지 않았으면 NULL)',
    ADD COLUMN fill_source VARCHAR(8) NULL COMMENT '채움 값 출처 gate|backfill',
    ADD COLUMN fill_price_ok TINYINT(1) NULL COMMENT '채운 값이 가격 조건을 통과했는가',
    ADD COLUMN fill_reach VARCHAR(8) NULL COMMENT '채운 가격 기준 먼저 닿은 쪽 target|stop|both|none',
    ADD COLUMN fill_reach_date DATE NULL COMMENT '채운 가격 기준 닿은 거래일',
    ADD COLUMN fill_last_day DATE NULL COMMENT '채움 측정이 반영한 최근 거래일';
```

- 가격 열의 자릿수는 구현 때 기존 `base_price` 열과 맞춘다.
- 인덱스는 추가하지 않는다. 재측정 조건은 `status` 인덱스로 좁혀진 뒤에 걸린다.

채움 열의 상태:

| 상태 | `fill_source` | `fill_target`/`fill_stop` | `fill_last_day` | `fill_reach` |
|---|---|---|---|---|
| 채움 없음 | NULL | NULL | 측정한 거래일 | NULL |
| 소급 직후 | backfill | 값 | NULL | NULL |
| 측정됨 · 아직 안 닿음 | gate/backfill | 값 | 거래일 | NULL (추적 중) 또는 none (끝남) |
| 측정됨 · 닿음 | gate/backfill | 값 | 거래일 | target/stop/both |
| 판정 불가 | gate/backfill | 값 | 거래일 | NULL |

"판정 불가"와 "아직 안 닿음"은 저장 값이 같다. 집계가 조합 가격의 `has_levels` 로 나눈다 (기존 `no_levels`·`waiting` 과 같은 방식).

### 3.4 대상·저장 타입 — `outcome_run.py`

```python
@dataclass(frozen=True)
class TrackTarget:
    ...
    fill: FillLevels | None = None
    fill_last_day: date | None = None


@dataclass(frozen=True)
class OutcomeDraft:
    ...
    fill: FillLevels | None = None
```

도달 결과는 `draft.outcome.fill_reach` 로 간다.

### 3.5 저장소 — `outcome_repository.py`

채움 값을 정하는 한 곳:

```python
def _fill(gate: Any, o: MaDecisionOutcomeModel | None) -> FillLevels | None:
    """판단 당시 기록이 먼저다. 없으면 저장된 소급 값."""
```

- `gate.level_candidates` 로 `fill_from_record` 를 먼저 본다. 값이 있으면 그것을 쓴다.
- 없고 `o.fill_source == 'backfill'` 이면 저장된 열로 `FillLevels` 를 만든다.
- `targets()` 와 `outcome_rows()` 가 같은 함수를 쓴다.

`targets()` 조건 추가:

```python
or_(
    o.decision_id.is_(None),
    o.status == OutcomeStatus.TRACKING.value,
    and_(                                   # 소급분은 끝났어도 한 번 (Plan FR-07)
        o.status == OutcomeStatus.DONE.value,
        o.fill_source == FillSource.BACKFILL.value,
        o.fill_last_day.is_(None),
    ),
)
```

`select` 에 `d.gate`, `o.fill_*` 를 더한다.

`_values()` 추가:

```python
fill = draft.fill
values.update(
    fill_target=None if fill is None else fill.target,
    fill_stop=None if fill is None else fill.stop,
    fill_source=None if fill is None else fill.source.value,
    fill_price_ok=None if fill is None else fill.price_ok,
    fill_reach=None if outcome.fill_reach is None else outcome.fill_reach.value,
    fill_reach_date=outcome.fill_reach_date,
    fill_last_day=draft.last_day,
)
```

`EXCLUDED` 초안은 `fill` 을 그대로 넘기고 도달은 비운다.

### 3.6 갱신 — `outcome_updater.py`

- `_pending`: 종목을 남기는 조건을 `t.last_day != latest or _fill_stale(t, latest)` 로 바꾼다. `_fill_stale` 은 `t.fill is not None and t.fill_last_day != latest`.
- `_draft`: `measure(..., fill=target.fill)`, `_to_draft` 가 `fill` 을 싣는다.
- 그 밖의 흐름·상한·실패 처리는 바꾸지 않는다.

끝난 판단을 다시 측정하면 `last_day`·`updated_at` 은 새 값이 된다. 수익률·도달·상태는 확정 일봉으로 다시 계산하므로 같아야 한다 (§8.4 R2 로 확인).

### 3.7 소급 — `src/application/market_analysis/level_fill_backfill.py` (새 파일)

`BackfillCandidate` 는 `src/domain/market_analysis/level_fill.py` 에 둔다. 소급 저장소(infrastructure)가 돌려주는 타입이고, infrastructure 는 application 을 import 하지 않기 때문이다 (§9). 나머지는 application 파일에 둔다.

```python
# domain/market_analysis/level_fill.py
@dataclass(frozen=True)
class BackfillCandidate:
    decision_id: int
    symbol: str
    score: int | None
    regime: str | None
    price: Decimal
    target: Decimal | None
    stop: Decimal | None
    has_outcome: bool
    already_filled: bool
    bars_payload: Any | None      # 판단 당시 get_price_history 응답


# application/market_analysis/level_fill_backfill.py
@dataclass(frozen=True)
class BackfillItem:
    decision_id: int
    symbol: str
    fill: FillLevels | None
    skipped: str | None           # §2.3 사유 코드


class LevelFillBackfill:
    def __init__(
        self,
        *,
        store: FillBackfillStore,
        settings: SettingReader,
        now_utc: Callable[[], datetime] = ...,   # 저장 시각. 테스트에서 고정한다
    ) -> None: ...
    async def plan(self, since: datetime, request_id: str) -> list[BackfillItem]: ...
    async def apply(self, items: list[BackfillItem], request_id: str) -> int: ...
```

- 계산은 `check_level_candidates(verdict, price, bars, setting, gate_fn)` 의 `record` 에서 `fill`·`price_ok` 를 읽는다. `setting` 은 현재 설정에서 `level_candidates_mode` 만 `shadow` 로 바꾼 복사본이다.
- `gate_fn` 은 `EntryGatePolicy.check(v, price=, regime=, setting=, open_positions=0, already_held=False, provisional=False)`. 가격 사유만 읽으므로 뒤의 세 인자는 결과에 영향이 없다 (ma-missing-price-levels E1 과 같은 방식).
- `price_ok` 는 **소급 시점의 설정**으로 계산한 값이다. 판단 당시 설정과 다를 수 있다는 점을 명령 출력과 문서에 적는다.
- `apply` 는 `skipped is None` 인 항목만 저장한다. 저장 시각은 `now_utc()` 로 받는다 (`OutcomeUpdater` 와 같은 방식).

포트(`ports.py`):

```python
class FillBackfillStore(Protocol):
    async def candidates(self, since: datetime, request_id: str) -> list[BackfillCandidate]: ...
    async def save_fills(self, fills: Mapping[int, FillLevels], now: datetime, request_id: str) -> int: ...
```

구현은 `src/infrastructure/market_analysis/level_fill_backfill_repository.py`. `save_fills` 는 `fill_source IS NULL` 인 행만 바꾼다(다시 실행해도 같은 결과).

명령 `idt/scripts/backfill_level_fills.py` (형식은 `reclassify_finance_positions.py` 를 따른다):

```
cd idt
uv run python -m scripts.backfill_level_fills --since 2026-12-01            # 표만 출력
uv run python -m scripts.backfill_level_fills --since 2026-12-01 --apply
```

### 3.8 집계 — `outcome_stats.py`

`OutcomeRow` 에 `fill: FillLevels | None = None`, `fill_reach: Reach | None = None` 을 더한다.

`summarize_outcomes` 응답에 `level_fill` 을 더한다. 대상은 체제 필터와 중복 묶기를 거친 `view.unique` 중 `fill` 이 있는 행이다.

```python
def _level_fill(view: _View) -> dict[str, Any]:
    rows = [
        r for r in view.unique
        if r.fill is not None and r.status is not OutcomeStatus.EXCLUDED
    ]
    ok = lambda r: r.fill is not None and r.fill.price_ok is True
    fail = lambda r: r.fill is not None and r.fill.price_ok is False
    return {
        "n": len(rows),
        "backfilled": sum(1 for r in rows if r.fill.source is FillSource.BACKFILL),
        "reach": _fill_reach(rows),
        "reach_price_ok": _fill_reach([r for r in rows if ok(r)]),
        "price_ok": view.group("price_ok", ok),
        "price_fail": view.group("price_fail", fail),
    }
```

`_fill_reach` 는 기존 `_reach_counts` 와 같은 모양이고 키 하나만 다르다:

| 키 | 뜻 |
|---|---|
| `target`·`stop`·`both`·`none` | 채운 가격 기준 도달 |
| `waiting` | 조합 가격은 유효하고 아직 판정 전 |
| `invalid` | 조합해도 한쪽이 비거나 목표가 > 판단가 > 손절가가 아님 |

제외(`excluded`) 행은 `n`·`backfilled`·도달 어디에도 세지 않는다. 그래서 `n` 은 도달 여섯 키의 합계와 같다. 화면이 "N건" 과 도달 숫자를 나란히 보이므로 합이 맞아야 한다.

---

## 4. API Specification

### 4.1 Endpoint List

새 엔드포인트는 없다. `GET /api/v1/market-analysis/decisions/outcome-stats` 응답에 필드 하나를 더한다.

### 4.2 `level_fill` 블록

```json
{
  "level_fill": {
    "n": 14,
    "backfilled": 12,
    "reach": {"target": 0, "stop": 0, "both": 0, "none": 0, "waiting": 0, "invalid": 0},
    "reach_price_ok": {"target": 0, "stop": 0, "both": 0, "none": 0, "waiting": 0, "invalid": 0},
    "price_ok": {"key": "price_ok", "n": 0, "raw_n": 0, "avg": null, "median": null,
                 "up_rate": null, "excess_n": 0, "excess_avg": null, "excess_median": null,
                 "sample_short": true},
    "price_fail": {"key": "price_fail", "...": "같은 모양"}
  }
}
```

- 채움 판단이 없어도 블록은 온다(`n: 0`). 화면이 숨긴다.
- `price_ok`·`price_fail` 은 고른 기간(`horizon`)의 값이다. 기존 그룹과 같은 타입이다.
- 권한·쿼리 인자·오류 응답은 바뀌지 않는다.

---

## 5. UI/UX Design

### 5.1 Screen Layout — 사후 추적 카드

기존 "20거래일 안 도달" 줄 아래에 영역 하나를 더한다.

```
전체 109건 · 중앙값 … · 평균 …
진입 1건 … / 보류 108건 …
20거래일 안 도달: 목표 먼저 12 · 손절 먼저 30 · …
─────────────────────────────────────────────────
서버 후보로 채웠다면  14건 (그중 나중에 계산 12건)
  채운 가격 기준 도달: 목표 먼저 6 · 손절 먼저 3 · 같은 날 0 · 미도달 1 · 판정 전 4 · 판정 불가 0
  그중 가격 조건 통과: 목표 먼저 1 · 손절 먼저 0 · …
  가격 조건 통과 1건 · 중앙값 … · 평균 … · 상승 … · 지수 대비 …   · 표본 부족
  가격 조건 미통과 13건 · 중앙값 … · 평균 … · 상승 … · 지수 대비 …   · 표본 부족
  ※ (안내 문장 — 아래 §5.2)
```

(숫자는 자리 표시다.)

### 5.2 동작

- `level_fill.n === 0` 이면 영역 전체를 그리지 않는다.
- 응답에 `level_fill` 이 없어도(이전 버전 서버) 영역만 빠지고 카드는 그대로 그린다.
- 안내 문장(`OUTCOME_FILL_NOTE`)은 두 가지를 말한다: 목표가가 판단가에 가까우면 쉽게 닿으니 가격 조건 통과 줄을 함께 볼 것, 나중에 계산한 건의 가격 조건은 계산 시점 설정 기준이라는 것 (FR-09 의 주의를 화면에도 적는다).
- `backfilled === 0` 이면 괄호 문구를 뺀다.
- 기간·체제·기간(5·10·20) 선택은 카드의 기존 선택을 그대로 따른다.

### 5.3 Component List

| Component | Location | Responsibility |
|-----------|----------|----------------|
| `OutcomeLevelFill` | `src/pages/MarketAnalysisPage/OutcomeLevelFill.tsx` (새 파일) | 채움 영역 |
| `OutcomeCard` | 같은 폴더 | `Overall` 아래에 `OutcomeLevelFill` 배치 |
| `outcomeGroupLine` | `src/utils/marketAnalysis.ts` | 카드의 `groupLine` 을 옮겨 두 곳에서 쓴다 |
| 타입·라벨 | `src/types/marketAnalysis.ts` | `OutcomeLevelFill`, `OutcomeFillReach`, 문구 상수 |

### 5.4 Page UI Checklist

- [ ] 채움 판단이 있으면 "서버 후보로 채웠다면 N건" 제목이 보인다
- [ ] 소급 건수가 있으면 "(그중 나중에 계산 N건)" 이 보인다
- [ ] 채운 가격 기준 도달 여섯 숫자가 보인다
- [ ] "그중 가격 조건 통과" 도달 줄이 보인다
- [ ] 가격 조건 통과·미통과 두 그룹 줄이 보이고, 표본이 20건 미만이면 "표본 부족" 이 붙는다
- [ ] 안내 문장이 보인다
- [ ] 채움 판단이 0건이면 영역이 보이지 않는다

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| `gate.level_candidates` 형식이 다르다 (문자열·음수·키 없음) | `fill_from_record` 가 `None` 을 돌려준다. 기존 측정은 그대로 저장된다 |
| 채움 값을 조합했더니 순서가 어긋난다 | 도달을 비우고 집계에서 `invalid` 로 센다 |
| 소급 대상에 사후 추적 행이 없다 | `NO_OUTCOME_ROW` 로 건너뛰고 표에 적는다 |
| 판단 당시 일봉 근거가 없거나 JSON 이 깨졌다 | `NO_BARS` 로 건너뛴다 |
| 소급 중 한 건에서 예외 | 그 건만 `NO_BARS` 로 남기고 계속한다. 저장은 한 트랜잭션이다 |
| 끝난 판단 재측정 중 종목 조회 실패 | 기존 종목 실패 처리 그대로. `fill_last_day` 가 비어 있어 다음 실행에서 다시 대상이 된다 |

---

## 7. Security Considerations

- 새 엔드포인트가 없다. 집계는 기존 view 권한을 따른다.
- 소급 명령은 서버에서 직접 실행한다. 앱과 같은 `DATABASE_URL` 을 쓰고 KIS 를 호출하지 않는다.
- `--apply` 없이는 쓰지 않는다.

---

## 8. Test Plan

### 8.1 Test Scope

| 종류 | 대상 | 도구 |
|---|---|---|
| 단위 | `level_fill`, `outcome.measure(fill=)`, `outcome_stats._level_fill` | pytest |
| 단위 | `LevelFillBackfill` (가짜 저장소) | pytest |
| 통합 | `OutcomeRepository.targets/save/outcome_rows`, 소급 저장소 | pytest (기존 저장소 테스트와 같은 방식) |
| 계약 | 모델과 V124 일치 | `test_models_match_migration.py` |
| 화면 | `OutcomeLevelFill` | Vitest + RTL + MSW |
| 실측 | 로컬 DB·KIS | §8.4 |

### 8.2 백엔드 사례

`level_fill`:

- 기록 없음 · `error` 있음 · `fill` 이 null → `None`
- 목표가만 채움 · 손절가만 채움 · 둘 다 채움
- 숫자가 아닌 값 · 0 · 음수 → 그쪽만 `None`, 둘 다 그러면 `None`
- `price_ok` 가 bool 이 아니면 `None`
- `combine`: 채운 쪽은 채움 값, 나머지는 판단 값

`outcome.measure`:

- `fill=None` 이면 결과가 기존과 같다 (기존 테스트 전부 통과)
- 목표가만 채움 + 판단 손절가 → 목표가 먼저 / 손절가 먼저 / 같은 날
- 조합 뒤 한쪽이 빔 → `fill_reach` 가 `None`
- 조합 뒤 순서가 어긋남(채운 목표가 ≤ 판단가) → `None`
- 20거래일 전 미도달 → `None`, 끝난 뒤 미도달 → `none`
- 보정 계수가 1 이 아닐 때 채움 값에도 곱해진다
- 판단 값이 이미 있고 채움 값이 같은 경우(live 적용) → `fill_reach == reach`

`outcome_repository`:

- `gate` 기록이 있으면 그 값, 없고 소급 열이 있으면 소급 값, 둘 다 없으면 `None`
- `targets()`: 끝났고 소급분이고 `fill_last_day` 가 비면 대상 / 측정된 뒤에는 대상 아님 / 끝났고 소급분이 아니면 대상 아님
- `save()`: 채움 없는 초안은 채움 열이 NULL 이고 `fill_last_day` 만 찬다

`outcome_updater`:

- 최근 거래일까지 반영됐지만 채움 측정이 뒤처진 종목은 조회한다
- 채움 값이 없는 종목은 호출 수가 기존과 같다

`level_fill_backfill`:

- 목표가만 빈 판단 → 저항 후보로 채움, `price_ok` 계산
- 사유 코드 네 가지
- `since` 이전 판단은 후보가 아니다
- `apply` 를 두 번 해도 두 번째는 0건

`outcome_stats`:

- 채움 행이 없으면 `n: 0`, 그룹 값은 `None`
- 도달 여섯 키 합계가 `n` 과 같다 (제외 행은 `n` 에도 들지 않는다)
- `reach_price_ok` 는 `price_ok is True` 인 행만
- 체제 필터가 블록에도 적용된다

### 8.3 프론트 사례

- 블록이 있으면 제목·여섯 숫자·두 그룹 줄이 보인다
- `n: 0` 이면 영역이 없다
- 응답에 `level_fill` 이 없으면 영역이 없고 카드의 나머지는 보인다
- `backfilled: 0` 이면 괄호 문구가 없다
- `sample_short` 이면 "표본 부족" 이 붙는다

### 8.4 실측 (module-5)

| 번호 | 내용 | 대응 |
|---|---|---|
| R1 | 로컬 V124 적용 전에 `ma_decision_outcome` 전체를 파일로 떠 둔다 | SC-3 준비 |
| R2 | V124 적용 → 갱신 1회 → 채움 값이 없는 행의 기존 열을 R1 과 대조 (`last_day`·`updated_at` 제외) | SC-3 |
| R3 | 소급 명령 미리보기 → 채움 값을 ma-missing-price-levels Design §1.3 표와 대조 | SC-2 |
| R4 | 소급 `--apply` → 갱신 1회 → 14건의 채움 열 확인 | SC-1 |
| R5 | 갱신·소급을 한 번 더 실행해 값이 같은지 확인 | SC-4 |
| R6 | 12건 중 2건 이상을 KIS 일봉으로 손 대조 (도달·도달일) | SC-5 |
| R7 | 끝난 판단에 소급이 들어간 경우 한 번 측정되고 대상에서 빠지는지 확인. 실측 시점에 끝난 판단이 없으면 테스트 결과로 대신하고 그렇게 적는다 | SC-6 |
| R8 | 집계 응답의 `level_fill` 숫자를 DB 직접 집계와 대조 | SC-7 |
| R9 | 화면에서 영역 확인 | SC-8 |

로컬 MySQL 은 Flyway 이력이 없어 V124 SQL 을 직접 실행한다. 갱신 실행과 화면 확인은 사용자가 띄운 서버로 한다.

---

## 9. Clean Architecture

| 계층 | 파일 | 규칙 |
|---|---|---|
| domain | `level_fill.py`, `outcome.py`, `outcome_stats.py`, `outcome_run.py` | 표준 라이브러리와 domain 만 import |
| application | `outcome_updater.py`, `level_fill_backfill.py`, `ports.py` | 포트로만 저장소·설정에 닿는다 |
| infrastructure | `outcome_repository.py`, `level_fill_backfill_repository.py`, `models.py` | application 을 import 하지 않는다 |
| interfaces | `scripts/backfill_level_fills.py` | 조립과 출력만 |

`level_fill_backfill.py` 는 application 의 `level_candidates_check` 를 쓴다. 같은 계층 안의 의존이다.

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, ruff 88자. `outcome_repository.py` 는 이미 369줄이라 소급 저장소를 따로 둔다.
- 파일 머리에 `Design Ref: ma-level-fill-outcome §N` 주석.
- 마이그레이션 COMMENT 는 한 줄 형식. 모델 `comment` 와 글자까지 같아야 한다.
- 프론트 런타임 상수·라벨은 `src/types/marketAnalysis.ts`. 컴포넌트 파일에서 상수를 export 하지 않는다.
- 프론트 회귀는 `--no-file-parallelism` 으로 돌린다.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
├── db/migration/V124__ma_decision_outcome_level_fill.sql         (새 파일)
├── scripts/backfill_level_fills.py                                (새 파일)
├── src/domain/market_analysis/
│   ├── level_fill.py                                              (새 파일)
│   ├── outcome.py                                                 (수정)
│   ├── outcome_run.py                                             (수정)
│   └── outcome_stats.py                                           (수정)
├── src/application/market_analysis/
│   ├── level_fill_backfill.py                                     (새 파일)
│   ├── outcome_updater.py                                         (수정)
│   └── ports.py                                                   (수정)
├── src/infrastructure/market_analysis/
│   ├── level_fill_backfill_repository.py                          (새 파일)
│   ├── models.py                                                  (수정)
│   └── outcome_repository.py                                      (수정)
└── tests/ (위 파일마다 테스트 추가·보강)
idt_front/src/
├── pages/MarketAnalysisPage/OutcomeLevelFill.tsx                  (새 파일)
├── pages/MarketAnalysisPage/OutcomeCard.tsx                       (수정)
├── pages/MarketAnalysisPage/outcomeLevelFill.test.tsx             (새 파일)
├── types/marketAnalysis.ts                                        (수정)
├── utils/marketAnalysis.ts                                        (수정)
└── __tests__/mocks/marketAnalysisMocks.ts                         (수정)
docs/research/prism-insight-comparison.md                          (수정 — §4.3)
```

새 파일 7개(테스트 제외 6개), 수정 11개.

### 11.2 Implementation Order

1. `level_fill.py` 와 테스트
2. `outcome.measure(fill=)` 와 테스트
3. V124 · 모델 · 모델 일치 테스트
4. `outcome_run` · `outcome_repository` · `outcome_updater` 와 테스트
5. 소급 application · 저장소 · 명령과 테스트
6. `outcome_stats` · `outcome_rows` 와 테스트
7. 프론트 타입 · 영역 · 목 데이터 · 테스트
8. 로컬 적용과 실측, 비교 문서 갱신

### 11.3 Session Guide

**Module Map**

| Module | 범위 | 파일 | 대응 |
|---|---|---|---|
| module-1 | 도메인 — 채움 값과 측정 | `level_fill.py`, `outcome.py` | FR-01~03 |
| module-2 | 저장·갱신 — V124, 대상, 저장 | V124, `models.py`, `outcome_run.py`, `outcome_repository.py`(targets·save), `outcome_updater.py`, `ports.py` | FR-04·07·12 |
| module-3 | 소급 | `level_fill_backfill.py`, `level_fill_backfill_repository.py`, `scripts/backfill_level_fills.py`, `ports.py` | FR-05·06·09 |
| module-4 | 집계·화면 | `outcome_stats.py`, `outcome_repository.py`(outcome_rows), 프론트 전부 | FR-08·10·11 |
| module-5 | 실측·문서 | 로컬 V124, R1~R9, 비교 문서 §4.3 | SC-1~8 |

**Recommended Session Plan**

| 세션 | 명령 | 비고 |
|---|---|---|
| 1 | `/pdca do ma-level-fill-outcome --scope module-1,module-2` | 백엔드 측정 경로. 끝나면 채움 열이 저장된다 |
| 2 | `/pdca do ma-level-fill-outcome --scope module-3,module-4` | 소급과 화면 |
| 3 | `/pdca do ma-level-fill-outcome --scope module-5` | 로컬 DB 를 바꾸므로 시작 전에 확인을 받는다 |

module-3 과 module-4 는 서로 기대지 않는다.

### 11.4 배포 순서

1. V124
2. 백엔드
3. 프론트
4. `backfill_level_fills --since <날짜>` 미리보기 → `--apply`
5. 사후 추적 "지금 갱신" 1회

4번은 운영에 과거 누락 판단이 있을 때만 한다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-25 | C안으로 초안 작성. Plan FR-07·FR-12 를 좁히고 소급 범위 인자·가격 조건 통과 도달 줄을 추가 | 배상규 |
| 0.2 | 2026-12-29 | 구현에 맞춤(분석 D-1~D-4): `BackfillCandidate` 위치를 domain 으로, `now_utc` 인자, `n` 에서 제외 행을 뺌, 안내 문장 내용. 응답에 `level_fill` 이 없을 때의 동작 추가(분석 G-2) | 배상규 |
