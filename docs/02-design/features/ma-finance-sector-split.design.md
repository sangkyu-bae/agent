# ma-finance-sector-split Design Document

> **Summary**: 새 domain 함수가 DART 업종코드(KSIC)와 **DART 회사명**으로 '금융' 대분류 종목을 지주회사·스팩·증권·보험·금융으로 나눈다. `SectorResolver` 는 KIS '금융' 대분류 종목과 DART 보충으로 금융이 된 종목에만 DART 를 조회하고(우선주는 보통주 코드로 재조회), 결과에 원래 업종과 규칙을 남긴다. 보유 포지션은 같은 규칙을 쓰는 일회성 스크립트로 보정한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-06
> **Status**: Draft
> **Planning Doc**: [ma-finance-sector-split.plan.md](../../01-plan/features/ma-finance-sector-split.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | '금융' 대분류만 있는 종목 201개 중 실제 금융사는 약 50개뿐이라, 섹터 한도가 지주사·스팩·은행을 한 업종으로 묶어 엉뚱한 진입을 막는다 |
| **WHO** | 시장 분석 운영자(P2) — 섹터 한도·분포를 보고 진입을 관리하는 사람 |
| **RISK** | ① KSIC·회사명만으로 지주사를 다 못 잡음(효성·HDC 등 5) ② 우선주는 DART 에서 회사를 못 찾음 ③ 새 업종명은 업종 지수·브리프 허용 목록에 없음 ④ 이미 '금융'으로 저장된 보유 포지션 |
| **SUCCESS** | 201개 재현 분포가 §1.1 과 일치, 지주사 보유가 은행 후보를 막지 않음, DART 실패 시 '금융' 유지, 보정 스크립트 dry-run·적용 |
| **SCOPE** | domain 분류 규칙 → SectorResolver 재분류 → 기록·분포 → 보유 포지션 보정 스크립트 → 재현·실회차 |

---

## 1. Overview

### 1.1 규칙 실측 (2026-12-06, scratchpad `fin/fin_rules.py`, 201개)

판별 입력은 **DART 회사명**(`find_corp.corp_name`)과 KSIC 다. `SectorResolver.resolve` 는 종목 코드만 받으므로 종목 이름을 쓰지 않는다.

| 순서 | 규칙 | 결과 | 수 |
|:-:|---|---|:-:|
| 1 | 회사명에 '스팩' 또는 '기업인수목적' | 스팩 | 69 |
| 2 | KSIC `6612…` (증권 중개·발행) | 증권 | 2 |
| 3 | KSIC `65…`·`662…` (보험·보험 관련 서비스) | 보험 | 2 |
| 4 | 회사명에 '금융' (KB·신한(신한금융지주회사)·하나·우리·BNK·JB·iM·메리츠·한국금융지주) | 금융 | 10 |
| 5 | KSIC `64992` 또는 회사명에 '홀딩스'·'지주' | 지주회사 | 77 |
| 6 | 그 밖의 KSIC 64~66 | 금융 | 41 |
| — | DART 회사 없음(신영스팩12호) | 금융 유지 | 1 |

**최종: 지주회사 77 · 스팩 69 · 금융 51 · 증권 2 · 보험 2.**

- 우선주 20개는 DART `CORP_NOT_FOUND` → 보통주 코드(끝자리 → '0')로 재조회하면 19개가 찾아진다(한화머시너리앤서비스홀딩스3우B `0220WL` 포함).
- 남는 지주 5개(효성·HDC·HS효성·해성산업·해성산업1우)는 KSIC 649·64999 이고 회사명에 '홀딩스'·'지주'가 없어 '금융'으로 남는다. KSIC `649` 를 지주로 보는 규칙은 캡스톤파트너스·컴퍼니케이(창투) 오탐이 생겨 넣지 않는다 — 지금보다 나빠지지 않는 쪽을 택함.

### 1.2 Design Goals

- 분류 규칙은 domain 순수 함수 하나, 조회는 기존 `SectorResolver._dart` 를 확장.
- '금융' 외 업종 종목은 지금과 같다(추가 호출 없음).
- 모드·마이그레이션 없음.

---

## 2. Architecture

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 구조 개편 | C: 절충 |
|---|:-:|:-:|:-:|
| 방식 | `sector_from_ksic`·Resolver 안에 규칙 | KSIC·회사명 DB 캐시 테이블·포트 | 새 domain 규칙 + Resolver 재분류 + 스크립트 재사용 |
| 마이그레이션 | 없음 | 있음 | 없음 |
| 규칙 테스트 | Resolver 에 섞임 | 분리 | 분리 |

**Selected**: C (Checkpoint 3). 금융지주는 '금융'(회사명 '금융' 규칙).

### 2.1 Data Flow

```
SectorResolver.resolve(symbols)
  ① KIS get_sector_info (기존)
  ② 대상 고르기:
       - KIS 이름 '금융' AND level 'large'          → 재분류
       - KIS 업종 없음(gaps)                         → DART 보충(기존) → 보충 결과가 '금융'이면 같은 규칙
  ③ _corp(symbol): DART find_corp → CORP_NOT_FOUND 면 common_share_code(symbol) 로 1회 재조회
  ④ classify_finance(ksic, corp_name) → FinanceClass(name, rule)
  ⑤ SectorInfo(name=새 이름, code=sector_index_code(board, 새 이름) (지주회사·스팩은 None),
               source='kis+dart' | 'dart', level='ksic', board, refined_from='금융', rule=…)
     DART 실패·KSIC 없음 → 원래 SectorInfo 그대로
```

---

## 3. Data Model

### 3.1 domain — `src/domain/market_analysis/finance_sector.py` (신규)

```python
HOLDING = "지주회사"
SPAC = "스팩"
FINANCE = "금융"
REFINED_SECTOR_NAMES = frozenset({HOLDING, SPAC})   # KIS 마스터에 없는 이름

class FinanceRule(StrEnum):
    SPAC_NAME = "spac_name"
    KSIC_SECURITIES = "ksic_securities"
    KSIC_INSURANCE = "ksic_insurance"
    FINANCE_NAME = "finance_name"
    HOLDING = "holding"
    OTHER = "other"

@dataclass(frozen=True)
class FinanceClass:
    name: str          # 지주회사 | 스팩 | 증권 | 보험 | 금융
    rule: FinanceRule

def classify_finance(ksic: str | None, corp_name: str | None) -> FinanceClass | None
    # ksic·회사명 모두 없으면 None (재분류 안 함)
def common_share_code(symbol: str) -> str | None
    # 끝자리가 '0' 이 아니면 끝자리를 '0' 으로 (6자리만), 아니면 None
```

정규식·KSIC 접두는 이 파일의 상수(분류 기준이며 운영 설정이 아님).

### 3.2 `SectorInfo` 확장 (`sector.py`)

```python
refined_from: str | None = None    # '금융' — 재분류했을 때만
rule: str | None = None            # FinanceRule 값
```
`to_dict` 에 두 키 추가(없으면 None) → 머리 사실·판단 기록 `gate.sector`(이름) 옆에 근거로 남는다.

### 3.3 섹터 분포 (`sector_distribution`)

`KIS_SECTOR_NAMES` 에 없는 이름은 '미확인'으로 묶는다 → **`KIS_SECTOR_NAMES | REFINED_SECTOR_NAMES`** 로 바꿔 지주회사·스팩이 분포에 이름 그대로 나온다(Plan FR-10 정정). 브리프 허용 목록(`macro_brief`)은 `KIS_SECTOR_NAMES` 그대로.

### 3.4 기록

- 머리 사실 `sector`: `{name: "지주회사", source: "kis+dart", level: "ksic", refined_from: "금융", rule: "holding", …}`
- 판단 기록 `gate.sector`: 기존 `{name, held_same, overlap, reasons}` + `refined_from`·`rule` (judgement `sector_check` 가 SectorInfo 에서 옮김)

---

## 4. API

API 변경 없음 — 섹터 이름은 문자열 그대로 전달된다. 프론트는 업종명을 표시만 한다(분포 카드는 서버 분포를 그대로 씀).
단 리포트 상세 섹터 줄의 출처 라벨(`SECTOR_SOURCE_LABELS`)에 새 source `kis+dart` → 'KIS 금융 → DART 재분류'를 더하고, `ReportSector` 타입에 `refined_from`·`rule`(선택)을 더한다 (Check I-1).

---

## 5. 보유 포지션 보정 스크립트 — `idt/scripts/reclassify_finance_positions.py`

- 대상: `ma_position` 중 열린 포지션(status open)이고 `sector = '금융'`.
- 종목마다 DART MCP(SSE URL 인자, 기본 로컬 8011) `find_corp` → `common_share_code` 재조회 → `classify_finance`.
- 기본 **dry-run**: `symbol · 이름 · 현재 '금융' → 새 업종 · 규칙` 표만 출력. `--apply` 일 때만 UPDATE(한 트랜잭션), 바뀐 행 수 출력.
- 재실행해도 결과 같음(이미 바뀐 행은 대상 아님). DART 실패 종목은 건너뛰고 목록에 표시.
- DB 접속은 `DATABASE_URL`(앱과 같은 설정).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| DART 호출 실패·`CORP_NOT_FOUND`(재조회도 실패) | 원래 '금융' 유지, 경고 로그 |
| KSIC 없음·회사명 없음 | 원래 유지 |
| 재분류 이름에 업종 지수 코드 없음(지주회사·스팩) | `code=None` → 업종 지수 사실 없음·브리프 강도 '순위 없음'(지금 지수 없는 업종과 같음) |
| 스크립트 DART 실패 | 그 종목만 건너뜀, `--apply` 여도 나머지 진행 |

---

## 7. Security

해당 없음.

---

## 8. Test Plan

### 8.1 domain — `tests/domain/market_analysis/test_finance_sector.py`

| # | 입력 | 기대 |
|---|---|---|
| 1 | 회사명 '케이비제32호기업인수목적', KSIC 66199 | 스팩 / spac_name |
| 2 | 회사명 'XX스팩', KSIC 없음 | 스팩 |
| 3 | KSIC 66121 | 증권 |
| 4 | KSIC 65110·66202 | 보험 |
| 5 | '(주)신한금융지주회사', 64992 | 금융 / finance_name |
| 6 | '(주)LG', 64992 | 지주회사 / holding |
| 7 | '오리온홀딩스', 649 | 지주회사 |
| 8 | '캡스톤파트너스', 649 | 금융 / other |
| 9 | '(주)효성', 649 | 금융 (알려진 한계) |
| 10 | KSIC·회사명 모두 없음 | None |
| 11 | `common_share_code`: 003555→003550, 0220W0 은 끝자리 '0' 이라 None, 00104K→001040 | 표 |
| 12 | 규칙 순서: '금융' 회사명 + 64992 → 금융(지주보다 먼저) | 금융 |

### 8.2 application — `test_sectors.py`

| # | 대상 | 기대 |
|---|---|---|
| 1 | KIS '금융'·large + DART 64992 'LG' | 지주회사, source kis+dart, refined_from 금융, code None |
| 2 | KIS '금융'·**mid** | DART 조회 안 함 |
| 3 | KIS '증권'·mid | 그대로 |
| 4 | KIS '금융'·large + DART 66121 | 증권, code 0024(코스피) |
| 5 | 우선주 CORP_NOT_FOUND → 보통주 재조회 | 재조회 1회, 분류 |
| 6 | DART 오류 | '금융' 유지 |
| 7 | KIS 업종 없음 + DART 64992 | 지주회사(보충 경로도 같은 규칙) |
| 8 | dart_server_id 없음 | 재분류 안 함 |

### 8.3 판단·분포

- `sector_check`: LG(지주회사) 보유 + 기업은행(금융) 후보 → 겹침 0. LG 보유 + SK(지주회사) → 1.
- `sector_distribution`: ['지주회사','스팩','금융'] → 미확인 없이 이름 그대로.
- `gate.sector` 에 refined_from·rule.

### 8.4 스크립트

임시 파일 SQLite 세션 + 가짜 DART 로 dry-run(변경 0)·`--apply`(변경)·재실행(대상 0).

### 8.5 실측

201개 코드 경로 재현(`SectorResolver` 를 실제 KIS·DART MCP 로) → §1.1 분포 일치, 10종목 수기 대조. 평일 실회차 1회(SC-6).

---

## 9. Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `classify_finance`·`common_share_code`·상수 | Domain | `finance_sector.py` |
| `SectorInfo` 두 필드·분포 이름 집합 | Domain | `sector.py` |
| 재분류·우선주 재조회 | Application | `sectors.py` |
| `gate.sector` 근거 | Application | `judgement.sector_check` |
| 보정 스크립트 | scripts | `idt/scripts/reclassify_finance_positions.py` |

---

## 10. Conventions

함수 40줄, 중첩 2단계, 분류 기준 상수는 domain(운영 설정 아님), 스크립트는 dry-run 기본·logger 사용.

---

## 11. Implementation Guide

### 11.1 Implementation Order

1. [ ] domain `finance_sector.py`·`SectorInfo`·분포 (+테스트)
2. [ ] `SectorResolver` 재분류·우선주·`gate.sector` (+테스트)
3. [ ] 보정 스크립트 (+테스트)
4. [ ] 201개 재현·수기 대조·실회차

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 도메인 | `module-1` | 분류 규칙·SectorInfo·분포 | 12 |
| 응용 | `module-2` | Resolver 재분류·우선주·기록 | 15 |
| 스크립트 | `module-3` | 보유 포지션 보정 | 10 |
| 실측 | `module-4` | 201개 재현·실회차 | 10 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 1 | `--scope module-1,module-2` | 27 |
| 2 | `--scope module-3,module-4` + analyze | 20 |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.2 | 2026-12-06 | Check 반영 — §4 프론트 출처 라벨, §1.1 우선주 표기 0220WL, §8.4 임시 파일 SQLite | 배상규 |
| 0.1 | 2026-12-06 | 규칙 실측(§1.1, 회사명 기준), C안, 금융지주는 금융, 분포 이름 집합 정정(Plan FR-10) | 배상규 |
