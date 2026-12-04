# ma-regime-price-limits Design Document

> **Summary**: 설정 메서드 `price_limits(regime)` 하나가 체제의 최소 손익비·최대 손절폭을 정하고, 진입 게이트·판단 기준 줄·필요 목표가 진단·미진입 사유 카드가 모두 그것을 쓴다. 덮어쓰기가 비면 모든 결과가 지금과 같다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **Planning Doc**: [ma-regime-price-limits.plan.md](../../01-plan/features/ma-regime-price-limits.plan.md)
> **Architecture**: C안 — 설정 메서드 하나 (사용자 결정)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·최대 손절폭만 체제와 무관 — 국면별로 다르게 둘 수 없다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 한 값을 여러 곳(게이트·판단 기준·진단·카드)이 따로 읽어 체제 값과 어긋남, 최소 손절폭 > 체제별 최대 손절폭 설정, 이전 기록·카드 숫자 해석 변화 |
| **SUCCESS** | 빈 덮어쓰기 = 기존 판정과 동일, 체제 값이 게이트·판단 기준·진단·카드에 같은 값으로 쓰임, 검증 규칙, 설정 왕복, 화면 |
| **SCOPE** | 손익비·최대 손절폭 체제별 덮어쓰기. 최소 손절폭·섹터 한도·청산 규칙·기본값 변경·shadow 모드·추가 확인 규칙은 범위 밖 |

---

## 1. Overview

### 1.1 설계안 비교

| | A 각 위치 직접 조회 | B 별도 도메인 모듈 | **C 설정 메서드 하나** |
|---|---|---|---|
| 규칙 위치 | 네 곳에 같은 `get(regime, 기본)` | `domain/price_limits.py` | `MarketAnalysisSetting.price_limits` |
| 어긋남 위험 | 높음 | 낮음 | 낮음 |
| 새 파일 | 0 | 1 + 테스트 | 0 |
| 선택 | | | **✓** |

### 1.2 원칙

- 체제 → 값 결정은 `price_limits` 만 한다. 소비처는 `setting.min_rr`·`setting.max_stop_pct` 를 직접 읽지 않는다(설정 검증·API 매핑·what-if 기본값 제외).
- 덮어쓰기가 없는 체제는 사유 문자열·판단 기준 줄이 지금과 글자 하나까지 같다.

---

## 2. Architecture

```
MarketAnalysisSetting
  ├ min_rr, max_stop_pct            (기본값, 기존)
  ├ min_rr_by_regime: dict          (신규, 빈 dict 기본)
  ├ max_stop_pct_by_regime: dict    (신규)
  └ price_limits(regime) -> PriceLimits(min_rr, max_stop_pct, overridden)
        │
        ├─ account.EntryGatePolicy.check → _level_reasons(verdict, price, setting, limits)
        ├─ criteria_block._conditions(setting, regime)
        ├─ judgement._diagnose(..)  → diagnose_levels(min_rr=limits.min_rr)
        └─ queries.entry_gate_stats → summarize_gates(limits=setting.price_limits, ...)
```

---

## 3. Data Model

### 3.1 도메인 (`domain/market_analysis/setting.py`)

```python
@dataclass(frozen=True)
class PriceLimits:
    min_rr: Decimal
    max_stop_pct: Decimal
    overridden: bool  # 이 체제에 덮어쓰기가 하나라도 있음 — 사유 문자열 체제 표시용

class MarketAnalysisSetting:
    ...
    # ma-regime-price-limits — 체제별 덮어쓰기 (빈 체제는 min_rr·max_stop_pct)
    min_rr_by_regime: dict[str, Decimal] = field(default_factory=dict)
    max_stop_pct_by_regime: dict[str, Decimal] = field(default_factory=dict)

    def price_limits(self, regime: str | None) -> PriceLimits:
        rr = self.min_rr_by_regime.get(regime) if regime else None
        stop = self.max_stop_pct_by_regime.get(regime) if regime else None
        return PriceLimits(
            min_rr=self.min_rr if rr is None else rr,
            max_stop_pct=self.max_stop_pct if stop is None else stop,
            overridden=rr is not None or stop is not None,
        )
```

- 인자는 체제 문자열(`Regime.value`, 기록의 `regime`). `None`·모르는 체제는 기본값.

### 3.2 DB (V116)

```sql
-- ma-regime-price-limits §3.2 — 체제별 최소 손익비·최대 손절폭 덮어쓰기 (NULL·빈 체제는 기본값)
ALTER TABLE ma_setting
    ADD COLUMN min_rr_by_regime JSON NULL COMMENT '체제별 최소 손익비 덮어쓰기 {체제: 값} (없는 체제는 min_rr)',
    ADD COLUMN max_stop_pct_by_regime JSON NULL COMMENT '체제별 최대 손절폭(%) 덮어쓰기 {체제: 값} (없는 체제는 max_stop_pct)';
```

- ALTER 는 컬럼마다 한 문장(2문) — 컬럼별로 이미 있는지 확인하기 쉽게 (v0.3).
- ORM 모델 동일 comment, `test_models_match_migration.py` `_ALTERS` 에 V116 추가.
- 저장소: 읽기 `NULL·dict 아님 → {}`, 값은 `Decimal(str(v))`, 숫자가 아니거나 NaN·무한이면 그 체제를 건너뜀(Analysis G-2). 쓰기 `{k: str(v)}`(JSON 에 문자열로 — Decimal 정밀도 유지), 빈 dict 는 NULL.

---

## 4. API

### 4.1 설정 (`GET/PUT /market-analysis/settings`)

| 키 | 타입 | 비고 |
|---|---|---|
| `min_rr_by_regime` | `dict[str, float]` | 기본 `{}` |
| `max_stop_pct_by_regime` | `dict[str, float]` | 기본 `{}` |

- 라우터 요청 모델 `dict[str, Decimal]`(Field default_factory=dict), 응답 `float`.

### 4.2 미진입 사유 집계 (`GET .../decisions/gate-stats`)

- `thresholds` 에 `regime_overrides: {"min_rr": {...}, "max_stop_pct": {...}}` 추가(float). 기존 `min_rr`·`max_stop_pct` 는 기본값 그대로.
- what-if 쿼리(`min_rr`·`max_stop_pct`)는 지금처럼 한 값을 모든 체제에 적용.

---

## 5. 동작 상세

### 5.1 진입 게이트 (`account.py`)

- `check` 에서 `limits = setting.price_limits(regime.value)` → `_level_reasons(verdict, price, setting, limits, regime.value)` (체제 문자열은 사유 표시용).
- 사유 문자열:

| 조건 | `RR_BELOW_MIN` | `STOP_TOO_WIDE` |
|---|---|---|
| `limits.overridden` False | `RR_BELOW_MIN(1.83<2.00)` (지금과 같음) | `STOP_TOO_WIDE(7.21>7.00)` |
| True | `RR_BELOW_MIN(1.83<2.50, strong_bear)` | `STOP_TOO_WIDE(7.21>6.00, strong_bear)` |

- `STOP_TOO_TIGHT` 는 `setting.min_stop_pct` 그대로. `normalize_reason` 은 `(` 앞에서 자르므로 카드 집계 불변.

### 5.2 판단 기준 줄 (`criteria_block._conditions`)

- `손익비 ≥ {limits.min_rr} · 손절폭 {min_stop_pct}~{limits.max_stop_pct}%` — 덮어쓰기 없으면 문구 불변. 체제 표시는 이미 줄 앞의 체제 문맥에 있으므로 추가하지 않는다.

### 5.3 필요 목표가 진단 (`judgement.py`)

- `diagnose_levels(min_rr=setting.price_limits(regime).min_rr, ...)` — `gate.levels.min_rr` 에 실제 쓴 값이 남는다.

### 5.4 미진입 사유 카드 (`entry_diagnostics.summarize_gates`)

```python
def summarize_gates(rows, *, limits: Callable[[str | None], PriceLimits],
                    overrides: dict,
                    whatif_min_rr: Decimal | None = None,
                    whatif_max_stop_pct: Decimal | None = None) -> dict
```

- `_rr_stats`: `at_or_above_min` 을 각 행 `limits(row.regime).min_rr` 로 비교(값 목록 대신 `(rr, 기준)` 쌍).
- `thresholds`: `{"min_rr": limits(None).min_rr, "max_stop_pct": limits(None).max_stop_pct, "regime_overrides": overrides}`.
- `_whatif`: 쿼리 값이 있으면 그 값을 모든 행에, 없으면 각 행 `limits(row.regime)` (현재 판정 재현).
- `queries.entry_gate_stats` 는 `limits=setting.price_limits`, `overrides=_price_overrides(setting)`(float dict), what-if 인자는 쿼리 값(없으면 None) 그대로 넘긴다. 응답 `whatif.min_rr`·`max_stop_pct` 는 쿼리 값, 없으면 기본값.
- `judgement._levels` 에 `regime` 인자 추가.

### 5.5 검증 (`setting_validation`)

| 규칙 | 오류 키·문구 |
|---|---|
| 키가 체제 5종 밖 | `min_rr_by_regime`: "알 수 없는 체제가 있습니다" (손절폭도 같은 형식) |
| 손익비 0.5~10 | `min_rr_by_regime`: "체제별 손익비는 0.5~10 사이여야 합니다" |
| 손절폭 0.5~30 | `max_stop_pct_by_regime`: "체제별 최대 손절폭은 0.5~30 사이여야 합니다" |
| 체제별 최대 손절폭 < `min_stop_pct` | `max_stop_pct_by_regime`: "최소 손절폭보다 작은 체제가 있습니다" |

- `_price_errors(errors, s)`(기본값 규칙 + `_regime_price_errors`)로 `validate` 에서 분리(Analysis G-5).

---

## 6. UI (`SettingsTab.tsx`)

- 카드 '진입 규칙 (서버가 다시 계산)' 의 기존 세 입력칸 아래:
  - 소제목 "체제별 손익비 · 최대 손절폭 (비우면 위 값)"
  - 체제 5개 열(`md:grid-cols-5`), 각 칸에 입력 두 개: aria-label `{체제} 최소 손익비`·`{체제} 최대 손절폭`, placeholder = 기본값.
  - 빈 문자열 → 그 체제 키 삭제(덮어쓰기 없음). 숫자 → 키 설정.
  - 오류 문구 두 줄(`errors.min_rr_by_regime`, `errors.max_stop_pct_by_regime`).
- 미진입 사유 카드(`GateStatsCard`): `regime_overrides` 에 값이 있으면 손익비 문장을 `(체제별 기준 이상 N건 / n건)` 으로 — 건수가 행별 체제 기준이라 기본 기준값을 보이지 않는다(Analysis G-7). 없으면 `(기준 {min_rr} 이상 …)` 그대로.
- 타입: `MarketAnalysisSettings` 에 두 `Record<string, number>`(선택 `?` — 구 응답 호환, 화면은 `?? {}`), `GateStats.thresholds.regime_overrides?`. 목 데이터 기본 `{}`.
- 계약 테스트 `test_price_limits_contract.py`: `src/` 에서 `.min_rr`·`.max_stop_pct` 를 허용 파일·PriceLimits 값 밖에서 읽으면 실패(Analysis G-1).

---

## 7. Error Handling

- 저장된 JSON 이 깨진 값(숫자 아님)이면 저장소 읽기에서 그 키를 건너뛴다(기본값 사용) — 설정 조회 실패로 회차가 멈추지 않게.

---

## 8. Test Plan

| ID | 위치 | 내용 |
|---|---|---|
| L1 | `test_setting.py` | `price_limits` 표: 덮어쓰기 없음·rr만·stop만·둘 다·None·모르는 체제, `overridden` |
| L2 | `test_account.py` | 같은 가격이 기본 체제 통과·덮어쓴 체제 `RR_BELOW_MIN(…, strong_bear)`, `STOP_TOO_WIDE` 체제 값, 덮어쓰기 없으면 기존 문자열 |
| L3 | `test_setting_validation.py` | 모르는 키·범위·최소 손절폭 초과 |
| L4 | `test_criteria_block.py` | 체제 값 문구, 빈 덮어쓰기 문구 불변 |
| L5 | `test_entry_diagnostics.py` | 행별 체제 기준 `at_or_above_min`, what-if 값 있음/없음, `regime_overrides` |
| L6 | `test_judgement*.py` | `gate.levels.min_rr` 가 체제 값 |
| L7 | 저장소·모델·마이그레이션 | 왕복(빈 dict ↔ NULL, Decimal 문자열), V116 `_ALTERS`, 깨진 값 건너뜀 |
| L8 | API | 설정 GET/PUT 두 dict, gate-stats `regime_overrides` |
| F1 | 프론트 | 체제 입력칸 렌더·placeholder, 빈 값 → 키 삭제, 저장 요청 모양, 오류 표시, 카드 '체제별 기준 적용' |
| R1 | 로컬 재현 | 로컬 기록에 강한 하락 손익비 2.5 → 카드 결과 = 직접 계산 |

---

## 9. Clean Architecture

- 도메인: `setting.py`(PriceLimits·메서드), `account.py`, `entry_diagnostics.py`, `setting_validation.py` — 표준 라이브러리만.
- 응용: `criteria_block.py`, `judgement.py`, `queries.py` — 메서드 호출만.
- 인프라: ORM·저장소·V116. 인터페이스: 라우터.

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, 도메인 → 인프라 참조 금지, DDL COMMENT 필수, 프론트 상수는 `src/types`, prettier 금지.

---

## 11. Implementation Guide

### 11.1 순서

1. 도메인: `PriceLimits`·두 dict·`price_limits` → 게이트 `_level_reasons` → 검증.
2. 진단·카드: `entry_diagnostics` 시그니처·행별 기준, `queries` 전달.
3. 응용: `criteria_block`·`judgement` 진단 호출.
4. 저장: V116·ORM·저장소·모델 일치 테스트, 로컬 V116 적용.
5. API·프론트: 라우터, 타입·목·설정 탭·카드 문구.

### 11.2 Files

| 구분 | 파일 |
|---|---|
| 신규 | `db/migration/V116__ma_setting_regime_price_limits.sql`, `regimePriceLimits.test.tsx` |
| 수정(도메인) | `setting.py`, `account.py`, `entry_diagnostics.py`, `setting_validation.py` |
| 수정(응용) | `criteria_block.py`, `judgement.py`, `queries.py` |
| 수정(인프라·API) | `models.py`, `repositories.py`, `market_analysis_router.py` |
| 수정(프론트) | `types/marketAnalysis.ts`, `SettingsTab.tsx`, `GateStatsCard.tsx`, `marketAnalysisMocks.ts` |

### 11.3 Session Guide

| Module | 범위 | 테스트 |
|---|---|---|
| module-1 | 도메인: PriceLimits·`price_limits`·게이트 사유·검증 | L1·L2·L3 |
| module-2 | 진단·카드·판단 기준: `entry_diagnostics`·`queries`·`criteria_block`·`judgement` | L4·L5·L6 |
| module-3 | 저장·API: V116·ORM·저장소·라우터 (+ 로컬 V116 적용) | L7·L8 |
| module-4 | 프론트: 타입·목·설정 탭·카드 문구 + 로컬 재현 | F1·R1 |

권장: 세션 1 = module-1·2, 세션 2 = module-3·4.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.3 | 2026-12-04 | Act-1 — V116 2문, `_level_reasons(regime)`, 저장소 유한값, `_price_errors` 분리, 카드 '체제별 기준 이상', 타입 선택 필드, 계약 테스트 | 배상규 |
| 0.2 | 2026-12-04 | module-1·2 구현 반영 — `summarize_gates(limits, overrides, whatif…)`(defaults 인자 대신 `limits(None)`), `_levels(regime)` | 배상규 |
| 0.1 | 2026-12-04 | 초안 — C안(설정 메서드 `price_limits`), 덮어쓰기 있을 때만 사유에 체제 표시, 카드 행별 기준·what-if 한 값, V116 JSON 2개 | 배상규 |
