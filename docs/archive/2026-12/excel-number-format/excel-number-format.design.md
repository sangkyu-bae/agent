# excel-number-format Design Document

> **Summary**: 컬럼 의미 타입에 `타입:자릿수` 표기를 더하고, 해석을 domain 함수 한 곳으로 모아 검증·합계·셀 서식·값 변환이 같은 결과를 내게 한다. 미리보기는 셀 `number_format`을 읽어 domain 표시 규칙으로 엑셀과 같은 모양의 문자열을 만든다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Implemented (PR #194, Act-1)
> **Planning Doc**: [excel-number-format.plan.md](../../01-plan/features/excel-number-format.plan.md)
> **기준 코드**: master `6faa589`, worktree `wt/excel-number-format` (branch `fix/excel-number-format`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 요청한 소수 자리가 반영되지 않고, 미리보기 숫자가 서식 없이 보여 보고서를 읽기 어렵다 |
| **WHO** | 엑셀 보고서를 받는 에이전트 사용자, 보고 에이전트를 만드는 P2 소유자 |
| **RISK** | ① `number:1` 같은 새 표기가 기존 타입 판정(합계 대상·값 변환)을 깨뜨림 ② 미리보기 문자열이 바뀌어 숫자를 다시 읽는 소비자(E2E 스크립트 등)가 깨짐 ③ 해석 못 하는 서식에서 잘못된 표시 |
| **SUCCESS** | 시연 재실행에서 달성률 셀 서식 `#,##0.0`·미리보기 `107.7`, 금액 미리보기 `14,440`. 기존 `number`·`percent` 표기 결과 무변화 |
| **SCOPE** | idt 백엔드만. 엑셀 생성기 의미 타입(검증·서식·합계·값 변환·계획 프롬프트) + 미리보기 리더 표시 문자열 |

---

## 1. Overview

### 1.1 Design Goals

1. `number:1`은 서식만 `#,##0.0`이고, 나머지 판정(값 변환·합계 대상)은 `number`와 똑같다.
2. 기존 표기(`number`, `percent` …)의 산출 파일은 바이트 단위로 같다(서식 문자열 동일).
3. 미리보기는 엑셀이 보여 주는 문자열과 같다. 모르는 서식은 지금처럼 원값을 보여 준다.

### 1.2 코드로 확인한 사실

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | 의미 타입 문자열은 5곳에서 직접 쓰인다: 검증(`validate_column_types`), 합계 대상(`resolve_total_columns`의 `TOTAL_NUMERIC_TYPES`), 본문 서식(`_apply_number_format`), 합계 서식(`_total_format`), 값 변환(`coerce_cell`) | `spec_policies.py:277-350`, `styled_excel_exporter.py:131,187-189,203,213` | 5곳 모두 새 함수를 거치게 바꾼다 |
| F-2 | `resolve_column_type`은 명시 타입 → `*` 와일드카드 순으로 고른다 | `spec_policies.py:292` | 그대로 두고 그 결과(타입 표기)를 해석하는 함수를 더한다 |
| F-3 | 미리보기 리더는 data_only 워크북을 `iter_rows(values_only=True)`로 읽는다 | `preview_reader.py:66-70` | 값 모드 쪽만 셀 객체로 읽어 `number_format`을 같이 모은다(수식 모드는 그대로) |
| F-4 | 표시값은 `FormulaGrid.display()`(수식 계산 포함) → `serialize_cell` 순서로 만든다 | `preview_reader.py:85-97` | `display()` 결과에 서식을 적용하고, 적용 불가면 `serialize_cell` |
| F-5 | 프론트는 미리보기 문자열을 그대로 표시한다. E2E 스크립트 `_num`은 쉼표를 제거한다 | `ExcelPreviewGrid.tsx`, `scripts/e2e_excel_report_sources.py:243` | 프론트 변경 없음. E2E 파서도 `14,440`을 읽는다 |

---

## 2. Architecture Options

| Criteria | A: 최소 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| Approach | 사용처마다 `split(':')`, 리더 안에서 서식 처리 | `ColumnType` 값 객체로 column_types 전면 교체 | domain 해석 함수 + domain 표시 규칙, 사용처는 호출만 |
| New Files | 0 | 2 | 1 |
| Modified Files | 4 | 9+ | 5 |
| Risk | 해석 분산(합계·값 변환 누락 위험) | 변경 범위 큼 | 낮음 |

**Selected**: **C** — 해석을 한 곳에 모아 F-1의 5곳이 같은 결과를 내게 하고, 범위는 문제에 맞춘다. 사용자 선택(2026-12-01).

### 2.1 Component Diagram

```
LLM 계획 column_types {"달성률": "number:1", "*": "currency"}
        │
        ▼
domain/excel_generator/spec_policies.py
  parse_column_type("number:1") → ("number", 1)        ← 검증·아래 함수들의 공통 해석
  base_column_type(col, types)  → "number"              ← coerce_cell·합계 대상
  number_format_for(col, types) → "#,##0.0"             ← exporter 본문·합계 서식
        │
        ▼
infrastructure/excel_export/styled_excel_exporter.py (호출만 교체)

xlsx ──▶ infrastructure/excel/preview_reader.py
           값 모드: iter_rows(values_only=False) → (value, number_format)
           FormulaGrid.display() → 계산값
           domain/excel_preview/number_format_policy.format_for_display(value, fmt)
             → "107.7" / None(모름 → serialize_cell)
```

---

## 3. Data Model

### 3.1 타입 표기 (FR-01·02)

```
<base>            base ∈ {text, integer, number, currency, percent, date}   (기존)
<base>:<digits>   base ∈ {number, currency, percent}, digits ∈ 0..6          (신규)
```

```python
# domain/excel_generator/spec_policies.py
DECIMAL_TYPES = frozenset({"number", "currency", "percent"})
MAX_DECIMALS = 6

def parse_column_type(spec: Any) -> tuple[str, int | None] | None:
    """"number:1" → ("number", 1), "number" → ("number", None), 잘못되면 None."""

def base_column_type(column: str, column_types: dict | None) -> str | None:
    """resolve_column_type 결과의 기본 타입. 미지정·잘못된 표기는 None."""

def number_format_for(column: str, column_types: dict | None) -> str:
    """셀 number_format. 자릿수 없으면 NUMBER_FORMATS 그대로(무회귀), 미지정은 "General"."""
```

| 표기 | number_format |
|------|---------------|
| `number` | `#,##0.00` (기존) |
| `number:0` / `number:1` / `number:3` | `#,##0` / `#,##0.0` / `#,##0.000` |
| `currency` | `#,##0` (기존) |
| `currency:2` | `#,##0.00` |
| `percent` | `0.0%` (기존) |
| `percent:0` / `percent:2` | `0%` / `0.00%` |
| `integer:1`, `date:2`, `text:0`, `number:7`, `number:-1`, `number:a`, `number:` | 검증 오류 |

검증 오류 문구: `알 수 없는 컬럼 타입: 'integer:1' (자릿수는 number·currency·percent에만 0~6)` — 기존 재시도 경로로 LLM이 고친다.

### 3.2 미리보기 표시 규칙 (FR-06·07·08)

```python
# domain/excel_preview/number_format_policy.py (신규, 순수)
def format_for_display(value: Any, number_format: str | None) -> str | None:
    """엑셀이 보여 줄 문자열. 지원하지 않는 서식·값이면 None (호출자가 원값 직렬화)."""
```

| 서식(세미콜론 앞 첫 구역 기준) | 값 | 결과 |
|------|------|------|
| `General`, 빈 값, None | 아무거나 | None |
| `0`, `0.0…`, `#,##0`, `#,##0.0…` | int/float(bool 제외) | 자릿수 = 점 뒤 `0` 개수, `,` 있으면 천 단위. 반올림은 엑셀과 같은 half-up(`Decimal.quantize(ROUND_HALF_UP)`). `-0.0`은 `0.0` |
| `0%`, `0.0…%`, `#,##0%`, `#,##0.0…%` | 숫자 | 값×100 후 같은 규칙 + `%` (천 단위 포함, 엑셀과 같음 — Analysis G-5) |
| 날짜(`yyyy`·`mm`·`dd`만, 구분자 `-` `/` `.`) | date/datetime | 같은 구분자로 `YYYY-MM-DD` 등 |
| 그 외(`$`, `[Red]`, `@`, 시간 `hh:mm`, 분수 등) | — | None |
| 숫자 서식인데 값이 문자열·bool·None | — | None |

- 세미콜론 구역이 있는 서식(`#,##0;-#,##0`)은 첫 구역만 보고, 음수는 `-` 부호로 표시한다(괄호·색 무시).
- 수식 계산 불가로 `display()`가 수식 원문 문자열을 주면 그대로 둔다(문자열 → None).

---

## 4. 변경 명세

### 4.1 spec_policies (domain)

| 대상 | 변경 |
|------|------|
| `validate_column_types` | `t not in SEMANTIC_TYPES` → `parse_column_type(t) is None` |
| `resolve_total_columns` | `semantic in TOTAL_NUMERIC_TYPES` → `base_column_type(...) in TOTAL_NUMERIC_TYPES`. 잘못된 표기(None)는 "타입 없음"이 아니라 비숫자로 본다(기존: 알 수 없는 타입은 TOTAL 아님과 동일) |
| 신규 | `DECIMAL_TYPES`, `MAX_DECIMALS`, `parse_column_type`, `base_column_type`, `number_format_for`, 서식 생성 헬퍼 |

`resolve_total_columns`의 "타입 없음 → 값으로 판단" 분기는 `resolve_column_type(...) is None`일 때만 탄다(지금과 같은 조건).

### 4.2 styled_excel_exporter (infrastructure)

| 위치 | 변경 |
|------|------|
| `_total_format` | `NUMBER_FORMATS.get(resolve_column_type(...) or "text", "General")` → `number_format_for(column, types)` |
| `_apply_styles` → `_apply_number_format` | 인자를 의미 타입 대신 `number_format_for(column, types)` 결과(서식 문자열)로 |
| `_coerce_rows` | `col_types = [base_column_type(c, types) ...]` |

### 4.3 계획 프롬프트 (generator.py)

5번 항목에 한 문장 추가:

> `number`·`currency`·`percent`는 `"number:1"`처럼 뒤에 소수 자릿수(0~6)를 붙일 수 있다. 사용자가 소수 자리를 말하면 반드시 붙여라. 이미 ×100 한 비율(예: 달성률 107.7)은 percent가 아니라 `number:1`처럼 쓴다.

### 4.4 preview_reader (infrastructure)

```python
# _stream_rows: 값 모드만 셀 객체로 읽는다
for row_cells, raw_f in zip(ws.iter_rows(max_col=..., values_only=False),
                            ws_f.iter_rows(max_col=..., values_only=True)):
    raw = [getattr(c, "value", None) for c in row_cells]
    fmts = [getattr(c, "number_format", None) for c in row_cells]
    ... scan.formats[(열, 행)] = fmt  # General 이 아닌 것만 dict 로 (헤더 포함, Analysis G-6)

# _resolve_cells: 표시
display = grid.display(c, r)
text = format_for_display(display, fmt) if fmt else None
cell = text if text is not None else serialize_cell(display)
```

- read_only 모드의 `EmptyCell`은 `number_format`이 없을 수 있어 `getattr` 기본값을 쓴다.
- 헤더 행에도 같은 규칙을 적용한다(헤더가 숫자일 때만 영향, 문자열은 None → 기존).
- 함수 40줄·중첩 2단계 규칙을 지키도록 서식 수집은 헬퍼로 뺀다.

---

## 5. UI/UX

프론트 변경 없음. 미리보기 숫자가 `14,440`, `107.7`, `10.5%`, `2026-07-05`처럼 보인다.

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 잘못된 타입 표기 | 검증 오류 → 기존 재시도 |
| E-2 | 서식 해석 중 예외(이상한 서식·값) | `format_for_display`가 None 반환, 원값 표시 |
| E-3 | 수식 계산 불가 | 수식 원문 그대로(기존) |
| E-4 | NaN·inf | None → `serialize_cell`이 빈 문자열(기존) |

## 7. Security

외부 입력은 xlsx 셀 서식 문자열뿐이다. 정규식은 고정 패턴(선형)이고 서식 문자열 길이 상한(64자)을 넘으면 None.

---

## 8. Test Plan

### 8.1 단위

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | `parse_column_type` | `number`, `number:0`, `number:6`, `currency:2`, `percent:1` | 해석 성공 |
| T-2 | `parse_column_type` | `integer:1`, `date:2`, `text:0`, `number:7`, `number:-1`, `number:a`, `number:`, `:1`, `1`, None | None |
| T-3 | `validate_column_types` | `{"달성률": "number:1"}` 통과, `{"x": "integer:1"}` 오류 문구 | |
| T-4 | `number_format_for` | §3.1 표 전부, 미지정 → `General`, `*` 와일드카드 `currency:0` | |
| T-5 | `resolve_total_columns` | `number:1`·`currency:0` 컬럼은 합계 대상, `percent:1`은 아님 | |
| T-6 | exporter | `number:1` 컬럼 셀 서식 `#,##0.0`, 값 원값(107.7046…), 합계 행 서식 `#,##0.0`, `coerce_cell` 적용("1,234.5" → 1234.5) | |
| T-7 | exporter 무회귀 | 기존 `number`·`percent`·`currency`·`date` 명세 서식 문자열 동일 | |
| T-8 | `format_for_display` | §3.2 표 전부(천 단위, 0~3자리, half-up 0.05→0.1, 음수, `-0`, %, 날짜 3 구분자, General·`$`·`[Red]`·`@`·시간 → None, 문자열·bool → None, 64자 초과 → None) | |
| T-9 | 미리보기 리더 | 서식 있는 xlsx(openpyxl로 생성): `#,##0` 14440 → `14,440`, `#,##0.0` → `107.7`, `0.0%` → `10.5%`, 날짜 → `2026-07-05`, General 1.5 → `1.5` | |
| T-10 | 미리보기 리더 수식 | 캐시값 없는 `=SUM(B2:B3)` + `#,##0` → `3,000` | |
| T-11 | 프롬프트 | 계획 프롬프트에 `"number:1"` 안내 포함 | |

### 8.2 회귀·화면

| # | 시나리오 | 기준 |
|---|----------|------|
| S-1 | idt 전체 회귀 | 기존 실패 목록 외 신규 0 (기존 미리보기 테스트 기대값이 원값이면 서식 없는 셀이라 그대로인지 확인) |
| S-2 | 화면 재시연(위키 시연 에이전트, 같은 요청) | 달성률 셀 서식 `#,##0.0`, 미리보기 `107.7`·금액 `14,440`·합계 `126,032`, verify.py 불일치 0 |

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| 타입 표기 해석·서식 생성 | Domain | `domain/excel_generator/spec_policies.py` (수정) |
| 미리보기 표시 규칙 | Domain | `domain/excel_preview/number_format_policy.py` (신규) |
| exporter 호출 교체 | Infrastructure | `infrastructure/excel_export/styled_excel_exporter.py` |
| 미리보기 서식 수집 | Infrastructure | `infrastructure/excel/preview_reader.py` |
| 계획 프롬프트 | Infrastructure | `infrastructure/excel_generator/generator.py` |

## 10. Coding Convention

함수 40줄 이하, 중첩 2단계 이하, domain은 표준 라이브러리만(`re`, `decimal`, `datetime`). ruff 신규 위반 0. Design 참조 주석 `# Design Ref: excel-number-format §x`.

---

## 11. Implementation Guide

### 11.1 Implementation Order

1. [x] spec_policies 해석 함수 + 검증·합계 교체 (T-1~T-5)
2. [x] exporter 호출 교체 + 프롬프트 (T-6, T-7, T-11)
3. [x] number_format_policy (T-8)
4. [x] preview_reader 서식 수집·적용 (T-9, T-10)
5. [x] 전체 회귀 → 화면 재시연 (S-1, S-2)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 자릿수 표기 | `module-1` | spec_policies 해석·검증·합계 + exporter + 프롬프트 (T-1~T-7, T-11) | 20-25 |
| 미리보기 서식 | `module-2` | number_format_policy + preview_reader (T-8~T-10) | 20-25 |
| 검증 | `module-3` | 전체 회귀 + 화면 재시연 (S-1, S-2) | 15-20 |

#### Recommended Session Plan

| Session | Phase | Scope |
|---------|-------|-------|
| 1 | Do | `--scope module-1,module-2` |
| 2 | Do + Check | `--scope module-3` → analyze |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — C안, 해석 5곳 통합(F-1), 리더는 값 모드만 셀 객체로 읽음(F-3) | 배상규 |
| 0.2 | 2026-12-02 | 구현 반영(Analysis G-5·G-6·G-9): 천 단위+% 허용, 서식 저장 dict, Status·체크리스트. Act-1: 큰 수 quantize 예외 → None(E-2), 자릿수는 ASCII 숫자만 | 배상규 |
