# ma-candidate-selection Design Document

> **Summary**: 선별 규칙과 통계는 순수 함수로, DB·KIS 조회는 얇은 층으로 나눈 측정 스크립트. 회차에는 순위 거래량을 저장하는 열 하나(V126)만 더한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-29
> **Status**: Draft
> **Planning Doc**: [ma-candidate-selection.plan.md](../../01-plan/features/ma-candidate-selection.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 종목 선별 순서가 결과에 도움이 되는지 모르고, 고른 종목의 62%가 20일선보다 15% 넘게 오른 종목이다 |
| **WHO** | 시장 분석 운영자(P2) — 비교표를 보고 선별 순서를 바꿀지 정하는 사람 |
| **RISK** | ① 표본 16거래일로는 우연과 구분되지 않음 ② 여러 규칙을 시험하면 하나는 좋아 보임 ③ 선별 당시 값 일부가 저장되지 않아 재현이 정확하지 않음 |
| **SUCCESS** | 같은 입력이면 같은 비교표, 실제 선택과의 일치율 보고, 기준 고정, 회차의 선별 동작 불변 |
| **SCOPE** | 1단계 측정 스크립트와 기준선 → (새 기록 40거래일) → 2단계 판정 → 통과할 때만 3단계 shadow |

---

## 1. Overview

### 1.1 Design Goals

- 규칙을 바꿔 가며 같은 방법으로 반복해서 잴 수 있다.
- 지금 순서는 실제 코드(`RoundCapPolicy.decide`)를 불러서 재현한다. 정렬 규칙을 두 벌 만들지 않는다.
- 합격 기준은 코드 한 곳에 상수로 두고, 스크립트가 판정까지 출력한다.

### 1.2 Design Principles

- 되살리지 못한 값은 대체 값을 쓰되 건수를 표에 적는다.
- 고를 때 알 수 없던 값은 규칙에 쓰지 않는다. 대체한 경우만 예외이고 따로 센다.
- 측정 쪽은 DB 를 읽기만 한다.

### 1.3 사용자 결정 (2026-12-29)

| 항목 | 결정 |
|---|---|
| 설계안 | C 절충 |
| 순위 거래량 | 저장한다. `ma_round_item.volume` (V126). 'DB 변경 없음'의 유일한 예외 |
| 청산 근사 손익 | 참고 열로 포함. 합격 기준에는 쓰지 않는다 |

### 1.4 Plan 에서 달라진 점

| 항목 | Plan | Design | 이유 |
|---|---|---|---|
| FR-06 규칙이 보는 값 | 전날 봉과 당일 봉 두 방식 | **선별 시점 가격**과 당일 종가 두 방식 | 전날 봉만 쓰면 '당일 등락률' 규칙을 계산할 수 없다. 저장된 신호 값에서 선별 시점 가격을 2,678행 중 2,205행(82%) 되살릴 수 있다 |
| FR-02 뺄 종목 | 당일 분석한 종목 | **그 규칙이** 같은 날 앞 회차에서 고른 종목 | 다른 순서였다면 앞 회차에서 다른 종목을 분석했을 것이다. 실제 기록의 `duplicate` 행도 후보로 되돌린다 |
| 동률의 대체 값 | 일봉 거래대금 | 일봉 **거래량** | 실제 정렬 키가 거래량이다 |
| SC-7 | 회차 코드 변경 없음 | 선별 결과 불변. 회차 기록에 거래량 전달 한 줄만 추가 | 거래량 저장 결정 |

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 구조 분리 | **C 절충** |
|---|---|---|---|
| 구성 | 스크립트 한 파일 | 포트·저장소·서비스 + 결과 테이블 | 순수 함수 2 + 조회·조립 2 + 스크립트 |
| 새 파일 (테스트 제외) | 1 | 8 안팎 | 5 + 마이그레이션 |
| 계산 검증 | 어려움 | 쉬움 | 쉬움 |
| shadow 에서 규칙 재사용 | 다시 작성 | 가능 | 가능 |
| DB 변경 | 거래량 열 | 거래량 열 + 새 테이블 | 거래량 열 |
| 위험 | 틀린 계산을 놓침 | 쓰지 않을 구조가 남음 | 낮음 |

**Selected: C** (사용자 결정)

### 2.1 Component Diagram

```
┌─ domain ───────────────────────────────────────────────┐
│ selection_rules.py   특징 계산 · 규칙 6개               │
│      └─▶ round.RoundCapPolicy.decide (지금 순서)        │
│ selection_study.py   회차 재현 · 수익률                 │
│ selection_verdict.py 재표집 · 판정                      │
└───────────▲────────────────────────────────────────────┘
            │
┌─ application ──────────────────────────────────────────┐
│ selection_study_run.py   기록 + 일봉 → 비교 결과        │
└───────────▲──────────────────────▲─────────────────────┘
            │                      │
┌─ infrastructure ─────────┐  ┌─ scripts ────────────────┐
│ selection_study_         │  │ measure_candidate_       │
│ repository.py (읽기만)   │  │ selection.py             │
└──────────────────────────┘  │ KIS 조회·파일·출력       │
                              └──────────────────────────┘
회차 쪽:  round_runner._draft ──▶ RoundItemDraft.volume ──▶ ma_round_item.volume
```

### 2.2 Data Flow

```
실행 → 진행 중 회차 확인(있으면 종료)
     → 기간 안의 회차 종목·체제 읽기
     → 파일에 없는 일봉만 조회 → 파일 저장
     → 날짜별로 회차를 시각 순서대로 재현 (규칙마다 따로)
     → 고른 종목의 수익률 → 하루 평균 → 지금 순서와의 날짜별 차이
     → 재표집 구간 → 판정 → 표 출력
```

### 2.3 Dependencies

새 외부 라이브러리는 없다. KIS 조회는 기존 `PlatformMarketTools`(서버당 동시 3건)를 쓴다. 조립은 `src.api.main._market_analysis_platform` 을 스크립트 안에서만 불러 얻는다. 앱의 lifespan 을 시작하지 않으므로 스케줄러는 돌지 않는다.

---

## 3. Data Model

### 3.1 순위 거래량 저장 — V126

`idt/db/migration/V126__ma_round_item_volume.sql`

```sql
-- ma-candidate-selection §3.1 — 선별 때 쓴 순위 거래량 (신호 개수가 같으면 이 값으로 순서를 정한다)
ALTER TABLE ma_round_item
    ADD COLUMN volume BIGINT NULL COMMENT '선별 때 쓴 순위 거래량 (모르면 NULL)';
```

- `RoundItemDraft` 끝에 `volume: int | None = None` 을 더한다. 기존 생성 코드는 그대로 동작한다.
- `round_runner._draft` 가 `candidate.volume` 을 넘기고 `RoundRepository.add_items` 가 저장한다.
- 정렬과 상한은 바꾸지 않는다. API 응답과 화면에도 내보내지 않는다.
- 과거 행은 NULL 로 둔다.

### 3.2 규칙 — `domain/market_analysis/selection_rules.py`

```python
@dataclass(frozen=True)
class Features:
    """선별 시점에 알 수 있던 값. 재료가 없으면 None."""
    ma20_gap_pct: Decimal | None
    change_pct: Decimal | None
    atr_pct: Decimal | None

@dataclass(frozen=True)
class PoolItem:
    candidate: SignaledCandidate      # volume 은 §3.4 에서 정한 값
    features: Features

class SelectionRule(StrEnum):
    CURRENT = "current"
    NO_OVERHEAT = "no_overheat"       # 후보 A
    NO_SURGE = "no_surge"             # 후보 B
    NO_VOLATILE = "no_volatile"       # 후보 C
    FEWEST = "fewest"                 # 대조군
    RANDOM = "random"                 # 대조군

def scan_price(signals, prev_close: Decimal | None) -> Decimal | None: ...
def features_of(price: Decimal | None, prior: Sequence[StudyBar]) -> Features: ...
def select(rule, pool: Sequence[PoolItem], k: int, *, taken: set[str], rng: Random) -> list[str]: ...
```

규칙:

| 규칙 | 거르기 | 순서 |
|---|---|---|
| CURRENT | 없음 | `RoundCapPolicy.decide(analyzed_today=taken, held=∅, max_per_round=k)` 를 그대로 호출 |
| NO_OVERHEAT | `ma20_gap_pct > 15` 제외 | CURRENT |
| NO_SURGE | `change_pct > 8` 제외 | CURRENT |
| NO_VOLATILE | `atr_pct > 8` 제외 | CURRENT |
| FEWEST | 없음 | 신호 개수 오름차순, 거래량 내림차순, 코드 |
| RANDOM | 없음 | 시드 고정 추출. 200회 평균을 쓴다 |

- 경계값과 같으면 남긴다.
- 특징을 모르면(None) 거르지 않는다. 건수는 표에 적는다.
- 거른 뒤 k개가 안 되면 있는 만큼만 고른다. 채워 넣지 않는다.
- `max_per_day` 는 재현 때 제한이 되지 않도록 `len(taken) + k` 를 넘긴다. k 가 이미 실제 상한의 결과다.

### 3.3 특징 계산

`prior` 는 판단일 **전날까지의** 확정 봉이다.

| 값 | 계산 |
|---|---|
| 선별 시점 가격 p | 신호 값의 `close` → 없으면 `change_pct` × 전일 종가 |
| `change_pct` | p ÷ 전일 종가 − 1 |
| `ma20_gap_pct` | p ÷ ((최근 19봉 종가 합 + p) ÷ 20) − 1 |
| `atr_pct` | 최근 14봉 실제 변동폭 평균 ÷ p (앞 봉 하나가 더 필요해 15봉) |

- p 가 전일 종가와 31% 넘게 차이 나면 버린다. 하루 가격제한폭(30%)을 넘으므로 이후의 수정주가 조정 때문에 두 값의 기준이 달라진 경우다. 실측에서 최대 66% 차이가 있었다.
- 신호에 전일 종가(`prev_close`)가 함께 저장돼 있고 지금 일봉의 전일 종가와 다르면, 두 값의 비율로 `close` 를 맞춘다. 회차 뒤에 무상증자·분할이 있으면 기준이 달라지기 때문이다. 실측에서 1,370행 중 15행이 달랐다.
- p 를 되살리지 못하면 당일 종가로 대신하고 건수를 센다.
- `--price close` 로 실행하면 모든 종목에 당일 종가를 쓴다. 탐색 때 방식과 비교하는 용도이며 판정은 하지 않는다.

실측(2026-11-26~12-29): 되살린 가격과 당일 종가의 차이는 장중 회차 중앙값 0.75%·90% 지점 4.4%, 마감 회차 0.36%·2.7%다.

### 3.4 거래량

회차 단위로 정한다. 저장된 거래량이 하나라도 있으면 그 회차는 저장 값을 쓰고 빈 값은 실제와 같이 0 으로 본다. 하나도 없으면(V126 이전) 회차 전체가 판단일 일봉 거래량을 쓴다. 두 출처를 한 회차 안에서 섞지 않는다. 대체한 회차 수를 표에 적는다.

### 3.5 회차 재현 — `domain/market_analysis/selection_study.py`

날짜마다, 규칙마다 `taken = ∅` 으로 시작해 회차를 id 순서로 돈다.

1. 후보: `held` 를 뺀 모든 행. `duplicate` 행도 넣는다.
2. 개수 k: 그 회차의 `done + failed` 행 수. 0 이면 건너뛴다.
3. `select()` 결과를 그날의 선택에 더하고 `taken` 에 넣는다.

실제 회차는 실패한 종목을 다시 분석할 수 있지만 재현에서는 구분하지 않는다. 지금까지 4건이다.

일치율 = CURRENT 가 고른 종목 중 실제 분석한 종목의 비율. 회차 단위로 비교하되 이 계산에서만 `taken` 에 그 회차가 실제로 뺀 종목(`duplicate` 행)을 넣는다. 실패 뒤 다시 분석한 종목은 빼지 않게 된다. 앞 회차에서 생긴 차이가 뒤로 이어지지 않게 하기 위해서다.

### 3.6 수익률

- 기준: 판단일 종가 C0. h = 5·10·20 거래일 뒤 종가. 거래일은 받은 일봉 날짜의 합집합으로 센다.
- `ret = (C_h ÷ C0 − 1) × 100 − 0.25`
- h 일이 아직 오지 않았으면 `pending`, 그날 봉이 없거나 거래량이 0 이면 `halted`. 둘 다 평균에서 빼고 건수를 적는다.
- 하루 값은 그날 고른 종목의 단순 평균이다.
- 하루가 '측정 완료'인 조건: h 거래일이 지났고, 그 규칙과 CURRENT 모두 값이 하나 이상 있다.

참고 열:

| 열 | 내용 |
|---|---|
| 당일 후보 대비 | 하루 값 − 그날 후보 전체의 중앙값 |
| 종목 중앙값 | 고른 종목을 모두 합친 중앙값 |
| 청산 근사 | 아래 규칙으로 계산한 손익의 하루 평균 |

청산 근사 (다음 거래일부터 최대 20거래일):

1. 시가가 손절가(C0 × 0.93) 이하이면 시가에 청산
2. 저가가 손절가 이하이면 손절가에 청산
3. 고점이 C0 × (1 + `trail_activation_pct`) 이상이고 종가가 고점에서 허용폭 이상 내려오면 종가에 청산. 허용폭은 판단일 체제에 따라 `trail_pct_bull`·`trail_pct_other`
4. 20거래일까지 청산되지 않으면 그날 종가

판단일 뒤 20거래일이 지나지 않았으면 이미 손절된 종목도 `pending` 으로 둔다. 먼저 청산된 종목만 세면 최근 날짜가 손절 쪽으로 치우친다.

손절 7% 는 가정이다. 분석하지 않은 종목은 손절가가 없다. 추세 약화 청산과 손절가 올리기는 넣지 않는다. 출력 표에 이 가정을 적는다.

### 3.7 구간과 판정 — `domain/market_analysis/selection_verdict.py`

- 표본: 날짜별 차이 `d = 규칙 하루 값 − CURRENT 하루 값`.
- 날짜를 복원 추출해 평균을 10,000번 계산한다. 시드 고정. 95% 와 98.3% 구간을 낸다.
- 연속 5일 묶음을 추출한 구간도 낸다. 5거래일 수익률은 서로 겹쳐 이웃한 날끼리 비슷하기 때문이다. 판정에는 두 구간을 모두 쓴다.
- 판정은 측정이 끝난 첫 40일, 중간 확인은 첫 20일로만 한다. 측정이 끝난 날은 5·10거래일 값이 모두 있는 날이다. 표에는 모든 날을 쓴다.

```python
CONFIRM_FROM = date(2026, 12, 30)
MIN_DAYS, INTERIM_DAYS, MIN_REGIME_DAYS = 40, 20, 10

class Verdict(StrEnum):
    EXPLORE = "explore"   # --since 가 2026-12-30 이 아니거나 --price close, 일봉 실패 5% 초과
    WAIT = "wait"         # 40일 미만
    STOP = "stop"         # 첫 20일에서 세 후보 모두 5일 차이 ≤ 0. 그 뒤에도 바뀌지 않는다
    PASS = "pass"
    FAIL = "fail"
```

`PASS` 는 후보 A·B·C 에만 적용하며 다섯 조건을 모두 채워야 한다: 측정이 끝난 40일 / 날짜 단위 98.3% 하한 > 0 / 5일 묶음 98.3% 하한 > 0 / 10거래일 차이 ≥ 0 / 측정일 10일 이상인 체제마다 5거래일 차이 ≥ 0. 충족하지 못한 조건을 모두 출력하고, 판정하지 않거나 중단할 때도 이유를 출력한다.

---

## 4. 실행 명령

API 는 추가하지 않는다.

```bash
cd idt
uv run python -m scripts.measure_candidate_selection --since 2026-11-26 --until 2026-12-29   # 탐색
uv run python -m scripts.measure_candidate_selection --since 2026-12-30                      # 판정
```

| 인자 | 기본값 | 뜻 |
|---|---|---|
| `--since` | 필수 | 이 날짜 이후 회차. 2026-12-30 일 때만 판정한다 |
| `--until` | 오늘 | 이 날짜까지의 회차. 일봉은 항상 최근 확정일까지 쓴다 |
| `--price` | `scan` | `scan` 선별 시점 가격 / `close` 당일 종가 |
| `--offline` | 꺼짐 | KIS 를 부르지 않고 저장된 일봉만 사용. 끝 날짜가 다른 종목보다 이르면 실패 종목으로 센다 |
| `--out` | `tmp/candidate-selection/` | 일봉 파일과 결과 마크다운 위치 (git 제외 경로) |

---

## 5. 출력

- [ ] 머리: 기간, 회차 수, 날짜 수, 체제별 날짜 수, 가격 방식, 시드
- [ ] 자료 상태: 가격 대체 건수, 거래량 대체 회차 수, 특징 없음 건수, 일봉 실패 종목, 거래정지·미도래 건수
- [ ] 일치율: CURRENT 와 실제 선택. 거래량을 저장한 회차와 아닌 회차를 나눠 표시
- [ ] 규칙별 표 (5·10·20거래일): 고른 종목 수, 날짜 수, 하루 평균, 당일 후보 대비, 종목 중앙값
- [ ] 차이 표: 평균 차이, 95%·98.3% 구간, 5일 묶음 구간, 이긴 날 수. 날짜가 10일 미만이면 구간을 표시하지 않는다
- [ ] 체제별 5거래일 차이와 날짜 수
- [ ] 실제 분석한 종목의 같은 값 (두 번째 기준선)
- [ ] 청산 근사 표와 가정 한 줄
- [ ] 판정과 이유

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 진행 중인 회차 있음 | 조회 전에 종료 (코드 2). `--offline` 이면 계속 |
| 조회 중 회차가 시작됨 | 50종목마다 다시 확인하고 멈춘다. 받은 만큼 저장해 다음 실행이 이어 간다 |
| 종목 조회 실패 | 한 번 더 시도, 그래도 실패하면 목록에 적고 수익률 평균에서 제외. 후보에는 남겨 선별 재현을 바꾸지 않는다 |
| 실패 종목이 전체의 5% 초과 | 표는 내되 판정은 하지 않는다 |
| 일봉 응답이 잘림(`truncated`) | 실패로 처리 |
| 기간에 회차가 없음 | 안내 후 종료 |

일봉 파일 (`bars_{--since}.json`):

- 시작일이 다른 실행끼리 파일을 나눈다. 확인 기간을 실행해도 탐색 결과를 `--offline` 으로 다시 만들 수 있다.
- 장중 봉(`provisional`)은 저장하지 않는다. 마지막 확정일은 한국 시각 18시 이후면 당일, 아니면 직전 평일이다. KIS 서버의 확정 기준과 같다.
- 필요한 마지막 날까지 있으면 다시 받지 않는다. 모자라면 그 종목 전체를 새로 받아 바꾼다. 이어 붙이면 수정주가 기준이 섞인다.
- 조회 시작일은 첫 판단일 45일 전, `limit` 200.
- 임시 파일에 쓴 뒤 이름을 바꿔 중간에 멈춰도 깨지지 않게 한다.

---

## 7. Security Considerations

- 측정 저장소는 SELECT 만 한다.
- KIS 는 허용목록을 거치는 기존 어댑터로 `get_price_history` 만 부른다.
- 결과와 일봉 파일은 git 제외 경로에 둔다.

---

## 8. Test Plan

### 8.1 Test Scope

| 구분 | 대상 | 도구 |
|---|---|---|
| 단위 | 규칙·특징·수익률·재표집·판정 | pytest |
| 저장소 | V126 열 저장, 읽기 조회 | pytest (sqlite) |
| 스크립트 | 파일 재사용·중단·출력 | pytest (가짜 도구) |
| 실제 자료 | 탐색 기간 실행 | 로컬 |

화면과 API 변경이 없어 L2·L3 는 해당 없음.

### 8.2 단위 테스트

| # | 내용 | SC |
|---|---|---|
| U1 | CURRENT 가 `RoundCapPolicy.decide` 와 같은 종목·순서. 동률과 거래량 None 포함 | SC-2 |
| U2 | 후보 A·B·C: 경계값 바로 아래·같음·위 | SC-1 |
| U3 | 특징 None 이면 남김, 거른 뒤 k 미만이면 있는 만큼, 빈 후보 | SC-1 |
| U4 | RANDOM: 같은 시드면 같은 결과 | SC-5 |
| U5 | 선별 가격: `close` 우선, `change_pct` 환산, 31% 초과 버림, 없음 | SC-3 |
| U6 | 특징 값이 손 계산과 같고, 판단일 봉을 바꿔도 결과가 같음 | SC-3 |
| U7 | 재현: 앞 회차 선택을 뒤 회차에서 제외, `held` 제외, `duplicate` 포함, k=0 | SC-1 |
| U8 | 수익률: 비용 차감, 미도래, 거래정지 | SC-3 |
| U9 | 청산 근사: 갭 하락 시가, 손절, 트레일링(체제별), 20일 만기, 미도래 | SC-3 |
| U10 | 재표집: 모든 차이가 같으면 구간이 그 값, 시드 고정 | SC-3, SC-5 |
| U11 | 판정: 조건 하나씩 어긋난 네 경우 FAIL, WAIT, STOP, EXPLORE, PASS | SC-3 |

### 8.3 저장소·스크립트 테스트

| # | 내용 | SC |
|---|---|---|
| R1 | 모델과 V126 일치, `add_items` 가 거래량 저장, 기존 호출은 NULL | SC-7 |
| R2 | 회차 실행 테스트: 네 상태의 행 모두 거래량을 남기고 선택 종목은 그대로 | SC-7 |
| R3 | 조회 결과의 기간·회차 순서·체제, 실행 뒤 행 변화 없음 | SC-4 |
| R4 | 진행 중 회차가 있으면 KIS 호출 0 | SC-4 |
| R5 | 두 번째 실행은 KIS 호출 0, 끝 날짜가 모자란 종목만 전체 교체 | SC-5 |
| R6 | 실패 종목 재시도 1회, 5% 초과 시 판정 없음 | SC-4 |
| R7 | 출력에 §5 항목이 모두 있음 | SC-4 |

### 8.4 실제 자료 확인

1. 탐색 기간 실행 → Plan §1.3 과 비교하고 차이의 이유를 분석 문서에 적는다. 하루 9개 고정, 종가 기준, 거래대금 대체를 모두 바꿨으므로 값이 같을 필요는 없다.
2. `--offline` 으로 두 번 실행해 결과 파일이 같은지 확인한다.
3. V126 이후 첫 회차에서 거래량이 저장되고, 그 회차의 일치율이 100% 인지 확인한다. 아니면 재현에 빠진 조건이 있다는 뜻이다.

### 8.5 탐색 기간 실행 결과 (2026-12-29)

2026-11-26 ~ 12-29, 42회차 17일, 675종목, 일봉 기준일 2026-12-28, 조회 실패 0. 같은 일봉으로 세 번 실행한 결과 파일이 같았다.

지금 순서와의 차이(%p, 괄호는 95% 구간):

| 규칙 | 5거래일 (15일) | 10거래일 (12일) |
|---|---|---|
| 이격 15% 초과 제외 | +0.71 (−1.22~+2.47) | −1.64 (−5.24~+2.08) |
| 당일 +8% 초과 제외 | −0.28 (−1.69~+1.19) | −0.98 (−3.47~+1.50) |
| ATR 8% 초과 제외 | +0.25 (−0.33~+0.84) | +0.18 (−0.47~+0.92) |
| 신호 적은 순 | −0.74 (−4.09~+2.59) | −4.04 (−7.82~−0.14) |
| 무작위 | +1.67 (−0.27~+3.54) | −0.31 (−3.40~+3.21) |

- 후보 A·B·C 모두 구간에 0 이 들어간다. 지금 순서보다 낫다는 근거가 없다.
- Plan §1.3 의 이격 제외 +1.58 이 +0.71 로 줄었다. 당일 종가 방식으로 바꿔도 +0.73 이라 가격 방식 때문은 아니다. 하루 9개 고정을 회차별 실제 개수로, 거래대금을 거래량으로 바꾼 영향으로 본다. 둘을 나눠 재지는 않았다.
- 재현 일치율은 118/123(95.9%)이다. 모두 일봉 거래량으로 대신한 회차다.
- 5일 묶음 구간은 날짜 단위 구간과 폭이 비슷하다.
- 이격 제외의 98.3% 구간 폭으로 어림하면 40일일 때 평균 차이가 +1.4%p 안팎은 돼야 합격한다. 5일 묶음 조건까지 더하면 더 커야 할 수 있다. 그보다 작은 개선은 이 기준으로 가려내지 못한다.

---

## 9. Clean Architecture

| Component | Layer | Location |
|---|---|---|
| 규칙·특징 | Domain | `src/domain/market_analysis/selection_rules.py` |
| 재현·수익률, 자료 타입 | Domain | `src/domain/market_analysis/selection_study.py` |
| 재표집·판정 | Domain | `src/domain/market_analysis/selection_verdict.py` |
| 기록과 일봉 조립 | Application | `src/application/market_analysis/selection_study_run.py` |
| 읽기 조회 | Infrastructure | `src/infrastructure/market_analysis/selection_study_repository.py` |
| 실행·KIS·파일·출력 | 스크립트 | `scripts/measure_candidate_selection.py` |

domain 은 표준 라이브러리와 같은 모듈의 domain 만 가져온다. 저장소가 돌려주는 타입은 domain 에 둔다.

---

## 10. Coding Convention

- 함수 40줄 이하, 테스트 먼저
- 규칙 경계값과 판정 기준은 domain 상수 한 곳에만 둔다. 명령 인자로 바꿀 수 없게 한다
- 가격과 수익률은 Decimal, 재표집은 float
- 파일 머리에 `Design Ref: ma-candidate-selection §N`

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/db/migration/V126__ma_round_item_volume.sql                       (신규)
idt/src/domain/market_analysis/round.py                               RoundItemDraft.volume
idt/src/application/market_analysis/round_runner.py                   _draft 한 줄
idt/src/infrastructure/market_analysis/{models,round_repository}.py   열과 저장
idt/src/domain/market_analysis/selection_rules.py                     (신규)
idt/src/domain/market_analysis/selection_study.py                     (신규)
idt/src/domain/market_analysis/selection_verdict.py                   (신규)
idt/src/application/market_analysis/selection_study_run.py            (신규)
idt/src/infrastructure/market_analysis/selection_study_repository.py  (신규)
idt/scripts/measure_candidate_selection.py                            (신규)
```

### 11.2 Implementation Order

1. V126 과 거래량 저장
2. 규칙과 특징
3. 재현·수익률·재표집·판정
4. 조회·조립·스크립트
5. 실제 자료 실행과 기준선 기록

### 11.3 Session Guide

| Module | Scope Key | 내용 | 확인 |
|---|---|---|---|
| 거래량 저장 | `module-1` | V126, 회차 기록 | R1·R2 |
| 규칙·특징 | `module-2` | `selection_rules.py` | U1~U6 |
| 재현·통계·판정 | `module-3` | `selection_study.py`, `selection_verdict.py` | U7~U11 |
| 조회·스크립트·실측 | `module-4` | 저장소, 조립, 스크립트, 탐색 기간 실행 | R3~R7, §8.4 |

**권장 순서**: `module-1` 을 먼저 구현해 별도 PR 로 병합한다. 확인 기간이 2026-12-30 에 시작하므로 병합이 늦어질수록 거래량 없는 회차가 늘어난다. 나머지는 `module-2,module-3` 한 번, `module-4` 한 번이 알맞다.

**배포 순서**: V126 → 백엔드. 순서가 바뀌면 회차가 종목을 저장하지 못하고 회차 상세 조회도 실패한다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-29 | 최초 작성 — C안, 거래량 저장, 청산 근사 참고 열 | 배상규 |
| 0.2 | 2026-12-29 | module-2·3 구현 반영 — 판정을 별도 파일로 분리, 일치율은 실제로 뺀 종목 기준, 청산 근사는 20거래일이 지난 날만 계산 | 배상규 |
| 0.3 | 2026-12-29 | module-4 구현 반영 — 실패 종목 처리, 마지막 확정일, 적은 날짜의 구간 숨김, 탐색 기간 결과(§8.5) | 배상규 |
| 0.4 | 2026-12-29 | Check 반영 — 첫 40일·20일 고정, 5일 묶음 조건, 판정 시작일 제한, 전일 종가 기준 맞춤, 기간별 일봉 파일 | 배상규 |
