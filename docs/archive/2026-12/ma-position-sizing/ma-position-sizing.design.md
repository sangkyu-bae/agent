# ma-position-sizing Design Document

> **Summary**: 진입 비중 정책을 domain 순수 함수(`position_sizing.py`)로 두고, 매수 판단은 게이트 통과 뒤 작은 헬퍼로 정책을 불러 `gate.sizing` 을 기록하고 live 일 때만 그 비중으로 포지션을 연다. 판단표에 새 종류 `sizing` 을 더한다. (C안)
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: v0.2
> **Planning Doc**: [ma-position-sizing.plan.md](../../01-plan/features/ma-position-sizing.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 모든 진입이 1슬롯 고정이라 약세장·경계 점수 진입도 같은 크기로 위험을 진다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | 줄인 비중이 수익 종목까지 줄여 누적 수익률이 오히려 낮아짐 → shadow 로 먼저 "줄였다면" 수익률을 비교한 뒤 live 결정 |
| **SUCCESS** | shadow 에서 진입 결과 불변·기록 100%, live 에서 slot_weight 저장과 누적 수익률 반영, 판단표 행 표시, 과거 청산 거래 재계산으로 "줄였다면" 수익률 산출 |
| **SCOPE** | 도메인 비중 정책 → 매수 판단 기록·live 저장 → 설정·V118·API·프론트 → 판단표 장치 행·보유 비중 표시 → 과거 거래 재계산 실측 |

---

## 1. Overview

### 1.1 Design Goals

- 진입 여부(게이트)와 진입 크기(비중)를 나눈다. `EntryGatePolicy` 는 바꾸지 않는다.
- off·shadow 에서 포지션 저장 값과 진입 여부가 지금과 같다.
- 비중 반영 계산(누적 수익률·used_slots)은 기존 식을 그대로 쓴다.

### 1.2 Design Principles

- 규칙은 domain, application 은 모드에 따라 기록·전달만 (idt/CLAUDE.md §2).
- 기존 shadow 장치(재진입·분산일·F1·F3)와 같은 모양: 모드 Enum + 기록 dict + 판단표 종류.
- 실패는 진입을 막지 않는다 (FR-10).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| 항목 | A. 최소 변경 | B. 깔끔한 분리 | **C. 절충 (선택)** |
|---|---|---|---|
| 규칙 위치 | judgement.py 헬퍼 | domain + 새 application 서비스·포트 | domain `position_sizing.py` 순수 함수 |
| 연결 | 진입 메서드 안 직접 계산 | 생성자 주입·팩토리 변경 | `judgement._sizing()` 헬퍼 하나 |
| 판단표 | GATE 규칙 재사용 | 새 종류 + 상세 집계 | 새 종류 `sizing`, 사유별 수 detail |
| 규칙 위반 | application 에 업무 규칙 | 없음 | 없음 |
| 변경량·위험 | 적음 | 많음(배선) | 중간 |

**선택**: C — 사용자 선택(2026-12-05). 기존 장치와 같은 구조라 테스트 패턴을 재사용한다.

### 2.1 Component Diagram

```
round_runner → BuyJudgement (judgement.py)
                 ├─ EntryGatePolicy.check  (변경 없음)
                 ├─ _sized(draft, score, adjustment, regime, setting, target, request_id)  ← 신규 헬퍼 → (draft, weight)
                 │     └─ domain.position_sizing.decide_slot_weight / applied_weight / sizing_record
                 ├─ decisions.add(draft + gate.sizing)
                 └─ positions.open_position(..., slot_weight=applied)  ← 인자 추가
QueryService.entry_gate_stats → domain.shadow_review.summarize_devices (+ DeviceKind.SIZING)
```

### 2.2 Data Flow

```
게이트 통과
  → 보정 점수 = effective_score(verdict.score, live 브리프 보정)   (게이트와 같은 값)
  → decide_slot_weight(regime, 보정 점수, setting) → SizingResult(weight, reasons, score, min_score)
  → mode=off: 기록 없음, 1.000 / shadow: 기록, 1.000 / live: 기록, weight
  → ma_decision.gate.sizing 저장 → ma_position.slot_weight 저장
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `position_sizing.py` | `setting.MarketAnalysisSetting`, `value_objects.Regime` | 순수 계산 |
| `judgement._sized` | `position_sizing`, `account.effective_score` | 기록·적용 비중 |
| `shadow_review` | `gate.sizing` 기록 | 판단표 집계 |

---

## 3. Data Model

### 3.1 Domain — `src/domain/market_analysis/position_sizing.py` (신규)

```python
class SizingMode(StrEnum):
    """ma_setting.position_sizing_mode — off 계산 안 함 · shadow 기록만 · live 비중 적용."""
    OFF = "off"; SHADOW = "shadow"; LIVE = "live"

FULL_WEIGHT = Decimal("1.000")
WEAK_REGIMES = frozenset({Regime.BEAR, Regime.STRONG_BEAR})
REGIME_WEAK = "REGIME_WEAK"
SCORE_BOUNDARY = "SCORE_BOUNDARY"

@dataclass(frozen=True)
class SizingResult:
    weight: Decimal          # 정책이 정한 비중 (소수 3자리)
    reasons: tuple[str, ...]
    score: int               # 게이트가 쓴 보정 점수
    min_score: int

def decide_slot_weight(*, regime: Regime, score: int,
                       setting: MarketAnalysisSetting) -> SizingResult:
    """FR-01~03: 약세 체제 또는 score <= min + margin 이면 reduced, 아니면 1.000."""

def applied_weight(result: SizingResult, mode: str) -> Decimal:
    """live 만 result.weight, 그 외 1.000."""

def sizing_record(result: SizingResult, mode: str, *, margin: int) -> dict[str, Any]:
    """gate.sizing — {mode, weight, applied, reasons, score, min_score, margin}. 숫자는 문자열."""
```

- 최소 점수는 게이트와 같은 식 `setting.min_score_by_regime.get(regime.value, 10)`. 어긋남을 막으려고 `MarketAnalysisSetting.min_score(regime: str) -> int` 를 추가하고, 게이트와 정책이 둘 다 이 메서드를 쓴다. 게이트의 결과는 바뀌지 않는다.
- 비중은 `reduced_slot_weight.quantize(Decimal("0.001"))` (컬럼 `NUMERIC(4,3)`).

### 3.2 설정 — `MarketAnalysisSetting` 필드

| 필드 | 타입 | 기본 | 검증 |
|---|---|---|---|
| `position_sizing_mode` | str | `"shadow"` | off·shadow·live |
| `reduced_slot_weight` | Decimal | `0.50` | 0.10~1.00 |
| `sizing_score_margin` | int | `0` | 0~2 |

### 3.3 Database Schema — `V118__ma_setting_position_sizing.sql`

```sql
-- ma-position-sizing §3.3 — 진입 비중 차등
ALTER TABLE ma_setting
    ADD COLUMN position_sizing_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '진입 비중 축소 모드 off|shadow|live',
    ADD COLUMN reduced_slot_weight DECIMAL(3,2) NOT NULL DEFAULT 0.50 COMMENT '축소 조건 진입 비중(슬롯 단위)',
    ADD COLUMN sizing_score_margin INT NOT NULL DEFAULT 0 COMMENT '경계 점수 여유(최소 점수+여유 이하이면 축소)';
```

`MaSettingModel` 에 같은 `comment=` 로 3개 컬럼. `ma_position` 은 바꾸지 않는다(`slot_weight NUMERIC(4,3)` 이미 있음).

### 3.4 판단 기록 — `ma_decision.gate.sizing`

```json
{"mode": "shadow", "weight": "0.500", "applied": "1.000",
 "reasons": ["REGIME_WEAK", "SCORE_BOUNDARY"], "score": 7, "min_score": 7, "margin": 0}
```
실패 시 `{"mode": "shadow", "error": "RuntimeError"}` — applied 1.000 으로 진입. off 면 키 없음. 게이트를 통과한 매수 판단에만 남는다.

---

## 4. API Specification

### 4.1 Endpoint List

새 엔드포인트 없음.

| Method | Path | 변경 |
|--------|------|------|
| GET/PUT | `/api/v1/market-analysis/settings` | 필드 3개 추가 |
| GET | `/api/v1/market-analysis/decisions/gate-stats` | `devices` 에 `position_sizing` 행 추가 |
| GET | `/api/v1/market-analysis/positions` | 변경 없음 (`slot_weight` 이미 응답) |

### 4.2 Detailed Specification

설정 요청 스키마(`market_analysis_router.py`):

```python
position_sizing_mode: Literal["off", "shadow", "live"] = "shadow"
reduced_slot_weight: Decimal = _DEFAULTS.reduced_slot_weight
sizing_score_margin: int = _DEFAULTS.sizing_score_margin
```
응답은 `reduced_slot_weight` 를 float 로(기존 `max_sector_ratio` 와 같음). 검증 오류는 기존 `setting_validation` 형식 `{field: message}` 422.

판단표 행:

```json
{"id": "position_sizing", "side": "buy", "kind": "sizing", "mode": "shadow",
 "records": 12, "hits": 5, "extra": null, "errors": 0, "sample_short": true,
 "detail": {"regime_weak": 4, "score_boundary": 2}}
```
- 해당 = `Decimal(weight) < 1`. 추가 차단 = 없음(None). 오류 = `error` 키.

---

## 5. UI/UX Design

### 5.1 Screen Layout

- **설정 탭**: F1·F3 카드 다음에 카드 "진입 비중 축소" — 설명 문장 + 모드 select(기존 `MACRO_MODES`·`MACRO_MODE_LABELS`) + 축소 비중 숫자 입력(0.05 단계 — 검증이 소수 둘째 자리) + 경계 점수 여유 숫자 입력.
  - 설명: "시장 체제가 약세·강한 약세이거나 점수가 체제별 최소 점수(+여유) 이하로 통과하면 1슬롯 대신 축소 비중으로 진입합니다. 기록만이면 판단 근거에만 남기고, 적용이면 그 비중으로 진입해 누적 수익률에 반영합니다. 보유 종목 수 한도는 종목 수로 셉니다."
- **판단표(DeviceTable)**: 라벨 `position_sizing` → "진입 비중 축소", `SHADOW_HIT_LABELS.sizing` → "축소". 셀 뒤에 `· 약세 N·경계 점수 M`. 표 아래 설명에 "축소 = 켜면 1슬롯보다 작게 진입하는 판단".
- **보유 종목(PositionsTab, 보유·청산 공통)**: 종목명 옆 `slot_weight < 1` 이면 Badge "0.5슬롯".

### 5.3 Component List

| Component | Location | 변경 |
|-----------|----------|------|
| SettingsTab | `pages/MarketAnalysisPage/SettingsTab.tsx` | 카드 추가 |
| DeviceTable | `pages/MarketAnalysisPage/DeviceTable.tsx` | sizing detail 문구 |
| PositionsTab | `pages/MarketAnalysisPage/PositionsTab.tsx` | 비중 Badge |
| types | `types/marketAnalysis.ts` | 설정 필드 3개, `ShadowDevice.kind` 에 `'sizing'`, 라벨 상수 |

### 5.4 Page UI Checklist

- [ ] 설정 탭: 모드 select(aria-label "진입 비중 축소 모드"), 축소 비중 입력, 여유 입력, 오류 메시지 표시
- [ ] 판단표: "진입 비중 축소" 행, "축소 N (P%) · 약세 a·경계 점수 b"
- [ ] 보유 종목: 0.5 비중 행에 "0.5슬롯" Badge, 1.0 행엔 없음, null 이면 없음

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 정책 계산 예외 | `logger.warning(..., exception=e)`(구조화 로거가 traceback 기록), `gate.sizing = {mode, error}`, 1.000 진입 |
| 설정 범위 밖 | `setting_validation` 422 `{field: message}` |
| V118 미적용 | 설정 조회 실패 — 배포 순서 V118 → 백엔드 → 프론트 |

## 7. Security Considerations

- 새 외부 입력은 설정 3개 — 기존 관리자 설정 API 권한 그대로, 범위 검증.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | `position_sizing`, 설정 검증, `shadow_review` sizing | pytest |
| 통합 | 매수 판단 off·shadow·live, 저장소 slot_weight 왕복, V118 | pytest (+ 로컬 DB) |
| UI | 설정 카드, 판단표, Badge | Vitest + RTL + MSW |
| 실측 | 과거 청산 거래 재계산 | scratchpad 스크립트 |

### 8.2 백엔드 테스트 (T-1~T-10)

| # | 테스트 | 기대 |
|---|---|---|
| T-1 | 체제 5종 × 점수 여유 큼 | bear·strong_bear 만 REGIME_WEAK, 0.500 |
| T-2 | 점수 = 최소, 최소+1 (margin 0) | 앞만 SCORE_BOUNDARY |
| T-3 | margin 1, 점수 = 최소+1 | SCORE_BOUNDARY |
| T-4 | 약세 + 경계 | 사유 2개, 비중 0.500(더 안 줄임) |
| T-5 | `applied_weight` off·shadow·live | 1.000·1.000·weight |
| T-6 | 설정 검증 0.09·1.01·margin 3·잘못된 모드 | 오류 4개 |
| T-7 | 매수 판단 shadow: 약세 진입 | gate.sizing 기록, open_position slot_weight 1.000 |
| T-8 | 매수 판단 live | open_position slot_weight 0.500, 기록 applied 0.500 |
| T-9 | 매수 판단 off·게이트 미통과 | gate.sizing 없음, 기존 결과와 같음 |
| T-10 | 정책 예외 | error 기록, 1.000 진입, 로그 |
| T-11 | live 브리프 보정이 있을 때 점수 | 게이트가 쓴 보정 점수로 경계 판정 |
| T-12 | `summarize_devices` sizing | records·hits·detail, 키 없는 행 제외 |
| T-13 | 계약: `EntryGatePolicy`·`decide_slot_weight` 가 같은 `setting.min_score` 사용 | 같은 값 |
| T-14 | 저장소 `open_position(slot_weight=0.5)` → `open_positions` | 0.500 |
| T-15 | DDL COMMENT 검사 | `test_migration_ddl_comments` 통과 |

### 8.3 프론트 테스트 (F-1~F-4)

| # | 테스트 |
|---|---|
| F-1 | 설정 카드 값 표시·변경·저장 요청 본문에 3필드 |
| F-2 | 설정 422 오류 메시지 표시 |
| F-3 | 판단표 sizing 행 문구 |
| F-4 | PositionsTab 0.5 Badge 표시, 1.0·null 미표시 |

### 8.5 Seed / 실측 (SC-6)

- `scratchpad/sizing_replay.py`: 청산 포지션 + 매수 판단(gate.regime·score·macro 보정)을 읽어 정책으로 비중 재계산 → 1슬롯 대비 누적 수익률(`PerformancePolicy.summary`)·청산일 순 실현 곡선 최대 낙폭·해당 건수 출력. 로컬 MySQL 필요.

---

## 9. Clean Architecture — Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `SizingMode`, `decide_slot_weight`, `applied_weight`, `sizing_record` | Domain | `src/domain/market_analysis/position_sizing.py` |
| 설정 필드·`min_score()`·검증 | Domain | `setting.py`, `setting_validation.py` |
| `DeviceKind.SIZING` 규칙 | Domain | `shadow_review.py` |
| `_sized()`·`_with_gate()` 헬퍼, `open_position` 호출 | Application | `application/market_analysis/judgement.py` |
| `PositionStore.open_position(slot_weight=)` | Application(port) | `ports.py` |
| 저장소·모델·매핑 | Infrastructure | `account_repository.py`, `models.py`, `repositories.py` |
| 설정 스키마 | Interface | `api/routes/market_analysis_router.py` |

## 10. Coding Convention Reference

- 진입 메서드가 이미 길다(기존 40줄 초과) — 비중 처리는 `_sized()` 호출 한 번과 `slot_weight=` 인자만 넣는다. gate 키 추가는 `_with_gate()`.
- 로그: `logger.warning("market_analysis sizing failed", exception=e, request_id=..., symbol=...)` (judgement 의 다른 실패 로그와 같은 형식).
- 프론트 라벨 상수는 `src/types/marketAnalysis.ts` (컴포넌트 파일 상수 export 금지).
- prettier 전체 실행 금지, ruff --fix 는 파일 목록으로만.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V118__ma_setting_position_sizing.sql            (신규)
  src/domain/market_analysis/position_sizing.py                (신규)
  src/domain/market_analysis/setting.py                        (필드 3 + min_score)
  src/domain/market_analysis/setting_validation.py             (검증)
  src/domain/market_analysis/account.py                        (게이트가 setting.min_score 사용)
  src/application/market_analysis/criteria_block.py            (min_score 사용)
  src/domain/market_analysis/shadow_review.py                  (SIZING)
  src/application/market_analysis/ports.py                     (slot_weight 인자)
  src/application/market_analysis/judgement.py                 (_sized·_with_gate, _macro_gate 의 min_score)
  src/infrastructure/market_analysis/{models,repositories,account_repository}.py
  src/api/routes/market_analysis_router.py
  tests/domain/market_analysis/test_position_sizing.py         (신규)
  tests/domain/market_analysis/test_min_score_contract.py      (신규, T-13 — min_score_by_regime 직접 읽기 금지)
  tests/application/market_analysis/test_buy_judgement_sizing.py (신규, T-7~11)
idt_front/src/
  types/marketAnalysis.ts
  pages/MarketAnalysisPage/{SettingsTab,DeviceTable,PositionsTab}.tsx
  pages/MarketAnalysisPage/positionSizing.test.tsx             (신규, F-1~4)
  __tests__/mocks/marketAnalysisMocks.ts                       (설정 3필드)
```

### 11.2 Implementation Order

1. [ ] domain 정책·설정·검증·`min_score` (T-1~6, T-13)
2. [ ] 포트·저장소 slot_weight, V118·모델·매핑·API 스키마 (T-14, T-15)
3. [ ] 매수 판단 연결 (T-7~11)
4. [ ] 판단표 SIZING (T-12)
5. [ ] 프론트 타입·설정 카드·판단표·Badge (F-1~4)
6. [ ] 로컬 V118 적용, 재계산 실측(SC-6)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated |
|--------|-----------|-------------|:---------:|
| 정책·설정 | `module-1` | position_sizing.py, 설정 필드·검증·min_score | ~150줄 (테스트 포함) |
| 저장·API·판단 연결 | `module-2` | 포트·저장소·V118·모델·매핑·스키마·judgement `_sizing` | ~250줄 |
| 판단표·프론트 | `module-3` | shadow_review SIZING, 타입·설정 카드·DeviceTable·Badge | ~250줄 |
| 실측 | `module-4` | 로컬 V118, 재계산 스크립트, 실회차 기록 확인 | 스크립트 |

#### Recommended Session Plan

| Session | Scope | 비고 |
|---------|-------|------|
| 1 | `--scope module-1,module-2` | 백엔드 완결, 전체 pytest |
| 2 | `--scope module-3` | 프론트 회귀 `--no-file-parallelism` |
| 3 | `--scope module-4` | 로컬 MySQL 필요(사용자 기동) |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 최초 작성 — C안 선택 | 배상규 |
| 0.2 | 2026-12-05 | Check 반영 — 헬퍼 이름·시그니처(`_sized`, `sizing_record(..., margin)`), 로그 형식, 파일 목록, 입력 간격 0.05, 설명 문장 | 배상규 |
