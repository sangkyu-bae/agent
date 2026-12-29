# ma-high-position Design Document

> **Summary**: 진입부 `_gate_and_enter` 를 같은 파일 안에서 다섯 단계로 나누고, 그 위에 고점 대비 위치 게이트(기본 shadow)를 넣는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-26
> **Status**: Draft
> **Planning Doc**: [ma-high-position.plan.md](../../01-plan/features/ma-high-position.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 고점에서 크게 내려온 종목의 진입을 거를 장치가 없고, 거르는 것이 맞는지 판단할 기록도 없다 |
| **WHO** | 시장 분석 운영자(P2) — 판단 장치 표와 사후 추적 카드를 보고 live 여부를 정하는 사람 |
| **RISK** | ① 과거 재현에서 효과가 10거래일에서만 보임 ② 기준 70%면 판단의 69%가 막힘 대상 ③ 함수 분리 중 기존 게이트 동작이 바뀜 |
| **SUCCESS** | 분리 전후 판단 결과 동일, off·shadow 판단 불변, live 차단, 재현 스크립트와 구현 판정 일치, 실회차 기록 |
| **SCOPE** | 진입부 함수 분리 → 도메인 판정 → 판단 연결 → 설정·V125·API → 프론트 → 과거 재현·실측 |

---

## 1. Overview

### 1.1 Design Goals

- 분리 커밋은 저장 기록·사유·호출 순서를 바꾸지 않는다.
- 새 게이트는 이미 있는 값(판단 시점 시세, `facts.high_n`, `facts.high_n_bars`)만 쓴다. 새 조회는 없다.
- 다음 게이트를 추가할 때 고칠 곳을 판정 묶음 한 곳으로 줄인다.

### 1.2 Design Principles

- 판정 규칙은 domain 순수 함수, 모드와 기록 조립은 application.
- 판정에 실패하면 막지 않고 기록만 남긴다.
- 기존 게이트(분산일·추가 확인)와 같은 모양을 따른다.

### 1.3 설계 전 실측

봉 수 분포(고유 107건): 120봉 20건(모두 2026-11-26~27 판단), 204봉 1건, 250봉 86건. 계획 v0.1 의 '100개'는 120개의 오기다.

기준 70%, 지수 대비 중앙값(%p, 괄호는 측정 건수):

| 최소 봉 수 | 판정 | 막힘 대상 | 5거래일 미만 / 이상 | 10거래일 미만 / 이상 |
|---|---|---|---|---|
| 120 | 107 | 74 | −3.2 (68) / −4.4 (24) | −2.0 (60) / +5.2 (17) |
| **200** | 87 | 60 | −3.2 (54) / −4.4 (18) | −1.6 (46) / +9.0 (11) |
| 250 | 86 | 59 | −3.2 (53) / −4.4 (18) | −1.6 (45) / +9.0 (11) |

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 별도 모듈 | C: 절충 |
|----------|:-:|:-:|:-:|
| 방식 | 시세 없음·진입 처리만 추출 | 진입 흐름을 `entry_gate.py` 로 이동 | `judgement.py` 안에서 5단계로 분리, 입력·판정을 dataclass 로 묶음 |
| 40줄 규칙 | 못 지킴 | 지킴 | 지킴 |
| 게이트 추가 시 수정 | 3곳 | 1곳 | 1곳 |
| 위험 | 낮음 | 높음 (의존성 이동·충돌) | 중간 |

**선택: C** (사용자 결정, 2026-12-26). 40줄 규칙과 확장 지점을 얻으면서 의존성 주입과 파일 경계는 그대로 둔다.

### 2.1 단계 구성

```
_gate_and_enter(_EntryInput)
  ① _pre_checks       브리프 보정(현행·legacy) · 재무 · 분산일 · 추가 확인
  ┌─ _entry_lock ───────────────────────────────────────────────┐
  │ ② _quote_stage    보유 조회 → 동반 등락 → get_quote → 가격 진단 │
  │      시세 없음 → _record_no_quote → 끝                        │
  │ ③ _high_position  현재가 ÷ 250봉 고점            (새 판정)     │
  │ ④ _decide_gate    사유 모으기 → 가격 후보 → EntryGatePolicy    │
  │      미통과 → _record → 끝                                    │
  │ ⑤ _enter          비중 → enter 기록 → 포지션 → 연결            │
  └────────────────────────────────────────────────────────────┘
  로그 (잠금 밖, 지금과 같음)
```

지켜야 할 순서: 동반 등락 판정이 시세 조회보다 먼저이고, 가격 진단은 시세 없음 분기보다 먼저다. 잠금은 보유 조회부터 포지션 연결까지 유지한다.

### 2.2 묶음 타입 (`judgement.py`)

```python
@dataclass(frozen=True)
class _EntryInput:
    """_gate_and_enter 가 지금 받는 인자 전부 — 이름과 기본값을 그대로 옮긴다."""
    target: AnalysisTarget
    checked: _Reconciled
    base: DecisionDraft
    setting: MarketAnalysisSetting
    regime: Regime
    request_id: str
    level_input: _LevelInput | None = None
    reentry: ReentryCheck = ReentryCheck()
    recall: JournalRecallCheck = JournalRecallCheck()
    target_closes: Closes = ()
    smart_net_5d: int | None = None
    level_bars: Sequence[LevelBar] = ()


@dataclass(frozen=True)
class _Checks:
    """판단 시점 게이트 묶음 — 게이트를 더할 때 여기만 고친다."""
    reentry: ReentryCheck
    fund: FundamentalGateCheck
    recall: JournalRecallCheck          # 기록만, 사유 없음
    dist: DistributionCheck
    xc: ExtraConfirmationCheck
    corr: CorrelationCheck = CorrelationCheck()
    high: HighPositionCheck = HighPositionCheck()   # 두 번째 커밋에서 추가

    @property
    def reasons(self) -> tuple[str, ...]:
        blocking = (self.reentry, self.fund, self.corr, self.dist, self.xc, self.high)
        return tuple(r for c in blocking for r in c.reasons)

    def gate(self) -> dict[str, Any]:
        recorded = (
            self.reentry, self.fund, self.recall,
            self.corr, self.dist, self.xc, self.high,
        )
        return {k: v for c in recorded for k, v in c.gate().items()}
```

- 사유 순서와 기록 키 순서는 지금 코드와 같다. 새 게이트는 둘 다 맨 뒤(가격 후보 사유 앞)에 둔다.
- 구현(module-1)에서 단계 사이로 넘기는 값은 `_EntryState`(판정 묶음·브리프 보정·보유·시세·가격 진단)와 `_Decided`(기록 초안·최종 판단·게이트 결과·적용 보정)로 묶었다. `_EntryInput` 은 호출부가 하나뿐이라 기본값을 두지 않았다.
- 구현(module-2)에서 ③ `_high_position` 은 `_quote_stage` 안에서 부른다. 시세가 없을 때도 '시세 없음'을 기록해야 하므로 시세 없음 분기보다 먼저 판정한다.
- 정확한 메서드 경계는 구현 때 조정할 수 있다. 조건은 각 40줄 이하와 §2.1 순서 유지다.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `domain/high_position.py` | 표준 라이브러리 | 비율·막힘 대상 판정 |
| `application/high_position_check.py` | domain, `facts.judgement_params` | 모드·오류·기록 |
| `judgement.py` | `high_position_check` | ③ 단계 연결 |

---

## 3. Data Model

### 3.1 도메인 판정 (`domain/market_analysis/high_position.py`)

```python
class HighPositionMode(StrEnum):
    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"

@dataclass(frozen=True)
class HighPosition:
    pct: Decimal          # 소수 둘째 자리에서 버림 (표시·기록용)
    would_block: bool     # 버림 전 비율 < 기준

def threshold_for(regime: str | None, by_regime: Mapping[str, Decimal]) -> Decimal | None
def assess_high_position(price: Decimal, high: Decimal, threshold: Decimal) -> HighPosition
def high_position_reason(pct: Decimal, threshold: Decimal) -> str
    # "HIGH_POSITION(62.41<70)" — normalize_reason 이 괄호 앞만 센다
```

- 비율 = 현재가 ÷ 고점 × 100. 기준과 같으면 통과.
- 기록 값을 반올림하지 않고 버리는 이유: 69.996% 가 '70.00 인데 막힘'으로 보이지 않게 한다.
- 현재가가 고점보다 높으면 100% 를 넘는다. 그대로 기록하고 통과한다.
- 분석 대상에 체제가 없으면 매수 판단이 중립으로 바꾼 뒤 게이트를 부르므로 중립 기준이 적용된다. 다른 게이트와 같다.

### 3.2 설정

| 필드 | 타입 | 기본값 | 검증 |
|---|---|---|---|
| `high_position_mode` | str | `shadow` | off·shadow·live |
| `high_position_by_regime` | dict[str, Decimal] | neutral·bear·strong_bear = 70 | 체제 이름, 값 30~95 |
| `judgement_params.high_position_min_bars` | int | 200 | 60~250 |

키가 없는 체제는 판정하지 않는다. **DB 의 NULL 과 빈 객체 `{}` 는 뜻이 다르다.**

| 저장 값 | 뜻 |
|---|---|
| NULL | 기본값(세 체제 70) |
| `{}` | 모든 체제에서 판정 안 함 |
| `{"neutral": "65"}` | 중립만 65, 나머지는 판정 안 함 |

`extra_confirmation_by_regime` 의 `_int_map(...) or 기본값` 방식을 그대로 쓰면 `{}` 가 기본값으로 되돌아간다. 저장소는 객체인지로 구분하고, 저장할 때도 `{}` 를 NULL 로 바꾸지 않는다.

DB 를 직접 고쳐 값이 깨졌을 때는 이렇게 읽는다. JSON 이 객체가 아니면 기본값, 객체 안의 깨진 값은 그 체제만 건너뛴다(판정 안 함).

### 3.3 Database Schema (V125)

```sql
-- ma-high-position §3.3 — 고점 대비 위치 게이트 (판단가 ÷ 최근 250봉 고점, 체제별 기준)
ALTER TABLE ma_setting
    ADD COLUMN high_position_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '고점 대비 위치 모드 off|shadow|live';
ALTER TABLE ma_setting
    ADD COLUMN high_position_by_regime JSON NULL COMMENT '체제별 고점 대비 최소 비율 {체제: %} (NULL이면 기본값, 없는 체제는 판정 안 함)';
```

V124 는 `ma-level-fill-outcome` 이 쓴다. 두 파일은 서로 다른 테이블을 고쳐 내용은 독립적이다. 이 PR 이 먼저 병합·배포되면 나중에 들어온 V124 는 Flyway 기본 설정에서 순서 오류가 나므로, 배포 전에 두 PR 의 병합 상태를 확인한다.

### 3.4 기록 `ma_decision.gate.high_position`

```json
{"mode": "shadow", "regime": "neutral", "pct": 62.41, "high": "10610",
 "bars": 250, "threshold": 70.0, "would_block": true}
```

| 상황 | 기록 |
|---|---|
| 모드 off, 체제 기준 없음 | 키 없음 |
| 정상 | 위 형식. `error` 키를 두지 않는다 |
| 판정 불가 | `{"mode", "regime", "error"}` + 알면 `bars` |

---

## 4. API Specification

새 엔드포인트는 없다. 기존 설정 조회·저장에 필드 두 개를 더한다.

| Method | Path | 변경 |
|--------|------|------|
| GET·PUT | 시장 분석 설정 | `high_position_mode: "off"\|"shadow"\|"live"`, `high_position_by_regime: {체제: number}` |
| GET | `/decisions/gate-stats` | `devices` 에 `high_position` 행 (구조 불변) |
| GET | `/decisions/outcome-stats` | GATE 장치 비교에 자동 포함 (구조 불변) |

- 응답은 체제별 최대 손익비와 같이 숫자(float)로 준다.
- 요청에서 필드를 빼면 기본값, `{}` 를 보내면 모든 체제 판정 안 함.
- 검증 오류는 기존 방식(필드별 문구)을 쓴다.

---

## 5. UI/UX Design

### 5.1 설정 탭 카드

```
┌ 고점 대비 위치 ───────────────────────────────────────────┐
│ 현재가가 최근 250봉 고점의 몇 % 인지 보고, 기준보다 낮으면     │
│ 신규 매수를 막습니다. 비운 체제는 판정하지 않습니다.            │
│ 모드 [기록만 ▾]                                            │
│ 체제별 기준 (%)                                            │
│ 강한 상승 [  ]  상승 [  ]  중립 [70]  하락 [70]  강한 하락 [70] │
└──────────────────────────────────────────────────────────┘
```

### 5.4 Page UI Checklist

#### 설정 탭

- [ ] 카드 '고점 대비 위치', 모드 선택(aria-label '고점 대비 위치 모드')
- [ ] 체제별 입력 5개(aria-label '<체제> 고점 대비 기준'), 비우면 키를 뺀다
- [ ] 숫자로 읽을 수 없는 입력(`70e`)은 받지 않고 직전 값을 유지한다. 손익비·손절폭 칸도 같다
- [ ] 필드별 오류 문구

#### 판단 근거

- [ ] `고점 대비 위치 — 중립 62.41% (기준 70%, 250봉 고점 10,610원) · 기록만 · 막힘 대상`
- [ ] 오류: `고점 대비 위치 — 봉 부족(120봉) · 기록만`

#### 관심종목 탭

- [ ] 미진입 사유 라벨 `HIGH_POSITION` → '고점 대비 위치 미달'
- [ ] 판단 장치 표와 사후 추적 카드의 장치 이름 '고점 대비 위치'

---

## 6. Error Handling

| 상황 | 처리 | 기록 `error` |
|---|---|---|
| 시세 없음 | 기존 `QUOTE_UNAVAILABLE` 로 끝남 | '시세 없음' |
| 판단 사실 없음, 고점 없음·0 이하 | 막지 않음 | '고점 없음' |
| 봉 수 < 최소 | 막지 않음 | '봉 부족' + `bars` |
| 판정 중 예외 | 막지 않음, 경고 로그(예외 포함) | '판정 실패' |
| 모드 값이 깨짐 | off 로 처리 | 키 없음 |

판단 장치 표의 '오류' 칸에는 위 네 가지가 모두 들어간다.

---

## 7. Security Considerations

- 설정 저장 권한은 기존 그대로다. 새 외부 호출과 비밀 값은 없다.

---

## 8. Test Plan

### 8.1 분리 커밋 (동작 불변)

기존 `test_buy_judgement.py` 를 고치지 않고 통과시킨다. 분리 **전** 코드에서 먼저 통과하는 고정 테스트를 추가한다.

| # | 시나리오 | 고정하는 것 |
|---|---|---|
| R1 | 진입 성공 | gate 키 순서, 호출 순서(보유 → 시세 → 기록 → 포지션 → 연결) |
| R2 | 게이트 여러 개가 live 로 막음 | 사유 순서와 `skip_reason` 전체 문자열 |
| R3 | 시세 오류 | `QUOTE_UNAVAILABLE`, 장치 기록이 남음 |
| R4 | 포지션 생성 실패 | `mark_entry_failed` 후 예외 전달 |

### 8.2 판정·연결

| # | 대상 | 시나리오 |
|---|---|---|
| D1 | domain | 69.99·70·70.01%, 100% 초과, 버림 표시(69.996 → 69.99) |
| D2 | domain | 체제 없음·기준 없는 체제 → None |
| C1 | check | off·기준 없음 → 기록·사유 없음 |
| C2 | check | shadow → 기록만, live → 사유 |
| C3 | check | 시세 없음·고점 없음·199봉·200봉·예외 |
| J1 | judgement | shadow 와 off 의 결정·사유·프롬프트가 같음 |
| J2 | judgement | live 막힘 → 포지션 없음, 비대상 → 진입 |
| J3 | judgement | MCP 호출 수 불변 |
| J4 | judgement | live 사유가 브리프 가정 판정(`macro.would_pass`)에도 반영 |

### 8.3 설정·API·프론트

| # | 대상 | 시나리오 |
|---|---|---|
| S1 | 저장소 | NULL → 기본값, `{}` → `{}` 로 저장·조회, 깨진 값 건너뜀 |
| S2 | 검증 | 모르는 체제, 29·30·95·96, 최소 봉 수 범위 |
| S3 | 모델 | 마이그레이션 일치 목록에 V125 |
| S4 | API | 조회·저장 왕복, 권한 기존과 같음 |
| S5 | 장치 표 | `high_position` 행, 해당·추가 차단·오류 집계 |
| F1 | 프론트 | 카드 표시, 값 비우기, 저장 요청 본문 |
| F2 | 프론트 | 판단 근거 정상·오류 문구, 사유·장치 라벨 |

### 8.4 실데이터

| # | 확인 | 기대 |
|---|---|---|
| E1 | 구현한 `assess_high_position` 으로 과거 107건 재현 (읽기 전용) | 최소 200봉: 판정 87, 막힘 대상 60, 나머지 20건 봉 부족. §1.3 과 일치 |
| E2 | 로컬 V125 적용 후 설정 조회·저장 | 기존 값 유지 |
| E3 | 병합 뒤 평일 장중 회차 1회 | `gate.high_position` 기록 |
| E4 | 화면 확인 | §5.4 |

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| `high_position.py` | Domain | `idt/src/domain/market_analysis/` |
| `high_position_check.py`, `judgement.py` | Application | `idt/src/application/market_analysis/` |
| `models.py`, `repositories.py` | Infrastructure | `idt/src/infrastructure/market_analysis/` |
| `market_analysis_router.py` | Interface | `idt/src/api/routes/` |

도메인은 다른 레이어를 import 하지 않는다. 모드 해석은 application 에서만 한다.

---

## 10. Coding Convention Reference

- 테스트 먼저, 함수 40줄 이하, `print` 금지, 기준값은 설정에서 받는다.
- 주석은 `Design Ref: ma-high-position §N` 형식.
- 마이그레이션은 한 줄 COMMENT 형식.
- 프론트 상수는 `src/types/*.ts` 에 둔다.
- 새 환경 변수 없음.

---

## 11. Implementation Guide

### 11.1 File Structure

| 파일 | 변경 |
|---|---|
| `idt/src/domain/market_analysis/high_position.py` | 신규 |
| `idt/src/application/market_analysis/high_position_check.py` | 신규 |
| `idt/db/migration/V125__ma_setting_high_position.sql` | 신규 |
| `idt/src/application/market_analysis/judgement.py` | 분리, 연결 |
| `idt/src/domain/market_analysis/{setting,setting_validation,judgement_facts,shadow_review}.py` | 설정·최소 봉 수·장치 |
| `idt/src/infrastructure/market_analysis/{models,repositories}.py` | 열·매핑 |
| `idt/src/api/routes/market_analysis_router.py` | 필드 |
| `idt_front/src/types/marketAnalysis.ts`, `src/utils/marketAnalysis.ts` | 타입·라벨·문구 |
| `idt_front/src/pages/MarketAnalysisPage/{SettingsTab,DecisionEvidence}.tsx` | 카드·근거 줄 |
| 테스트와 목 데이터 | §8 |

### 11.2 Implementation Order

1. [x] 고정 테스트 R1~R4 작성, 분리 전 코드에서 통과 확인
2. [x] `_gate_and_enter` 분리 → 테스트 통과 → **단독 커밋**(커밋은 사용자 확인 뒤)
3. [x] 도메인 판정 → 조립 → 설정 필드·검증 → 판단 연결
4. [x] V125·모델·저장소·API → 장치 표
5. [x] 프론트 타입·카드·근거·라벨
6. [x] E1 재현, E2 로컬 V125 적용 (E3 장중 회차·E4 화면 확인은 병합 뒤)

커밋은 사용자가 요청할 때 한다. 분리와 기능이 섞이지 않게 2번이 끝나면 먼저 커밋 여부를 묻는다.

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 진입부 분리 | `module-1` | 고정 테스트 + 5단계 분리 (동작 불변) | 25-35 |
| 판정·설정·연결 | `module-2` | 도메인, 조립, 설정, V125, API, 장치 표 | 35-45 |
| 프론트 | `module-3` | 타입, 설정 카드, 판단 근거, 라벨 | 20-30 |
| 재현·로컬 적용 | `module-4` | E1 재현, 로컬 V125, 회귀 | 15-20 |

#### Recommended Session Plan

| Session | Phase | Scope |
|---------|-------|-------|
| 1 | Do | `--scope module-1` |
| 2 | Do | `--scope module-2` |
| 3 | Do | `--scope module-3,module-4` |
| 4 | Check + Report | 전체 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-26 | 최초 작성 — C안, 최소 200봉(사용자 결정), 봉 수 분포 실측 | 배상규 |
| 0.2 | 2026-12-26 | module-1 구현 반영 — `_EntryState`·`_Decided` 추가, 분리 전후 기록 738건 일치 | 배상규 |
| 0.3 | 2026-12-26 | module-2 구현 반영 — 고점 대비 위치 판정을 시세 단계에서 호출 | 배상규 |
| 0.4 | 2026-12-26 | module-3 구현 반영 — 체제 이름을 화면의 기존 라벨(상승·하락)로 통일 | 배상규 |
| 0.5 | 2026-12-26 | module-4 — E1 이 §1.3 의 120·200·250봉 행과 모두 일치, 로컬 V125 적용, 전체 회귀에서 새 실패 0건 | 배상규 |
| 0.6 | 2026-12-29 | 분석 갭 반영 — 깨진 설정 값 처리, 체제 없음 처리, 숫자가 아닌 입력 처리 | 배상규 |
