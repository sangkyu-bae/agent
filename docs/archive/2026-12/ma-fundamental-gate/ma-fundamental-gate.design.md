# ma-fundamental-gate Design Document

> **Summary**: 약세·강한 하락 체제에서 재무 확인 fail 이 허용 수를 넘는 매수를 진입 게이트 사유 `FUNDAMENTAL_GATE` 로 판정한다(기본 shadow — 기록만)
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [ma-fundamental-gate.plan.md](../../01-plan/features/ma-fundamental-gate.plan.md)
> **Architecture**: Option C — 실용 균형 (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 재무 미달 종목이 점수만 넘으면 진입할 수 있다 — 재무 필터가 LLM 점수표에만 있다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 약세장 진입 감소, LLM 재무 판정 흔들림이 게이트로 번짐, V112 배포 순서 |
| **SUCCESS** | 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.fundamental_gate` 기록, live 에서 사유 추가, 로컬 기록 재판정(17건 모두 이미 점수 미달 → 추가 차단 0) |
| **SCOPE** | 약세·강한 하락 체제, fail 1개 이상(체제별 허용 수 JSON 조정), 모드 off/shadow/live. 점수표·지침·F 판정 방식은 바꾸지 않음 |

---

## 1. Overview

### 1.1 Design Goals

- 판정은 도메인 순수 함수 하나 — 같은 `fundamental_check`·체제·기준이면 같은 결과.
- DB 추가 조회 없음(reconcile 후 판정 결과만 쓴다).
- off·shadow 에서 진입 판정 불변. `EntryGatePolicy.check` 는 40줄 그대로.
- 재진입 냉각(ma-reentry-guard)과 같은 모양으로 둬서 운영·화면이 같은 규칙을 따른다.

### 1.2 Design Principles

- 규칙은 domain, 모드 적용·기록 모양은 작은 application 모듈, 조립은 `judgement.py` 헬퍼 호출만.
- 게이트 인자 `reentry_reasons` 를 `extra_reasons`("판단 시점 추가 사유")로 이름만 바꿔 두 규칙이 같이 쓴다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 | B 클린 | **C 실용 균형** |
|---|---|---|---|
| 새 파일 | 0 | 공통 규칙 인터페이스 + 재진입 이전 | `domain/fundamental_gate.py` + `application/fundamental_gate_check.py` + V112 |
| 규칙 위치 | application | domain + 공통 레지스트리 | domain 순수 함수 |
| 게이트 인자 | `reentry_reasons` 에 섞음(이름 불일치) | 규칙 목록 | `extra_reasons` 로 이름 변경 |
| 머지된 코드 변경 | 없음 | 큼(재진입 구조 이전) | 인자 이름 1곳 + 테스트 2건 |
| `check()` 40줄 | 유지 | 바뀜 | 유지 |

### 2.1 데이터 흐름

```
BuyJudgement → reconcile(verdict, facts, params, f2_mode)    ← live F2 는 서버 값으로 바뀐 뒤
  └ _gate_and_enter(..., reentry)
        ├ fund = check_fundamental_gate(verdict.fundamental_check, regime, setting)   (시세 조회 전, 1줄)
        ├ EntryGatePolicy.check(..., extra_reasons=(*reentry.reasons, *fund.reasons))
        └ gate = {..., **reentry.gate(), **fund.gate(), ...}   (시세 없음 경로 포함)
```

### 2.2 Dependencies

| Component | Depends On | Purpose |
|---|---|---|
| `domain/fundamental_gate.py` | `Regime` | 판정·모드·사유 |
| `application/fundamental_gate_check.py` | `fundamental_gate`, `facts.judgement_params` | 모드 적용·gate 기록 |
| `judgement._gate_and_enter` | 위 모듈 | 호출·전달 |

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/fundamental_gate.py` (신규)

```python
class FundamentalGateMode(StrEnum):      # ma_setting.fundamental_gate_mode
    OFF = "off"; SHADOW = "shadow"; LIVE = "live"

GATED_REGIMES = (Regime.BEAR, Regime.STRONG_BEAR)

@dataclass(frozen=True)
class FundamentalGateAssessment:
    applies: bool                  # 대상 체제인가
    fails: tuple[str, ...] | None  # fail 항목 키(정렬, 예 ("F2","F3")). fundamental_check 없으면 None
    max_fails: int | None          # 대상 체제의 허용 수
    blocked: bool

def assess_fundamental_gate(
    regime: Regime, check: Any, max_fails: Mapping[Regime, int]   # 형식 오류 입력도 받는다(판정 불가 처리)
) -> FundamentalGateAssessment: ...
def fundamental_gate_reason(a: FundamentalGateAssessment, regime: Regime) -> str:
    # "FUNDAMENTAL_GATE(F2·F3, strong_bear)"
```

판정 규칙:

| 조건 | 결과 |
|---|---|
| 체제가 bear·strong_bear 가 아님 | `applies=False, fails=None, blocked=False` |
| `check` 가 없거나 dict 가 아님 | `applies=True, fails=None, blocked=False` (판정 불가) |
| 항목 값이 dict 이고 `result == "fail"` 인 키 | fails (키 정렬). no_data·pass·형식 오류는 세지 않음 |
| `len(fails) > max_fails` | blocked |

### 3.2 `JudgementParams` 추가

| 키 | 타입 | 기본 | 범위 |
|---|---|---|---|
| `fundamental_max_fails_bear` | int | 0 | 0~4 (`_RANGES`) |
| `fundamental_max_fails_strong_bear` | int | 0 | 0~4 |

4 이면 사실상 끈 것과 같다(F 항목 4개).

### 3.3 설정 `ma_setting.fundamental_gate_mode` (V112)

```sql
ALTER TABLE ma_setting ADD COLUMN fundamental_gate_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '약세장 재무 미달 진입 게이트 모드 off|shadow|live';
```

- 한 줄 COMMENT, `test_models_match_migration._ALTERS` 에 V112.
- 설정 4계층·라우터: `reentry_mode` 와 같은 자리.

### 3.4 `gate.fundamental_gate` (mode ≠ off, 매수 기록)

```json
{
  "mode": "shadow",
  "regime": "strong_bear",
  "applies": true,
  "fails": ["F2"],
  "max_fails": 0,
  "would_block": true
}
```

- 대상 체제 아님: `{"mode", "regime", "applies": false, "fails": null, "max_fails": null, "would_block": false}`.
- `fundamental_check` 없음: `applies: true, fails: null, would_block: false`.

### 3.5 응용 — `src/application/market_analysis/fundamental_gate_check.py` (신규)

```python
@dataclass(frozen=True)
class FundamentalGateCheck:
    reasons: tuple[str, ...] = ()           # live 이고 blocked 일 때만
    record: dict[str, Any] | None = None    # off 면 None
    def gate(self) -> dict[str, Any]: ...   # {"fundamental_gate": record} | {}

def check_fundamental_gate(
    check: Mapping[str, Any] | None, regime: Regime, setting: MarketAnalysisSetting
) -> FundamentalGateCheck: ...
```

### 3.6 게이트 인자 이름 변경

- `EntryGatePolicy.check(reentry_reasons=())` → `extra_reasons=()`. 호출부는 `judgement._gate_and_enter` 한 곳, 테스트 G1 2건 이름만 바꿈. 결과·순서 불변(섹터 사유 다음).

---

## 4. API Specification

| Method | Path | 변경 |
|---|---|---|
| GET/PUT | `/api/v1/market-analysis/settings` | `fundamental_gate_mode: Literal["off","shadow","live"] = "shadow"` |

허용 수 2키는 기존 `judgement_params` JSON 경로.

---

## 5. UI/UX Design

| 위치 | 변경 |
|---|---|
| `SettingsTab.tsx` | 카드 "약세장 재무 미달 게이트" — 모드 선택(`MACRO_MODES`·라벨 재사용), aria-label "약세장 재무 게이트 모드", 설명 "하락·강한 하락 체제에서 재무 확인(F1~F4)에 미달(fail)이 있으면 진입하지 않습니다. 기록만이면 판단 근거에만 남깁니다. 허용 개수는 판단 임계값(fundamental_max_fails_bear·fundamental_max_fails_strong_bear, 기본 0)으로 바꿉니다." |
| `DecisionEvidence.tsx` | 한 줄 — 막힘 대상: `약세장 재무 게이트 — 미달 F2 (허용 0) · 강한 하락 · 기록만 · 막힘 대상` / 기준 이내: `약세장 재무 게이트 — 미달 없음 (허용 0) · 강한 하락 · 기록만` / 판정 불가: `약세장 재무 게이트 — 재무 확인 없음 · 기록만` / 대상 체제 아님: 줄 없음 |
| `types/marketAnalysis.ts` | `MarketAnalysisSetting.fundamental_gate_mode`, `FundamentalGateRecord`, `gate.fundamental_gate?`, `SKIP_REASON_LABELS.FUNDAMENTAL_GATE = '약세장 재무 미달'` |
| `utils/marketAnalysis.ts` | `decisionFundamentalGateNote(gate)`, `hasDecisionEvidence` 에 포함. 체제 라벨은 기존 `REGIME_LABELS` |

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| `fundamental_check` 없음·형식 오류 | 판정 불가(`fails: null`), 사유 없음 — 판단 계속 |
| `judgement_params` 범위 밖 | 설정 검증 오류. 저장값이 깨져 있으면 기본값(기존 동작) |

---

## 7. Security Considerations

- 새 외부 호출·조회 없음.

---

## 8. Test Plan

| Type | Target | Tool |
|---|---|---|
| Domain | `assess_fundamental_gate`·사유 | pytest |
| Gate | `extra_reasons` 이름 변경 후 G1 | pytest |
| Application | off/shadow/live, 시세 없음, 브리프 가정 게이트, 재진입과 함께 | pytest + fakes |
| Infra/API | 설정 저장소·모델↔DDL·라우터 | pytest |
| Front | 설정 카드, 판단 근거 줄 3종, 사유 라벨 | Vitest + MSW |

### 8.1 Test Cases

- U1 표: strong_bear fail1/허용0 → blocked / bear fail1 → blocked / neutral fail2 → applies False / no_data 만 → 통과 / 허용1: fail1 통과·fail2 blocked / check None → fails None / 형식 오류 항목 무시 / fails 정렬
- U2 사유 `FUNDAMENTAL_GATE(F2·F3, strong_bear)`
- G1 `extra_reasons=()` 기본 → 기존 결과
- J1 off: gate 에 키 없음 · J2 shadow: off 와 진입 판정·사유·포지션 같고 기록만 · J3 live: 사유·미진입 · J4 neutral: applies False · J5 시세 없음 기록 · J6 live 재진입 + live 재무 게이트 → 두 사유 모두 · J7 live F2(ma-industry-f2) 덮어쓴 값으로 셈
- SC-4 스크립트(scratchpad): 로컬 68건 재판정 — 강한 하락 fail≥1 8건 would_block, 그중 점수 통과 0

---

## 9. Clean Architecture

| Component | Layer | Location |
|---|---|---|
| 판정·모드·사유 | Domain | `src/domain/market_analysis/fundamental_gate.py` |
| 게이트 인자 | Domain | `src/domain/market_analysis/account.py` |
| 모드 적용·기록 | Application | `src/application/market_analysis/fundamental_gate_check.py` |
| 호출 | Application | `judgement.py` |
| 설정 | Domain/Infra/Interfaces | setting 4계층, 라우터 |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계. `check()` 40줄 유지. `_gate_and_enter` 증가는 3줄 이내(기존 부채).
- 프론트 런타임 상수는 `src/types/*.ts`. prettier 사용 안 함.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V112__ma_setting_fundamental_gate_mode.sql        (신규)
  src/domain/market_analysis/fundamental_gate.py                 (신규)
  src/domain/market_analysis/account.py                          (extra_reasons 이름)
  src/domain/market_analysis/judgement_facts.py                  (허용 수 2키·_RANGES)
  src/domain/market_analysis/setting.py · setting_validation.py
  src/application/market_analysis/fundamental_gate_check.py      (신규)
  src/application/market_analysis/judgement.py                   (호출 3줄)
  src/infrastructure/market_analysis/models.py · repositories.py
  src/api/routes/market_analysis_router.py
  tests/...
idt_front/
  src/types/marketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/SettingsTab.tsx · DecisionEvidence.tsx
  src/pages/MarketAnalysisPage/fundamentalGate.test.tsx           (신규)
  src/__tests__/mocks/marketAnalysisMocks.ts
```

### 11.2 Implementation Order

1. [ ] 도메인 `fundamental_gate.py` + 허용 수 2키 (U1·U2)
2. [ ] `extra_reasons` 이름 변경 (G1)
3. [ ] 설정 `fundamental_gate_mode` 4계층 + V112 + 라우터
4. [ ] `fundamental_gate_check.py` + `judgement.py` 연결 (J1~J7)
5. [ ] 프론트 (S1·E1·라벨)
6. [ ] 로컬 V112 적용, SC-4 재판정 스크립트

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인·게이트 인자 | `module-1` | `fundamental_gate.py`, 허용 수 2키, `extra_reasons` | 8 |
| 설정 | `module-2` | `fundamental_gate_mode` 4계층·V112·라우터 | 8 |
| 매수 판단 연결 | `module-3` | `fundamental_gate_check.py`·`judgement.py`, J1~J7, SC-4 | 10 |
| 프론트 | `module-4` | 타입·유틸·설정 카드·판단 근거 줄·라벨 | 8 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` (+ 로컬 V112 적용) |
| 2 | `--scope module-3,module-4` |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-01 | 초안 — C안, 사유 코드 `FUNDAMENTAL_GATE`(LLM 코드와 구분, 사용자 결정), 게이트 인자 `extra_reasons` 로 이름 변경, gate.fundamental_gate 모양, V112 | 배상규 |
| 0.2 | 2026-12-01 | Do 반영 — (1) `_gate_and_enter` 는 `fund = check_fundamental_gate(...)` 1줄·gate 2곳·`extra_reasons=(*reentry.reasons, *fund.reasons)` (+3줄) (2) live F2(서버 값)로 덮어쓴 뒤 셈 — J7 확인 (3) 판단 근거: 대상 체제 아님이면 줄도 '판단 근거 보기' 근거도 없음, 기준 이내 줄은 '막힘 대상' 꼬리 없이 (4) SC-4 로컬 재판정: 강한 하락 45건 중 8건 막힘 대상, 그중 점수 통과 0 · 중립 23건 대상 아님 | 배상규 |
| 0.3 | 2026-12-01 | Check 반영 — §3.1 시그니처 `check: Any`, §5 설명 체제 표기를 `REGIME_LABELS`('하락·강한 하락')에 맞춤, v0.2 SC-4 건수 정정(45건 중 8건), 테스트 fg_j8(브리프 가정 게이트)·보류 사유 번역 추가 | 배상규 |
