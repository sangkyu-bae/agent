# ma-outcome-tracking Design Document

> **Summary**: 매수 판단마다 5·10·20거래일 뒤 결과를 별도 테이블에 저장한다. 계산과 집계는 도메인 순수 함수, 갱신은 하루 한 번 실행되는 작업 하나로 두고, 30초 틱과 지수 일봉 적재는 기존 것을 쓴다
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-17
> **Status**: Draft
> **Planning Doc**: [ma-outcome-tracking.plan.md](../../01-plan/features/ma-outcome-tracking.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 보류가 판단의 대부분인데 결과를 모르면 어떤 기준도 조정할 근거가 없다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 수정주가와 판단가의 기준 차이, 같은 종목 반복 판단으로 인한 표본 부풀림, 적은 표본의 과신, KIS 호출 한도, 평균이 소수 급등 종목에 끌려감 |
| **SUCCESS** | 거래일 계산·수익률 정의 표 테스트, 재실행해도 같은 값, 과거분 채우기, 집계 API 와 화면, 기존 판단·집계 불변 |
| **SCOPE** | 측정·집계·표시만. 새 게이트, 기준값 변경, 장치 자동 전환, 매도 판단 추적은 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 수익률 정의를 순수 함수 한 곳에 둔다. 갱신 작업·집계·화면은 그 결과만 쓴다.
- 갱신이 실패하거나 느려도 회차에 영향을 주지 않는다.
- 값이 없는 이유(아직 안 됨·거래정지·제외)를 구분해 남긴다.

### 1.2 Design Principles

- 확정 봉만 쓴다. 모르는 값은 비우고 0 으로 채우지 않는다.
- 판단 기록(`ma_decision`)은 고치지 않는다.
- 화면에는 숫자와 표본 수만 낸다. 기준 변경 권장 문구는 넣지 않는다.

### 1.3 Plan 에서 달라진 점

코드와 로컬 DB(2026-12-17)를 확인하고 아래 네 가지를 바꿨다.

| # | Plan | Design | 이유 |
|---|---|---|---|
| D-1 | D0 = 판단일 | **09:00 전 판단은 직전 거래일을 D0 로 둔다** | 장 시작 전 판단가는 전 거래일 종가다. 판단일을 D0 로 두면 하루치 변동이 빠지고 지수 기준과도 하루 어긋난다. 로컬에 6건 있다 |
| D-2 | 같은 종목·같은 판단일은 1건 | **같은 종목·같은 기준일(D0)은 1건** | 주말·장전 판단은 앞 거래일 판단과 측정 기간이 같다. 103건이 100건으로 묶인다 |
| D-3 | 판단 장치 표(`DeviceTable`)에 사후 수익률 추가 | **사후 성과 카드 안에 장치 비교 표를 둔다** | 기존 표는 관심종목 기간(오늘·7일·30일)을 따르는데, 오늘·7일에는 5거래일 결과가 거의 없어 빈 칸이 된다 |
| D-4 | 보정이 필요할 때 일봉 1회 추가 | **D0 가 최근 확정 거래일이 아닌 첫 측정에서만 원주가 1회 추가** | D0 원주가 종가를 저장해 두면 이후에는 추가 조회 없이 보정 비율을 정확히 구한다 |

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 분리 우선 | **C 실용 균형 (선택)** |
|---|---|---|---|
| 갱신 위치 | `RoundScheduler` 안 | 전용 실행 루프 | 새 작업 클래스, 기존 틱이 호출 |
| 저장 | 결과 테이블 | 종목 일봉 전체 + 실행 기록 | 결과 + 실행 기록 |
| 집계 API | `gate-stats` 확장 | 새 API 여러 개 | 새 조회 API 1개 + 수동 실행 1개 |
| 회차 코드 영향 | 큼 | 없음 | 틱 파일 한 곳 |
| 추적 기간 변경 | 재조회 필요 | 쉬움 | 재조회 필요 |
| 위험 | 갱신 오류가 회차에 번짐 | 액면분할 때 저장 일봉 전체 갱신 | 낮음 |

사용자 선택: **C** (2026-12-17).

### 2.1 Component Diagram

```
MarketAnalysisTicker (기존, 30초)
 ├─ RoundScheduler.tick            (기존)
 └─ OutcomeScheduler.tick          (신규, 별도 try)
        └─ OutcomeUpdater.run
             ├─ OutcomeStore               대상 조회 · 저장 · 실행 기록
             ├─ IndexChartService.ensure_confirmed   지수 확정 일봉 꼬리 적재
             ├─ MarketTools(KIS)           get_price_history · get_sector_info
             └─ domain/outcome.py          기준일 · 보정 · 측정

GET  /decisions/outcome-stats → OutcomeQueries → domain/outcome_stats.py
GET  /decisions               → 기존 응답 + outcome 키
POST /outcomes/run-now        → OutcomeScheduler.run_now
```

### 2.2 갱신 흐름

```
1. 선점          ma_outcome_run 에 실행 행 추가 (UNIQUE 로 중복 실행 차단)
2. 대상          kind='buy' ∧ 판단가 있음 ∧ (결과 행 없음 또는 status='tracking')
                 없으면 done 으로 끝낸다
3. 지수          ensure_confirmed(가장 이른 판단일 − 10일) → 거래일 목록 = KOSPI 봉 날짜
                 두 지수의 마지막 날이 다르거나 조회 실패면 실행 전체를 failed 로 끝낸다
4. 기준일        base_date(판단 시각, 거래일 목록). 아직 정할 수 없으면 이번에는 건너뛴다
5. 시장          저장된 board → 리포트 header_facts.sector.board → get_sector_info(100종목씩)
6. 종목별        동시 3종목, 종목마다 시간 상한
                 일봉 1회(+필요하면 원주가 1회) → measure → 한 트랜잭션으로 저장
7. 마감          건수·실패 종목을 실행 기록에 남기고 선점을 푼다
```

- 이미 최근 확정 거래일까지 반영된 종목(`last_day` = 최근 거래일)은 KIS 를 부르지 않는다. 휴장일 실행과 같은 날 재실행은 실패분만 다시 시도한다.
- 5단계가 필요한 이유: 로컬 매수 판단 113건 중 30건은 리포트에 시장 구분이 없다. `index_for_board` 는 모르는 종목을 코스피로 보므로 **여기서는 쓰지 않는다**. 끝까지 모르면 초과 수익률만 비운다.

### 2.3 Dependencies

| 모듈 | 의존 |
|---|---|
| `domain/outcome.py` | 표준 라이브러리, `round.KST_OFFSET` |
| `domain/outcome_stats.py` | `outcome`, `entry_diagnostics.normalize_reason`, `shadow_review.DEVICES`·`SAMPLE_MIN` |
| `application/outcome_updater.py` | 포트(`OutcomeStore`·`IndexBars`·`MarketTools`·`SettingReader`), `bounded` |
| `application/outcome_scheduler.py` | `OutcomeUpdater`, `OutcomeStore`, `RoundStore.any_running` |
| `application/outcome_queries.py` | `OutcomeStore`, `SettingReader` |
| `infrastructure/outcome_repository.py` | 모델, 도메인 값 타입 (application import 금지 — 격리 계약 I5) |

---

## 3. Data Model

### 3.1 측정 — `src/domain/market_analysis/outcome.py`

```python
HORIZONS = (5, 10, 20)
MARKET_OPEN = time(9, 0)

class HorizonState(StrEnum): OK = "ok"; HALTED = "halted"      # 아직이면 None
class Reach(StrEnum): TARGET = "target"; STOP = "stop"; BOTH = "both"; NONE = "none"

@dataclass(frozen=True)
class DayBar:       day: date; high: Decimal; low: Decimal; close: Decimal; volume: int | None

@dataclass(frozen=True)
class Subject:      # 측정 대상 판단
    decision_id: int; symbol: str; decided_at: datetime
    price: Decimal; target: Decimal | None; stop: Decimal | None

@dataclass(frozen=True)
class HorizonResult: state: HorizonState | None; ret: Decimal | None
                     excess: Decimal | None; high: Decimal | None; low: Decimal | None

@dataclass(frozen=True)
class Outcome:      base_date: date; factor: Decimal; horizons: dict[int, HorizonResult]
                    reach: Reach | None; reach_date: date | None; done: bool

def base_date(decided_at_utc, trading_days) -> date | None
def adjust_factor(adjusted_close, raw_close) -> Decimal
def measure(subject, base, factor, bars, index_closes, trading_days) -> Outcome
```

규칙:

| 항목 | 규칙 |
|---|---|
| 기준일 | 판단 시각을 KST 로 바꾼 날짜. 09:00 전이면 하루 앞당긴다. 그 날짜 이하의 마지막 거래일이 D0 |
| 기준일 보류 | 거래일 목록의 마지막 날이 그 날짜보다 앞이면 `None`. 오늘 봉이 확정되기 전에 어제를 D0 로 잘못 잡는 것을 막는다 |
| N거래일 | 거래일 목록에서 D0 다음부터 N번째. 목록에 없으면 상태 `None`(대기) |
| 거래정지 | N번째 날의 종목 봉이 없거나 거래량이 0 이면 `halted`, 값은 모두 비운다 |
| 보정 비율 | D0 수정 종가 ÷ D0 원주가 종가. 기준가·목표가·손절가에 곱한다 |
| 수익률 | N번째 종가 ÷ (판단가 × 비율) − 1, % |
| 최고·최저 | D0 다음 날부터 N번째 날까지 거래된 봉의 고가 최댓값·저가 최솟값, 같은 기준가 대비 % |
| 초과 수익률 | 수익률 − (N번째 날 지수 종가 ÷ D0 지수 종가 − 1). 시장을 모르면 비운다 |
| 도달 | 목표가 > 판단가 > 손절가일 때만 판정. 20거래일 안에 먼저 닿은 쪽, 같은 날이면 `both`, 20거래일까지 없으면 `none`. 판정 전이거나 조건이 안 맞으면 비운다 |
| 완료 | 20거래일 상태가 정해지면 `done` |

비율은 % 단위 소수 4자리로 저장하고, API 는 2자리로 낸다.

### 3.2 집계 — `src/domain/market_analysis/outcome_stats.py`

```python
@dataclass(frozen=True)
class OutcomeRow:   # 판단 + 결과 (집계 입력)
    decision_id, symbol, name, created_at, base_date, decision, score, regime,
    provisional, gate, signals, horizons, reach

def dedupe(rows) -> list[OutcomeRow]           # (symbol, base_date) 마다 마지막 판단
def summarize_outcomes(rows, *, horizon, setting) -> dict
```

그룹 하나의 값(`Group`):

| 키 | 뜻 |
|---|---|
| `n` / `raw_n` | 묶은 뒤 건수 / 원래 건수 |
| `avg` · `median` | 수익률 평균·중앙값(%) |
| `up_rate` | 수익률이 0 보다 큰 비율(%) |
| `excess_n` · `excess_avg` · `excess_median` | 초과 수익률을 아는 건수·평균·중앙값 |
| `sample_short` | `n < 20` |

- 고른 기간의 상태가 `ok` 인 행만 그룹에 넣는다. 중복 묶기를 먼저 하고 `ok` 여부를 본다.
- `n = 0` 이면 비율·평균은 모두 `null`.

그룹 나누기:

| 축 | 구분 | 비고 |
|---|---|---|
| 판단 | 진입 · 보류 | |
| 보류 사유 | `gate.reasons` 를 `normalize_reason` 으로 정리한 코드 | 보류만. 사유마다 세고, 그 사유 하나뿐인 건수를 `only_n` 으로. 에이전트 보류(`DECISION_SKIP`)가 같이 붙은 것은 빼고 본다(`after_score` 와 같은 기준) |
| 신호 | `ma_report.signals[].rule` 7종 | 신호마다 센다 |
| 손익비 | 값 없음 · 1 미만 · 1~1.5 · 1.5~2 · 2~3 · 3 이상 | 아래쪽 경계 포함. 로컬 분포 40·51·9·3·4·6 |
| 점수 | 점수값별 · 점수 없음 | |
| 체제 | 기록된 체제 | |
| 판단 장치 | 게이트 5종의 `would_block` 참 · 거짓 | 기록이 없거나 오류인 행은 양쪽 모두에서 뺀다 |

장치 목록은 `DEVICES` 에서 `kind is GATE` 로 고른다. 새 게이트가 생기면 자동으로 포함된다.

놓친 기회·회피한 손실은 보류 행마다 확정된 가장 긴 기간의 수익률을 쓴다. 양수 상위 5건, 음수 하위 5건이며 기간을 함께 낸다.

### 3.3 Database Schema

마이그레이션 1건(테이블 2개). 번호는 착수 시점의 다음 번호로 정한다(현재 master 기준 V122). FK·CHARSET COLLATE 지정 없음, COMMENT 에 쉼표 없음(`docs/wiki/backend/db/mysql-fk-collation.md`).

```sql
CREATE TABLE ma_decision_outcome (
    decision_id   BIGINT        NOT NULL COMMENT '판단 ID (ma_decision)',
    symbol        VARCHAR(16)   NOT NULL COMMENT '종목 코드',
    base_date     DATE          NOT NULL COMMENT '기준 거래일 D0 (KST)',
    base_price    DECIMAL(14,2) NOT NULL COMMENT '판단가 (보정 전)',
    board         VARCHAR(8)    NULL COMMENT '시장 kospi|kosdaq (모르면 NULL)',
    raw_close     DECIMAL(14,2) NULL COMMENT 'D0 원주가 종가 (첫 측정 때 고정)',
    adjust_factor DECIMAL(18,8) NOT NULL DEFAULT 1 COMMENT '수정주가 보정 비율',
    last_day      DATE          NULL COMMENT '반영한 마지막 확정 거래일',
    state_5  VARCHAR(8) NULL COMMENT '5거래일 상태 ok|halted (NULL 은 대기)',
    ret_5    DECIMAL(12,4) NULL COMMENT '5거래일 수익률 %',
    excess_5 DECIMAL(12,4) NULL COMMENT '5거래일 지수 대비 %p',
    high_5   DECIMAL(12,4) NULL COMMENT '5거래일 기간 최고 %',
    low_5    DECIMAL(12,4) NULL COMMENT '5거래일 기간 최저 %',
    -- 10 · 20 도 같은 5열
    reach         VARCHAR(8)    NULL COMMENT '먼저 닿은 쪽 target|stop|both|none',
    reach_date    DATE          NULL COMMENT '닿은 거래일',
    status        VARCHAR(16)   NOT NULL COMMENT 'tracking|done|excluded',
    status_reason VARCHAR(32)   NULL COMMENT '제외 사유 코드',
    created_at    DATETIME      NOT NULL COMMENT '생성 시각 (UTC)',
    updated_at    DATETIME      NOT NULL COMMENT '갱신 시각 (UTC)',
    PRIMARY KEY (decision_id),
    KEY ix_ma_outcome_status (status),
    KEY ix_ma_outcome_symbol (symbol, base_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='시장 분석 매수 판단 사후 성과';

CREATE TABLE ma_outcome_run (
    id           BIGINT      NOT NULL AUTO_INCREMENT COMMENT '실행 ID',
    run_trigger  VARCHAR(16) NOT NULL COMMENT 'auto|manual',
    auto_date    DATE        NULL COMMENT '자동 실행 날짜 (하루 1회 보장)',
    active_key   VARCHAR(8)  NULL COMMENT '실행 중이면 active (동시 실행 차단)',
    status       VARCHAR(16) NOT NULL COMMENT 'running|done|partial|failed|abandoned',
    last_day     DATE        NULL COMMENT '반영한 마지막 확정 거래일',
    targets      INT         NOT NULL DEFAULT 0 COMMENT '대상 판단 수',
    saved        INT         NOT NULL DEFAULT 0 COMMENT '저장한 판단 수',
    failures     JSON        NULL COMMENT '실패 종목과 사유 코드',
    error        VARCHAR(64) NULL COMMENT '실행 전체 실패 코드',
    started_at   DATETIME    NOT NULL COMMENT '시작 시각 (UTC)',
    finished_at  DATETIME    NULL COMMENT '종료 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_ma_outcome_run_auto (auto_date),
    UNIQUE KEY uq_ma_outcome_run_active (active_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='시장 분석 사후 성과 갱신 실행 기록';
```

회차 테이블(`ma_round`)을 함께 쓰지 않는 이유는 회차 목록·마지막 회차·상한 계산에 갱신 기록이 섞이기 때문이다.

### 3.4 실행 선점

| 상황 | 처리 |
|---|---|
| 여러 서버가 동시에 자동 시작 | `auto_date` 또는 `active_key` UNIQUE 위반 → 한 곳만 성공 |
| 수동 실행 중 자동 시각 도래 | `active_key` 위반. 오늘 자동 기록이 없으면 다음 틱에서 다시 시도 |
| 정상 종료·실패 종료 | `active_key` 를 비운다. 자동은 `auto_date` 를 남겨 그날 다시 시작하지 않는다 |
| 서버가 실행 중 꺼짐 | 전체 상한 + 2분이 지난 `running` 행을 `abandoned` 로 바꾸고 두 키를 모두 비운다. 그날 다시 시작할 수 있다 |

종료 처리는 `status='running'` 인 행만 바꾼다. 회수된 실행이 뒤늦게 끝나도 새 실행의 선점을 풀지 않는다.

### 3.5 액면분할 보정

| 경우 | 원주가 종가를 얻는 방법 |
|---|---|
| D0 가 최근 확정 거래일 | 수정 종가와 원주가 종가가 같다. 받은 봉의 종가를 `raw_close` 로 저장(추가 조회 없음) |
| 첫 측정인데 D0 가 더 과거(과거분 채우기, 하루 이상 건너뜀) | `adjusted=false` 로 1회 더 조회해 저장 |
| 이후 실행 | 저장된 `raw_close` 사용 |

비율이 1 이 아니면 목록 응답에 `adjusted: true` 로 표시한다. KIS 수정주가는 현금 배당을 반영하지 않으므로 배당락은 하락으로 나온다(한계, 화면 안내에는 넣지 않고 문서에만 남긴다).

---

## 4. API Specification

### 4.1 Endpoint List

| Method | Path | 권한 | 변경 |
|---|---|---|---|
| GET | `/api/v1/market-analysis/decisions/outcome-stats` | 보기 | 신규 |
| POST | `/api/v1/market-analysis/outcomes/run-now` | 관리 | 신규 |
| GET | `/api/v1/market-analysis/decisions` | 보기 | 항목에 `outcome` 추가 |

`gate-stats` 응답은 바꾸지 않는다(D-3).

### 4.2 `GET /decisions/outcome-stats`

쿼리: `period=30d|90d|all`(기본 90d) · `horizon=5|10|20`(기본 5) · `regime` · `include_provisional`(기본 true)

```json
{
  "period": "90d", "since": "2026-09-18T10:00:00+00:00", "horizon": 5,
  "filters": {"regime": null, "include_provisional": true},
  "sample_min": 20,
  "coverage": {"decisions": 113, "no_price": 4, "deduped": 100,
               "measured": 85, "waiting": 14, "halted": 1, "excluded": 0},
  "overall": {"key": "all", "n": 85, "raw_n": 91, "avg": 1.2, "median": -0.8,
              "up_rate": 44.7, "excess_n": 83, "excess_avg": 0.4,
              "excess_median": -0.5, "sample_short": false},
  "by_decision": [], "by_reason": [{"key": "RR_BELOW_MIN", "only_n": 3}],
  "by_signal": [], "by_rr": [], "by_score": [], "by_regime": [],
  "devices": [{"id": "distribution", "mode": "shadow", "blocked": {}, "clear": {}}],
  "reach": {"target": 5, "stop": 9, "both": 0, "none": 0, "waiting": 40, "no_levels": 31},
  "missed": [{"decision_id": 1, "symbol": "000000", "name": "…", "base_date": "2026-11-26",
              "horizon": 10, "return_pct": 18.4, "excess_pct": 15.1, "reasons": ["SCORE_BELOW_MIN"]}],
  "avoided": [],
  "run": {"running": false, "last": {"status": "done", "trigger": "auto", "last_day": "2026-12-16",
          "targets": 109, "saved": 109, "failed": 0, "error": null, "finished_at": "…"},
          "as_of": "2026-12-16"}
}
```

- 숫자는 예시다. `by_*` 항목은 모두 `Group` 모양이며 `n` 큰 순서(손익비·점수는 구간 순서).
- `coverage` 의 `measured + waiting + halted + excluded = deduped`. 결과 행이 아직 없는 판단은 `waiting` 이다.
- 결과 행이 없는 판단은 기준일을 모르므로 묶기 키로 판단일(KST)을 쓴다.
- `by_regime` 만 체제 필터 적용 전 기준이다(기존 `gate-stats` 와 같은 방식).
- `period=all` 이면 `since` 는 `null`.
- `run.running` 은 실행 기록 테이블에서 읽는다(다른 서버의 실행도 보인다). 상한 + 2분이 지난 `running` 행은 실행 중으로 보지 않는다. `run.last` 는 끝난 실행 중 가장 최근 것이다. `run.as_of` 는 저장된 결과가 반영한 가장 최근 거래일이며, 카드의 "종가 기준" 날짜는 이 값을 쓴다(마지막 실행이 실패해도 남는다).
- 화면은 `include_provisional` 을 보내지 않고 기본값만 쓴다.

### 4.3 `POST /outcomes/run-now`

| 응답 | 조건 |
|---|---|
| 202 `{"run_id": 12}` | 시작됨. 결과는 `outcome-stats` 의 `run` 으로 확인 |
| 409 `MA_OUTCOME_RUNNING` | 갱신이 이미 실행 중 |
| 409 `MA_ROUND_RUNNING` | 회차 실행 중 (기존 코드 재사용) |

자동 분석 스위치·요일·시각과 무관하다. 장중에 실행하면 전 거래일까지 확정된 값만 반영한다.

### 4.4 `GET /decisions` 의 `outcome`

```json
"outcome": {"status": "tracking", "horizon": 10, "return_pct": -3.2, "excess_pct": -1.1,
            "high_pct": 4.0, "low_pct": -6.3, "reach": "stop", "base_date": "2026-11-27", "adjusted": false, "halted": false}
```

- 가장 긴 `ok` 기간의 값. 확정된 기간이 없으면 `horizon` 과 값은 `null`(화면에 '대기').
- `halted` 는 마지막으로 정해진 기간이 거래정지라는 뜻이다. 값이 없을 때 화면에 '거래정지'로 쓴다. 제외(`excluded`)면 값을 내지 않고 화면에는 '-'.
- 결과 행이 없거나 매도 판단이면 `outcome` 은 `null`. 손익비는 기존 `gate.rr` 를 쓴다.
- 페이지의 판단 ID 로 한 번 더 조회해 붙인다. 이 조회가 실패하면 경고를 남기고 `null` 로 두어 목록은 그대로 나온다.

---

## 5. UI/UX Design

### 5.1 Screen Layout — 관심종목 탭

```
[오늘][7일][30일]
┌ 미진입 사유 (기존) ─────────────────────────────┐
└──────────────────────────────────────────────┘
┌ 판단 후 성과 (신규) ────────────────────────────┐
│ 기간 [최근 30일|최근 90일|전체 기간]  측정 [5|10|20거래일]  체제 ▾   [지금 갱신] │
│ 측정 85 · 대기 14 · 거래정지 1 · 2026-12-16 종가 기준            │
│ 전체  중앙값 -0.8%  평균 +1.2%  상승 45%  지수 대비 -0.5%p       │
│ 기준 [보류 사유|신호|손익비|점수|체제]                            │
│ ┌ 구분 · 건수 · 중앙값 · 평균 · 상승 비율 · 지수 대비(중앙값) ┐   │
│ 판단 장치: 장치 · 모드 · 막힘 대상(건수·중앙값) · 해당 없음(건수·중앙값) │
│ 놓친 기회 5 │ 회피한 손실 5                                      │
│ 안내 문장                                                        │
└──────────────────────────────────────────────┘
관심종목 표: … 손절가 · 손익비(신규) · 판단 후(신규) · 체제 · 리포트
```

### 5.2 동작

- 카드는 탭의 기간 버튼과 별개로 자기 기간을 가진다. 탭 기본값 7일에는 결과가 거의 없기 때문이다. 버튼 이름은 탭의 '30일'과 겹치지 않게 '최근 30일'·'최근 90일'·'전체 기간'으로 둔다.
- 전체 요약 아래에 진입·보류 각각의 요약 한 줄과 목표·손절 도달 건수 한 줄을 둔다.
- 5개 축은 한 번에 하나만 표로 보인다(기본 보류 사유). 응답은 한 번에 받으므로 축을 바꿔도 다시 요청하지 않는다.
- '지금 갱신'은 관리 권한에만 보인다. 실행 중이면 '갱신 중'으로 비활성화하고 5초마다 다시 조회한다. 끝나면 관심종목 목록도 갱신한다.

### 5.3 Component List

| 컴포넌트 | 위치 | 역할 |
|---|---|---|
| `OutcomeCard` | `pages/MarketAnalysisPage/OutcomeCard.tsx` | 필터·요약·축 선택·갱신 버튼 |
| `OutcomeTables` | `pages/MarketAnalysisPage/OutcomeTables.tsx` | 그룹 표·장치 비교 표·놓친 기회/회피한 손실 |
| `WatchlistTab` | 기존 | 카드 배치, 손익비·판단 후 열, `canManage` 전달 |

### 5.4 Page UI Checklist

#### 관심종목 탭

- [ ] 카드 제목 '판단 후 성과', 기간 3개·측정 기간 3개 버튼, 체제 선택
- [ ] 측정·대기·거래정지 건수와 마지막 반영 거래일
- [ ] 전체 요약: 중앙값·평균·상승 비율·지수 대비
- [ ] 축 5개 전환, 사유 표에는 '이 사유만' 건수 열
- [ ] 20건 미만 행에 '표본 부족'
- [ ] 장치 5종의 막힘 대상·해당 없음 비교
- [ ] 놓친 기회·회피한 손실: 종목명·기간(예: '10거래일')·수익률·사유
- [ ] 관리 권한에만 '지금 갱신', 마지막 실행이 실패·일부 실패면 사유 표시
- [ ] 표의 손익비(소수 2자리, 없으면 '-')
- [ ] 표의 '판단 후': `-3.2% (10거래일)` / '대기' / '거래정지' / 판단가 없으면 '-'
- [ ] 안내 문장: "판단가 대비 종가 기준입니다. 지수 대비는 판단일 지수 종가로 계산한 근사치입니다. 측정 기간이 겹치는 판단이 많으니 중앙값과 건수를 함께 보십시오."

---

## 6. Error Handling

| 상황 | 처리 | 코드 |
|---|---|---|
| KIS 서버·실행 사용자 미설정 | 실행 failed | `KIS_NOT_CONFIGURED` |
| 지수 조회 실패, 두 지수의 마지막 날이 다름 | 실행 failed. 저장된 결과는 그대로 | `INDEX_UNAVAILABLE` |
| 종목 일봉 실패·빈 응답·잘린 응답 | 그 종목만 실패. 다음 실행에서 재시도 | 도구 오류 코드 · `EMPTY_BARS` · `TRUNCATED` |
| 종목 시간 상한 초과 | 그 종목만 실패 | `STOCK_TIMEOUT` |
| 전체 시간 상한 초과 | 끝난 종목까지 저장, 실행 partial | `RUN_TIMEOUT` |
| 봉은 왔는데 D0 봉이 없음 | `status='excluded'` | `NO_BASE_BAR` |
| 시장 조회 실패 | 초과 수익률만 비우고 다음 실행에서 재시도. 20거래일이 확정돼도 시장을 모르면 끝내지 않고 5거래일 더 찾은 뒤 끝낸다 | 경고 로그 |
| D0 원주가 종가 없음 | 그 종목 전체가 그 실행에서 실패(같은 종목의 다른 판단 포함). 다음 실행에서 재시도 | `RAW_CLOSE_MISSING` |
| 예상하지 못한 예외 | 실행 failed 또는 그 종목만 실패 | `UNEXPECTED` |
| 틱에서 예외 | 기록만 하고 루프 계속. 회차 틱과 `try` 를 나눈다 | — |

- 빈 응답을 거래정지로 보지 않는다. 거래정지 판정은 다른 날짜의 봉이 정상으로 왔을 때만 한다.
- 실패한 종목의 기존 결과 값은 지우지 않는다.
- 종목의 최근 거래일 봉만 없으면 그 실행에서는 하루 전까지만 측정한다. 늦게 들어온 봉을 거래정지나 제외로 굳히지 않기 위해서이며, 다음 거래일에도 없으면 그때 정한다.

---

## 7. Security Considerations

- 조회는 `require_view`, 수동 실행은 `require_manage`.
- KIS 호출은 기존 `MarketTools` 와 설정의 실행 사용자를 쓴다. 새 도구 허용이나 자격 증명은 없다.
- 로그·실행 기록에는 종목 코드와 오류 코드만 남긴다.

---

## 8. Test Plan

### 8.1 Test Scope

| 층 | 파일 | 범위 |
|---|---|---|
| 도메인 | `test_outcome.py` | M1~M8 |
| 도메인 | `test_outcome_stats.py` | S1~S7 |
| 저장소 | `test_outcome_repository.py` | R1~R5 |
| 응용 | `test_outcome_updater.py` · `test_outcome_scheduler.py` | U1~U9 · C1~C6 |
| 응용 | `test_outcome_queries.py` · `test_queries.py` 에 추가 | A1(응답 모양) · A4 · A5 |
| API | `test_market_analysis_api.py` 에 추가 | A1(인자·422) · A2 · A3 |
| 프론트 | `outcomeCard.test.tsx` · `WatchlistTab` 테스트 | F1~F7 |

### 8.2 백엔드 사례

| ID | 사례 | 확인 |
|---|---|---|
| M1 | 평일 장중·휴장일·08:59·09:00 판단 | 기준일 |
| M2 | 거래일 목록이 판단일보다 앞에서 끝남 | 기준일 없음 |
| M3 | D0 이후 4·5·10·19·20거래일 | 상태와 값의 경계 |
| M4 | N번째 날 봉 없음 / 거래량 0 | `halted`, 값 없음 |
| M5 | 최고·최저 | D0 봉 제외, N번째 날 포함 |
| M6 | 1→5 액면분할 전후 | 수익률·목표·손절 판정이 분할 전 기준과 같음 (SC-2) |
| M7 | 목표 먼저·손절 먼저·같은 날·미도달·가격 순서 오류 | `reach` |
| M8 | 시장 모름 | 초과 수익률만 없음 |
| S1 | 같은 종목·같은 기준일 3건 | 마지막 1건, `raw_n` 3 |
| S2 | 복수 사유·단독 사유 | 사유마다 집계, `only_n` |
| S3 | 건수 0·19·20, 짝수·홀수 중앙값 | 표본 부족·중앙값 |
| S4 | 손익비 경계 1·1.5·2·3, 값 없음 | 구간 |
| S5 | 장치 기록 없음·오류·참·거짓 | 양쪽 그룹 |
| S6 | 놓친 기회·회피한 손실 | 가장 긴 기간, 부호, 5건 제한 |
| S7 | 건수 합 | `measured + waiting + halted + excluded = deduped` |
| R1 | 동시 선점 2회 | 1회만 성공 |
| R2 | 끝난 자동 실행 후 같은 날 자동 / 수동 | 거절 / 허용 |
| R3 | 오래된 `running` 회수 | 두 키 비움, 늦은 종료가 새 실행에 영향 없음 |
| R4 | 같은 결과 두 번 저장 | 행 수·값 동일, `raw_close` 고정 |
| R5 | 대상 조회 | 매도·판단가 없음·done·excluded 제외 |
| U1 | 한 종목 여러 판단 | 일봉 조회 1회 |
| U2 | 두 번 실행 | 값 동일, 두 번째는 일봉 조회 0회 (SC-3) |
| U3 | 한 종목 실패 | 나머지 저장, 다음 실행에서 채움 (SC-3) |
| U4 | 원주가 추가 조회 조건 | §3.5 표 세 경우 |
| U5 | 장중 봉 포함 응답 | 계산·저장에 쓰이지 않음 |
| U6 | 지수 실패·지수 날짜 불일치 | 실행 failed, 저장 없음 |
| U7 | 종목·전체 시간 상한 | 부분 저장, partial |
| U8 | 시장 조회 순서 | 저장값 → 리포트 → 도구, 실패 시 초과만 없음 |
| U9 | KIS 미설정 | failed, 도구 호출 0 |
| C1 | 18:59·19:00·주말 | 시작 여부 |
| C2 | `enabled=0` | 시작함 (SC-4) |
| C3 | 회차 실행 중 | 선점하지 않고 다음 틱에서 다시 시도 |
| C4 | 오늘 자동 실행 완료 | 시작하지 않음 |
| C5 | 갱신 틱 예외 | 회차 틱은 계속, 반대도 같음 |
| C6 | 종료(`stop`) | 작업 취소, 실행 기록 `abandoned` |
| A1 | `outcome-stats` 응답 모양·잘못된 `horizon` | 200 / 422 |
| A2 | 수동 실행 | 202 / 409 두 종류 |
| A3 | 권한 | 보기 권한은 조회만, 실행 403 |
| A4 | `/decisions` 기존 키 | 불변 + `outcome` |
| A5 | 결과 조회 실패 | 목록 200, `outcome` null |

### 8.3 프론트 사례

F1 요약·건수 표시 · F2 축 전환(재요청 없음) · F3 표본 부족 · F4 측정 기간 변경 요청 · F5 갱신 버튼 권한·409 문구·실행 중 비활성 · F6 목록 열(값·대기·거래정지·'-') · F7 빈 결과·오류.

### 8.4 실측

| ID | 내용 | 대응 |
|---|---|---|
| E1 | 로컬 과거분 채우기 1회. 2026-12-16 종가 기준 예상: 10거래일 67건 · 5거래일만 24건 · 대기 18건 (합 109) | SC-5 |
| E2 | 무작위 5건을 KIS 일봉으로 직접 계산해 비교 | SC-5 |
| E3 | 거래정지 종목의 KIS 일봉 모양(봉 없음 / 거래량 0) 확인 | M4 의 전제 |
| E4 | 화면에서 값·대기·표본 부족 확인 (서버는 사용자가 기동) | SC-8 |

20거래일 값은 2026-12-24 무렵부터 나온다. 그 전에는 테스트로만 확인한다.

---

## 9. Clean Architecture

| 층 | 파일 | 규칙 |
|---|---|---|
| Domain | `outcome.py` · `outcome_run.py` · `outcome_stats.py` | 표준 라이브러리와 자기 패키지만 (I3) |
| Application | `outcome_updater.py` · `outcome_scheduler.py` · `outcome_queries.py` · `ports.py` | 포트로만 접근 (I4) |
| Infrastructure | `outcome_repository.py` · `models.py` · `ticker.py` | application import 금지 (I5) |
| Interface | `market_analysis_router.py` · `market_analysis_di.py` | 조립은 DI 한 곳 |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, 주석 `Design Ref: ma-outcome-tracking §n`.
- 시각은 UTC naive 저장, 날짜 판단은 `RoundSchedulePolicy.to_kst`.
- 프론트 상수·라벨은 `src/types/marketAnalysis.ts`, 컴포넌트 파일에서 런타임 상수 export 금지, prettier 금지.

| 설정(`config.py`) | 기본값 | 용도 |
|---|---|---|
| `ma_outcome_max_s` | 900 | 갱신 전체 상한 |
| `ma_outcome_stock_max_s` | 60 | 종목별 상한 |

시작 시각(19:00 KST)과 동시 조회 수(3)는 코드 상수다. 19:00 은 KIS 일봉이 18:00 에 확정되고 로컬 마지막 회차가 18:10 이어서 정했다. 마감 회차가 길어지면 끝난 뒤 시작한다. 그날 시작하지 못하면 다음 거래일 실행이 빠진 날까지 함께 채운다.

`MARKET_ANALYSIS_TICKER_ENABLED=false` 인 서버에서는 자동 실행이 없고 수동 실행만 된다.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V122__create_ma_decision_outcome.sql            (신규, 번호 재확인)
  src/domain/market_analysis/outcome.py                        (신규)
  src/domain/market_analysis/outcome_run.py                    (신규 — 대상·저장 값·실행 결과·시작 시각)
  src/domain/market_analysis/outcome_stats.py                  (신규)
  src/application/market_analysis/ports.py                     (OutcomeStore·IndexBars)
  src/application/market_analysis/outcome_updater.py           (신규)
  src/application/market_analysis/outcome_scheduler.py         (신규)
  src/application/market_analysis/outcome_queries.py           (신규)
  src/application/market_analysis/index_chart.py               (ensure_confirmed)
  src/application/market_analysis/queries.py                   (decisions 에 outcome)
  src/infrastructure/market_analysis/models.py                 (모델 2개)
  src/infrastructure/market_analysis/outcome_repository.py     (신규)
  src/infrastructure/market_analysis/ticker.py                 (두 번째 스케줄러)
  src/api/market_analysis_di.py · routes/market_analysis_router.py · config.py
idt_front/
  src/constants/api.ts · src/lib/queryKeys.ts
  src/types/marketAnalysis.ts · src/services/marketAnalysisService.ts
  src/hooks/useMarketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/OutcomeCard.tsx · OutcomeTables.tsx   (신규)
  src/pages/MarketAnalysisPage/WatchlistTab.tsx · index.tsx
```

기존 코드에서 주의할 점:

- `IndexChartService.ensure_confirmed(since, request_id)` 는 5분 캐시를 보지 않고 기존 잠금 안에서 꼬리만 받는다. `chart()` 는 올해 1월 1일부터만 채우므로, 연말 판단을 연초에 측정하려면 `since` 를 받아야 한다.
- `MarketAnalysisTicker` 는 두 번째 스케줄러를 선택 인자로 받는다. 없으면 지금과 동작이 같다.

### 11.2 Implementation Order

1. [x] `outcome.py` (M1~M8)
2. [x] `outcome_stats.py` (S1~S7)
3. [x] 마이그레이션·모델·저장소 (R1~R5)
4. [x] `ensure_confirmed`·`OutcomeUpdater` (U1~U9)
5. [x] `OutcomeScheduler`·틱·DI·설정 (C1~C6)
6. [x] 조회·라우터 (A1~A5), 시장 분석 기존 테스트 묶음
7. [x] 프론트 타입·훅·카드·목록 열 (F1~F7)
8. [ ] 로컬 마이그레이션 적용과 과거분 채우기, 화면 확인 (E1~E4) — E1~E3 완료(2026-12-22), E4 화면 확인 남음

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 측정·집계 | `module-1` | `outcome.py`, `outcome_stats.py` | 10 |
| 저장·갱신 | `module-2` | 마이그레이션, 저장소, 갱신 작업, 스케줄러, 틱 | 16 |
| API | `module-3` | 집계 조회, 수동 실행, 목록 `outcome` | 8 |
| 프론트 | `module-4` | 카드, 표, 목록 열 | 12 |
| 실측 | `module-5` | 과거분 채우기, 대조, 화면 확인 | 6 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3,module-4` |
| 3 | `--scope module-5` |

### 11.4 배포 순서

마이그레이션 → 백엔드 → 프론트 → '지금 갱신' 1회(과거분 채우기). MCP 서버 변경은 없다.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-17 | 초안 — C안(사용자 결정), 테이블 2개, 19:00 자동 실행과 UNIQUE 선점, 원주가 종가 저장 방식의 보정, 집계 API 1개, Plan 과 다른 점 4가지(D-1~D-4) | 배상규 |
| 0.2 | 2026-12-17 | Do 반영(module-1·2) — (1) 갱신 작업 값 타입을 `outcome_run.py` 로 분리 (2) 최근 봉만 늦은 종목은 하루 기다림(테스트로 확인) (3) `only_n` 은 에이전트 보류를 빼고 판정, `reach` 에 `no_levels` 추가 (4) 가격 열은 기존 `ma_decision` 과 같은 DECIMAL(14,2) (5) `ensure_confirmed` 는 저장분이 시작일보다 12일 넘게 뒤에서 시작하면 앞쪽부터 다시 받음 (6) 수동 갱신도 멈추도록 앱 종료에서 `outcomes.stop()` 호출 (7) 백엔드 관련 테스트 1,614 passed. 실제 MySQL 적용과 KIS 실호출은 module-5 | 배상규 |
| 0.3 | 2026-12-18 | Do 반영(module-3·4) — (1) 조회 포트 `OutcomeReader` 추가, `OutcomeRepository` 가 구현 (2) 목록 `outcome` 에 `halted` 추가 (3) `run` 은 실행 기록 테이블 기준 (4) 카드 기간 버튼 이름 변경, 진입·보류 요약과 도달 건수 줄 추가 (5) `MarketDecision.outcome` 은 선택 필드(이전 응답 호환) (6) 백엔드 관련 테스트 1,637 passed, 프론트 시장 분석 화면 138 passed + 관련 34 passed. 화면 실확인과 실데이터는 module-5 | 배상규 |
| 0.4 | 2026-12-22 | 실측(module-5, 로컬) — (1) V122 로컬 적용 (2) E1: 수동 갱신 1회 약 90초, 대상 109건(매수 113건 중 판단가 없는 4건 제외) 전부 저장·실패 0. 2026-12-21 종가 기준 10거래일 82 · 5거래일만 18 · 대기 9. 보정 비율 1 이 아닌 건 0, 시장 모름 0 (3) 한 번 더 실행하면 저장 0건, 값 합계 동일 (4) E2: 종목이 다른 무작위 5건을 KIS 일봉으로 따로 계산해 5·10거래일 수익률·지수 대비·최고·최저 20개 값 모두 일치 (5) E3: 거래정지 구간(009410, 2024-03-14~)은 봉이 빠지지 않고 거래량 0 · 시가=고가=저가=종가 인 봉으로 온다 — `measure` 의 거래량 0 제외 규칙이 맞는 전제. 재개일부터 거래량이 다시 찍힌다 (6) 목록 `outcome` 응답 확인. E4 화면 확인은 서버 기동 뒤 | 배상규 |
| 0.5 | 2026-12-22 | 분석 반영(Act-1) — (1) `run.as_of` 추가, 카드 날짜가 이 값을 쓴다 (2) 시장을 모르는 판단은 20거래일 뒤 5거래일까지 끝내지 않고 다시 찾는다(`BOARD_RETRY_DAYS`) (3) 자동 분석이 꺼진 설정에서 갱신이 도는 테스트 추가(C2) (4) §6 에 `RAW_CLOSE_MISSING`·`UNEXPECTED` 와 종목 단위 실패 명시 (5) 화면은 `include_provisional` 기본값만 사용 (6) 문서와 다른 채로 둔 것: `OutcomeRow` 는 `provisional` 대신 가격·상태 필드를 들고 잠정 판단 필터는 SQL 에서 한다, `outcome_stats` 는 `setting`·`KST_OFFSET` 을, `outcome_queries` 는 `STALE_SLACK_S` 를 쓴다, F6 테스트는 `outcomeCard.test.tsx` 에 있다 (7) 백엔드 관련 테스트 1,641 passed, 카드 테스트 13 passed | 배상규 |
