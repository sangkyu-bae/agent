# ma-extra-confirmation Design Document

> **Summary**: 새 domain 함수가 체제별 필요 개수와 확인 요소 두 개(5일 누적 순매수·브리프 강도 상위 업종)로 판정하고, application 체크 객체가 분산일 게이트와 같은 모양으로 사유(live)·기록을 만든다. 게이트 연결은 기존 `extra_reasons`, 기록 키 `gate.extra_confirmation`, 판단표 GATE 행. 기존 게이트 코드는 바꾸지 않는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft (v0.2)
> **Planning Doc**: [ma-extra-confirmation.plan.md](../../01-plan/features/ma-extra-confirmation.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 점수·모멘텀만으로 진입한다 — prism 국면 매트릭스의 '추가 확인'만 아직 없다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | ① 브리프가 꺼져 있거나 업종을 모르면 한 요소만 남아 판정이 수급 하나에 좌우 ② 5일 누적 순매수 > 0 이 너무 느슨하거나 빡빡함 ③ 같은 진입부를 고치는 ma-position-sizing(V118)과 충돌 |
| **SUCCESS** | 판정 단위 테스트(요소별·체제별·재료 없음), off·shadow 판단 불변, live 차단, 로컬 표본 재판정으로 막힘 대상 비율 제시, 실회차 shadow 기록 |
| **SCOPE** | 도메인 판정 → 매수 판단 기록·live 사유 → 설정·V119·API·프론트 → 판단표 장치 행 → 재판정·실측 |

---

## 1. Overview

### 1.1 로컬 표본 재판정 (2026-12-05, scratchpad `xc/xc_probe.py`)

로컬 매수 판단 83건 = 중립 38 + **강한 약세 45**(약세 0). 강한 약세 45건은 모두 시장 브리프 기능 전(판단 id 1~48)의 기록이다.

| 요소 | 충족 | 미충족 | 알 수 없음 |
|---|:-:|:-:|:-:|
| ① 5일 누적 순매수 > 0 | 13 | 5 | 27 (당시 판단 사실에 값 없음) |
| ② 브리프 강도 상위 업종 | 0 | 0 | 45 (브리프 이전) |

판정(필요 1): 통과 13 · **막힘 대상 5 (판정 가능 18 중 28%)** · 판정 안 함 27. 실제 게이트 통과 약세 매수 1건(HC홈센타)은 '판정 안 함' → **추가 차단 0**.

표본이 오래되고 작아 기준(> 0)을 바꿀 근거가 없다 — 기본값 그대로 shadow 로 쌓고 판단표로 본다. 최근 회차(597 등)는 모두 중립(필요 0)이라 대상이 아니다.

### 1.2 Design Goals

- 판정은 domain 순수 함수, 사유·기록은 application 체크 객체(`distribution_check.py` 와 같은 모양), 연결은 기존 `extra_reasons`.
- 주도 업종은 이미 계산된 브리프 보정 결과(`MacroAdjustment.codes`)를 읽는다 — 강도 계산을 두 번 하지 않고 보정과 어긋나지 않는다.
- 추가 MCP·LLM 호출 0, 매수 지침 불변.

---

## 2. Architecture

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 구조 개편 | C: 절충 |
|---|:-:|:-:|:-:|
| 방식 | 분산일 체크·EntryGatePolicy 에 조건 추가 | 판단 시점 게이트 5종을 규칙 목록으로 리팩터 + 추가 | 새 domain 1 + application 체크 1, 기존 `extra_reasons` |
| 기존 게이트 수정 | 있음(책임 섞임) | 큼 | 없음 |
| position-sizing 충돌 | 중 | 높음 | 낮음(인자 한 줄·기록 한 줄) |

**Selected**: C (Checkpoint 3)

### 2.1 Data Flow

```
BuyJudgement.__call__
  result.facts.smart_net_5d ─┐
_gate_and_enter(…, smart_net_5d=…)
  macro = _macro_adjustment(...)            (기존 — macro_mode off 면 None)
  xc = self._extra_confirmation(regime, smart_net_5d, macro, setting, request_id)
        └ check_extra_confirmation(...)   → ExtraConfirmationCheck(reasons, record)
             └ domain confirm(required, flow, lead)
  gate_args.extra_reasons = (*reentry, *fund, *corr, *dist, *xc.reasons)
      → 실제 게이트 · 브리프 가정 게이트(would) 둘 다 반영 (FR-08)
  draft.gate = {..., **xc.gate()}            → gate.extra_confirmation
판단표: Device("extra_confirmation", "buy", "extra_confirmation", GATE, "extra_confirmation_mode")
```

---

## 3. Data Model

### 3.1 domain — `src/domain/market_analysis/extra_confirmation.py` (신규)

```python
class ExtraConfirmationMode(StrEnum): OFF, SHADOW, LIVE
class Factor(StrEnum):
    FLOW = "flow"        # 외국인+기관 5일 누적 순매수 > 0
    LEADER = "leader"    # 시장 브리프 강도 상위 업종

@dataclass(frozen=True)
class Confirmation:
    required: int
    met: tuple[Factor, ...]
    missed: tuple[Factor, ...]
    unknown: tuple[Factor, ...]
    @property
    def determined(self) -> bool: return bool(self.met or self.missed)
    @property
    def would_block(self) -> bool: return self.determined and len(self.met) < self.required

def flow_status(smart_net_5d: int | None) -> bool | None      # None → 알 수 없음, > 0 → True
def leader_status(codes: Sequence[str] | None) -> bool | None
    # None(보정 off)·NO_BRIEF·SECTOR_UNKNOWN·SECTOR_NOT_RANKED → None
    # TOP_STRENGTH 포함 → True, 그 밖 → False
def confirm(required: int, flow: bool | None, leader: bool | None) -> Confirmation
def required_for(regime: str | None, by_regime: Mapping[str, int]) -> int   # 없으면 0
def extra_confirmation_reason(regime: str, c: Confirmation) -> str
    # "EXTRA_CONFIRMATION(strong_bear 0/1)"
```

규칙:
- 필요 개수 0 → 판정·기록 안 함.
- 두 요소 모두 알 수 없음 → `determined=False`, 막지 않음(기록에 unknown 두 개).
- 하나만 알면 그것만으로 판정(알 수 없는 요소는 미충족으로 세지 않음). 필요 2 인데 하나만 알면 그 하나가 충족이어도 `met 1 < 2` → 막힘 대상(필요 2 는 운영자가 의도한 엄격 설정).

### 3.2 설정 `MarketAnalysisSetting`

```python
extra_confirmation_mode: str = "shadow"
extra_confirmation_by_regime: dict[str, int] = field(
    default_factory=_default_extra_confirmation)
# {"strong_bull": 0, "bull": 0, "neutral": 0, "bear": 1, "strong_bear": 1}
```
검증: 모드 off·shadow·live, 체제 키는 `Regime` 값만(일부만 있어도 됨, 없는 체제는 0), 값 0~2. 기본값은 화면 입력칸이 체제 5개를 모두 보이도록 5개 키를 가진다(Check G-2).

### 3.3 DB — `V119__ma_setting_extra_confirmation.sql`

```sql
-- ma-extra-confirmation §3.3 — 약한 체제 신규 매수 추가 확인
ALTER TABLE ma_setting
    ADD COLUMN extra_confirmation_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '약세 체제 추가 확인 모드 off|shadow|live',
    ADD COLUMN extra_confirmation_by_regime JSON NULL COMMENT '체제별 필요 확인 요소 수 {regime: 0~2}, NULL 이면 기본값(bear·strong_bear 1)';
```
모델 같은 comment, 저장소는 `min_momentum_by_regime` 처럼 NULL → 기본값.

### 3.4 기록 `gate.extra_confirmation` (필요 개수 > 0 이고 모드 off 아님)

```json
{"mode": "shadow", "regime": "strong_bear", "required": 1,
 "met": ["flow"], "missed": [], "unknown": ["leader"],
 "smart_net_5d": 1224, "macro_codes": ["NO_BRIEF"],
 "would_block": false}
```
판정 예외 → `{"mode", "regime", "error": "CHECK_FAILED"}` (판단표 GATE 규칙은 `error` 키 존재로 오류를 센다 — 정상 기록엔 `error` 키를 넣지 않는다). 판정 안 함(두 요소 모두 모름)은 `would_block: false`.

---

## 4. API

- 설정 요청·응답: `extra_confirmation_mode: Literal["off","shadow","live"] = "shadow"`, `extra_confirmation_by_regime: dict[str, int]`(기본 bear·strong_bear 1).
- 프론트 `MarketAnalysisSettings` 두 필드, `MarketDecision.gate.extra_confirmation?: ExtraConfirmationRecord`.

---

## 5. UI

- 설정 탭: 분산일 카드 아래 **"약세 체제 추가 확인"** 카드 — 설명(요소 두 개·모르면 판정 안 함), 모드 선택, 체제 5개 필요 개수 입력(0~2).
- 판단 근거 줄(`decisionExtraConfirmationNote`): `약세 추가 확인 — 강한 하락 1개 필요 · 충족 없음 · 미충족 수급 · 모름 주도 업종 · 기록만 · 막힘 대상`(체제는 화면 라벨, 미충족·모름은 있을 때만). 오류면 `약세 추가 확인 — 판정 실패 · 적용` (Check G-3).
- 판단표 라벨 `extra_confirmation: '약세 추가 확인'`(GATE 규칙 그대로).
- 미진입 사유 라벨: `EXTRA_CONFIRMATION` → '약세 추가 확인 부족'.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 브리프 off·없음·업종 모름·순위 없음 | 주도 업종 = 알 수 없음 |
| 판단 사실 없음·`smart_net_5d` 없음 | 수급 = 알 수 없음 |
| 두 요소 모두 모름 | 판정 안 함, 막지 않음 |
| 체제 없음·필요 0 | 기록 안 함 |
| 판정 예외 | 기록 `error`, 막지 않음 (`_extra_confirmation` 래퍼, 분산일과 같음) |

---

## 7. Security

해당 없음.

---

## 8. Test Plan

### 8.1 domain — `tests/domain/market_analysis/test_extra_confirmation.py`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | `flow_status`: None·0·-1·1 | None·False·False·True |
| 2 | `leader_status`: None·NO_BRIEF·SECTOR_UNKNOWN·SECTOR_NOT_RANKED·TOP_STRENGTH·(TOP_STRENGTH, PLUS_BLOCKED_TREND_GATE)·BOTTOM_STRENGTH·() | None×4·True·True·False·False |
| 3 | 필요 1, 수급 True·업종 None | 통과, unknown [leader] |
| 4 | 필요 1, 수급 False·업종 False | would_block |
| 5 | 필요 1, 수급 False·업종 None | would_block (아는 요소로 판정) |
| 6 | 필요 1, 둘 다 None | determined False, would_block False |
| 7 | 필요 2, 수급 True·업종 None | would_block |
| 8 | `required_for`: 기본 dict·없는 체제·None | 1·0·0 |
| 9 | 사유 문자열 | `EXTRA_CONFIRMATION(strong_bear 0/1)` |
| 10 | 설정 검증: 모드·체제 키·0~2 | 오류 키 |

### 8.2 application — `test_extra_confirmation_check.py` + `test_buy_judgement.py`

| # | 대상 | 기대 |
|---|---|---|
| 1 | off | 기록·사유 없음 |
| 2 | 중립(필요 0) | 기록 없음 |
| 3 | shadow 막힘 대상 | 기록 would_block true, 사유 없음, 판단 불변 |
| 4 | live 막힘 대상 | 사유 `EXTRA_CONFIRMATION(...)`, 진입 없음 |
| 5 | live 충족 | 진입 |
| 6 | live 판정 안 함 | 진입(막지 않음) |
| 7 | 예외 | error 기록, 진입 막지 않음 |
| 8 | 브리프 가정 게이트 | live 사유가 `gate.macro.would_pass` 에도 반영 |
| 9 | 판단표 | 새 장치 행, GATE 규칙으로 막힘 대상·추가 차단·오류 |

### 8.3 API·저장

설정 왕복·422, 저장소 NULL → 기본값, DDL COMMENT(모델↔마이그레이션 테스트에 V119).

### 8.4 프론트 (`--no-file-parallelism`)

설정 카드 저장 payload, 판단 근거 줄 3종, 판단표 라벨, 사유 라벨.

### 8.5 실측

로컬 V119 적용 → 재판정 스크립트를 코드 경로(`confirm`)로 다시 돌려 §1.1 과 일치, 약세 체제 회차가 나오면 shadow 기록 확인(SC-6, 약세장 대기 가능).

---

## 9. Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `confirm`·`flow_status`·`leader_status`·`required_for`·사유 | Domain | `extra_confirmation.py` |
| 설정·검증 | Domain | `setting.py`, `setting_validation.py` |
| 판단표 장치 | Domain | `shadow_review.py` |
| 체크 객체 | Application | `extra_confirmation_check.py` |
| 연결 | Application | `judgement.py` (`_extra_confirmation`, `_gate_and_enter` 인자 `smart_net_5d`) |
| 컬럼·매핑 | Infrastructure | V119, `models.py`, `repositories.py` |
| 스키마 | Interfaces | `market_analysis_router.py` |
| 화면 | Front | `SettingsTab`, `utils/marketAnalysis.ts`, `types/marketAnalysis.ts`, `DecisionEvidence` |

---

## 10. Conventions

함수 40줄, 설정값 하드코딩 금지(필요 개수는 설정), DDL COMMENT, API 계약 동기화, 지침 불변. **ma-position-sizing 과 같은 파일(`judgement.py`·`setting.py`·`shadow_review.py`·설정 카드)을 고치므로 Do 는 그 PR 머지 뒤 최신 master 에서 시작.**

---

## 11. Implementation Guide

### 11.1 Implementation Order

1. [ ] domain 판정·설정·검증·판단표 (+테스트)
2. [ ] 체크 객체·judgement 연결 (+테스트)
3. [ ] V119·모델·저장소·라우터 (+테스트)
4. [ ] 프론트 (+테스트)
5. [ ] 로컬 V119·재판정·(약세 회차 시) 실회차

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | `extra_confirmation.py`, 설정·검증, 판단표 | 15 |
| 응용 | `module-2` | `extra_confirmation_check.py`, judgement 연결 | 15 |
| 저장·API | `module-3` | V119, models, 저장소, 라우터 | 10 |
| 프론트 | `module-4` | 설정 카드·근거 줄·판단표·사유 라벨 | 15 |
| 실측 | `module-5` | 재판정·실회차 | 10 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 1 | `--scope module-1,module-2` | 30 |
| 2 | `--scope module-3,module-4` | 25 |
| 3 | `--scope module-5` + analyze | 15 |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-05 | 로컬 재판정(§1.1), 설계안 C, 주도 업종은 `MacroAdjustment.codes` 재사용 | 배상규 |
| 0.2 | 2026-12-05 | Check 동기화 — 기본값 5개 키(G-2), 근거 줄 형식(G-3) | 배상규 |
