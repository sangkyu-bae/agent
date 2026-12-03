# ma-distribution-days Design Document

> **Summary**: 지수 분산일(전일 대비 −0.2% 이하 + 거래량 증가)을 최근 25 확정 거래일에서 세어 기준(5) 이상이면 신규 매수 게이트 사유. 체제 단계가 받는 지수 봉 재사용, 판단 시점에 모드·기준 적용, 기본 shadow
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **Planning Doc**: [ma-distribution-days.plan.md](../../01-plan/features/ma-distribution-days.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 체제가 종가 이평선으로만 정해져 거래량 동반 하락(분산)이 쌓이는 고점 국면을 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 거래량 미확정(장중 잠정 봉), 지수 거래량 단위·결측, 하락장에서는 체제 게이트와 겹침, 강세장 조정마다 진입이 멈출 수 있음, V115 배포 순서 |
| **SUCCESS** | 분산일 판정 표 테스트, 종목 시장별 지수 선택, shadow 무영향 + 기록, live 사유, 추가 KIS 호출 0, 과거 지수 재현 |
| **SCOPE** | 신규 매수 게이트만. 보유 포지션 청산·체제 강등·분산일 소멸(반등 5%) 규칙은 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 분산일 판정은 도메인 순수 함수 — 같은 봉·기준이면 같은 결과.
- 지수 봉은 체제 단계의 조회 결과를 회차 스냅샷 → 매수 대상으로 넘겨 재사용(추가 호출 0).
- 모드·기준(`judgement_params`)은 판단 시점에 적용 — 회차 도중 설정을 바꿔도 다음 판단부터 반영.
- off·shadow 에서 진입 판정·LLM 입력 불변. live 사유는 `extra_reasons`.

### 1.2 Design Principles

- 재진입·재무·동반 등락과 같은 모양: 도메인 판정 + 응용 `*_check.py` 의 `.gate()`·`.reasons`.
- 데이터가 모자라면 막지 않는다(판정 안 함 + 기록).

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 분리 우선 | **C 실용 균형 (선택)** |
|---|---|---|---|
| 계산 위치 | 체제 서비스에서 수까지 | 새 서비스·포트 | 도메인 판정 + 응용 조립 |
| 기준 적용 시점 | 체제 단계(회차 시작) | 판단 시점 | 판단 시점 |
| 추가 호출 | 0 | 지수 재조회 | 0 |
| 선례 | — | — | 재진입·재무·동반 등락 |

### 2.1 데이터 흐름

```
RoundRunner
  └ MarketRegimeService.snapshot
       get_index_history KOSPI 80봉 · KOSDAQ 61봉(5→61)
       └ MarketSnapshot.index_bars = {"KOSPI": IndexBars, "KOSDAQ": IndexBars}  (신규)
  └ AnalysisTarget(..., index_daily=snapshot.index_bars)                      (신규 필드)
BuyJudgement._gate_and_enter
  dist = check_distribution(target, setting)       ← 지수 선택(board) · 판정 · 기록 · 모드
  gate: **dist.gate()     extra_reasons=(*reentry, *fund, *corr, *dist.reasons)
```

### 2.2 Dependencies

| 모듈 | 의존 |
|---|---|
| `domain/market_analysis/distribution.py` | 표준 라이브러리 + `decimal` |
| `application/market_analysis/distribution_check.py` | 도메인 `distribution`, `facts.judgement_params` |
| `regime.py` | 도메인 `distribution.IndexBar`(봉 변환) |
| `judgement.py` | `distribution_check` |

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/distribution.py` (신규)

```python
class DistributionMode(StrEnum):  OFF / SHADOW / LIVE

@dataclass(frozen=True)
class IndexBar:
    day: str            # YYYY-MM-DD
    close: Decimal
    volume: int | None  # 없거나 0 이하면 None
    provisional: bool

IndexBars = tuple[IndexBar, ...]   # 날짜 오름차순

@dataclass(frozen=True)
class DistributionAssessment:
    count: int | None          # 판정 불가면 None
    days: tuple[str, ...]      # 분산일 날짜 (오름차순)
    would_block: bool
    reason_code: str | None    # None | "insufficient_bars"

def distribution_days(bars: IndexBars, *, window: int, decline_pct: Decimal) -> tuple[str, ...] | None
    # 확정 봉만, 최근 window 개 봉 각각을 바로 앞 확정 봉과 비교.
    # 확정 봉이 window+1 개 미만이면 None.
    # 조건: (close/prev - 1)*100 <= -decline_pct  그리고 volume > prev.volume (둘 다 값 있을 때)
def assess_distribution(bars, *, window, decline_pct, threshold) -> DistributionAssessment
def distribution_reason(index: str, count: int, window: int) -> str   # "DISTRIBUTION_DAYS(KOSPI 6/25)"
def index_for_board(board: str | None) -> str                         # "kosdaq" → "KOSDAQ", 그 밖 → "KOSPI"
```

- 비교 단위는 Decimal, 하락률 경계 포함(−0.20% 정확히 → 분산일).
- 거래량이 한쪽이라도 None 이면 그 날은 분산일이 아님(판정 제외, 세지 않음).

### 3.2 `JudgementParams` 추가

| 키 | 기본 | 범위 |
|---|---|---|
| `distribution_decline_pct` | 0.20 (Decimal) | 0.10~1.00 |
| `distribution_window` | 25 (int) | 10~60 (KOSDAQ 62봉 = 60 + 비교 1 + 장중 잠정 1) |
| `distribution_threshold` | 5 (int) | 1~15 |

### 3.3 설정 `ma_setting.distribution_mode` (V115)

```sql
ALTER TABLE ma_setting ADD COLUMN distribution_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '시장 지수 분산일 진입 게이트 모드 off|shadow|live';
```

설정 4계층 + 라우터 `Literal["off","shadow","live"]`, 검증 "off·shadow·live 중 하나여야 합니다".

### 3.4 `gate.distribution` (mode ≠ off, 매수 기록)

```json
{"mode": "shadow", "index": "KOSPI", "count": 6, "window": 25, "threshold": 5,
 "decline_pct": 0.2, "days": ["2026-11-10", "..."], "would_block": true}
```

- 봉 부족·조회 실패: `{"mode", "index", "error": "지수 봉 부족"}` — 사유 없음.

### 3.5 응용 — `src/application/market_analysis/distribution_check.py` (신규)

```python
BARS_SHORT = "지수 봉 부족"

def index_bars_from_payload(bars: list[dict]) -> IndexBars     # regime 의 봉 dict → IndexBar (date·close·volume·provisional)

@dataclass(frozen=True)
class DistributionCheck:
    reasons: tuple[str, ...] = ()
    record: dict | None = None
    def gate(self) -> dict

def check_distribution(target: AnalysisTarget, setting) -> DistributionCheck
    # mode off(또는 깨진 값) → 빈
    # index = index_for_board(target.sector.board if target.sector else None)
    # bars = target.index_daily.get(index, ())
    # assess → count None 이면 error 기록, 아니면 record; live 이고 would_block 이면 reasons
```

### 3.6 회차 스냅샷·매수 대상

- `regime.KOSDAQ_BARS` 5 → 62 (장중 마지막 봉은 잠정이라 제외되므로 기간 상한 60 + 비교 1 + 잠정 1). `MarketSnapshot.index_bars: dict[str, IndexBars]`(기본 빈 dict) — snapshot 이 KOSPI·KOSDAQ 봉을 변환해 담는다. KIS 장애 경로는 빈 dict.
- `AnalysisTarget.index_daily: dict[str, IndexBars]`(compare=False, 기본 빈 dict) — round_runner 가 `snapshot.index_bars` 를 넣는다. 매수 판단 외 경로는 쓰지 않는다.

---

## 4. API Specification

| Endpoint | 변경 |
|---|---|
| `GET/PUT /api/v1/market-analysis/settings` | `distribution_mode: "off"|"shadow"|"live"` 추가 |
| 판단 목록 | `gate.distribution` 키가 생길 수 있음 |

---

## 5. UI/UX Design

- 설정 탭 카드 "시장 분산일" — 설명 "지수가 거래량을 늘리며 내린 날(분산일)이 최근 거래일 안에 기준 이상이면 신규 매수를 하지 않습니다(기본: 0.2% 이상 하락·25거래일·5일). 코스닥 종목은 KOSDAQ, 그 밖은 KOSPI 로 셉니다. 기록만이면 판정 결과만 판단 근거에 남깁니다. 기준은 판단 임계값(distribution_decline_pct·distribution_window·distribution_threshold)으로 바꿉니다." aria "분산일 게이트 모드", 라벨 끔·기록만·적용(`MACRO_MODE_LABELS`).
- 판단 근거 한 줄 `decisionDistributionNote`:
  - `분산일 — KOSPI 6/25 (기준 5) · 기록만 · 막힘 대상`
  - 기준 미만: `분산일 — KOSDAQ 2/25 (기준 5) · 적용`
  - 오류: `분산일 — KOSPI 지수 봉 부족 · 기록만`, 판정 예외 `분산일 — KOSPI 판정 실패 · 기록만`
- 미진입 사유 라벨 `DISTRIBUTION_DAYS` = '시장 분산일 과다'.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 지수 봉 부족·조회 실패(빈 봉) | `{mode, index, error}`, 사유 없음 |
| 거래량 없음·0 | 그 날 분산일 아님 |
| 장중 잠정 봉 | 제외 |
| 모드 값 깨짐 | OFF |
| 판정 중 예외 | `judgement` 가 잡아 `{mode, index, error: "판정 실패"}` + 경고 로그(request_id·symbol), 막지 않음 |

---

## 7. Security Considerations

- 외부 입력 없음, 새 조회 없음.

---

## 8. Test Plan

| 층 | 범위 |
|---|---|
| 도메인 | `test_distribution.py` D1(분산일 판정)·D2(평가·사유·지수 선택) |
| 응용 | `test_distribution_check.py` K1(봉 변환)·K2(기록·모드) |
| 체제 | `test_regime*.py` R1(KOSDAQ limit 61, snapshot.index_bars) |
| 회차 | round_runner 가 target.index_daily 를 채움 |
| 매수 판단 | `test_buy_judgement.py` dd_j1~dd_j7 |
| 설정·API·DDL | 기존 묶음 |
| 프론트 | `distributionDays.test.tsx` S1·E1~E3·라벨 |

### 8.1 Test Cases

- D1: −0.5%+거래량↑ → 분산일, −0.5%+거래량↓ → 아님, −0.19% → 아님, −0.20% → 분산일, 거래량 None → 아님, 잠정 봉 제외, window 밖 제외, 확정 봉 window+1 미만 → None
- D2: 기준 5 경계(5 → 막힘, 4 → 아님), 사유 문자열, `index_for_board` (kosdaq·kospi·None)
- K1: 봉 dict 변환(쉼표·문자열 숫자·volume 없음·정수 문자열 volume·provisional), 기간 60 + 확정 61 + 잠정 1 판정
- K2: off → 빈, 봉 없음 → error, shadow → 기록만, live+막힘 → 사유, 기준 바꾸면 판정 변경
- R1: snapshot 이 KOSDAQ 를 limit 61 로 부르고 index_bars 에 두 지수, 호출 수 2 그대로
- dd_j1 off 기록 없음 · dd_j2 shadow 판정·입력 동일 + 기록 · dd_j3 live 사유 · dd_j4 would 반영 · dd_j5 시세 없음 경로 · dd_j6 kosdaq 종목은 KOSDAQ 봉 사용 · dd_j7 판정 예외여도 오류 기록·막지 않음·로그에 request_id

---

## 9. Clean Architecture

| 층 | 파일 | 규칙 |
|---|---|---|
| Domain | `distribution.py`, `judgement_facts.py`, `report.py`(필드) | 도메인만 |
| Application | `distribution_check.py`, `regime.py`, `round_runner.py`, `judgement.py` | 새 조회 없음 |
| Infrastructure | ORM·저장소 | 규칙 없음 |
| Interface | 라우터 Literal | 로직 없음 |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, Design Ref 주석 `ma-distribution-days §n`.
- DDL COMMENT 한 줄, `_ALTERS` 에 V115.
- 프론트 상수는 `src/types/marketAnalysis.ts`, prettier 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V115__ma_setting_distribution_mode.sql            (신규)
  src/domain/market_analysis/distribution.py                     (신규)
  src/domain/market_analysis/judgement_facts.py                  (3키)
  src/domain/market_analysis/report.py                           (AnalysisTarget.index_daily)
  src/domain/market_analysis/setting.py · setting_validation.py
  src/application/market_analysis/distribution_check.py          (신규)
  src/application/market_analysis/regime.py                      (KOSDAQ 61, index_bars)
  src/application/market_analysis/round_runner.py                (target 에 전달)
  src/application/market_analysis/judgement.py                   (check·gate·extra_reasons)
  src/infrastructure/market_analysis/models.py · repositories.py
  src/api/routes/market_analysis_router.py
  tests/...
idt_front/
  src/types/marketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/SettingsTab.tsx · DecisionEvidence.tsx
  src/pages/MarketAnalysisPage/distributionDays.test.tsx         (신규)
  src/__tests__/mocks/marketAnalysisMocks.ts
```

### 11.2 Implementation Order

1. [ ] 도메인 `distribution.py` + 3키 (D1·D2)
2. [ ] 설정 `distribution_mode` 4계층 + V115 + 라우터
3. [ ] `distribution_check.py` (K1·K2), `regime.py`·`report.py`·`round_runner.py` 전달 (R1)
4. [ ] `judgement.py` 연결 (dd_j1~j6)
5. [ ] 프론트 (S1·E1~E3·라벨)
6. [ ] 로컬 V115 적용, SC-6 과거 재현 스크립트

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | `distribution.py`, 3키·범위 | 8 |
| 설정 | `module-2` | `distribution_mode` 4계층·V115·라우터 | 8 |
| 회차·매수 판단 연결 | `module-3` | `distribution_check.py`·`regime`·`round_runner`·`judgement`, SC-6 재현 | 12 |
| 프론트 | `module-4` | 타입·유틸·설정 카드·판단 근거 줄·라벨 | 8 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` (+ 로컬 V115 적용) |
| 2 | `--scope module-3,module-4` |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-03 | 초안 — C안(사용자 결정), 체제 단계 지수 봉을 `MarketSnapshot.index_bars` → `AnalysisTarget.index_daily` 로 전달(KOSDAQ 5→61봉), 판단 시점 모드·기준, gate.distribution 모양, V115, params 3키 | 배상규 |
| 0.2 | 2026-12-03 | Do 반영 — (1) 응용에 `failed_check`·`CHECK_FAILED` 두고 `judgement._distribution` 이 판정 예외를 잡음(막지 않음) (2) 봉 변환은 `distribution_check.index_bars_from_payload`(regime 이 import) — 거래량 0·bool 은 None (3) KIS 장애 경로는 `index_bars` 빈 dict (4) **SC-6 재현(로컬 KIS MCP 8009, 2026-04-24~12-02 확정 149봉)**: 기본값(0.2%·25일·5)이면 판정 가능 124일 중 기준 이상 KOSPI 111일(90%)·KOSDAQ 104일(84%), 최근 KOSPI 9/25·KOSDAQ 6/25. 민감도(기준 이상 비율) KOSPI 0.2%: 5→90%·7→52%·9→21%, 0.5%: 84·47·14%, 1.0%: 60·28·6%; KOSDAQ 0.2%: 84·44·20%. → 기본값 그대로 live 면 대부분 날 진입이 멈춤 — shadow 유지, 기준 재조정은 운영 결정(judgement_params) (5) 백엔드 1244 passed(새 모듈 100%), 프론트 MarketAnalysis·utils·types 555 passed | 배상규 |
| 0.3 | 2026-12-03 | Act-1 — (1) KOSDAQ 62봉(장중 잠정 봉 제외 후에도 기간 60 판정) + 상한 계약 테스트 (2) 판정 예외 로그에 request_id·symbol (3) 거래량 정수 문자열('470,174') 읽기 (4) 오류 문구 '판정 실패'(줄에 '분산일' 중복 제거) (5) §5 설명 문장·§8 dd_j7 반영. 기본 기준 5 유지(사용자 결정 — shadow 표본 후 조정) | 배상규 |
