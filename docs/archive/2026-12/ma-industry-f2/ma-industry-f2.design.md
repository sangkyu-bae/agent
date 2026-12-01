# ma-industry-f2 Design Document

> **Summary**: 재무 건전성(F2)을 서버가 판정한다. 판단 사실 계산 때 DART 업종코드·재무상태표로 금융업 여부와 부채비율을 구하고, 매수 판단이 설정 기준으로 pass/fail 을 정해 `gate.fundamental_server` 에 남긴다. live 모드에서만 [판단 사실]에 넣고 LLM 의 F2 를 서버 값으로 덮어쓴다
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [ma-industry-f2.plan.md](../../01-plan/features/ma-industry-f2.plan.md)
> **선택 설계안**: C — 실용 균형 (도메인 순수 함수 1파일 + 기존 facts·reconcile·render 확장, DART 추가 호출 없음)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | F2(부채비율)를 LLM 이 KIS 업종 이름만 보고 판단해 금융업·지주사에서 오판하고, 같은 종목도 회차마다 결과가 갈린다 |
| **WHO** | 시장 분석 운영자(P2) — 매수 판단 근거·점수를 보는 사람 |
| **RISK** | 금융업 오판별(지주회사·금융 연결 지주), DART 재무 누락 시 판정 공백, live 전환 시 점수 분포 변화, 설정 컬럼 추가(마이그레이션) 배포 순서 |
| **SUCCESS** | 판별·부채비율 표 테스트, 로컬 오판 사례 재판정이 기대와 일치, shadow 에서 LLM 입력 불변, live 에서 판단 사실·LLM F2 일치, 진입 게이트 불변 |
| **SCOPE** | 금융업 판별 + 전 종목 F2 서버 판정, 모드 off/shadow/live(기본 shadow). 지주회사 별도 재무·수주산업·적자 바이오는 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

1. 같은 DART 입력이면 같은 F2.
2. 금융업 판별은 코드가 근거와 함께 정한다 — KIS 업종 이름에 기대지 않는다.
3. shadow 에서 LLM 입력·판정·점수 불변, 모든 모드에서 진입 게이트 불변.
4. DART 추가 호출 없음.

### 1.2 실데이터 확인 (로컬 `ma_evidence`, 2026-12-01)

| 종목 | DART KSIC | 재무상태표 유동/비유동 | 이 설계의 판별 | 서버 F2 (연결, 연간) | 기존 LLM F2 |
|---|---|---|---|---|---|
| 키움증권 | 66121 | 없음 (예수부채·차입부채 등) | 금융 (코드·구조 둘 다) | no_data — 금융업 기준 미적용 | 제외 ✅ |
| 유비쿼스홀딩스 | 64992 | 있음 | 일반 (지주 제외) | 8.67% pass | 금융으로 보고 제외 ⚠️ |
| 삼성전자 | 264 | 있음 | 일반 | 29.94% pass | "데이터 없음" no_data ⚠️ |
| 모베이스전자 | 303 | 있음 | 일반 | 208.58% fail | no_data·fail 갈림 ⚠️ |
| 다우기술 | 631 | **있음** | 일반 | 1006.86% fail | fail — **이 설계로 못 고침** (금융 연결 지주, 범위 밖) |
| 삼성중공업 | 3111 | 있음 | 일반 | 265.05% fail | fail (수주산업, 범위 밖) |

- DART `industry_code` 는 3~5자리(예: `631`, `3111`, `66121`) — 판별은 앞자리 기준.
- 주요계정 재무상태표 계정명: `유동자산`·`비유동자산`·`자산총계`·`유동부채`·`비유동부채`·`부채총계`·`자본금`·`이익잉여금`·`자본총계` (금융사는 유동/비유동 대신 `예수부채`·`차입부채` 등).

---

## 2. Architecture

### 2.0 Options (선택: C)

| | A 최소 | B 클린 | **C 실용** |
|---|:-:|:-:|:-:|
| 규칙 위치 | application(facts) | domain 패키지 + 서비스 | domain 1파일 |
| 모드 | judgement_params JSON (화면 없음) | 컬럼 + 화면 | 컬럼 + 화면 |
| 마이그레이션 | 없음 | V110 | V110 |
| 생성자·조립 변경 | 없음 | 있음 | 없음 |

### 2.1 Data Flow

```
prefetch outcomes (DART_CORP, DART_FINANCIALS, DART_FINANCIALS_LATEST, …)
  → facts.compute_facts
        └ financial_health.assess(industry_code, bs_latest or bs_annual) → FinancialHealth
          (financial, basis, debt_ratio, period, source, missing_reason)
  → JudgementFacts.health
매수 판단
  → reconcile(verdict, facts, params, mode)
        └ financial_health.server_f2(health, threshold) → ServerF2(result, reason)
        └ evidence["fundamental_server"] (mode != off)
        └ live: fundamental_check["F2"] = 서버 값
  → 참고 자료: render_criteria(..., include_f2=(mode == live)) → [판단 사실]에 F2 줄
```

pass/fail 은 매수 판단 때 `judgement_params.max_debt_ratio_pct`(기본 200)로 정한다 — `compute_facts` 시그니처를 바꾸지 않고, 섹션·전략·요약용 판단 사실에는 F2 줄을 넣지 않는다.

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/financial_health.py` (신규)

```python
FINANCIAL_KSIC_PREFIXES = ("641", "642", "649", "65", "66")   # 은행·저축, 투자기관, 기타 금융, 보험·연금, 금융 서비스
HOLDING_KSIC = "64992"                                         # 지주회사 — 금융업으로 보지 않는다
_SPLIT_ACCOUNTS = ("유동자산", "비유동자산", "유동부채", "비유동부채")

@dataclass(frozen=True)
class FinancialHealth:
    financial: bool
    basis: str                 # "KSIC 66121" · "재무상태표 유동/비유동 구분 없음" · "KSIC 64992 지주회사 — 일반" · "판별 근거 없음 — 일반"
    debt_ratio: Decimal | None # 부채총계/자본총계×100, 소수 2자리. 자본총계 ≤ 0 이면 None + reason
    period: str | None         # "2026 3분기" · "2025 연간" (근거 키 + current_name)
    source: str | None         # "dart_financials_latest" | "dart_financials"
    missing_reason: str | None # "재무 누락" · "자본잠식"

@dataclass(frozen=True)
class ServerF2:
    result: str                # pass | fail | no_data
    reason: str                # 한 줄 근거 (판단 사실·gate·note 공용)

def classify_financial(industry_code: str | None, bs_accounts: Mapping[str, int | None]) -> tuple[bool, str]: ...
def assess(industry_code: str | None, bs: Mapping[str, int | None], *, period: str | None, source: str | None) -> FinancialHealth: ...
def server_f2(health: FinancialHealth, threshold: Decimal) -> ServerF2: ...
```

판별 순서 (`classify_financial`):

1. `industry_code` 가 `64992` 로 시작 → 일반 (`KSIC 64992 지주회사 — 일반`)
2. 앞자리가 `FINANCIAL_KSIC_PREFIXES` 중 하나 → 금융 (`KSIC {code}`)
3. 재무상태표에 `자산총계`·`부채총계`가 있고 `_SPLIT_ACCOUNTS` 가 하나도 없음 → 금융 (`재무상태표 유동/비유동 구분 없음`)
4. 그 밖 → 일반 (`KSIC {code}` 또는 `판별 근거 없음`)

`server_f2`:

| 조건 | result | reason 예 |
|---|---|---|
| financial | no_data | `금융업(KSIC 66121) — 부채비율 기준 미적용` |
| 자본총계 ≤ 0 | fail | `자본잠식 — 자본총계 0 이하 (2025 연간, 연결)` |
| debt_ratio 없음 | no_data | `재무 누락 — 부채총계·자본총계 없음` |
| debt_ratio < threshold | pass | `부채비율 29.94% < 200% (2025 연간, 연결)` |
| debt_ratio ≥ threshold | fail | `부채비율 208.58% ≥ 200% (2025 연간, 연결)` |

### 3.2 `JudgementFacts` / `JudgementParams`

- `JudgementFacts.health: FinancialHealth | None = None` (기본값 — 기존 생성 코드 무수정)
- `JudgementParams.max_debt_ratio_pct: Decimal = Decimal("200")` (`judgement_params` JSON 으로 덮어쓰기 — 기존 방식). NaN·무한대 임계값은 `from_dict` 가 거절(설정 검증 오류)
- gate 의 `threshold` 는 reason 과 같은 표기(`plain_number` — `250.0` → `"250"`)

### 3.3 `facts.compute_facts` 추가분

- `DART_CORP` payload 의 `industry_code`
- 재무상태표: `DART_FINANCIALS_LATEST` 가 오류 아니고 BS 항목이 있으면 그것, 아니면 `DART_FINANCIALS`. `{account: amount(current_amount)}` 로 변환 — 금액은 `evidence.amount` (정수·쉼표 문자열, 못 읽으면 None)
- 최신 BS 가 있어도 일반 기업인데 부채총계·자본총계가 없으면(`재무 누락`) 연간으로 다시 본다. 둘 다 누락이면 최신 쪽 기록을 남긴다
- period 문자열은 payload 의 연도·보고서 구분·연결/별도(`period_label`). 연도를 모르면 빼고 적는다
- 둘 다 없으면 `health = assess(code, {}, ...)` → `missing_reason="재무 누락"`
- 예외는 삼키고 `health=None` (판단 사실 상태(`status`)에는 따로 남기지 않는다 — 서버 F2 기록이 `판단 사실 없음` 으로 드러난다)
- `health` 는 모드와 무관하게 계산해 리포트 머리 `judgement_facts.health` 에 남긴다(LLM 입력·gate 에는 영향 없음). 모드는 판단 시점(`reconcile`·`render_criteria`)에서만 적용한다

### 3.4 `gate.fundamental_server` (buy 행, mode ≠ off)

```json
{
  "mode": "shadow",
  "financial": false,
  "basis": "KSIC 303",
  "debt_ratio": "208.58",
  "threshold": "200",
  "period": "2025 연간",
  "f2": "fail",
  "reason": "부채비율 208.58% ≥ 200% (2025 연간, 연결)",
  "llm_f2": "no_data",
  "mismatch": true
}
```

`health` 가 None 이면 `{"mode": …, "f2": null, "reason": "판단 사실 없음"}`.

### 3.5 설정

| 항목 | 위치 | 기본 |
|---|---|---|
| `industry_f2_mode` | `ma_setting` 컬럼 (V110), `MarketAnalysisSetting`, 설정 API, 설정 탭 | `shadow` |
| `max_debt_ratio_pct` | `judgement_params` JSON (기존 판단 임계값과 같은 곳) | 200 |

V110:

```sql
ALTER TABLE ma_setting
    ADD COLUMN industry_f2_mode VARCHAR(8) NOT NULL DEFAULT 'shadow'
        COMMENT '재무 건전성(F2) 서버 판정 모드 off|shadow|live';
```

---

## 4. Reconcile · Render · Prompt

### 4.1 `reconcile`

- 시그니처에 `f2_mode: str` 추가 (기본 `"off"` — 기존 호출·테스트 무수정).
- mode ≠ off 이고 `facts.health` 가 있으면 `server_f2(health, params.max_debt_ratio_pct)` → `evidence["fundamental_server"]`.
- `llm_f2 = (verdict.fundamental_check or {}).get("F2", {}).get("result")`, `mismatch = llm_f2 is not None and llm_f2 != server.result`.
- live: `verdict.fundamental_check["F2"] = {"result": server.result, "note": "서버 판정 — " + server.reason}` (새 dict, 원본 불변). `evidence["fundamental_check"]` 도 덮어쓴 값.

### 4.2 `[판단 사실]` F2 줄 (live, 매수 판단만)

```
F2 재무 건전성(서버 판정): fail — 부채비율 208.58% ≥ 200% (2025 연간, 연결) · 업종 KSIC 303
```

`render_criteria(…, include_f2: bool = False)` → `render_facts(…, include_f2)`. 섹션·전략·요약 호출은 기본값 그대로.

### 4.3 매수 지침 (BUY_JUDGE)

현재:
```
   F2 재무 건전성: 부채비율이 200% 미만인가 (금융업은 no_data)
```
변경:
```
   F2 재무 건전성: [판단 사실]에 'F2 재무 건전성(서버 판정)' 줄이 있으면 그 결과를 그대로 옮긴다. 없으면 부채비율이 200% 미만인가 (금융업은 no_data)
```

- 줄이 없는 off·shadow 에서는 지침 의미가 지금과 같다 → LLM 판정 기준 불변.
- `prompt_chars` 기대값 갱신(`test_market_analysis_api.py` buy_judge).

---

## 5. API · Frontend

| 위치 | 변경 |
|---|---|
| `market_analysis_router.py` 설정 스키마·응답 | `industry_f2_mode: Literal["off","shadow","live"]` (`macro_mode` 옆) |
| `idt_front/src/types/marketAnalysis.ts` | `MarketAnalysisSettings.industry_f2_mode`, `MarketDecision.gate.fundamental_server?` |
| `SettingsTab.tsx` | 판단 기준 영역에 "재무 건전성(F2) 서버 판정" 모드 선택 (off/shadow/live, 설명 한 줄) |
| `DecisionEvidence.tsx` | `fundamental_server` 가 있으면 "서버 F2: fail — 이유 (LLM: no_data, 불일치)" 한 줄 |
| 상수 | 모드 라벨은 `types/marketAnalysis.ts` (컴포넌트 export 금지 규칙) |

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| DART 미설정·오류 | `health` 재무 누락 → F2 no_data(`재무 누락`), 금융 판별은 업종코드만으로 |
| 업종코드 없음 | 구조 판별 → 그래도 없으면 일반(`판별 근거 없음`) |
| 자본총계 ≤ 0 | fail(`자본잠식`) |
| facts 계산 예외 | `health=None`, gate `f2: null` |
| live 인데 health 없음 | 덮어쓰지 않음(LLM 값 유지), gate 에 `reason: 판단 사실 없음` |

---

## 7. Test Plan

`tests/domain/market_analysis/test_financial_health.py`
- H1 판별 표: `66121` 금융 · `641xx` 금융 · `65` 금융 · `64992` 일반 · `649` 금융(3자리 — 지주 아님을 확정 못 하지만 표대로) · `631` 일반 · 코드 없음 + 유동/비유동 없음 → 금융 · 코드 없음 + 계정 없음 → 일반
- H2 키움증권·유비쿼스홀딩스·삼성전자·모베이스전자·다우기술 실데이터 픽스처(§1.2 계정값) → 기대 판별·부채비율
- H3 `server_f2` 표: 199.99 pass / 200 fail / 자본잠식 fail / 누락 no_data / 금융 no_data, reason 문자열
- H4 기간·출처 문자열

`tests/application/market_analysis/test_facts*.py`
- F1 최신 우선, 최신 오류·빈 BS → 연간, 둘 다 없음 → 재무 누락
- F2 DART_CORP 없음 → 구조 판별

`tests/application/market_analysis/test_buy_judgement.py`
- J1 off: gate 에 `fundamental_server` 없음, 참고 자료 F2 줄 없음
- J2 shadow: 참고 자료·`fundamental_check`·점수·판정이 off 와 같고 gate 만 추가, mismatch 계산
- J3 live: 참고 자료에 F2 줄, `fundamental_check.F2` = 서버 값(note "서버 판정 — …"), 진입 게이트 인자·결과 불변
- J4 live + health 없음 → 덮어쓰기 없음

`tests/application/market_analysis/test_default_prompts.py` / API
- P1 F2 문장, `prompt_chars` 갱신
- A1 설정 GET/PUT 에 `industry_f2_mode`, 잘못된 값 422
- 저장소: 설정 왕복(기존 macro_mode 테스트 방식)

프론트
- S1 설정 탭 모드 선택·저장 요청 본문
- E1 판단 근거에 서버 F2 줄·불일치 표시

실측 (SC-7): shadow 장중 회차 1회 → `gate.fundamental_server` mismatch 수

---

## 8. Clean Architecture

| Layer | 파일 |
|---|---|
| domain | `financial_health.py`(신규), `judgement_facts.py`(health·max_debt_ratio_pct), `setting.py`(industry_f2_mode) |
| application | `facts.py`, `judgement.py`(reconcile·render 호출), `criteria_block.py`, `default_prompts.py` |
| infrastructure | `models.py`(컬럼), 설정 저장소 매핑, V110 |
| interfaces | 설정 라우터 스키마 |
| frontend | types·SettingsTab·DecisionEvidence |

---

## 9. Implementation Guide

### 9.1 Order

1. module-1 도메인 `financial_health.py` + H1~H4
2. module-2 facts 연결 + F1·F2, `JudgementFacts.health`·`max_debt_ratio_pct`
3. module-3 설정(V110·도메인·ORM·저장소·라우터) + reconcile·render·지침 + J1~J4·P1·A1
4. module-4 프론트 설정 탭·판단 근거 + S1·E1
5. 회귀, 로컬 V110 적용, SC-3 실데이터 재판정 스크립트

### 9.2 Session Guide

| Module | Scope Key | 예상 |
|---|---|---|
| 도메인 판별·F2 | `module-1` | ~120줄 + 테스트 ~150 |
| facts 연결 | `module-2` | ~50줄 + ~80 |
| 설정·reconcile·지침 | `module-3` | ~120줄 + V110 + ~150 |
| 프론트 | `module-4` | ~60줄 + ~80 |

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3,module-4` + 로컬 V110 + SC-3 |
| 3 | SC-7 장중 shadow 실측 + `/pdca analyze` |

worktree `wt/ma-industry-f2`, 브랜치 `feat/ma-industry-f2`. **V110 예약.** 배포 순서: V110 → 백엔드 → 프론트 → 매수 지침 "기본 지침으로 바꾸기".

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — C안, 실데이터 6종목 판별 확인(다우기술은 한계), KSIC 앞자리 표·구조 판별, pass/fail 은 매수 판단 때 기준값, live 만 판단 사실 F2 줄 | 배상규 |
| 0.2 | 2026-12-01 | Do 반영 — (1) 모드 값 `F2Mode`(off/shadow/live) 를 `financial_health.py` 에 둠 (2) `render_criteria` 가 설정에서 live 여부를 정해 `render_facts(include_f2=…)` 로 넘김 — 호출부 인자 추가 없음 (3) F2 줄 꼬리의 업종 근거는 금융이 아닐 때만(금융은 reason 에 이미 포함) (4) V110 은 `ADD COLUMN … COMMENT` 한 줄(모델·DDL 일치 테스트 파서 형식), 그 테스트의 ALTER 목록에 V110 추가 (5) 라우터는 `Literal` 로 받아 잘못된 값 422 (6) 프론트 모드 선택지는 기존 `MACRO_MODES`·라벨 재사용 (7) SC-3: 저장된 근거 8종목 재판정이 §1.2 표와 일치, 지씨지놈은 재무 항목 없음 → `재무 누락` no_data | 배상규 |
| 0.3 | 2026-12-01 | Check 반영 — 금액 `evidence.amount` 로 읽기(쉼표 문자열), 최신 BS 총계 누락 시 연간 재시도, 자본잠식 reason `자본총계 0 이하`, gate threshold 표기 통일, 연도 없는 기간 표기, NaN 임계값 거절, 상수명 `HOLDING_KSIC`, off 에서도 health 는 리포트에 기록(판단 영향 없음) 명시 | 배상규 |
