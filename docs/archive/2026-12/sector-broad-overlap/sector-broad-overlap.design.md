# sector-broad-overlap Design Document

> **Summary**: 상위 업종 표와 겹침 계산 함수 하나를 도메인에 두고, 섹터 한도·gate 기록·매수 참고 자료 보유 줄이 그 함수를 함께 쓴다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Planning Doc**: [sector-broad-overlap.plan.md](sector-broad-overlap.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 대분류 이름으로 들어온 종목이 하위 업종 보유분과 따로 세어져 섹터 집중 한도를 피한다 |
| **WHO** | 시장 분석 운영자(P2) — 회차 결과·미진입 사유를 보는 사람 |
| **RISK** | 겹침 표가 실제 KIS 업종 계층과 다르면 엉뚱한 종목이 막힌다. 양방향 계산이라 "제조"·"금융" 후보가 쉽게 막힌다 |
| **SUCCESS** | 넓은 이름 후보·하위 업종 후보 양쪽에서 겹침 수가 한도·비율·보유 줄·gate 기록에 같게 반영되고, 정확 일치만 있는 기존 경우는 결과가 그대로다 |
| **SCOPE** | 도메인 겹침 표·계산 함수 → 한도 정책 → 참고 자료 보유 줄·gate 기록. 마이그레이션·설정·프론트 변경 없음 |

---

## 0. 실측 — 업종 계층 (2026-11-30)

`idxcode.mst` 에는 상하위 관계가 없다(코드·이름만). 계층은 종목 마스터의 지수업종 (대분류, 중분류) 쌍에서 나온다. KIS 공개 배포 파일(`kospi_code.mst.zip`·`kosdaq_code.mst.zip`)을 받아 MCP 파서와 같은 위치(tail[3:7]·tail[7:11])로 집계했다.

| 대분류 | 중분류(하위 업종) | 대분류만 있는 종목 |
|---|---|---|
| 제조 (코스피 0027 · 코스닥 1009) | 음식료·담배, 섬유·의류, 종이·목재, 화학, 제약, 비금속, 금속, 기계·장비, 전기·전자, 의료·정밀기기, 운송장비·부품 (두 시장) · 기타제조, 출판·매체복제 (코스닥만) — 13개 | 코스피 8 · 코스닥 0 |
| 금융 (코스피 0021 · 코스닥 1014) | 증권, 보험 (코스피만) | 코스피 100 · 코스닥 104 |
| 그 밖의 대분류 (유통·건설·일반서비스·IT 서비스 등) | 없음 | — |

- 넓은 이름은 "제조"·"금융" 두 개뿐이다. 나머지 대분류는 중분류가 없어 겹칠 대상이 없다.
- **결정 (2026-11-30, Check I-1)**: "금융"은 겹침 표에서 뺀다. "금융" 대분류만 있는 종목 이름을 확인하니 코스피는 LG·SK·CJ·롯데지주·HD현대 같은 사업 지주사가, 코스닥은 스팩·창투사가 대부분이었다. 증권·보험과 묶으면 지주사 보유가 증권·보험 진입을 막는다. 겹침 표에는 "제조"만 남긴다.
- 실제로 자주 생기는 쪽은 "금융"이다(대분류만 있는 종목 204개). Plan 에서 본 로컬 판단 기록 57건의 "금융" 1건보다 잠재 빈도가 높다.
- 코스닥 "금융"에는 하위 업종이 없지만, 업종명으로 묶으므로 코스피 증권·보험 보유분과 겹친다(같은 이름의 코스피·코스닥 업종을 함께 세는 기존 원칙과 같다).

---

## 1. Overview

### 1.1 Design Goals

- 겹침 규칙(어떤 두 업종명이 겹치는가)은 한 곳에만 둔다.
- 한도 판정·gate 기록·참고 자료가 같은 입력에서 같은 수를 낸다.
- 정확 일치만 있는 경우의 결과·문장·사유 형식은 바뀌지 않는다.

### 1.2 Design Principles

- 업종 분류 사실은 도메인 상수다(설정값 아님). 출처·확인 날짜를 주석으로 남긴다.
- 순수 함수 — 외부 호출·상태 없음.
- 이름 기반 판정 — 포지션에 level 이 없다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| 기준 | A 최소 | B 클린 | **C 실용 (선택)** |
|------|:-:|:-:|:-:|
| 방식 | 정책 안에서만 겹침 계산, 나머지 두 곳은 각자 구현 | `SectorExposure` 값 객체를 한 번 계산해 전달 | 상위 업종 표 + 순수 함수 하나를 세 호출부가 공유 |
| 바뀌는 시그니처 | 없음 | 정책·`render_criteria` | 없음 |
| 규칙 중복 | 3곳 | 없음 | 없음 |
| 계산 횟수 | 3회 | 1회 | 2~3회 (보유 수십 개 이하 리스트 순회) |
| 기존 테스트 수정 | 적음 | 많음 | gate 기록 기대값 1건 |
| 위험 | 세 계산이 어긋남 | 변경 범위 | 낮음 |

**Selected**: C — 사용자 선택(2026-11-30). 규칙은 한 곳에 두고, 계산 비용이 무시할 수준이라 값 객체를 따로 전달할 이유가 없다.

### 2.1 Component Diagram

```
domain/market_analysis/sector.py
  SECTOR_PARENT ─┐
  sectors_overlap(a, b)  ◄── 규칙 1곳
  overlapping_holdings(name, held) -> {보유 업종명: 종목 수}
        ▲                 ▲                         ▲
        │                 │                         │
 SectorConcentrationPolicy.check   application/judgement.sector_check   application/criteria_block._holding_line
   (SECTOR_LIMIT·SECTOR_RATIO)       (gate.sector 기록)                   (매수 참고 자료 보유 줄)
```

### 2.2 Data Flow

```
SectorResolver → SectorInfo(name) ─┐
PositionStore.open_positions → [p.sector] ─┤
                                    ├→ overlapping_holdings → same = 합계
                                    │     ├→ 정책: same ≥ max_same_sector / (same+1)/(보유+1) > max_sector_ratio
                                    │     ├→ gate.sector: held_same·overlap
                                    │     └→ 보유 줄 문장
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `SectorConcentrationPolicy` | `overlapping_holdings` | 한도 판정 |
| `judgement.sector_check` | `overlapping_holdings`, 정책 | gate 기록 |
| `criteria_block._holding_line` | `overlapping_holdings` | 참고 자료 문장 |

---

## 3. Data Model

### 3.1 도메인 상수·함수 (`idt/src/domain/market_analysis/sector.py`)

```python
# 하위 업종 → 넓은 업종명. KIS 종목 마스터 지수업종 (대분류, 중분류) 쌍,
# 2026-11-30 실제 파일(kospi_code.mst · kosdaq_code.mst) 확인. 중분류가 없는
# 종목은 KIS 가 대분류 이름을 준다 — 그 이름은 하위 업종 전부와 겹친다.
SECTOR_PARENT: dict[str, str] = {
    **dict.fromkeys(
        (
            "음식료·담배", "섬유·의류", "종이·목재", "화학", "제약", "비금속", "금속",
            "기계·장비", "전기·전자", "의료·정밀기기", "운송장비·부품", "기타제조",
            "출판·매체복제",
        ),
        "제조",
    ),
}  # fmt: skip


def sectors_overlap(a: str, b: str) -> bool:
    """같은 업종이거나, 한쪽이 다른 쪽의 넓은 업종명이면 겹친다.

    하위 업종끼리·서로 다른 넓은 업종끼리는 겹치지 않는다. 표에 없는 이름
    (이전 버전 자유 문장 섹터 등)은 정확히 같을 때만 겹친다.
    """
    return a == b or SECTOR_PARENT.get(a) == b or SECTOR_PARENT.get(b) == a


def overlapping_holdings(
    name: str | None, held: Sequence[str | None]
) -> dict[str, int]:
    """후보 업종(name)과 겹치는 보유 업종명 → 종목 수. 보유 순서를 따른다.

    name 이 None 이면 빈 dict — 섹터를 모르면 한도를 적용하지 않는다.
    """
```

- 겹침 방향은 양방향(Plan 결정): 후보 "제조" ↔ 보유 "화학" 겹침, 후보 "화학" ↔ 보유 "제조" 겹침.
- 보유 섹터가 None 인 포지션은 세지 않는다(지금과 같다).

### 3.2 정책 변경

```python
same = sum(overlapping_holdings(sector.name, held).values())
```

나머지(사유 문자열 `SECTOR_LIMIT({name} {same}>={max})`·`SECTOR_RATIO({name} {ratio}>{limit})`, 비율 계산식, 최소 보유 수 조건)는 그대로다. 사유의 업종명은 **후보의 업종명**이다.

### 3.3 Database Schema

변경 없음.

---

## 4. 기록·문장 형식 (API 대신)

외부 API 변경은 없다. 바뀌는 것은 판단 기록 JSON 과 LLM 참고 자료 문장이다.

### 4.1 gate.sector (판단 기록 `ma_decision.gate` JSON)

| 키 | 지금 | 변경 후 |
|---|---|---|
| `name` | 후보 업종명 | 같음 |
| `held_same` | 정확 일치 보유 수 | 겹치는 보유 수 합계 |
| `overlap` | 없음 | `{보유 업종명: 종목 수}` — 항상 있음(겹침 없거나 미확인이면 `{}`) |
| `reasons` | 정책 사유 또는 `["SECTOR_UNKNOWN"]` | 같음 |

예: 후보 "제조", 보유 [전기·전자, 화학, 제약, 유통]

```json
{"name": "제조", "held_same": 3,
 "overlap": {"전기·전자": 1, "화학": 1, "제약": 1},
 "reasons": ["SECTOR_LIMIT(제조 3>=3)", "SECTOR_RATIO(제조 0.80>0.30)"]}
```

프론트는 `gate.sector` 를 읽지 않는다(`ReportDetail.tsx` 는 리포트 header 의 `sector` 만 표시). 키 추가로 깨지는 소비처 없음.

### 4.2 매수 참고 자료 보유 줄 (`_holding_line`)

| 경우 | 문장 |
|---|---|
| 섹터 미확인 | `섹터: 미확인 — 섹터 한도를 적용하지 않음` (그대로) |
| 겹침이 같은 이름뿐이거나 없음 | `섹터 보유: 전기·전자 2/3종목` (그대로) |
| 다른 이름과 겹침 | `섹터 보유: 제조 3/3종목 (상·하위 업종 포함: 전기·전자 1, 화학 1, 제약 1)` |

괄호 안에는 겹친 보유 업종을 모두 보유 순서대로 적는다(후보와 같은 이름도 포함). 역할별 지침(`default_prompts.py`)은 바꾸지 않는다 — `prompt_chars` 기대값 영향 없음.

---

## 5. UI/UX Design

해당 없음 (프론트 변경 없음).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 후보 섹터 None | `overlapping_holdings` → `{}`, 정책 사유 없음, gate `reasons: ["SECTOR_UNKNOWN"]` (지금과 같다) |
| 보유 섹터 None | 세지 않음 |
| 표준 밖 업종명(자유 문장) | 정확 일치만 — `SECTOR_PARENT` 에 없음 |

예외를 새로 던지는 경로는 없다.

---

## 7. Security Considerations

해당 없음 (외부 입력·권한 변경 없음).

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 도메인 단위 | 상위 업종 표·`sectors_overlap`·`overlapping_holdings`·정책 | pytest |
| 응용 단위 | `sector_check` gate 기록, `_holding_line` 문장, 매수 판단 흐름 | pytest (기존 fake) |
| L1~L3 | 해당 없음 — API·UI 변경 없음 | — |

### 8.2 도메인 (`tests/domain/market_analysis/test_sector_policy.py`)

| # | 케이스 | 기대 |
|---|---|---|
| D-1 | `SECTOR_PARENT` 키·값 ⊂ `KIS_SECTOR_NAMES` | 통과 (Plan SC-7) |
| D-2 | 넓은 이름은 "제조" 하나, 하위 업종 13개 (금융 제외 — §0 결정) | 일치 |
| D-3 | `sectors_overlap`: 같은 이름(화학·금융) / 제조↔화학 / 화학↔제조 | True |
| D-4 | `sectors_overlap`: 화학↔제약 / 제조↔금융 / 금융↔증권 / 보험↔금융 / "반도체"↔제조 | False |
| D-5 | `overlapping_holdings("제조", [전기·전자, 화학, None, 유통, 화학])` | `{"전기·전자": 1, "화학": 2}` |
| D-6 | `overlapping_holdings(None, [...])` | `{}` |
| D-7 | 보유 [전기·전자, 화학, 제약] + 후보 제조 | `("SECTOR_LIMIT(제조 3>=3)",)` (SC-1) |
| D-8 | 보유 [제조, 전기·전자, 화학] + 후보 전기·전자 | `()` — 겹침 2 (SC-2) |
| D-9 | 보유 [화학, 제약, 유통, 건설] + 후보 제조 | `("SECTOR_RATIO(제조 0.60>0.30)",)` (SC-3) |
| D-11 | 보유 [증권, 보험, 증권] + 후보 금융 | `()` — 금융은 겹치지 않음 (§0 결정) |
| D-10 | 보유 [제조, 제조, 제조] + 후보 화학 | `SECTOR_LIMIT(화학 3>=3)` — 역방향 |
| — | 기존 17건 | 그대로 통과 (SC-4·SC-6) |

### 8.3 응용

| # | 파일 | 케이스 | 기대 |
|---|---|---|---|
| A-1 | `test_criteria_block.py` | 후보 제조, 보유 [전기·전자, 화학] | `섹터 보유: 제조 2/3종목 (상·하위 업종 포함: 전기·전자 1, 화학 1)` |
| A-2 | `test_criteria_block.py` | 기존 `섹터 보유: 전기·전자 2/3종목` | 그대로 (괄호 없음) |
| A-3 | `test_buy_judgement.py:317` | 기존 gate 기록 동등 비교 | `overlap: {}` 추가로 기대값 수정 |
| A-4 | `test_buy_judgement.py` | 후보 제조 종목, 보유 전기·전자·화학·제약 3포지션 | skip, `SECTOR_LIMIT(제조 3>=3)` in skip_reason, gate `held_same == 3`, `overlap` 내역 (SC-5) |
| A-5 | `test_buy_judgement.py` | A-4 와 같은 입력에서 참고 자료 보유 줄 수 == gate `held_same` | 일치 (SC-5) |

### 8.4 회귀

- `uv run python -m pytest tests/domain/market_analysis tests/application/market_analysis -q`
- master 상시 실패 목록 외 새 실패 없음.

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `SECTOR_PARENT`, `sectors_overlap`, `overlapping_holdings` | Domain | `idt/src/domain/market_analysis/sector.py` |
| `SectorConcentrationPolicy.check` | Domain | 같은 파일 |
| `sector_check` | Application | `idt/src/application/market_analysis/judgement.py` |
| `_holding_line` | Application | `idt/src/application/market_analysis/criteria_block.py` |

domain → application 참조 없음. 새 import 는 application → domain 방향뿐이다.

---

## 10. Coding Convention Reference

### 10.4 This Feature's Conventions

| Item | Convention Applied |
|------|-------------------|
| 상수 표 | 기존 `KSIC_TO_SECTOR` 처럼 `dict.fromkeys` + `# fmt: skip`, 출처·날짜 주석 |
| 함수 | 40줄·중첩 2단계 이하, 타입 명시 |
| 추적 주석 | `Design Ref: sector-broad-overlap §3.1` 등 |
| 문장 | 참고 자료 문장은 지침과 같은 어투(짧은 명사형) |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/market_analysis/sector.py          (수정: 표·함수 2개·정책 1줄)
idt/src/application/market_analysis/judgement.py  (수정: sector_check)
idt/src/application/market_analysis/criteria_block.py (수정: _holding_line)
idt/tests/domain/market_analysis/test_sector_policy.py   (추가 D-1~D-10)
idt/tests/application/market_analysis/test_criteria_block.py (추가 A-1)
idt/tests/application/market_analysis/test_buy_judgement.py  (수정 A-3, 추가 A-4·A-5)
```

### 11.2 Implementation Order

1. [ ] worktree `wt/sector-broad-overlap` (브랜치 `feat/sector-broad-overlap`)
2. [ ] D-1~D-10 테스트 작성 → 실패 확인
3. [ ] `SECTOR_PARENT`·`sectors_overlap`·`overlapping_holdings` → 정책 한 줄 교체 → 도메인 테스트 통과
4. [ ] A-1~A-5 테스트 작성/수정 → 실패 확인
5. [ ] `sector_check`·`_holding_line` 수정 → 통과
6. [ ] market_analysis 도메인·응용 테스트 전체 회귀, ruff
7. [ ] 비교 문서 §1 표·§4 후보 5 상태 갱신은 Report 단계에서

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 도메인 겹침 규칙 | `module-1` | 표·함수·정책, D-1~D-10 | 10~15 |
| 응용 반영 | `module-2` | gate 기록·보유 줄, A-1~A-5, 회귀 | 10~15 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` (변경이 작아 한 세션 권장) | 20~30 |
| Session 2 | Check + Report | 전체 | 15~20 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — C안, 업종 계층 실측(§0) | 배상규 |
| 0.2 | 2026-11-30 | Check I-1 반영 — 금융 겹침 제외 | 배상규 |
