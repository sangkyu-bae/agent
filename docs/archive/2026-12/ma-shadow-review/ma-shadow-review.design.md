# ma-shadow-review Design Document

> **Summary**: shadow 판단 장치(매수 7·매도 2)의 `gate.*` 기록을 장치 표 하나로 집계해 기존 미진입 사유 API·카드에 '판단 장치' 표로 더한다. 도메인 순수 집계 + 저장소 kind 인자 + 카드 안 새 컴포넌트
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **Planning Doc**: [ma-shadow-review.plan.md](../../01-plan/features/ma-shadow-review.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 장치가 늘었는데 전환 근거를 보려면 gate JSON 을 장치마다 직접 세야 한다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 장치마다 기록 모양이 달라 "막힘 대상" 정의가 다름(F2·브리프·과거 거래), 이전 기록에는 키가 없음, 표본이 적어 숫자를 과신, 미진입 사유 카드가 길어짐 |
| **SUCCESS** | 장치별 집계 순수 함수 표 테스트, 추가 차단 정의 일치, 표본 부족 표시, 기존 집계 응답 불변 + 키 추가, 매도 포함, 로컬 기록 재현 |
| **SCOPE** | 집계·표시만. 전환 권장 문구·자동 전환·새 게이트·마이그레이션·장치별 상세 목록 화면은 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 장치 정의(키·종류·모드 설정 이름)를 한 표에 두고, 집계는 그 표를 도는 순수 함수 하나로.
- 모든 장치를 같은 네 숫자(기록·해당·추가 차단·오류)로 보여 주되, '해당'의 뜻은 장치 종류마다 다르게 정의하고 화면에 적는다.
- 기존 `summarize_gates`·응답 키는 그대로.

### 1.2 Design Principles

- 키가 없는 행(이전 기록·모드 off)은 그 장치의 분모에 넣지 않는다.
- 새 기준값을 만들지 않는다(표본 부족 기준 20 만).

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 분리 우선 | **C 실용 균형 (선택)** |
|---|---|---|---|
| 집계 위치 | `entry_diagnostics.py` 안 | 새 서비스·엔드포인트 | 새 도메인 모듈 |
| API | 기존 응답 확장 | 새 엔드포인트 | 기존 응답 확장 |
| 화면 요청 | 1 | 2 | 1 |
| 기존 코드 영향 | 큼 | 없음 | 작음(저장소 인자·쿼리 2줄) |

### 2.1 데이터 흐름

```
GET /decisions/gate-stats?period&regime&include_provisional
  MarketAnalysisQueries.entry_gate_stats
    buy  = store.buy_gate_rows(since)                     (기존)
    sell = store.gate_rows(kind="sell", since)            (신규, buy_gate_rows 는 kind="buy" 위임)
    필터(미확정·체제) → 매수·매도 각각
    summary = summarize_gates(buy, ...)                   (기존, 불변)
    devices = summarize_devices(buy, sell, setting)       (신규)
  → {...기존 키, "devices": [...]}
GateStatsCard → <DeviceTable devices={data.devices} />    (신규 컴포넌트)
```

### 2.2 Dependencies

| 모듈 | 의존 |
|---|---|
| `domain/market_analysis/shadow_review.py` | `entry_diagnostics.GateRow`, `setting.MarketAnalysisSetting` |
| `application/market_analysis/queries.py` | `shadow_review.summarize_devices` |
| `infrastructure/market_analysis/query_repository.py` | `gate_rows(kind=…)` |

---

## 3. Data Model

### 3.1 도메인 — `src/domain/market_analysis/shadow_review.py` (신규)

```python
SAMPLE_MIN = 20

class DeviceKind(StrEnum):  GATE / F2 / MACRO / RECALL / DISCLOSURE

@dataclass(frozen=True)
class Device:
    id: str            # "reentry" … "sell_disclosures"
    side: str          # "buy" | "sell"
    key: str           # gate JSON 키
    kind: DeviceKind
    mode_field: str | None   # MarketAnalysisSetting 속성 이름, 없으면 None(공시: 항상 켜짐)

DEVICES: tuple[Device, ...] = (
  Device("reentry", "buy", "reentry", GATE, "reentry_mode"),
  Device("fundamental_gate", "buy", "fundamental_gate", GATE, "fundamental_gate_mode"),
  Device("correlation", "buy", "correlation", GATE, "correlation_mode"),
  Device("distribution", "buy", "distribution", GATE, "distribution_mode"),
  Device("industry_f2", "buy", "fundamental_server", F2, "industry_f2_mode"),
  Device("macro", "buy", "macro", MACRO, "macro_mode"),
  Device("journal_recall_buy", "buy", "journal_recall", RECALL, "journal_recall_mode"),
  Device("journal_recall_sell", "sell", "journal_recall", RECALL, "journal_recall_mode"),
  Device("sell_disclosures", "sell", "disclosures", DISCLOSURE, None),
)

def summarize_devices(buy: Sequence[GateRow], sell: Sequence[GateRow], setting) -> list[dict]
```

장치마다 `{"id", "side", "kind", "mode", "records", "hits", "extra", "errors", "sample_short"}`, 종류별 보조 `detail`:

| 종류 | records | hits (해당) | extra (추가 차단) | errors | detail |
|---|---|---|---|---|---|
| GATE | 키 있는 행 | `would_block` true | `would_block` ∧ `gate.passed` true | `error` 키 있음 | — |
| F2 | 키 있는 행 | `mismatch` true | 서버 `f2`=fail ∧ LLM≠fail (live 면 새로 fail) | `f2` null | `{"server_fail": n}` |
| MACRO | 키 있는 행 | `would_pass`≠`actual_pass` (둘 다 bool) | `would_pass` false ∧ `actual_pass` true (live 면 새로 막힘) | — (0) | `{"to_pass": n, "to_block": n}` |
| RECALL | 키 있는 행 | `picked` 길이 ≥ 1 | null | `error` 키 있음 | — |
| DISCLOSURE | 키 있는 행 | `critical` 길이 ≥ 1 | null | `error` 값 있음 | — |

- `mode`: `getattr(setting, mode_field)`, 없으면 `"always"`.
- `sample_short = records < SAMPLE_MIN`.
- 키 값이 dict 가 아니면 그 행은 세지 않음.

### 3.2 저장소

- `QueryRepository.gate_rows(*, kind: str, since, request_id) -> list[GateRow]` — 기존 `buy_gate_rows` 본문을 옮기고 `where kind == kind`. `buy_gate_rows` 는 `gate_rows(kind="buy", …)` 위임(포트·호출자 불변).
- 포트 `QueryStore` 에 `gate_rows` 추가.

### 3.3 응답

```json
"devices": [
  {"id": "reentry", "side": "buy", "kind": "gate", "mode": "shadow",
   "records": 9, "hits": 0, "extra": 0, "errors": 0, "sample_short": true, "detail": {}},
  {"id": "macro", "side": "buy", "kind": "macro", "mode": "shadow",
   "records": 23, "hits": 2, "extra": 1, "errors": 0, "sample_short": false,
   "detail": {"to_pass": 1, "to_block": 1}}
]
```

순서는 `DEVICES` 순서. 매도 행에도 미확정 제외·체제 필터를 같은 방식으로 적용.

---

## 4. API Specification

| Endpoint | 변경 |
|---|---|
| `GET /api/v1/market-analysis/decisions/gate-stats` | 응답에 `devices` 추가. 쿼리 파라미터·기존 키 불변 |

---

## 5. UI/UX Design

- `GateStatsCard` 의 `Body` 끝에 `<DeviceTable devices={data.devices} />` (신규 `DeviceTable.tsx`).
- 표 제목 '판단 장치 (기록으로 본 전환 영향)', 열: 장치 · 모드 · 기록 · 해당 · 추가 차단 · 오류.
- 장치 이름(`SHADOW_DEVICE_LABELS`, `src/types/marketAnalysis.ts`):
  재진입 냉각 · 약세장 재무 게이트 · 보유 동반 등락 · 시장 분산일 · F2 서버 판정 · 시장 브리프 보정 · 과거 거래(매수) · 과거 거래(매도) · 보유 중 공시(매도)
- '해당' 뜻(`SHADOW_HIT_LABELS`, 종류별): gate '막힘 대상' · f2 'LLM 과 다름' · macro '통과 여부 바뀜' · recall '사례 고름' · disclosure '중대 공시'.
- 셀: 해당은 `n (r%)`(records 0 이면 '-'), 추가 차단 null 이면 '-'. 모드 라벨은 기존 `MACRO_MODE_LABELS`·`RECALL_MODE_LABELS`, `always` 는 '항상'.
- 표본 부족 행: 장치 이름 뒤 '· 표본 부족' 배지(muted).
- 표 아래 한 줄: "추가 차단 = 막힘 대상이면서 실제 게이트는 통과한 판단 — 켜면 새로 막힙니다. 표본 20건 미만은 표본 부족."
- 기존 카드 문구·what-if 는 그대로.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| gate 가 None·키 없음·dict 아님 | 그 장치에서 세지 않음 |
| 설정에 모드 속성 없음 | `"always"` |
| 매도 행 조회 실패 | 기존 집계처럼 예외 전파(같은 저장소·세션) — 화면은 기존 오류 처리 |

---

## 7. Security Considerations

- 읽기 전용, 기존 권한(`require_view`) 그대로.

---

## 8. Test Plan

| 층 | 범위 |
|---|---|
| 도메인 | `test_shadow_review.py` V1(GATE)·V2(F2)·V3(MACRO)·V4(RECALL·DISCLOSURE)·V5(표본 경계·모드·순서) |
| 저장소 | `gate_rows(kind="sell")` 가 매도만, `buy_gate_rows` 그대로 |
| 응용 | `entry_gate_stats` 에 devices, 기존 키 불변, 매도에도 필터 |
| API | 응답 계약 |
| 프론트 | `shadowReview.test.tsx` T1(표 렌더·비율)·T2(표본 부족·'-')·T3(모드 라벨·항상) |

### 8.1 Test Cases

- V1: 키 없음 → 0, would_block+passed → hits·extra, would_block+passed false → hits 만, passed 없음(시세 없음 경로) → extra 아님, error → errors
- V2: mismatch → hits, server fail ∧ llm pass → extra, f2 null → errors, detail.server_fail
- V3: would/actual (False,True)→to_block·extra, (True,False)→to_pass, None 포함 → 세지 않음
- V4: picked [] vs [1] / error, critical [] vs [1] / error 값
- V5: records 19 → sample_short, 20 → 아님, mode 값, `DEVICES` 순서 그대로

---

## 9. Clean Architecture

| 층 | 파일 | 규칙 |
|---|---|---|
| Domain | `shadow_review.py` | 도메인만 |
| Application | `queries.py`, `ports.py` | 저장소 포트로만 |
| Infrastructure | `query_repository.py` | 조회만 |
| Interface | 라우터 변경 없음 | — |

---

## 10. Coding Convention Reference

- 함수 40줄·if 2단계, Design Ref 주석 `ma-shadow-review §n`.
- 프론트 상수는 `src/types/marketAnalysis.ts`, 컴포넌트 파일 런타임 상수 export 금지, prettier 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  src/domain/market_analysis/shadow_review.py                  (신규)
  src/application/market_analysis/ports.py                     (gate_rows)
  src/application/market_analysis/queries.py                   (devices)
  src/infrastructure/market_analysis/query_repository.py       (gate_rows, buy 위임)
  tests/domain/market_analysis/test_shadow_review.py           (신규)
  tests/... (저장소·응용·API 갱신)
idt_front/
  src/types/marketAnalysis.ts                                  (타입·라벨)
  src/pages/MarketAnalysisPage/DeviceTable.tsx                 (신규)
  src/pages/MarketAnalysisPage/GateStatsCard.tsx               (한 줄)
  src/pages/MarketAnalysisPage/shadowReview.test.tsx           (신규)
  src/__tests__/mocks/marketAnalysisMocks.ts                   (devices)
```

### 11.2 Implementation Order

1. [ ] 도메인 `shadow_review.py` (V1~V5)
2. [ ] 저장소 `gate_rows` + 포트
3. [ ] `entry_gate_stats` devices + 응용·API 테스트
4. [ ] 프론트 타입·라벨·`DeviceTable`·목 (T1~T3)
5. [ ] 로컬 기록 재현(API 인프로세스 결과 = 스크립트 결과)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | `shadow_review.py`, V1~V5 | 8 |
| 저장소·응용 | `module-2` | `gate_rows`·포트·`entry_gate_stats`·API, SC-5 재현 | 8 |
| 프론트 | `module-3` | 타입·라벨·`DeviceTable`·목·테스트 | 8 |

#### Recommended Session Plan

| Session | Scope |
|---|---|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3` |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-03 | 초안 — C안(사용자 결정), 장치 표 9개(매수 7·매도 2)·종류 5개, 네 숫자(기록·해당·추가 차단·오류) + 종류별 정의, `gate_rows(kind)`, 카드 안 `DeviceTable` | 배상규 |
| 0.2 | 2026-12-03 | Do 반영(module-1·2) — (1) 종류별 규칙은 이름 있는 함수 표 `_RULES`(해당·추가 차단·오류) (2) 체제 필터를 `queries._by_regime` 로 묶어 매수·매도에 같이 적용 (3) SC-5 로컬 재현(30일, 매수 74·매도 3): reentry 9·fundamental_gate 6·correlation 3·distribution 0·F2 11(LLM 과 다름 1·서버 fail 2·추가 0)·macro 23(바뀜 0)·과거 거래 매수 3·매도 0·공시 0, 막힘 대상 0 — Plan 직접 집계와 같음 (4) 백엔드 1262 passed, `shadow_review.py` 100% | 배상규 |
| 0.3 | 2026-12-03 | Do 반영(module-3) — (1) `devices` 는 이전 서버 응답에 없을 수 있어 타입은 optional, 비어 있으면 표를 그리지 않음 (2) 목 데이터 `MA_GATE_STATS` 는 바꾸지 않음(기존 카드 테스트 영향 없음) — 표 테스트는 자체 응답 사용 (3) 모드 라벨은 과거 거래만 `RECALL_MODE_LABELS`, 나머지 `MACRO_MODE_LABELS`, always 는 '항상' (4) 프론트 MarketAnalysis·utils·types 559 passed, eslint 0, tsc 새 오류 없음 | 배상규 |
| 0.4 | 2026-12-04 | Act-1 — (1) 표 위에 제목 '판단 장치 (기록으로 본 전환 영향)' (2) '해당' 셀은 `{종류별 뜻} n (r%)` 형식(뜻을 셀에 같이), F2 는 `· 서버 fail n` 덧붙임 — 다른 detail 은 화면에서 계산 가능해 API 만 (3) 안내 문장에 F2·브리프 보정의 추가 차단 뜻 추가 (4) 표는 펼침 고정(접기 없음) (5) `entry_gate_stats` 의 매도 조회·필터를 `_sell_rows` 로 분리 (6) 테스트: 매도 미확정 제외(Q2), API 가 devices 를 그대로 넘김(A2), 화면 제목·F2·안내 문장 | 배상규 |
