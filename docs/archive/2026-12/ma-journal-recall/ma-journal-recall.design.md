# ma-journal-recall Design Document

> **Summary**: 청산 저널에서 비슷한 과거 거래(같은 종목 > 같은 섹터 > 같은 체제)를 최대 3건 골라 매수·매도 참고 자료에 사실로만 넣는다(기본 shadow — 고른 결과만 기록)
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-02
> **Status**: Draft
> **Planning Doc**: [ma-journal-recall.plan.md](../../01-plan/features/ma-journal-recall.plan.md)
> **Architecture**: Option C — 실용 균형 (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 저널을 쓰지만 판단은 보지 않는다 — 과거 경험이 원칙(운영자 활성화)을 거쳐야만 판단에 닿는다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 표본 2건(고르는 품질 검증 어려움), 저널 교훈이 지시처럼 읽혀 판단을 끌고 감, 원칙과 역할 겹침, 참고 자료 길이 증가, V113 배포 순서, 매수·매도 지침 두 곳 변경 |
| **SUCCESS** | 고르기 표 테스트, shadow 에서 LLM 입력 불변 + gate 기록, on 에서 블록(최대 3건·사실만), 매수·매도 양쪽, 로컬 2건 재현 |
| **SCOPE** | 저널 고르기·블록·모드, 매수·매도 판단. 임베딩 유사도·태그 매칭·원칙 자동 활성화는 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 고르기는 도메인 순수 함수 하나 — 같은 후보·대상이면 같은 결과.
- 매수는 판단마다 1회, 매도는 회차당 1회 후보 조회(보유 포지션마다 고르기만).
- off·shadow 에서 LLM 입력 불변, 진입·청산 판정은 모든 모드에서 불변.
- 저널 저장소가 없거나 조회가 실패해도 판단은 계속(off 처럼 동작 + 기록).

### 1.2 Design Principles

- 사례(사실)는 이 블록, 규칙은 활성 원칙 — 블록에 지시 문장을 넣지 않는다.
- 재진입 냉각(`reentry_check`)·재무 게이트와 같은 모양: 도메인 규칙 + 작은 응용 모듈 + 호출부는 몇 줄.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 | B 클린 | **C 실용 균형** |
|---|---|---|---|
| 포트 | `PrincipleReader` 에 덧붙임 | 블록 공통 인터페이스 | 새 읽기 포트 `JournalRecallReader` |
| 규칙 위치 | application | domain + 공통 블록 | domain 순수 함수 |
| 머지된 코드 변경 | 적음 | 재진입·공시 블록 이전 | 생성자 선택 인자 1개씩 + DI 1줄 |
| 위험 | 포트 의미 흐려짐 | 리팩터 큼 | 낮음 |

### 2.1 데이터 흐름

```
매수 BuyJudgement.__call__
  ├ cases = _recall_cases()                         ← JournalRecallReader.recall_cases(limit=50) (off 면 조회 안 함)
  ├ recall = check_journal_recall(cases, symbol, sector, regime, setting)
  ├ _context(..., recall.block)                     ← on 일 때만 블록 (최근 청산 이력 다음)
  └ _gate_and_enter(..., recall)                    ← gate {**recall.gate()} (시세 없음 경로 포함)

매도 PositionManager.manage (회차)
  ├ cases = _recall_cases()  (회차당 1회) → _Ctx.recall_cases
  └ 포지션마다 recall = check_journal_recall(cases, position.symbol, position.sector, regime, setting)
        ├ _base(...): gate {"disclosures":…, **recall.gate()}
        └ _context(...): [매수 당시 근거] 다음에 recall.block (on)
```

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/journal_recall.py` (신규)

```python
class RecallMode(StrEnum):           # ma_setting.journal_recall_mode
    OFF = "off"; SHADOW = "shadow"; ON = "on"

@dataclass(frozen=True)
class JournalCase:
    journal_id: int
    symbol: str
    name: str | None
    sector: str | None
    entry_regime: str | None         # 매수 판단 regime
    exit_at: datetime                # UTC
    exit_reason: str | None
    profit_rate: Decimal | None
    holding_days: int | None
    one_line: str | None
    lessons: tuple[str, ...]

@dataclass(frozen=True)
class PickedCase:
    case: JournalCase
    score: int
    match: tuple[str, ...]           # ("same_symbol","same_sector","same_regime") 중

def pick_cases(cases: Sequence[JournalCase], *, symbol: str, sector: str | None,
               regime: str | None, limit: int = 3) -> list[PickedCase]: ...
```

점수·순서:

| 조건 | 점수 | match |
|---|---|---|
| `case.symbol == symbol` | +3 | `same_symbol` |
| `sector` 와 `case.sector` 둘 다 값이 있고 같음 | +2 | `same_sector` |
| `regime` 와 `case.entry_regime` 둘 다 값이 있고 같음 | +1 | `same_regime` |

점수 0 은 제외, 점수 내림차순 → `exit_at` 최근 순 → `journal_id` 큰 순, 최대 `limit`.

### 3.2 저장소 — `JournalRecallReader.recall_cases(limit, request_id)`

- `ma_journal` J ⨝ `ma_position` P(J.position_id) ⟕ `ma_decision` D(P.buy_decision_id) — P.status=closed, `exit_at` 최근 순 `limit`(50).
- lessons: JSON 배열 문자열만, 앞 2개(블록용) — 저장소는 전체를 tuple 로, 자르기는 렌더에서.

### 3.3 설정 `ma_setting.journal_recall_mode` (V113)

```sql
ALTER TABLE ma_setting ADD COLUMN journal_recall_mode VARCHAR(8) NOT NULL DEFAULT 'shadow' COMMENT '매매일지 비슷한 과거 거래 주입 모드 off|shadow|on';
```

### 3.4 `gate.journal_recall` (mode ≠ off, 매수·매도 기록)

```json
{
  "mode": "shadow",
  "candidates": 2,
  "picked": [{"journal_id": 2, "symbol": "060560", "score": 1, "match": ["same_regime"]}]
}
```

- 저장소 없음(주입 안 됨)·조회 실패: `{"mode", "error": "저널 조회 실패"}`, 블록 없음.

### 3.5 응용 — `src/application/market_analysis/journal_recall_check.py` (신규)

```python
@dataclass(frozen=True)
class JournalRecallCheck:
    block: str = ""                         # on 이고 고른 게 있을 때만
    record: dict[str, Any] | None = None    # off 면 None
    def gate(self) -> dict[str, Any]: ...   # {"journal_recall": record} | {}

def check_journal_recall(cases: Sequence[JournalCase] | None, *, symbol, sector, regime,
                         setting) -> JournalRecallCheck: ...
def render_recall_block(picked: Sequence[PickedCase]) -> str: ...
```

블록 문구(사실만, 지시 없음):

```
[비슷한 과거 거래 — 청산 저널 요약. 참고 사례]
- 2026-11-26 청산 · HC홈센타(060560) · 진입 체제 강한 하락 · 손절가 도달 · -9.42% · 보유 0일 · 매칭: 같은 체제
  요약: 약세장 속 단기 기술 신호만 근거로 진입했다가 같은 날 손절가 이탈로 청산된 거래…(120자)
  교훈: …(80자) / …(80자)
```

- 날짜는 KST(`reentry.kst_day`), 청산 사유는 `reentry.EXIT_LABELS`, 체제는 한글 라벨(응용 `application/market_analysis/regime.py` 의 `REGIME_LABELS` 재사용 — 새 도메인 상수 없음), 매칭은 `같은 종목·같은 섹터·같은 체제`.

### 3.6 지침 문장

- 매수(`[미진입 사유]` 끝, 최근 청산 이력 문장 다음): `- [비슷한 과거 거래]는 참고 사례다. 규칙으로 따르지 않고, 근거에 인용할 때는 청산일을 적는다.`
- 매도: 같은 문장을 매도 지침 판단 목록 끝에.

---

## 4. API Specification

| Method | Path | 변경 |
|---|---|---|
| GET/PUT | `/api/v1/market-analysis/settings` | `journal_recall_mode: Literal["off","shadow","on"] = "shadow"` |

---

## 5. UI/UX Design

| 위치 | 변경 |
|---|---|
| `SettingsTab.tsx` | 카드 "비슷한 과거 거래(매매일지)" — 모드 선택 off/shadow/on(라벨 끔·기록만·적용), aria-label "과거 거래 주입 모드", 설명 "청산 저널에서 같은 종목·섹터·체제의 과거 거래를 최대 3건 골라 매수·매도 판단에 사실로 보여 줍니다. 기록만이면 고른 결과만 판단 근거에 남깁니다." |
| `DecisionEvidence.tsx` | 한 줄: `과거 거래 — 2건 (같은 종목 1·같은 체제 1) · 기록만` / 없음: `과거 거래 — 비슷한 사례 없음 (후보 2) · 기록만` / 오류: `과거 거래 — 저널 조회 실패 · 적용` |
| `types/marketAnalysis.ts` | `journal_recall_mode`, `JournalRecallRecord`, `gate.journal_recall?`, `RECALL_MODES`·라벨 |
| `utils/marketAnalysis.ts` | `decisionJournalRecallNote(gate)`, `hasDecisionEvidence` 에 포함 |

모드 값이 `on`(다른 모드의 `live` 와 다름)이라 라벨 표는 별도(`RECALL_MODE_LABELS`).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 저장소 미주입(테스트·구 조립) | off 아니면 `error` 기록, 블록 없음 |
| 조회 예외 | 경고 로그(스택) → 같은 처리, 판단 계속 |
| lessons 형식 오류 | 문자열만 남김 |

---

## 7. Security Considerations

- 저널 원문은 내부 생성 텍스트. 블록은 길이를 자른다.

---

## 8. Test Plan

- R1 `pick_cases` 표: 같은 종목 우선 / 섹터 비면 체제만 / 점수 0 제외 / 동점 최근 순·id / 3건 상한 / regime None
- R2 블록 문구(KST·라벨·자르기·교훈 2개), 지시어 없음
- J1 매수 off: 조회·기록 없음 · J2 shadow: LLM 입력 off 와 같음 + gate · J3 on: 블록 위치(최근 청산 이력 다음, 리포트 요약 앞) · J4 시세 없음 기록 · J5 조회 실패·저장소 없음
- S1 매도 off/shadow/on: base gate 에 기록, on 에서 블록이 [매수 당시 근거] 다음, 회차당 조회 1회
- I1 저장소 조회(조인·순서·상한·lessons)
- P1 매수·매도 지침 문장
- SC-4 로컬 재현 스크립트

---

## 9. Clean Architecture

| Component | Layer | Location |
|---|---|---|
| 사례·점수·모드 | Domain | `journal_recall.py` |
| 포트 | Application | `ports.JournalRecallReader` |
| 블록·gate | Application | `journal_recall_check.py` |
| 조회 | Infrastructure | `journal_repository.JournalRepository.recall_cases` |
| 주입 | Interfaces(DI) | `market_analysis_di.py` judge_deps |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, 시각 naive UTC(표시만 KST), 프론트 상수는 `src/types`, prettier 사용 안 함.
- 기존 긴 함수(`BuyJudgement.__call__`·`_gate_and_enter`·`positions` 회차 함수) 증가는 호출 몇 줄로 제한.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V113__ma_setting_journal_recall_mode.sql             (신규)
  src/domain/market_analysis/journal_recall.py                      (신규)
  src/application/market_analysis/journal_recall_check.py           (신규)
  src/application/market_analysis/ports.py                          (JournalRecallReader)
  src/application/market_analysis/judgement.py · positions.py       (주입·블록·gate)
  src/application/market_analysis/default_prompts.py                (매수·매도 한 문장)
  src/infrastructure/market_analysis/journal_repository.py          (recall_cases)
  src/infrastructure/market_analysis/models.py · repositories.py
  src/domain/market_analysis/setting.py · setting_validation.py
  src/api/routes/market_analysis_router.py · src/api/market_analysis_di.py
idt_front/
  src/types/marketAnalysis.ts · src/utils/marketAnalysis.ts
  src/pages/MarketAnalysisPage/SettingsTab.tsx · DecisionEvidence.tsx
  src/pages/MarketAnalysisPage/journalRecall.test.tsx               (신규)
```

### 11.2 Implementation Order

1. [ ] 도메인 `journal_recall.py` (R1)
2. [ ] 포트·저장소 `recall_cases` + fake (I1)
3. [ ] 설정 `journal_recall_mode` 4계층 + V113 + 라우터
4. [ ] `journal_recall_check.py` + 매수 연결 (R2, J1~J5)
5. [ ] 매도 연결 (S1), DI 주입, 지침 두 문장 (P1)
6. [ ] 프론트
7. [ ] 로컬 V113, SC-4 재현

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인·조회 | `module-1` | `journal_recall.py`, 포트·`recall_cases`·fake | 10 |
| 설정 | `module-2` | `journal_recall_mode` 4계층·V113·라우터 | 8 |
| 판단 연결 | `module-3` | `journal_recall_check.py`, 매수·매도·DI·지침, SC-4 | 15 |
| 프론트 | `module-4` | 타입·유틸·설정 카드·판단 근거 줄 | 8 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` (+ 로컬 V113) |
| 2 | `--scope module-3,module-4` |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-02 | 초안 — C안, 새 포트 JournalRecallReader, 매수 판단마다·매도 회차당 조회, gate.journal_recall, 블록·지침 문구, V113 | 배상규 |
| 0.2 | 2026-12-02 | Do 반영 — (1) 저장소 미주입은 off 처럼 기록 없음(§6 의 error 기록 대신, 기존 조립·테스트 무변경) (2) 조회·모드 판단 헬퍼 `recall_enabled`·`load_cases` 를 `journal_recall_check.py` 에 둠(매수·매도 공용) (3) 매도 `_Ctx.recall`: False=끔·None=조회 실패·tuple=후보, 포지션별 `_recall()` 은 순수라 gate·블록에서 두 번 불러도 같음 (4) 매도 참고 자료는 빈 블록을 거름(`*filter(None, …)`) — off·shadow 입력 불변 (5) 지침 매수 3024→3081자, 매도 1626→1683자 (6) SC-4: 강한 하락·다른 종목 → HC홈센타 '같은 체제', 삼성전자 → [E2E] 삼성전자 '같은 종목', 강세 → 없음 | 배상규 |
| 0.3 | 2026-12-02 | Act-1 — (1) 체제 라벨은 응용 `REGIME_LABELS` 재사용(§3.5 정정) (2) 매수에서 대상 체제가 없으면 None 그대로 넘겨 체제 매칭 안 함(매도와 같게, 진입 판단의 neutral 기본값과 분리) (3) 저장소 `_lessons`: JSON 이 리스트일 때만 문자열 항목을 쓰고 문자열·dict 는 빈 값 (4) 매도 off·shadow LLM 입력 비교 테스트 추가 | 배상규 |
