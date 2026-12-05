# ma-server-f1-f3 Design Document

> **Summary**: 새 domain 모듈이 최신·연간 손익으로 F1(수익성)·F3(성장성)을 판정하고, 매수 판단이 F2 와 같은 순서로 shadow 기록 또는 live 덮어쓰기를 한다. 기록은 새 키 `gate.fundamental_f13`, 모드는 `fundamental_server_mode`(V117, 기본 shadow). F2 코드·기록 형식은 바꾸지 않는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft (v0.2)
> **Planning Doc**: [ma-server-f1-f3.plan.md](../../01-plan/features/ma-server-f1-f3.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 숫자로 정해지는 F1·F3 를 LLM 이 판정해 흔들릴 수 있고, 재무 게이트가 그 값을 쓴다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | 계정 이름이 회사마다 달라 서버가 no_data 를 많이 내거나, 3개월 값·누적 값을 섞어 판정이 틀어진다 |
| **SUCCESS** | 실측 표본에서 서버 판정 가능 비율 ≥ 90%, 수기 대조 불일치 0, shadow 기록 100%, live 에서 F1·F3 덮어쓰기와 [판단 사실] 줄 확인 |
| **SCOPE** | 도메인 판정 → 판단 사실(손익 수집) → 매수 판단 기록·live → 설정·V117·API·프론트 → 판단표 장치 행 → 실측 |

---

## 1. Overview

### 1.1 계정 이름 실측 (2026-12-04, DART MCP, 31종목 — 2026 3분기 + 2025 사업보고서)

대형주·금융(은행·지주·보험·증권·인터넷은행)·지주·건설·바이오·게임·코스닥 소형주·인프라 펀드를 섞었다(scratchpad `f13_accounts_probe.py`·`f13_sim.py`).

| 계정 | 이름 (등장 회사 수 / 30) | 비고 |
|---|---|---|
| 영업이익 | `영업이익` 25, `영업이익(손실)` 5 | 금융 5곳이 `(손실)` 표기. 접두 "영업이익" 으로 30/30 |
| 매출 | `매출액` 27 | 없는 3곳 = KB금융·신한지주·삼성화재(금융). 카카오뱅크·미래에셋증권은 `매출액` 있음 |
| 당기순이익 | `당기순이익(손실)` 30 — **회사마다 두 줄**(같은 값) | 첫 줄 사용 |
| 자본총계 | `자본총계` 30 (재무상태표) | |
| 없음 | 맥쿼리인프라(인프라 펀드) — 손익·재무상태 0건 | no_data |

- 분기 손익의 누적 필드(`current_cumulative_amount`·`previous_cumulative_amount`)는 30/30 채워짐.
- 계정 이름 변형이 적어 **별칭 표는 접두 일치 3개로 충분**: 영업이익 → 접두 `영업이익`, 매출 → `매출액`(정확 일치, `수익(매출액)` 같은 변형은 후속 별칭), 순이익 → 접두 `당기순이익`.

**모의 판정(이 설계 규칙, 31종목)**: F1 pass 29·fail 1(카카오게임즈)·no_data 1 / F3 pass 27(매출 20·ROE 7)·fail 3(에코프로비엠 ROE 4.5·에코프로 −2.4·카카오게임즈 −11.9)·no_data 1. **판정 가능 F1·F3 모두 30/31 = 96.8%** (Plan SC-2 목표 95%·90% 충족 예상).

### 1.2 Design Goals

- 판정은 domain 순수 함수, 데이터 수집은 application(facts), 모드·기록은 judgement — F2 와 같은 층.
- F2 코드·`gate.fundamental_server` 형식은 손대지 않는다(이미 shadow 로 쌓이는 기록 호환).
- 추가 DART·LLM 호출 0.

---

## 2. Architecture

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 구조 개편 | C: 절충 |
|---|:-:|:-:|:-:|
| 방식 | `financial_health.py`·`_server_f2` 확장, 같은 기록 키에 f1·f3 | F1·F2·F3 공통 서버 판정 구조로 F2 이전 | 새 모듈 + F2 패턴의 F1·F3 처리, 새 기록 키 |
| F2 기록 형식 | 바뀜 (판단표·화면 F2 규칙 수정) | 바뀜 (호환층 필요) | **불변** |
| 새 파일 | 0 | 3+ | 2 (domain 1, migration 1) |
| 위험 | 중간 | 높음 | 낮음 |

**Selected**: C (Checkpoint 3, 사용자 선택)

### 2.1 Data Flow

```
prefetch (기존): dart_financials_latest(누적 포함) · dart_financials(연간) · dart_corp
  └─ facts._earnings(outcomes) → EarningsFacts (최신 IS·연간 IS·연간 자본총계, 기간 표기)
       JudgementFacts.earnings  (health.financial 은 F2 판별 결과 재사용)
매수 판단 _reconcile:
  _server_f2(...)            (기존)
  _server_f13(verdict, facts, params, mode)   ← 신규
     off    → 그대로
     shadow → gate.fundamental_f13 기록만
     live   → fundamental_check.F1/F3 를 서버 값으로 덮어쓰기 + 기록
  → 이후 재무 게이트(FUNDAMENTAL_GATE)·점수 등 기존 흐름 (live 면 서버 값 사용)
[판단 사실] (live 일 때만): "F1 수익성(서버 판정): pass — 2026 1~9월 누적 영업이익 …" / "F3 성장성(서버 판정): …"
판단표: Device("fundamental_f13", "buy", "fundamental_f13", DeviceKind.F13, "fundamental_server_mode")
```

---

## 3. Data Model

### 3.1 domain — `src/domain/market_analysis/fundamental_server.py` (신규)

```python
@dataclass(frozen=True)
class PeriodAmounts:
    current: int | None          # 누적(분기·반기) 또는 연간
    previous: int | None         # 전년 같은 기간 누적 또는 전년
    period: str | None           # "2026 3분기보고서 (1~9월 누적)" 등 (FilingPeriod.label)

@dataclass(frozen=True)
class EarningsFacts:
    latest_operating: PeriodAmounts | None
    latest_revenue: PeriodAmounts | None
    annual_operating: PeriodAmounts | None
    annual_net_income: int | None
    annual_equity: int | None
    annual_period: str | None
    financial: bool               # FinancialHealth.financial 재사용
    def to_dict(self) -> dict: ...

@dataclass(frozen=True)
class ServerCheck:
    result: str                   # pass | fail | no_data
    reason: str                   # 근거 문장 (기간·금액·계산식)
    basis: str | None = None      # F3: "revenue" | "roe"

def server_f1(e: EarningsFacts) -> ServerCheck
def server_f3(e: EarningsFacts, min_roe_pct: Decimal) -> ServerCheck
def account_kind(name: str) -> str | None   # "operating" | "revenue" | "net_income" | None
```

규칙:
- **F1**: `latest_operating.current` → 없으면 `annual_operating.current`. `> 0` pass, `≤ 0` fail, 둘 다 없으면 no_data. 근거 `"{기간} 영업이익 {억원} 흑자|적자"`.
- **F3**: 금융업이 아니고 매출 비교가 되면(최신 누적 대 전년 같은 기간, 없으면 연간 대 전기) `current > previous` → pass(basis revenue). 아니면 ROE = `annual_net_income ÷ annual_equity × 100`(소수 둘째 자리, 자본 ≤ 0 이면 계산 안 함) ≥ `min_roe_pct` → pass, 미달 fail(basis roe). **매출이 줄었는데 ROE 를 모르면 no_data**(매출 OR ROE 라 정할 수 없음). 매출 비교 불가 + ROE 불가 → no_data. 근거에 매출 증감률·ROE·문턱(소수 둘째 자리, 끝 0 생략).
- 금액 표기는 억 원(소수 첫째, 1억 미만은 원) — `format_won`.
- `EarningsFacts` 는 `JudgementFacts.earnings` 로 들고 다니되 **`to_dict()`(머리 사실 JSON = 프롬프트)에서 뺀다** — 프롬프트 불변.
- 수집(`facts._earnings`)은 근거 블록과 같은 기준을 쓰려고 `evidence._filing`·`_amount_pair` 를 공개 이름 `filing_of`·`amount_pair` 로 바꿔 재사용한다(분기 누적·1분기 3개월=누적).

### 3.2 `JudgementParams.min_roe_pct: Decimal = Decimal("5")` (검증 0~100)

### 3.3 설정 `MarketAnalysisSetting.fundamental_server_mode: str = "shadow"` — 값은 `F2Mode` 와 같은 off·shadow·live(같은 enum 재사용)

### 3.4 DB — `V117__ma_setting_fundamental_server_mode.sql`

```sql
-- ma-server-f1-f3 §3.4 — 재무 확인 F1(수익성)·F3(성장성) 서버 판정 모드
-- off: 판정 안 함 · shadow: gate.fundamental_f13 에 기록만 · live: F1·F3 를 서버 값으로
ALTER TABLE ma_setting
    ADD COLUMN fundamental_server_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '재무 확인 F1·F3 서버 판정 모드 off|shadow|live';
```
SQLAlchemy 모델에 같은 `comment=`.

### 3.5 기록 `gate.fundamental_f13`

```json
{
  "mode": "shadow",
  "financial": false,
  "f1": {"result": "pass", "reason": "2026 3분기보고서 (1~9월 누적) 영업이익 44.1억 원 흑자", "llm": "pass", "mismatch": false},
  "f3": {"result": "pass", "basis": "revenue", "reason": "1~9월 누적 매출 … 전년 같은 기간 대비 +115.49%", "roe": null, "threshold": "5", "llm": "pass", "mismatch": false},
  "error": null
}
```
판정 중 예외 → `{"mode", "error": "<예외 이름>"}` 만, LLM 값 유지 (FR-11).

---

## 4. API

- 설정 응답·저장 스키마에 `fundamental_server_mode: Literal["off","shadow","live"] = "shadow"` (라우터 `SettingsBody`·응답 dict). `judgement_params` 는 기존 JSON 경로로 `min_roe_pct` 가 들어감.
- 프론트 `src/types/marketAnalysis.ts`: `MarketAnalysisSetting.fundamental_server_mode`, 판단 기록 `gate.fundamental_f13?: FundamentalF13Record`.

---

## 5. UI

- 설정 탭: F2 카드 아래 **"수익성·성장성(F1·F3) 서버 판정"** 카드 — 설명 한 줄 + 모드 선택(기존 `MACRO_MODES`·라벨 재사용). ROE 문턱은 판단 임계값(`min_roe_pct`)이라고 설명에 표기.
- 판단 근거 줄(`decisionF13Note`, F2 줄 아래): `서버 F1 미달 — {근거} · F3 통과(ROE) — {근거} · 기록만 · LLM 과 다름: F1`. 손익 사실 없음 → `서버 F1·F3 — 손익 사실 없음 · 적용`, 판정 오류 → `서버 F1·F3 — 판정 오류(RuntimeError) · 기록만`.
- 판단표 해당 열: `LLM 과 다름 5 (25%) · 서버 fail F1 1·F3 3`.
- 판단표 장치 라벨 `fundamental_f13: 'F1·F3 서버 판정'`, 해당 열 뜻 `f13: 'LLM 과 다름'`.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 근거 없음·계정 없음 | 그 항목 no_data, 근거에 "계정 없음: …" |
| 분기 누적 없음(구버전 MCP) | 그 근거로는 판정 안 함 → 연간 (1분기는 3개월=누적이라 MCP 가 채움) |
| 자본총계 ≤ 0 | ROE 계산 안 함 |
| 판정 예외 | 기록에 error, LLM 값 유지, 판단 계속 |
| live + no_data | LLM 값 대신 no_data 로 덮어씀(F2 와 같음 — 재무 게이트에서 no_data 는 fail 로 세지 않음) |

---

## 7. Security

해당 없음 (새 외부 입력 없음, 설정은 기존 권한 경로).

---

## 8. Test Plan

### 8.1 domain — `tests/domain/market_analysis/test_fundamental_server.py`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | 최신 누적 영업이익 양수 | F1 pass, 근거에 기간 |
| 2 | 최신 없음·연간 음수 | F1 fail (연간) |
| 3 | 둘 다 없음 | F1 no_data |
| 4 | 매출 증가 | F3 pass basis revenue |
| 5 | 매출 감소·ROE 6% | F3 pass basis roe |
| 6 | 매출 감소·ROE 4.5% (실측 에코프로비엠) | F3 fail |
| 7 | 금융업 + 매출 있음 | 매출 무시, ROE 로 |
| 8 | 매출 비교 불가·ROE 불가 | F3 no_data |
| 9 | 자본 ≤ 0 | ROE 계산 안 함 |
| 10 | `account_kind`: `영업이익(손실)`·`당기순이익(손실)`·`매출액`·`영업비용`(None) | 분류 |
| 11 | ROE 문턱 경계 5.0% | pass |

### 8.2 application

| # | 대상 | 기대 |
|---|---|---|
| 1 | `facts._earnings` — 삼성전자형 payload(누적·두 줄 순이익) | 첫 줄 순이익, 누적 사용 |
| 2 | 최신 근거 없음 / 미제출 | 연간만으로 |
| 3 | `_server_f13` off | 기록 없음, verdict 불변 |
| 4 | shadow | 기록만, verdict 불변, mismatch 계산 |
| 5 | live | F1·F3 덮어쓰기(note "서버 판정 — …") |
| 6 | live 후 재무 게이트 | 서버 fail 이 fail 수에 들어감 |
| 7 | 예외 | error 기록, verdict 불변 |
| 8 | [판단 사실] | live 일 때만 F1·F3 줄 |
| 9 | 판단표 F13 장치 | 불일치·새로 fail·판정 불가(error 또는 f1·f3 없음) 수, detail `f1_fail`·`f3_fail` |
| 10 | `min_roe_pct` 검증 | 범위 밖 거부 |

### 8.3 API·저장

설정 저장·조회 왕복(`fundamental_server_mode`), 잘못된 값 422, 저장소 매핑, DDL COMMENT 검사(`test_migration_ddl_comments.py`).

### 8.4 프론트 (Vitest, `--no-file-parallelism`)

설정 카드 렌더·저장 payload, 판단 근거 줄, 판단표 라벨.

### 8.5 실측

- DART 20+종목 재현을 **실제 코드 경로**(prefetch → facts → server_f1·f3)로 다시 돌려 §1.1 모의값과 일치(SC-2·SC-3), 5종목 수기 대조.
- 로컬 V117 적용 → 백엔드 재시작 → 실회차 1회 shadow 기록(SC-7).

---

## 9. Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `EarningsFacts`·`server_f1`·`server_f3`·`account_kind` | Domain | `src/domain/market_analysis/fundamental_server.py` |
| `min_roe_pct` | Domain | `judgement_facts.py` |
| `fundamental_server_mode`·검증 | Domain | `setting.py`, `setting_validation.py` |
| 판단표 F13 | Domain | `shadow_review.py` |
| `_earnings` 수집 | Application | `facts.py` |
| `_server_f13`·기록 | Application | `judgement.py` |
| [판단 사실] 줄 | Application | `criteria_block.py` |
| 컬럼·매핑 | Infrastructure | `models.py`, 설정 저장소, V117 |
| 스키마 | Interfaces | `market_analysis_router.py` |
| 화면 | Front | `SettingsTab.tsx`, `utils/marketAnalysis.ts`, `types/marketAnalysis.ts` |

---

## 10. Conventions

- 함수 40줄·중첩 2단계, config 하드코딩 금지(ROE 문턱은 params), DDL COMMENT, 루트 §4-1 API 계약 동기화, 프론트 상수는 `src/types/*.ts`, 지침 문장 변경 없음(`prompt_chars` 불변 — 지침 초기화 불필요).

---

## 11. Implementation Guide

### 11.1 Implementation Order

1. [ ] domain 판정·params·설정·판단표 (+테스트)
2. [ ] facts 수집·judgement 기록/live·[판단 사실] (+테스트)
3. [ ] V117·모델·저장소·라우터 (+테스트)
4. [ ] 프론트 타입·설정 카드·근거 줄·판단표 라벨 (+테스트)
5. [ ] 로컬 V117·실측(코드 경로 재현 + 실회차)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | `fundamental_server.py`, params·설정·검증, 판단표 F13 | 20 |
| 응용 | `module-2` | `facts._earnings`, `judgement._server_f13`, `criteria_block` 줄 | 20 |
| 저장·API | `module-3` | V117, models, 저장소, 라우터 | 12 |
| 프론트 | `module-4` | 타입·설정 카드·근거 줄·판단표 라벨 | 15 |
| 실측 | `module-5` | 코드 경로 재현·수기 대조·실회차 | 15 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 1 | `--scope module-1,module-2` | 40 |
| 2 | `--scope module-3,module-4` | 27 |
| 3 | `--scope module-5` + analyze | 25 |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | 계정 이름 실측(§1.1), 설계안 C, 기록 키를 `gate.fundamental_f13` 로 분리(Plan FR-07 의 `gate.fundamental_server.f1/f3` 대신 — F2 기록 형식 보존) | 배상규 |
| 0.2 | 2026-12-04 | module-1·2 구현 반영: F3 연간 매출 대체·매출 감소+ROE 불명=no_data·ROE 소수 둘째 자리, 손익 묶음 프롬프트 제외, evidence 헬퍼 공개, 판단표 detail 키 | 배상규 |
