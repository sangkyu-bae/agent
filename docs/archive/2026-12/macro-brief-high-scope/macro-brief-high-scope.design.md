# macro-brief-high-scope Design Document

> **Summary**: 시장 브리프의 high 리스크를 원문 인용·업종 언급·업종 수로 검증하는 도메인 정책(`macro_risk.py`)을 두고, 통과하지 못한 이벤트는 medium 으로 낮춘다. −1 은 인용에서 확인된 업종에만 주고, 기존 규칙 결과는 `gate.macro.legacy` 로 함께 남긴다.
>
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Planning Doc**: [macro-brief-high-scope.plan.md](../../01-plan/features/macro-brief-high-scope.plan.md)
> **선행 설계**: `docs/archive/2026-11/macro-sector-brief/macro-sector-brief.design.md` §3.1·§3.2·§3.5

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | LLM 이 거시 뉴스를 high 로 넓게 매겨 관련 없는 업종 종목에 −1 이 걸린다. live 전환 전에 막아야 한다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록으로 보정 효과를 보고 live 전환을 결정하는 사람 |
| **RISK** | 별칭·인용 대조가 너무 엄격하면 정당한 high 까지 모두 medium 이 되어 리스크 감점이 사라진다 |
| **SUCCESS** | 표본 3건 기준 RISK_HIGH 적용 이벤트 4→1 이하, 장중 3회차에서 기존·새 규칙 결과 기록 100%, 진입 결정 변화 0 (shadow) |
| **SCOPE** | 도메인 필터·보정 규칙 → LLM 출력 스키마·지침 → 원문 저장(V109) → gate.macro 비교 기록 → 화면 강등 표시 → 장중 실측 |

---

## 1. Overview

### 1.1 Design Goals

- high 판정을 LLM 판단 그대로 쓰지 않고, 검색 원문으로 코드가 확인한 경우에만 감점에 쓴다.
- 같은 LLM 출력과 원문이면 결과가 항상 같다(순수 함수).
- 이벤트는 화면·요약에 그대로 남기고 감점만 뺀다. 무엇이 왜 강등됐는지 기록한다.
- 기존 규칙 결과를 함께 남겨 shadow 표본으로 효과를 센다.

### 1.2 Design Principles

- 날짜 원문 대조(`_written_in`)와 같은 방식이다. LLM 이 낸 값은 원문에 실제로 있을 때만 쓴다.
- 판정 규칙은 도메인 계층에, 저장·호출은 바깥 계층에 둔다.
- 기준 문장·별칭·수치는 새로 정한다(prism-insight 문장·수치를 옮기지 않음, AGPL).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| 기준 | A. 최소 변경 | B. 분리 우선 | **C. 절충 (선택)** |
|---|---|---|---|
| 구조 | `macro_brief.py` 의 `_event()` 안에 검증, 별칭도 같은 파일 | `risk_verification/` 패키지(검증기·값 객체·별칭) + 재검증 응용 서비스 + 매퍼 분리 | 새 도메인 파일 `macro_risk.py`(별칭·정규화·`HighRiskPolicy`), `_event()` 는 호출만 |
| 신규 파일 | 1 (V109) | 6 | 3 (V109, `macro_risk.py`, 테스트) |
| 복잡도 | 낮음 | 높음 | 중간 |
| 유지보수 | `macro_brief.py` 560줄대, 함수 40줄 제한 압박 | 쓸 곳이 하나뿐인데 구조가 큼 | 규칙 테스트가 독립, 기존 파일 증가 작음 |
| 위험 | 필터·검증이 엉켜 테스트 경계가 흐림 | 과설계 | 낮음 |

**선택: C** (사용자 결정 2026-11-30) — 검증 규칙만 독립 파일로 떼어 테스트하고, 브리프 흐름은 기존 구조를 그대로 쓴다.

### 2.1 Component Diagram

```
round_runner ①-1
   │
MacroBriefService._build ── Perplexity research(1회) ── research.text ──┐
   │                                                                    │
   ├─ market_brief 에이전트 → BriefModel(evidence 추가)                  │
   │                                                                    ▼
   ├─ _brief() → BriefFilterPolicy.filter(events, themes, research_text)
   │                 └─ _event() ── 기존: 업종명·심각도·날짜
   │                              └─ 신규: HighRiskPolicy.verify(...)  ← macro_risk.py
   │                                   → severity / raw_severity / downgrade / confirmed_sectors
   ├─ BriefStore.save(brief, research_text=...)  → ma_market_brief (+research_text, V109)
   │
judgement._macro_adjustment
   ├─ MacroAdjustmentPolicy.decide(...)          새 규칙 (판정·진입에 사용)
   └─ MacroAdjustmentPolicy.legacy(...)          기존 규칙 (기록만)
        → gate.macro = {...새 규칙, legacy: {value, codes}}
```

### 2.2 Data Flow

LLM JSON → 모양 검사(`BriefEventModel`) → 필터(허용 업종·심각도 값·날짜) → **high 검증(업종 수 → 인용 존재 → 인용 원문 대조 → 업종 언급)** → `RiskEvent` 저장 → 매수 판단 보정(새 규칙) + legacy 기록

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `macro_risk.HighRiskPolicy` | `macro_brief.AGGREGATE_SECTORS`, `sector.KIS_SECTOR_NAMES` | 업종 수 계산, 별칭 표 키 검증 |
| `macro_brief._event` | `HighRiskPolicy` | high 검증 호출 |
| `MacroAdjustmentPolicy` | `RiskEvent.confirmed_sectors`·`raw_severity` | 새 규칙·legacy 계산 |

순환 방지: `macro_risk.py` 는 `macro_brief.py` 를 import 하지 않는다. `AGGREGATE_SECTORS` 는 인자로 받거나 `macro_risk.py` 로 옮기고 `macro_brief.py` 가 다시 내보낸다(Do 에서 결정, 기존 import 경로 유지).

---

## 3. Data Model

### 3.1 도메인 (`idt/src/domain/market_analysis/`)

```python
# macro_risk.py (신규)
class DowngradeCode(StrEnum):
    TOO_MANY_SECTORS = "TOO_MANY_SECTORS"          # 집계 지수 제외 피해 업종 > MAX_HIGH_SECTORS
    EVIDENCE_MISSING = "EVIDENCE_MISSING"          # evidence 없음·정규화 후 15자 미만
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"      # 인용이 검색 원문에 없음
    SECTOR_NOT_IN_EVIDENCE = "SECTOR_NOT_IN_EVIDENCE"  # 인용에 피해 업종명·별칭이 하나도 없음

@dataclass(frozen=True)
class HighRiskVerdict:
    severity: str                        # 최종 심각도 (high 유지 또는 "medium")
    downgrade: DowngradeCode | None
    confirmed_sectors: tuple[str, ...]   # high 유지 시 인용에 나온 업종, 아니면 ()

class HighRiskPolicy:
    MAX_HIGH_SECTORS = 2
    MIN_QUOTE_CHARS = 15
    EVIDENCE_MAX = 300

    @staticmethod
    def verify(severity, sectors, evidence, research_text) -> HighRiskVerdict: ...
```

판정 순서 (첫 실패에서 멈춤, high 가 아니면 검사하지 않음):

| 순서 | 조건 | 실패 시 |
|---|---|---|
| 1 | `len([s for s in sectors if s not in AGGREGATE_SECTORS]) <= 2` | `TOO_MANY_SECTORS` |
| 2 | 정규화한 evidence 가 있고 조각마다 15자 이상 | `EVIDENCE_MISSING` |
| 3 | 정규화한 evidence 의 모든 조각이 정규화한 원문에 들어 있음 | `EVIDENCE_NOT_FOUND` |
| 4 | 인용에 업종명·별칭이 나온 업종이 1개 이상 → `confirmed_sectors` | `SECTOR_NOT_IN_EVIDENCE` |

**정규화 (O3 결정)**: NFKC → 소문자 → 따옴표류(`"'‘’“”「」『』` 와 백틱) 제거 → 공백 연속을 한 칸으로. 말줄임(`…`, `...`)으로 나눈 조각은 각각 원문에 있어야 한다(중간 생략 인용 허용). 조각 양끝 구두점은 지운다.

**원문 이스케이프 (analysis G-1, v0.2)**: 검색 결과가 payload 면 원문은 `json.dumps` 문자열이라 기사 속 따옴표·줄바꿈이 `\"`·`\n` 으로 남는다. 원문만 정규화 전에 `\"` `\\` `\/` → 그 글자, `\n` `\r` `\t` `\b` `\f` → 공백으로 **한 번에** 푼다(`unescape_research`). 인용은 LLM JSON 을 파서가 이미 풀었으므로 풀지 않는다 — 양쪽을 다 풀면 원문의 실제 백슬래시(`C:\new`)가 인용 쪽에서만 바뀐다.

**업종 언급 판정**: 업종마다 (1) 제외어를 인용에서 먼저 지우고 (2) 별칭 중 하나가 남은 인용에 있으면 언급으로 본다. 한글 별칭은 부분 문자열, 영문 별칭은 앞뒤가 영숫자가 아닐 때(`(?<![a-z0-9])…(?![a-z0-9])`) 대소문자 무시 — `\b` 와 달리 한글이 바로 붙어도("chip수출") 잡는다.

**별칭 표 (O2 결정 — 한국어 + 영문)** — 업종명 자체(가운뎃점·공백을 뺀 표기 포함)는 자동 포함. 아래는 초안이고, 코드(`macro_risk.SECTOR_ALIASES`)가 기준이다. Do 에서 더한 것: 영문 복수형(chemicals, chipmakers, automakers 등), `2차전지`, `steelmaker`, 운송장비·부품의 `운송장비`(업종명 변형으로는 생기지 않음).

| 업종 | 별칭 | 제외어 |
|---|---|---|
| 음식료·담배 | 식품, 음료, 주류, 담배, food, beverage, tobacco | |
| 섬유·의류 | 섬유, 의류, 패션, textile, apparel | |
| 종이·목재 | 제지, 종이, 목재, paper | |
| 화학 | 석유화학, 정유, chemical, petrochemical, refiner | |
| 제약 | 바이오, 의약품, pharma, pharmaceutical, biotech | |
| 비금속 | 시멘트, 유리, cement | |
| 금속 | 철강, 비철, steel, metal | 비금속 |
| 기계·장비 | 기계, 장비, machinery, equipment | 운송장비 |
| 전기·전자 | 전자, 반도체, 디스플레이, 배터리, 이차전지, semiconductor, chip, chips, chipmaker, electronics, display, battery | 전자담배 |
| 의료·정밀기기 | 의료기기, 정밀기기, medical device | |
| 운송장비·부품 | 자동차, 조선, 자동차부품, automaker, auto, shipbuilder, shipbuilding | |
| 유통 | 소매, 백화점, 편의점, 대형마트, 면세점, 이커머스, retail, retailer, e-commerce | |
| 전기·가스 | 전력, 가스, 한전, 유틸리티, utility, utilities, electricity | |
| 건설 | 건설사, 주택건설, 시공, construction, builder | |
| 운송·창고 | 해운, 항공, 물류, 택배, 운송, shipping, airline, logistics | 운송장비 |
| 통신 | 이동통신, 통신사, telecom | |
| 금융 | 은행, 금융지주, bank, banks, banking, lender | 금융당국, 금융위원회, 금융위, 금융감독원, 금감원, 금융시장, 금융통화위원회, 금통위 |
| 증권 | 증권사, brokerage, securities | 증권가 |
| 보험 | 보험사, insurer, insurance | 건강보험 |
| 일반서비스 | (업종명만) | |
| 제조 | 제조업, manufacturing | |
| 부동산 | 리츠, 주택시장, real estate, property, reit | |
| IT 서비스 | 소프트웨어, 인터넷, 플랫폼, software, internet | |
| 오락·문화 | 엔터, 게임, 콘텐츠, 카지노, 레저, entertainment, gaming | |
| 기타제조 | (업종명만) | |
| 출판·매체복제 | 출판, publishing | |

표 키가 `KIS_SECTOR_NAMES` 와 정확히 같은지 테스트로 확인한다(업종 추가 시 누락 방지).

### 3.2 `RiskEvent` 필드 추가 (`macro_brief.py`)

```python
@dataclass(frozen=True)
class RiskEvent:
    title: str
    severity: str                         # 최종 (강등 반영)
    affected_sectors: tuple[str, ...]
    source_date: date
    source: str | None
    raw_severity: str | None = None       # LLM 이 낸 값. None 이면 severity 와 같음(옛 행)
    downgrade: str | None = None          # DowngradeCode
    evidence: str | None = None           # 300자 이내
    confirmed_sectors: tuple[str, ...] | None = None  # None 이면 affected_sectors(옛 행)
```

`to_dict` 는 네 키를 모두 쓴다. 옛 행 복원 시 기본값으로 기존 의미를 유지한다.

### 3.3 보정 규칙 변경

```python
def _risk_codes(sector, brief, *, legacy=False):
    for e in brief.risk_events:
        if legacy:   # 기존 규칙 — LLM 원래 심각도 + 피해 업종 전체
            hit = (e.raw_severity or e.severity) == "high" and sector.name in e.affected_sectors
        else:        # 새 규칙 — 최종 심각도 + 확인된 업종
            confirmed = e.affected_sectors if e.confirmed_sectors is None else e.confirmed_sectors
            hit = e.severity == "high" and sector.name in confirmed
```

`confirmed_sectors` 가 `None`(검증 이전 행)일 때만 피해 업종 전체로 돌아간다. 빈 튜플은 "확인된 업종 없음"이다(v0.2, analysis G-4).

`MacroAdjustmentPolicy.decide(..., legacy=False)` 에 키워드 인자를 두고 `legacy()` 는 `decide(..., legacy=True)` 를 부르는 얇은 함수다. 강도 규칙(+1·하위 −1·추세 게이트)은 두 규칙에서 같다.

### 3.4 Database Schema — V109 (이 갈래 예약)

```sql
-- V109__ma_market_brief_research_text.sql
-- macro-brief-high-scope design §3.4 — 검색 원문 저장(규칙 재검증용). 기존 행은 NULL.
ALTER TABLE ma_market_brief
    ADD COLUMN research_text TEXT NULL COMMENT '브리프 검색 원문 (최대 12000자, high 검증 재현용)';
```

검색 원문은 `RESEARCH_TEXT_MAX = 12_000` 자로 잘리므로 UTF-8 기준 64KB 안 → `TEXT`. 이벤트 JSON 키 추가와 `gate.macro.legacy` 는 기존 JSON 컬럼이라 마이그레이션이 없다. 강등 건수는 저장하지 않고 이벤트에서 센다(O4 결정 — 같은 사실을 두 곳에 두지 않음).

---

## 4. API Specification

엔드포인트 추가·변경 없음. 기존 응답 모양에 필드만 추가한다(선택 필드, 하위 호환).

### 4.1 브리프 객체 (`brief_view`, 대시보드·회차 상세)

```jsonc
{
  "risk_events": [{
    "title": "한국은행 기준금리 3.25% 인상",
    "severity": "medium",                 // 최종
    "raw_severity": "high",               // 신규
    "downgrade": "TOO_MANY_SECTORS",      // 신규, 없으면 null
    "evidence": "…",                      // 신규
    "confirmed_sectors": [],              // 신규
    "affected_sectors": ["금융", "보험", "부동산", "건설", "유통"],
    "source_date": "2026-11-29", "source": "…"
  }],
  "downgraded": {"TOO_MANY_SECTORS": 1},  // 신규 — 이벤트 downgrade 를 센 값
  "...": "기존 필드 그대로"
}
```

`research_text` 는 응답에 넣지 않는다(크기).

### 4.2 판단 기록 `gate.macro`

```jsonc
{"macro": {"mode": "shadow", "value": 0, "codes": [], "brief_id": 3,
           "legacy": {"value": -1, "codes": ["RISK_HIGH"]},   // 신규
           "score": 7, "effective_score": 7, "min_score": 7, "would_pass": true, "actual_pass": true}}
```

---

## 5. UI/UX Design

### 5.1 브리프 카드 (`MarketBriefCard.tsx`) 리스크 줄

```
[중간] 한국은행 기준금리 3.25% 인상   금융, 보험, 부동산, 건설, 유통 · 2026-11-29 · 출처
       높음→중간 · 업종 범위가 넓음
[높음] 반도체 수출 공급망 의존 경고    전기·전자, 제조 · 2026-11-30 · 출처
       감점 업종: 전기·전자
```

- `downgrade` 가 있으면 둘째 줄에 `{원래 심각도}→{최종} · {사유 라벨}` (작은 글씨, muted)
- high 이고 `confirmed_sectors` 가 `affected_sectors` 보다 적으면 `감점 업종: …`
- 카드 하단 상태 줄에 강등 건수 합이 0보다 크면 `high 강등 N건`

### 5.2 판단 근거 (`DecisionEvidence` → `decisionMacroNote`)

`legacy.value` 가 `value` 와 다르면 기존 문구 뒤에 `(이전 규칙이면 −1)` 를 붙인다. 같으면 표시하지 않는다.

### 5.3 Component / Type List

| 위치 | 변경 |
|---|---|
| `src/types/marketAnalysis.ts` | `BriefRiskEvent` 선택 필드 4개, `MarketBriefView.downgraded?`, `MacroGateRecord.legacy?`, `MACRO_DOWNGRADE_LABELS` (as const 상수는 types 파일 규칙) |
| `MarketBriefCard.tsx` | 강등 줄·감점 업종 줄·강등 건수 |
| `src/utils/marketAnalysis.ts` | `decisionMacroNote` legacy 문구 |
| `__tests__/mocks/marketAnalysisMocks.ts` | 강등 이벤트 1건 추가 |

### 5.4 Page UI Checklist

#### 시장 분석 > 대시보드 / 회차 상세 브리프 카드
- [ ] 강등 이벤트: 배지는 최종 심각도(중간), 둘째 줄에 "높음→중간 · {사유}"
- [ ] high 유지 + 일부 업종 확인: "감점 업종: …"
- [ ] 강등 0건이면 추가 줄 없음, 옛 브리프(새 필드 없음) 기존과 같게 표시
- [ ] 강등 건수 표시 "high 강등 N건"

#### 관심종목 판단 근거
- [ ] legacy 와 값이 다를 때만 "(이전 규칙이면 ±1)" 표시

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| evidence 가 문자열이 아님·너무 김 | `BriefEventModel` 이 문자열로 바꾸고 300자로 자른다(거부하지 않음 — 거부하면 이벤트 전체가 버려짐, 기존 M-6 교훈) |
| 검색 실패로 원문 빈 문자열 | 날짜 대조(`_written_in`)에서 이벤트가 먼저 버려진다. high 검증까지 오면 §3.1 순서대로 판정되고 인용 대조에서 `EVIDENCE_NOT_FOUND` (v0.2, analysis G-5) |
| 원문이 JSON 문자열(payload) | 원문만 이스케이프를 풀고 대조 (§3.1, analysis G-1) |
| 원문 저장 실패 | 기존처럼 브리프 저장 실패로 경고 로그만, 회차 계속 |
| 옛 브리프 복원 | 새 키 없으면 기본값(raw=severity, confirmed=affected) |

---

## 7. Security Considerations

- 검색 원문은 공개 뉴스 요약이며 개인정보 없음. 응답에 싣지 않고 DB 에만 둔다.
- 정규식은 별칭을 `re.escape` 로 넣어 인용 문자열이 패턴이 되지 않게 한다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 도메인 단위 | `HighRiskPolicy`, 별칭·정규화, `_event` 통합, `_risk_codes` 새·legacy | pytest |
| 응용 | 브리프 서비스 research_text 전달, `brief_view.downgraded`, `_macro_gate.legacy`, 지침 길이 | pytest (fake) |
| 저장소 | 새 필드 왕복·옛 행 복원·research_text 저장 | pytest |
| 프론트 | 카드 강등 표시·decisionMacroNote | Vitest + RTL |
| 실측 | 장중 3회차 | 로컬 서버 + DB 조회 |

### 8.2 도메인 테스트 케이스 (핵심)

| # | 입력 | 기대 |
|---|---|---|
| D-1 | 표본 id=2 기준금리(5업종, high) | medium, `TOO_MANY_SECTORS`, confirmed () |
| D-2 | 표본 id=3 기준금리 | 같음 |
| D-3 | 표본 id=2 반도체 경고 [전기·전자, 제조], 인용 "chip export boom increasingly reliant…"(원문에 있음) | high 유지, confirmed (전기·전자) — 업종 수는 제조 제외 1 |
| D-4 | 표본 id=3 증안펀드 [증권, 금융], 인용 "금융당국, 증안펀드 … 논의" | medium, `SECTOR_NOT_IN_EVIDENCE` (금융당국 제외어) |
| D-5 | high, 인용 없음 | `EVIDENCE_MISSING` |
| D-6 | high, 인용이 원문과 다름(LLM 이 바꿔 씀) | `EVIDENCE_NOT_FOUND` |
| D-7 | high, 인용 "…" 로 두 조각, 둘 다 원문에 있음 | 통과 |
| D-8 | high [건설, 부동산], 인용에 "건설사" 만 | high, confirmed (건설) |
| D-9 | medium·low | 검사 없음, downgrade None |
| D-10 | 따옴표·공백·전각 차이 | 통과 |
| D-11 | "비금속" 만 나온 인용으로 금속 판정 | 금속 미확인 |
| D-12 | 별칭 표 키 == `KIS_SECTOR_NAMES` | 통과 |
| D-13 | SC-1 통합: 표본 3건 이벤트 전체 필터 후 RISK_HIGH 대상 이벤트 수 | 4 → 1 |
| D-14 | `_risk_codes` legacy: D-1 이벤트로 유통 종목 | legacy −1, 새 규칙 0 |
| D-15 | 옛 행(새 필드 없음) high 이벤트 | 새 규칙도 기존처럼 −1 |

표본 원문 픽스처는 출처 제목·기사 문장으로 만든 합성 텍스트다(실제 원문은 저장되지 않았음 — §3.4 배경).

### 8.3 응용·저장소

- A-1 `_brief()` 가 research.text 를 필터에 넘기고 강등 결과가 brief 에 들어감
- A-2 `BriefStore.save` 에 `research_text` 전달(fake 에 기록 확인), 검색 실패면 None
- A-3 `brief_view` 의 `downgraded` 집계, 새 이벤트 키 포함
- A-4 `_macro_gate` 에 `legacy` 키, mode off 면 macro 자체 없음(기존)
- A-5 `test_default_prompts`: `market_brief` 지침에 evidence·악재만·거시 medium 문장, `prompt_chars` 기대값 갱신
- R-1 저장소 왕복(새 키 4개 + research_text), R-2 옛 행 JSON 복원

### 8.4 실측 (module-6)

| SC | 방법 |
|---|---|
| SC-3 | 평일 장중 3회차 후 `ma_decision.gate` 에서 macro 있는 행 중 legacy 있는 비율, value≠legacy.value 건수 |
| SC-4 | 같은 회차 `ma_market_brief.research_text IS NOT NULL` (research_status OK 인 행) |
| SC-5 | `actual_pass` 와 shadow 이전 경로 비교 — macro_mode shadow 확인 |
| SC-6 | 브리프 카드 화면 확인 (강등 이벤트가 생긴 회차) |
| 지연·비용 | 브리프 단계 시간(기준 32.8초), cost_usd(기준 $0.060) |

---

## 9. Clean Architecture

### 9.1 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `HighRiskPolicy`, `DowngradeCode`, 별칭 표, 정규화 | Domain | `idt/src/domain/market_analysis/macro_risk.py` (신규) |
| `RiskEvent` 필드, `_event`, `_risk_codes`, `MacroAdjustmentPolicy.legacy` | Domain | `idt/src/domain/market_analysis/macro_brief.py` |
| `BriefEventModel.evidence` | Application | `idt/src/application/market_analysis/verdict_parser.py` |
| research_text 전달, `brief_view.downgraded` | Application | `idt/src/application/market_analysis/macro_brief.py` |
| `BriefStore.save(research_text=)` | Application port | `idt/src/application/market_analysis/ports.py` |
| `_macro_adjustment`·`_macro_gate` legacy | Application | `idt/src/application/market_analysis/judgement.py` |
| 지침 | Application | `idt/src/application/market_analysis/default_prompts.py` |
| 컬럼·저장·복원 | Infrastructure | `models.py`, `brief_repository.py`, `idt/db/migration/V109__…sql` |
| 화면 | Front | `idt_front/src/types/marketAnalysis.ts`, `MarketBriefCard.tsx`, `utils/marketAnalysis.ts` |

도메인은 바깥 계층을 import 하지 않는다. `macro_risk.py` 는 표준 라이브러리와 `sector.py` 만 쓴다.

---

## 10. Coding Convention Reference

- 함수 40줄 이하(`idt/CLAUDE.md`), 새 분기마다 테스트 먼저(TDD)
- 파일·핵심 로직에 `Design Ref: macro-brief-high-scope §N` / `Plan SC-N` 주석
- 구조화 출력 경로의 `INTERNAL_LLM_TAG` 유지(기존 계약 테스트)
- 프론트: 런타임 상수는 `src/types/*.ts` 에 `as const`/Record, 컴포넌트 파일에서 export 금지, prettier 전체 실행 금지
- 환경 변수 추가 없음

### 10.1 지침 변경안 (`market_brief`, 새로 쓴 문장)

기존 2번(severity) 문장을 아래로 바꾸고, 출력 형식에 `evidence` 를 추가한다.

```
1. risk_events — 특정 업종에 불리한 사건(악재)만 적는다. 부양책·지원책·수혜 소식은 risk_events 에 넣지 않고 themes 에 적는다. (날짜·출처·5개 이내 문장은 기존 유지)
2. severity — high 는 한두 업종의 실적·규제·수요에 직접 불리한 영향이 검색 결과 문장으로 확인된 사건만. 금리·환율·수출·유가·지수 흐름처럼 여러 업종에 함께 걸리는 거시 사건은 medium 이하로 적는다. medium 은 영향 가능성이 언급된 사건, low 는 그 밖.
3. evidence — high 사건은 검색 결과에서 그 업종 이름이 들어간 문장을 고치지 않고 그대로 옮긴다(영문은 영문 그대로, 300자 이내). 옮길 문장이 없으면 high 로 적지 않는다. medium·low 는 비워도 된다.
```

JSON 예시의 이벤트에 `"evidence": "검색 결과 문장 그대로 (high 필수)"` 추가. 번호가 바뀌므로 themes·summary 는 4·5번.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
├── db/migration/V109__ma_market_brief_research_text.sql          (신규)
├── src/domain/market_analysis/macro_risk.py                      (신규)
├── src/domain/market_analysis/macro_brief.py                     (수정)
├── src/application/market_analysis/{verdict_parser,macro_brief,judgement,default_prompts,ports}.py (수정)
├── src/infrastructure/market_analysis/{models,brief_repository}.py (수정)
├── scripts/replay_macro_brief_risk.py                            (신규, O5 — V109 이후 브리프 재검증)
└── tests/
    ├── domain/market_analysis/test_macro_risk.py                 (신규)
    ├── domain/market_analysis/test_macro_brief.py                (수정)
    ├── application/market_analysis/{test_macro_brief_service,test_buy_judgement,test_default_prompts}.py (수정)
    └── infrastructure/.../test_brief_repository.py               (수정)
idt_front/src/
├── types/marketAnalysis.ts                                       (수정)
├── utils/marketAnalysis.ts                                       (수정)
├── pages/MarketAnalysisPage/MarketBriefCard.tsx                  (수정)
└── __tests__/mocks/marketAnalysisMocks.ts, pages/MarketAnalysisPage/macroBrief.test.tsx (수정)
```

### 11.2 Implementation Order

1. [ ] `macro_risk.py` 테스트(D-1~D-12) → 구현
2. [ ] `RiskEvent` 필드·`_event` 연결·`_risk_codes` legacy (D-13~D-15)
3. [ ] `BriefEventModel.evidence` + 지침 + `prompt_chars`
4. [ ] V109·모델·저장소·포트·서비스 research_text, `brief_view.downgraded`
5. [ ] `judgement._macro_gate` legacy
6. [ ] 프론트 타입·카드·판단 근거 문구
7. [ ] 재검증 스크립트, 로컬 V109 적용, 지침 초기화, 장중 실측

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 검증 정책 | `module-1` | `macro_risk.py`(별칭·정규화·HighRiskPolicy) + `RiskEvent` 필드 + `_event` 연결 + 새·legacy `_risk_codes` — 도메인 테스트 D-1~D-15 | 20~25 |
| LLM 출력·지침 | `module-2` | `BriefEventModel.evidence`(자르기), `market_brief` 지침 §10.1, `prompt_chars` 기대값 | 8~10 |
| 원문 저장·응답 | `module-3` | V109·모델·`BriefStore.save(research_text=)`·저장소 왕복·서비스 전달·`brief_view.downgraded` | 12~15 |
| 판단 기록 | `module-4` | `_macro_adjustment` 에서 legacy 계산, `gate.macro.legacy` | 6~8 |
| 화면 | `module-5` | 프론트 타입·카드·판단 근거 문구·목업·테스트 | 10~12 |
| 실측 | `module-6` | 재검증 스크립트, 로컬 V109 적용, 지침 초기화, 평일 장중 3회차 SC-3~6 | 10~15 (장중) |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| 1 | Do | `--scope module-1,module-2` (worktree 생성 포함) | 30~35 |
| 2 | Do | `--scope module-3,module-4` | 20~25 |
| 3 | Do | `--scope module-5` + PR | 15~20 |
| 4 | Do·Check | `--scope module-6` (평일 장중) → `/pdca analyze` | 15~20 |

병렬 규칙(비교 문서 §4.1): worktree `wt/macro-brief-high-scope`, V109 는 이 갈래, 지침 변경 갈래끼리는 하나씩 머지 후 rebase·`prompt_chars` 재조정, 장중 실측은 한 번에 한 갈래.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — C안 선택, O1 확인 업종에만 −1, O2 한국어+영문 별칭, O3 정규화 규칙, O4 강등 건수 비저장(이벤트에서 집계), O5 기존 원문 복구 불가 확인(ai_run_step 응답 1,024자만) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — G-1 원문 JSON 이스케이프 풀기(원문만), G-2 별칭 표는 코드가 기준, G-4 `confirmed_sectors` None/빈 튜플 구분, G-5 §6 빈 원문 경로, 영문 경계 표기 | 배상규 |
