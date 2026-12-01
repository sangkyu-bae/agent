# ma-reentry-guard Design Document

> **Summary**: 손실 청산 후 14일 안 같은 종목 재진입을 진입 게이트 사유 `RECENT_LOSS_EXIT` 로 판정(기본 shadow — 기록만)하고, 매수 참고 자료에 그 종목의 최근 청산 이력을 넣는다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [ma-reentry-guard.plan.md](../../01-plan/features/ma-reentry-guard.plan.md)
> **Architecture**: Option C — 실용 균형 (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손실 청산한 종목에 곧바로 다시 들어가 같은 이유로 또 잃는 것을 막을 장치가 없고, 매수 판단 LLM 은 그 이력을 모른다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 진입 감소, 설정 컬럼 추가(V111) 배포 순서, 지침 문장 변경(reset 필요), 청산 이력 조회 추가 쿼리 |
| **SUCCESS** | 냉각 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.reentry` 기록, live 에서 사유 추가, 참고 자료 이력 줄, 로컬 실데이터(삼성전자 11-26 손절 → 11-29·30 판단 4건) 재현 |
| **SCOPE** | 같은 종목 손실 청산 냉각(기본 14일·1회), 모드 off/shadow/live, 매수 참고 자료 청산 이력 + 지침 한 문장. 섹터 단위 냉각·매매일지 기억(후보 8)·펀더 게이트(후보 7)는 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 냉각 판정은 도메인 순수 함수 하나로, 같은 입력(청산 목록·판단 시각·기준)이면 같은 결과.
- 매수 판단당 DB 조회 1회. 이력 블록(LLM 입력)과 게이트가 같은 조회 결과를 쓴다.
- off·shadow 에서 진입 판정 불변. 기존 `EntryGatePolicy.check` 호출은 인자 추가 없이 그대로 동작.
- 이미 139줄인 `_gate_and_enter` 에는 헬퍼 호출만 더한다.

### 1.2 Design Principles

- 규칙은 domain, 조회는 infrastructure, 조립은 application (Thin DDD).
- 모드·기준값 패턴은 `macro_mode`·`industry_f2_mode`·`judgement_params` 선례를 그대로 따른다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 | B 클린 | **C 실용 균형** |
|---|---|---|---|
| 새 파일 | 0 | 4~5 (포트·저장소·서비스·렌더) | 1 (`domain/reentry.py`) + V111 |
| 규칙 위치 | application(judgement.py) | domain + service | domain 순수 함수 |
| `_gate_and_enter` 증가 | 크다 | 작다 | 헬퍼 호출 2줄 |
| fake·배선 | 적음 | 많음(새 포트·DI) | 기존 `FakePositions` 에 메서드 1개 |
| 위험 | 레이어 규칙 위반 | 과한 추상화 | 낮음 |

### 2.1 데이터 흐름

```
BuyJudgement.judge(target, result, setting, regime)
  ├ held = positions.open_positions()
  ├ exits = _recent_exits(symbol, now)            ← PositionStore.recent_exits (1회, 실패 시 [] + 경고 로그)
  ├ context = _context(..., exits)                ← render_exit_history(exits) 블록 (모드 무관)
  ├ LLM → verdict → reconcile
  └ _gate_and_enter(..., exits)
        ├ assessment = assess_reentry(exits, now, params)       (mode != off)
        ├ reasons = reentry_reasons(assessment, mode)            (live 만 비어 있지 않음)
        ├ EntryGatePolicy.check(..., reentry_reasons=reasons)
        └ gate["reentry"] = reentry_record(assessment, mode)     (mode != off, 시세 없음 경로 포함)
```

### 2.2 Dependencies

| Component | Depends On | Purpose |
|---|---|---|
| `domain/market_analysis/reentry.py` | `account.ExitReason`(문자열 값만) | 판정·모드·이력 VO |
| `EntryGatePolicy.check` | — | `reentry_reasons` 를 사유 목록에 덧붙임 |
| `judgement.py` | `PositionStore.recent_exits`, `reentry.py` | 조회·전달·gate 기록 |
| `criteria_block.render_exit_history` | `reentry.RecentExit` | 참고 자료 블록 |

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/reentry.py` (신규)

```python
class ReentryMode(StrEnum):          # ma_setting.reentry_mode
    OFF = "off"; SHADOW = "shadow"; LIVE = "live"

EXIT_LABELS = {"stop": "손절가 도달", "trail": "트레일링 스톱", "trend": "추세 약화",
               "judge": "매도 판단", "target": "목표가 도달"}

@dataclass(frozen=True)
class RecentExit:
    exit_at: datetime                 # UTC
    reason: str | None                # ExitReason 값
    profit_rate: Decimal | None       # %
    holding_days: int | None
    entry_price: Decimal
    exit_price: Decimal | None

    @property
    def is_loss(self) -> bool: ...    # FR-01: profit_rate<0, 없으면 exit_price<entry_price, 둘 다 없으면 False

@dataclass(frozen=True)
class ReentryAssessment:
    losses: int                       # 기간 안 손실 청산 수
    last_loss_at: datetime | None
    days_left: int | None             # 막힘일 때 남은 달력일(올림), 아니면 None
    blocked: bool

def assess_reentry(exits: Sequence[RecentExit], now: datetime, *,
                   cooldown_days: int, max_losses: int) -> ReentryAssessment: ...
def reentry_reason(a: ReentryAssessment) -> str: ...
    # "RECENT_LOSS_EXIT(1회, 마지막 2026-11-26, 11일 남음)"
```

판정 규칙 (`assess_reentry`):

| 조건 | 결과 |
|---|---|
| `now - exit_at <= cooldown_days 일` 이고 `is_loss` 인 청산 수 = losses | |
| `losses >= max_losses` (max_losses ≥ 1) | blocked |
| `days_left` | `ceil((last_loss_at + cooldown_days일 - now) / 1일)`, 최소 1 |
| 경계 | `now - exit_at == cooldown_days 일` → 기간 안(막힘). 1초라도 넘으면 기간 밖 |

### 3.2 `JudgementParams` 추가

| 키 | 타입 | 기본 | 검증 |
|---|---|---|---|
| `reentry_cooldown_days` | int | 14 | 1~90 (`from_dict` 에서 범위 밖 ValueError) |
| `reentry_max_losses` | int | 1 | 1~5 |

### 3.3 설정 `ma_setting.reentry_mode` (V111)

```sql
ALTER TABLE ma_setting ADD COLUMN reentry_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '손실 청산 후 재진입 냉각 모드 off|shadow|live';
```

- 한 줄 COMMENT 형식(모델↔DDL 테스트 파서), `test_models_match_migration._ALTERS` 에 V111 추가.
- 설정 4계층: `setting.py` 필드 → `setting_validation`("off·shadow·live 중 하나여야 합니다") → ORM `String(8)` → `repositories` 2곳 매핑.

### 3.4 `gate.reentry` (mode ≠ off, 매수 기록)

```json
{
  "mode": "shadow",
  "losses": 1,
  "last_loss_at": "2026-11-26T11:15:43",
  "days_left": 11,
  "cooldown_days": 14,
  "max_losses": 1,
  "would_block": true,
  "exits": [{"exit_at": "2026-11-26T11:15:43", "reason": "stop", "profit_rate": "-9.42"}]
}
```

- `would_block` = 규칙상 막힘 여부(모드 무관). live 면 실제 사유에도 들어간다.
- `exits` 는 이력 블록과 같은 목록(최대 3건).
- 조회 실패 시: `{"mode", "error": "청산 이력 조회 실패"}` — 판정하지 않음(사유 추가 없음).

### 3.5 참고 자료 블록·지침 문장

`_context` 의 `render_criteria` 바로 뒤(판단 기준·사실 다음, 리포트 요약 앞)에 둔다. 조회 기간은 `reentry_cooldown_days`(기본 14일), 손익 무관, 최근 순 최대 3건. 없거나 조회 실패면 블록 생략.

```
[최근 청산 이력 — 서버 기록. 같은 종목, 최근 14일]
- 2026-11-26 청산 · 손절가 도달 · 수익률 -9.42% · 보유 0일
```

매수 지침 `[미진입 사유]` 목록 끝(활성 매매 원칙 줄 다음)에 한 문장:

> - [최근 청산 이력]이 있으면 지난 청산 사유와 지금 무엇이 다른지 rationale 의 '반대 근거' 줄에 적는다.

---

## 4. API Specification

| Method | Path | 변경 |
|---|---|---|
| GET/PUT | `/api/v1/market-analysis/settings` | `reentry_mode: Literal["off","shadow","live"] = "shadow"` 요청·응답 |

- `judgement_params` 의 두 키는 기존 JSON 경로(전용 입력 칸 없음).
- 판단 목록 응답의 `gate` 는 dict 그대로 — 키 추가만.

---

## 5. UI/UX Design

| 위치 | 변경 |
|---|---|
| `SettingsTab.tsx` | 판단 기준 영역 카드 "손실 청산 후 재진입 냉각" — 모드 선택(`MACRO_MODES`·라벨 재사용), 설명 "손실로 청산한 종목을 냉각 기간({judgement_params.reentry_cooldown_days ?? 14}일) 안에 다시 사지 않습니다. …", aria-label "재진입 냉각 모드" |
| `DecisionEvidence.tsx` | `gate.reentry` 한 줄: `재진입 냉각 — 손실 청산 1회 (마지막 2026-11-26) · 11일 남음 · 기록만 · 막힘 대상` / 기준 미만 손실: `재진입 냉각 — 손실 청산 1회 (마지막 …) · 기록만 · 기준 미만` / 손실 없음: `재진입 냉각 — 기간 안 손실 청산 없음 · 기록만` / 오류: `재진입 냉각 — 청산 이력 조회 실패 · 적용`(모드 표시). 날짜는 한국 날짜(`kstDay`) |
| `types/marketAnalysis.ts` | `MarketAnalysisSetting.reentry_mode`, `ReentryRecord`, `gate.reentry?`, `SKIP_REASON_LABELS.RECENT_LOSS_EXIT = '최근 손실 청산 종목'` |
| `utils/marketAnalysis.ts` | `decisionReentryNote(gate)`, `hasDecisionEvidence` 에 포함 |

미진입 사유 카드(`GateStatsCard`)는 `SKIP_REASON_LABELS` 로 라벨을 찾으므로 라벨 추가로 끝난다(`normalize_reason` 이 괄호 앞을 자름).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| `recent_exits` 조회 예외 | 경고 로그(스택 포함) → exits `None`, 이력 블록 생략, gate 에 `error`, 사유 추가 없음 — 매수 판단은 계속 |
| `judgement_params` 범위 밖 | 설정 검증 오류, 저장된 값이 깨져 있으면 `judgement_params()` 가 기본값으로 계속(기존) |
| 청산 행의 `profit_rate`·`exit_price` 모두 없음 | 손실로 보지 않음(이력에는 표시, 수익률 "—") |

---

## 7. Security Considerations

- 새 외부 호출 없음. 설정 API 권한은 기존과 같음.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|---|---|---|
| Domain | `assess_reentry`·`is_loss`·`reentry_reason` | pytest |
| Gate | `EntryGatePolicy.check(reentry_reasons=…)` | pytest |
| Application | `BuyJudgement` off/shadow/live, 이력 블록, 조회 실패 | pytest + fakes |
| Infra | `recent_exits` 쿼리(종목·기간·정렬), 설정 저장소, 모델↔DDL | pytest |
| API | 설정 GET/PUT `reentry_mode`, 잘못된 값 422 | pytest |
| Front | 설정 카드(S1), 판단 근거 줄(E1·E2), 미진입 사유 라벨 | Vitest + MSW |

### 8.2 Test Cases

- R1 표: 손실 13일 전 → blocked, days_left 1 / 15일 전 → 통과 / 정확히 14일 → blocked / 이익 청산 → 통과 / profit_rate 없음 + exit<entry → 손실 / 둘 다 없음 → 손실 아님 / max_losses=2 에서 1회 → 통과, 2회 → blocked
- R2 `reentry_reason` 문자열, `days_left` 올림
- G1 `reentry_reasons=()` 기본 → 기존 결과와 같음 / 사유 넣으면 passed=False, 사유 끝에 추가
- J1 off: gate 에 `reentry` 없음, 사유 없음 (이력 블록은 있음)
- J2 shadow: off 와 진입 결과·사유·포지션 수 같고 `gate.reentry.would_block=true`
- J3 live: 사유 `RECENT_LOSS_EXIT(…)`, 미진입, 포지션 없음
- J4 이력 블록: 최대 3건 최근 순, 사유 한글, 없으면 블록 없음 / 시세 없음 경로에도 `gate.reentry`
- J5 조회 실패: 판단 계속, gate `error`, 블록 생략
- P1 지침 문장 포함, `prompt_chars` 갱신
- SC-5 로컬 재현 스크립트(scratchpad): 저장된 `ma_position` 으로 11-29·30 시각 → 막힘, 12-11 이후 → 통과

---

## 9. Clean Architecture

| Component | Layer | Location |
|---|---|---|
| `ReentryMode`·`RecentExit`·`assess_reentry` | Domain | `src/domain/market_analysis/reentry.py` |
| `EntryGatePolicy.check` 인자 | Domain | `src/domain/market_analysis/account.py` |
| `PositionStore.recent_exits` 포트 | Application | `src/application/market_analysis/ports.py` |
| 조회·gate 기록·이력 블록 조립 | Application | `judgement.py`, `criteria_block.py` |
| `recent_exits` 구현 | Infrastructure | `account_repository.py` |
| 설정 스키마 | Interfaces | `market_analysis_router.py` |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, Decimal, 시각 UTC(`exit_at` naive UTC 그대로 비교 — 기존 저장 방식). 화면·사유·참고 자료에 보이는 날짜만 한국 날짜(`reentry.kst_day`, FE `kstDay`). gate 의 시각은 naive UTC ISO 그대로.
- 프론트 런타임 상수는 `src/types/*.ts` (컴포넌트 파일 export 금지).

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V111__ma_setting_reentry_mode.sql                (신규)
  src/domain/market_analysis/reentry.py                         (신규)
  src/domain/market_analysis/account.py                         (reentry_reasons 인자)
  src/domain/market_analysis/judgement_facts.py                 (JudgementParams 2키)
  src/domain/market_analysis/setting.py · setting_validation.py
  src/application/market_analysis/ports.py                      (recent_exits)
  src/application/market_analysis/judgement.py                  (조회·전달·gate)
  src/application/market_analysis/criteria_block.py             (render_exit_history)
  src/application/market_analysis/default_prompts.py            (지침 한 문장)
  src/infrastructure/market_analysis/account_repository.py      (recent_exits)
  src/infrastructure/market_analysis/models.py · repositories.py
  src/api/routes/market_analysis_router.py
  tests/... (domain·application·infra·api, fakes.FakePositions.recent_exits)
idt_front/
  src/types/marketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/SettingsTab.tsx · DecisionEvidence.tsx
  src/pages/MarketAnalysisPage/reentryGuard.test.tsx            (신규)
  src/__tests__/mocks/marketAnalysisMocks.ts
```

### 11.2 Implementation Order

1. [ ] 도메인 `reentry.py` + `JudgementParams` 2키 (R1·R2)
2. [ ] `EntryGatePolicy.check(reentry_reasons=())` (G1)
3. [ ] 포트·저장소 `recent_exits(symbol, since)` + fake (infra 테스트) — 기간 안 전부(손실 횟수 계산용), 이력 블록이 3건으로 자름
4. [ ] 설정 `reentry_mode` 4계층 + V111 + 라우터 (API·저장소·모델↔DDL 테스트)
5. [ ] `judgement.py` 조회·전달·gate, `criteria_block.render_exit_history`, 지침 문장 (J1~J5, P1)
6. [ ] 프론트 타입·유틸·설정 카드·판단 근거 줄·사유 라벨 (S1·E1·E2)
7. [ ] 로컬 V111 적용, SC-5 재현 스크립트

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인·게이트 | `module-1` | `reentry.py`, `JudgementParams`, `EntryGatePolicy` 인자 | 10 |
| 조회·설정 | `module-2` | `recent_exits` 포트·구현·fake, `reentry_mode` 4계층·V111·라우터 | 15 |
| 매수 판단 연결 | `module-3` | `judgement.py`·`criteria_block`·지침, J1~J5·P1, SC-5 재현 | 15 |
| 프론트 | `module-4` | 타입·유틸·설정 카드·판단 근거 줄·사유 라벨 | 10 |

#### Recommended Session Plan

| Session | Scope | 비고 |
|---|---|---|
| 1 | `--scope module-1,module-2` | 백엔드 기반 + 로컬 V111 적용 |
| 2 | `--scope module-3,module-4` | 연결·화면, 회귀 |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-01 | 초안 — C안, 도메인 reentry.py·PositionStore.recent_exits·EntryGatePolicy 인자, gate.reentry 모양, 이력 블록·지침, V111 | 배상규 |
| 0.2 | 2026-12-01 | Do module-1·2 반영 — (1) `recent_exits` 는 limit 없이 기간 안 전부(max_losses 최대 5 를 세야 함), 블록·gate exits 는 3건으로 자름 (2) 범위 검증은 `JudgementParams.from_dict` 의 `_RANGES`(1~90·1~5) (3) `EntryGatePolicy.check` 40줄 유지 — 섹터·재진입 사유를 한 줄로 덧붙임 | 배상규 |
| 0.3 | 2026-12-01 | Do module-3·4 반영 — (1) 조회·모드 적용·블록 렌더를 `application/market_analysis/reentry_check.py`(`check_reentry`·`render_exit_history`·`ReentryCheck`)로 분리 — judgement.py·criteria_block.py 증가를 줄임(신규 파일 1 추가) (2) `_gate_and_enter` 는 `reentry: ReentryCheck` 인자 1개 + gate 2곳 `**reentry.gate()` + 사유 1줄(기존 143→147줄, 40줄 초과는 기존 부채) (3) 매수 지침 2957→3024자 (4) 수익률은 소수 2자리로 표기·기록 (5) SC-5 로컬 재현: HC홈센타 11-26 11:15 손절 → 12-10 11:15 까지 막힘·12-11 통과 | 배상규 |
| 0.4 | 2026-12-01 | Check 반영 — 표시 날짜 KST(`kst_day`·`kstDay`), 설정 카드 설명에 실제 냉각 일수(`reentryDays`), §5 판단 근거 문구(기준 미만·오류 줄 모드) 갱신, 테스트 J6(live 재진입 + 브리프 가정 게이트)·J7·R2-KST·FE S2·E1 기준 미만·KST·사유 카드 추가 | 배상규 |
