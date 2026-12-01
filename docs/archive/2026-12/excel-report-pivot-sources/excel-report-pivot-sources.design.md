# excel-report-pivot-sources Design Document

> **Summary**: 엑셀 생성기에 derive·pivot 연산과 합계 행·열 수식(totals)을 추가하고, 수식 셀을 미리보기·첨부 파서가 직접 계산한다. 도구 결과(ToolMessage)의 표를 raw 원천으로 올리는 공통 규약과, 고정 조회형 원장 MCP 서버를 만든다.
>
> **Project**: sangplusbot (idt 백엔드 + agent_mcp)
> **Version**: idt 0.1.x
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **Planning Doc**: [excel-report-pivot-sources.plan.md](../../01-plan/features/excel-report-pivot-sources.plan.md)

---

## Context Anchor

> Plan에서 복사. Design → Do 인계 시 전략 맥락 유지용.

| Key | Value |
|-----|-------|
| **WHY** | 집계형 업무 엑셀(팀×월×항목, 계산 항목, 합계)을 만들 연산과 원천 경로가 없어, 지금은 LLM이 숫자를 옮겨 적거나 계산해야 한다 |
| **WHO** | P2(KB 운영자·에이전트 소유자) — 위키·사내 DB·첨부 엑셀을 원천으로 정기 보고 엑셀을 만드는 에이전트를 조립하는 사용자, 그리고 그 파일을 받는 실무자 |
| **RISK** | ① 수식 셀은 openpyxl이 계산값을 저장하지 않아 미리보기가 빈칸 ② `analysis_source`가 덮어쓰기 채널이라 원천이 서로 지워짐 ③ 급여 데이터가 대화 스냅샷·로그에 남음 ④ DB 서버가 임의 조회 통로가 됨 ⑤ LLM이 잘못된 피벗·계산식을 명세 |
| **SUCCESS** | 가상 10개 팀 × 12개월 데이터를 첨부 엑셀·위키·DB 세 경로로 각각 넣어 만든 보고서 5개 시트의 모든 셀이 미리 계산한 기대값과 일치하고, 세 경로 결과가 서로 같다. 합계 셀은 수식이며 미리보기 값이 기대값과 같다. 기존 엑셀 생성 경로는 출력이 바뀌지 않는다 |
| **SCOPE** | 한 Plan·Design, PR 3개: PR-A 연산(derive·pivot·totals 수식·미리보기 계산) → PR-B 표 결과 규약 + 위키 표 + 원천 누적 → PR-C 원장 MCP 서버(agent_mcp) + 3경로 E2E. PR-A만 머지돼도 첨부 엑셀 보고서는 완성된다 |

---

## 1. Overview

### 1.1 Design Goals

1. 보고서 숫자는 전부 코드(pandas·순수 함수)가 계산한다. LLM은 명세(JSON)만 쓴다.
2. 새 명세가 없는 기존 계획은 산출 파일이 바이트 수준이 아니라 **셀 값·서식 수준에서 동일**하다.
3. 표 결과 규약은 특정 도구 이름을 모른다. 위키·MCP·앞으로 추가될 도구가 같은 경로를 쓴다.
4. 원장 MCP 서버는 SQL을 받지 않는다. 없는 기능은 호출될 수 없다.

### 1.2 Design Principles

- **문자열 평가 금지**: derive 식과 수식은 직접 만든 토큰 파서로만 해석한다(`eval`·`DataFrame.eval` 금지, 기존 ops 원칙 유지).
- **규칙은 domain 순수 함수**: 식 파싱·수식 평가·표 추출은 외부 의존 없는 domain 모듈. pandas·openpyxl은 infrastructure.
- **검증은 정적 + 실행(dry-run)**: pivot 뒤 열 이름은 데이터에 달려 있어 정적으로 알 수 없다. 계획 검증 단계에서 실제 원천에 ops를 한 번 실행해 오류를 재시도 사유로 쓴다.
- **대형 파일은 호출만 추가**: `workflow_compiler.py`(3,000줄+)에는 호출 1줄만 넣는다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: Minimal | Option B: Clean | Option C: Pragmatic |
|----------|:-:|:-:|:-:|
| **Approach** | 기존 파일에만 추가 | 표 원천 독립 도메인·전용 exporter·수식 AST | 순수 규칙 3개만 domain 신규, 나머지는 기존 파일 확장 |
| **idt New Files** | 0 | 10+ | 4 |
| **idt Modified Files** | 9 | 8 | 10 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Low (workflow_compiler 비대화, infra에 규칙) | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | 레이어 검사 위반 | 과도한 추상화(CLAUDE.md 금지) | Low |

**Selected**: **Option C** — **Rationale**: 사용자 선택. 규칙(식·수식·표 추출)은 테스트하기 쉬운 순수 함수로 떼고, 실행 경로는 기존 ops·exporter 구조를 그대로 확장해 회귀 범위를 줄인다.

### 2.1 Component Diagram

```
                         ┌──────────────── PR-B ────────────────┐
 react 워커 (wiki_read, │ _wrap_worker ──▶ tool_table_sources   │
 원장 MCP, 기타 도구)    │   (호출 1줄)      └▶ table_extract_policy (domain)
   ToolMessage ─────────┘        │
                                 ▼ analysis_source (누적 reducer)
 분석 워커(첨부 엑셀) ───────────▶│
                                 ▼
 ┌──────────────────────── PR-A ──────────────────────────────────┐
 │ ExcelGenerator                                                  │
 │  카탈로그(출처 표시) → 계획 LLM → 정적 검증(spec_policies)       │
 │  → dry-run 실행(ops_executor: derive·pivot) → 재시도 1회         │
 │  → ExcelSheetData(totals) → StyledExcelExporter(=SUM 수식)       │
 │                 expression_policy (domain) ◀─ derive             │
 └─────────────────────────────────────────────────────────────────┘
                                 ▼ .xlsx 저장
 미리보기 preview_reader ─┐
 첨부 파서 pandas_excel_parser ─┴▶ formula_policy (domain) — 캐시 없는 허용 수식 계산

 ┌──────── PR-C (agent_mcp) ────────┐
 │ mcp-ledger-server                │  ← 데모 원장 DB (ledger_demo, 읽기 전용 계정)
 │  ledger_dimensions / ledger_query│  → 표준 표 JSON {"columns","rows","total","truncated"}
 └──────────────────────────────────┘
```

### 2.2 Data Flow

```
사용자 요청 "팀별 월별 인건비·판관비 엑셀"
 → supervisor → (원천 워커: 위키 열람 | 원장 MCP | 첨부 분석)
 → 워커 래퍼가 ToolMessage 표 추출 → analysis_source += raw_source
 → excel_export 노드 → ExcelGenerator
     카탈로그: [0] 첨부 | [1] wiki_read 표1 | [2] ledger_query 표1 (출처 표시)
     계획 LLM: 시트 5개 × {raw:i, ops[pivot→derive→pivot], column_types{"*":currency}, totals}
     정적 검증 → dry-run → (위반 시 재시도 1회) → 실행 결과 재사용
 → StyledExcelExporter: 값 + 합계 행/열 =SUM 수식 + 서식
 → 첨부 저장 → 다운로드 링크 → 미리보기 시 수식 셀은 formula_policy가 계산
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `ops_executor` (infra) | `expression_policy`, `spec_policies` (domain) | derive 식 실행, 숫자 해석 |
| `ExcelGenerator` (infra) | `ops_executor`, `spec_policies` | dry-run 검증·실행 |
| `StyledExcelExporter` (infra) | `spec_policies.resolve_total_columns` (domain) | 합계 대상 컬럼 결정 |
| `preview_reader`, `formula_cache_filler` (infra) | `formula_policy` (domain) | 수식 계산 |
| `tool_table_sources` (application) | `table_extract_policy` (domain), `message_text` | ToolMessage → raw_source |
| `workflow_compiler._wrap_worker` | `tool_table_sources` | 호출 1줄 |
| `mcp-ledger-server` | `mcp_shared.db.ReadOnlyDB`, `mcp_shared` 표 규약 | 읽기 전용 조회 |

---

## 3. Data Model (명세 스키마)

### 3.1 derive op

```json
{"op": "derive", "as": "인건비합계", "expr": ["급여", "+", "퇴직급여"]}
{"op": "derive", "as": "1인당", "expr": ["(", "급여", "+", "퇴직급여", ")", "/", "인원"]}
```

| 필드 | 규칙 |
|------|------|
| `as` | 비어 있지 않은 문자열, 현재 컬럼과 중복 금지 (중복이면 위반 — 덮어쓰기 없음) |
| `expr` | 토큰 배열, 1~50개. 문자열 토큰은 연산자 `+ - * / ( )` 이거나 **현재 컬럼명**. 숫자 토큰(int·float, bool 제외)은 상수 |
| 문법 | 이항 연산만(단항 `-` 미지원 → `0 - x`로 쓰게 프롬프트 안내). 우선순위 `* /` > `+ -`, 괄호, 왼쪽 결합 |

**빈칸 규칙 (사용자 결정 Q2)** — 셀 값은 `clean_numeric_text`로 해석, 해석 불가(텍스트·None)는 빈칸:

| 경우 | 결과 |
|------|------|
| `a + b`, `a - b`에서 한쪽만 빈칸 | 빈칸을 0으로 계산 |
| `a + b`, `a - b`에서 양쪽 빈칸 | 빈칸 |
| `*`, `/`에서 한쪽이라도 빈칸 | 빈칸 |
| `/ 0` | 빈칸 |
| 식이 참조하는 **컬럼 값이 전부 빈칸** | 빈칸 (상수가 있어도. `급여 + 100`에서 급여 빈칸 → 빈칸) |
| 결과가 정수값 float | int로 저장 (`56300000.0` → `56300000`) |

### 3.2 pivot op

```json
{"op": "pivot", "index": ["부서", "기간"], "columns": "계정", "values": "금액", "fn": "sum"}
{"op": "pivot", "index": ["부서"], "columns": "기간", "values": "인건비합계", "order": "source"}
```

| 필드 | 규칙 |
|------|------|
| `index` | 1개 이상 컬럼명 배열 |
| `columns` | 컬럼명 1개 (index에 포함 금지) |
| `values` | 컬럼명 1개 (index·columns와 달라야 함) |
| `fn` | `sum`(기본)·`mean`·`count`·`min`·`max` — 기존 `ALLOWED_AGG_FNS` |
| `order` | `natural`(기본) · `source` |
| 결과 컬럼 | `index` + 펼친 열 라벨들. 라벨은 문자열화: 날짜 → `YYYY-MM-DD`(시각 00:00이면 날짜만), 정수값 float → 정수 문자열, 그 외 `str()`. 빈 라벨(None)은 `(빈값)` |
| 결과 행 순서 | index 조합의 원천 첫 등장 순서 (`sort=False`) |
| 빈 조합 | 빈칸(None). sum도 0으로 채우지 않음 — 데이터 없음 ≠ 0 (기존 `_sum_or_none`) |
| 상한 | 펼친 열 100개 초과 → 실행 오류(dry-run 위반) |
| 충돌 | 펼친 라벨이 index 이름과 같으면 실행 오류 |

**자연 정렬 (사용자 결정 Q4)** — `order: natural`의 키:
1. 모든 라벨 원값이 날짜로 해석되면(`parse_date_text`) 시간순
2. 아니면 라벨을 숫자/비숫자 조각으로 나눠 비교: `"1월" < "2월" < "10월"`, `"2026-01" < "2026-02"`, `"Q1" < "Q2"`
3. 같은 키는 원천 등장 순서 유지 (안정 정렬)

### 3.3 column_types 와일드카드

pivot 뒤 열 이름은 계획 시점에 모를 수 있어 `"*"` 키를 허용한다.

```json
"column_types": {"부서": "text", "*": "currency"}
```

- `"*"`는 명시되지 않은 나머지 컬럼 전체에 적용.
- 정적 검증: `"*"`는 존재 검사 제외. 명시 컬럼은 결과 컬럼에 있어야 함(아래 §3.5 와일드카드 추적 규칙 적용).

### 3.4 totals (시트 단위)

```json
"totals": {"row": {"label": "합계"}, "column": {"label": "연간합계"}}
```

| 필드 | 규칙 |
|------|------|
| `row` | 선택. 데이터 아래 1행 추가. 숫자 컬럼마다 `=SUM(X2:X{n+1})` |
| `column` | 선택. 맨 오른쪽 1열 추가. 행마다 숫자 컬럼 합 `=SUM(B2:M2)` (불연속이면 `=SUM(B2,D2,F2)`) |
| `label` | 선택, 1~30자. 기본 row=`합계`, column=`합계` |
| 숫자 컬럼 판정 (`resolve_total_columns`, domain) | column_types(와일드카드 해석 후)가 `integer·number·currency`인 컬럼. column_types가 없는 컬럼은 non-null 값이 1개 이상이고 전부 int/float(bool 제외)일 때. `percent`·`date`·`text`는 제외 |
| 행 라벨 위치 | 첫 번째 비숫자 컬럼. 없으면 라벨 생략 |
| 모서리 셀 | row·column 둘 다면 우하단 = 합계 열의 `=SUM` (세로 합) |
| 숫자 컬럼 0개 | totals 무시 + 경고 로그 (위반 아님) |
| 적용 대상 | raw·llm 시트 모두 |

### 3.5 정적 검증의 와일드카드 추적

`validate_ops`의 컬럼 추적에 "열 이름 미정" 상태를 둔다.

```python
PIVOT_WILDCARD = "*"   # 결과 컬럼 목록에 들어가는 표식
```

- pivot 통과 시 결과 컬럼 = `index + ["*"]`.
- 컬럼 목록에 `"*"`가 있으면 이후 op·column_types·totals의 **없는 컬럼 검사를 건너뛴다**(다른 형식 검사는 유지). 실제 존재 여부는 dry-run이 잡는다.
- select가 `"*"` 없이 컬럼을 고르면 그 뒤로는 다시 정상 추적.

### 3.6 SheetPlanItem / ExcelSheetData 변경

```python
# domain/excel_generator/schemas.py
@dataclass(frozen=True)
class SheetPlanItem:
    ...                                   # 기존 필드 유지
    totals: dict | None = None            # §3.4, 없으면 기존 동작

# domain/excel_export/schemas.py
class ExcelSheetData(BaseModel):
    ...
    totals: dict | None = None            # 기본 None → REST·ExcelExportTool 무영향
```

### 3.7 표 결과 규약 (PR-B·PR-C 공통)

**표준 JSON 표** — 도구 결과 텍스트 전체가 아래 객체이거나, 최상위 객체의 값 중 하나가 아래 객체(1단계)일 때 인식:

```json
{"columns": ["부서", "기간", "계정", "금액"],
 "rows": [["영업1팀", "2026-01", "급여", 52000000], ...],
 "total": 360, "truncated": false}
```

- `columns`: 비어 있지 않은 문자열 배열(중복 금지). `rows`: 배열의 배열, 각 행 길이 = columns 길이(다르면 그 표 무시 + 경고).
- `total`·`truncated`는 선택. `truncated: true`면 카탈로그에 `(원천 잘림)` 표시.
- 코드펜스 ```` ```json ```` 블록 안의 표준 표도 인식.
- `list[dict]` 레코드 배열은 이번 범위 밖(과다 추출 위험) — 후속 후보.

**마크다운 표** — 연속된 `|`가 들어간 줄 묶음 중(v0.4 — 바깥 `|`가 없는 표도 인식, 구분선이 있어야 표로 인정하므로 설명문 오탐은 막힌다):
- 1행 헤더, 2행 구분선(`|---|:---:|` 형태), 3행부터 데이터 1행 이상.
- 컬럼 2개 이상. 셀은 앞뒤 공백 제거, `\|` 이스케이프 복원. 행 폭이 다르면 None 패딩/절단.
- 값은 문자열 그대로 둔다(숫자 해석은 ops·exporter가 `clean_numeric_text`로).

**상한** (domain 상수):

| 상수 | 값 |
|------|----|
| `MAX_TABLES_PER_MESSAGE` | 5 |
| `MAX_ROWS_PER_TABLE` | 20,000 (초과분 절단 + truncated) |
| `MAX_TABLE_SOURCES_PER_TURN` | 20 (워커 래퍼 기준, 초과분 버림 + 경고) |

**raw_source 항목 형태** — 기존 엑셀 원천과 같은 `excel` dict 형태를 재사용해 생성기·스냅샷 코드를 바꾸지 않는다.

```python
{
  "origin": "wiki_worker",            # 워커 id (reducer 교체 단위)
  "kind": "raw_source",
  "source_type": "tool_table",        # 신규 키. 기존 분석 노드 항목은 키 없음 = 첨부 분석
  "excel": {
    "filename": "wiki_read",          # 도구 이름 (카탈로그 출처 표시용)
    "sheets": {
      "인건비 원장 표1": {             # 제목 추출 시 "{제목} 표{n}", 아니면 "{도구} 표{n}"
        "columns": [...],
        "data": [{col: val, ...}, ...],
        "dtypes": {},
        "row_count": 360,
        "truncated": False,
      }
    },
  },
}
```

제목 추출: 도구 결과 첫 줄이 `[위키 문서: {제목}]` 패턴이면 제목을 쓴다(wiki_read 출력 형식, `wiki_read_tool.py:35`). 일반 규약이 아니라 표시용 힌트일 뿐이며 실패해도 동작에 영향 없다.

### 3.8 analysis_source reducer

```python
# application/agent_builder/supervisor_state.py
def merge_analysis_sources(left: list[dict], right: list[dict]) -> list[dict]:
    """right에 있는 origin(워커)의 기존 항목은 전부 교체, 나머지는 유지."""
    replaced = {e.get("origin") for e in right or []}
    return [e for e in left or [] if e.get("origin") not in replaced] + list(right or [])

analysis_source: Annotated[list[dict], merge_analysis_sources]
```

- 같은 워커가 다시 돌면 그 워커의 원천 전체가 새것으로 바뀐다(재호출 중복 방지).
- 그래프는 체크포인터 없이 매 실행 `analysis_source: []`로 시작한다(`supervisor_nodes.py:413`) → 턴 간 누적 없음.
- `run_agent_use_case`의 캡처(`run_agent_use_case.py:1669`)도 같은 함수로 병합한다(노드 출력은 델타가 됨).

### 3.9 엑셀 생성기 카탈로그 소스 우선순위 변경

현재: analysis_source(P1)가 있으면 첨부 파싱(P2)을 건너뛴다(`generator.py:156`). 도구 표가 P1에 들어오면 첨부가 빠지는 문제가 생긴다.

변경: **첨부 분석 항목(`source_type` 없음)이 하나도 없을 때만** 첨부를 직접 파싱한다. 도구 표 항목만 있으면 첨부도 함께 카탈로그에 넣는다.

카탈로그 렌더링: `origin=` 대신 사람이 읽는 출처를 쓴다 — `[첨부] 시트 '...'`, `[도구 wiki_read] 시트 '인건비 원장 표1' (원천 잘림)`.

### 3.10 데모 원장 DB (PR-C, agent_mcp 쪽 시드 — idt Flyway 아님)

```sql
CREATE DATABASE IF NOT EXISTS ledger_demo DEFAULT CHARACTER SET utf8mb4;
CREATE TABLE ledger_demo.ledger_entry (
  id          BIGINT AUTO_INCREMENT PRIMARY KEY COMMENT '원장 행 id',
  dept_name   VARCHAR(50)  NOT NULL COMMENT '부서명',
  period      CHAR(7)      NOT NULL COMMENT '회계 기간 YYYY-MM',
  account     VARCHAR(50)  NOT NULL COMMENT '계정과목명',
  amount      BIGINT       NOT NULL COMMENT '금액(원)',
  KEY ix_period (period, dept_name)
) COMMENT='데모 원장 — 부서·기간·계정별 금액';
-- 읽기 전용 계정
CREATE USER 'ledger_ro'@'%' IDENTIFIED BY '<로컬 전용>';
GRANT SELECT ON ledger_demo.* TO 'ledger_ro'@'%';
```

---

## 4. API Specification

### 4.1 REST

**변경 없음.** 미리보기 API 응답 스키마(`ExcelSheetData` 문자열 셀)는 그대로이고, 수식 셀의 값만 빈 문자열 대신 계산값(또는 수식 원문)으로 채워진다. → idt_front 변경 없음(api-contract-sync 대상 아님).

### 4.2 MCP 도구 (mcp-ledger-server, 포트 8013 — Do에서 미사용 확인)

#### `ledger_dimensions()`

```json
{"departments": ["영업1팀", "..."], "accounts": ["경비", "급여", "퇴직급여"],
 "period_min": "2026-01", "period_max": "2026-12"}
```

#### `ledger_query(period_from, period_to, departments=None, accounts=None, limit=5000)`

| 인자 | 규칙 |
|------|------|
| `period_from`, `period_to` | 필수, `YYYY-MM`, from ≤ to, 최대 36개월 |
| `departments`, `accounts` | 선택, 문자열 배열 최대 50개. `ledger_dimensions` 값과 정확히 일치하는 것만(모르는 값은 `rejected` + 목록) |
| `limit` | 1~5000 |

응답 = 표준 표 JSON (§3.7):

```json
{"columns": ["부서", "기간", "계정", "금액"], "rows": [[...]], "total": 360, "truncated": false}
```

SQL: 코드 안 고정 SELECT 1개 + `IN (%s, ...)` 플레이스홀더 개수만 조립(값은 바인딩). 정렬 `ORDER BY period, dept_name, account`.

거부 응답: `{"rejected": true, "code": "...", "message": "...", "allowed": [...]}` (v0.4 — 구현은 고정 `code`와 사람이 읽는 `message`를 나눈다. idt는 이 키를 파싱하지 않는다).

### 4.3 mcp_shared 표 규약 헬퍼

```python
# common/src/mcp_shared/schemas/table.py (신규)
def table_payload(columns: list[str], rows: list[list], *, total: int | None = None,
                  truncated: bool = False) -> dict: ...
```
행 길이 검증 + 키 이름 고정. 이후 다른 MCP 서버도 이 헬퍼로 표를 내면 idt가 자동으로 raw 원천으로 받는다.

---

## 5. UI/UX Design

화면 변경 없음. 기존 .xlsx 다운로드 링크·미리보기 모달을 그대로 쓴다. 미리보기에서 합계 셀이 빈칸 대신 값으로 보이는 것만 달라진다.

---

## 6. Error Handling

### 6.1 실패 경로

| # | 상황 | 처리 |
|---|------|------|
| 1 | derive 식 문법 오류·없는 컬럼·`as` 중복 | 정적 위반 → 재시도 1회 → 실패 시 `ExcelGenerateError`(기존 안내 노옵) |
| 2 | pivot 키 오류(정적) | 정적 위반 → 재시도 |
| 3 | pivot 열 100개 초과·라벨 충돌·와일드카드 뒤 없는 컬럼 | dry-run 실행 오류 → `sheets[i] 연산 실행 실패: …` 위반 → 재시도 |
| 4 | totals 숫자 컬럼 0개 | 무시 + 경고 로그 |
| 5 | totals 서식 적용 실패 | 수식·값은 유지, 서식만 생략 + 경고(기존 §6.1 #7과 동일) |
| 6 | 수식 계산 불가(허용 밖 함수·범위 밖 참조) | 미리보기: 수식 원문 표시. 파서: NaN 유지 |
| 7 | 도구 결과 표 파싱 실패·행 폭 불일치 | 그 표만 무시 + 경고(행 값 로그 금지). 워커 흐름 비중단 |
| 8 | 표 추출 중 예외 | 래퍼에서 잡아 경고, 원천 없이 진행 (그래프 비중단) |
| 9 | MCP: 기간 형식·범위 오류, 모르는 부서·계정 | `rejected` 응답 |
| 10 | MCP: DB 접속 실패 | mcp_shared 예외 규약대로 오류 응답 |

### 6.2 로그 필드 (행 값 금지)

| 이벤트 | 필드 |
|--------|------|
| `tool table sources extracted` | worker_id, tool_names(목록), table_count, row_counts, truncated — request_id는 로거 컨텍스트에 맡김 (v0.4) |
| `tool table skipped` (warning, v0.4) | worker_id, rejected_count — columns·rows 형식이 어긋나 버린 JSON 표 |
| `ExcelGenerator ops failed` (`phase="dry_run"`, error 레벨) | request_id, sheet_name, exception — 기존 실행 실패 로그 이름을 유지해 기존 테스트·대시보드와 호환 (Do module-2에서 변경). 위반 문구는 `시트 '{이름}': 연산 실패 — {사유}` |
| `ExcelGenerator done` | 기존 + `pivot_sheet_count`, `totals_sheet_count` |
| `formula evaluated` (debug) | sheet, evaluated_count, unsupported_count |

---

## 7. Security Considerations

- [ ] 식·수식은 토큰 파서로만 해석(문자열 eval 0) — 소스 스캔 테스트 `test_no_eval_in_excel_paths`
- [ ] MCP 서버: SQL 문자열 입력 없음, `ReadOnlyDB`(SELECT/SHOW 외 거부), 전용 `ledger_ro` 계정 SELECT만, 소스 스캔 테스트(INSERT/UPDATE/DELETE/DDL 0)
- [ ] 조회 범위 제한: 기간 필수·36개월, limit 5000, 필터 값은 화이트리스트(차원 목록)
- [ ] 로그에 행 값·금액 미기록(테스트로 확인)
- [ ] 대화 분석 스냅샷: 기존 `render_raw_source` 샘플링 정책 그대로 적용 — 도구 표도 첨부 엑셀과 같은 수준으로만 저장
- [ ] PII 미들웨어: LLM 요청만 마스킹·응답 복원하고 state의 ToolMessage 원문은 그대로이므로(`application/pii_masking/middleware.py`) 표 추출 입력에 마스킹 토큰이 섞이지 않는다. 반대로 카탈로그 샘플 5행은 엑셀 생성 LLM 호출에 들어가며, 이 경로의 마스킹 적용 여부는 기존 엑셀 생성기와 같다(변경 없음)
- [ ] 도구 권한: 원장 MCP 도구는 기존 tool_access(에이전트·사용자 권한) 흐름으로만 노출

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| L0 Unit | domain 순수 함수 3개 + 정책 확장 | pytest | Do |
| L1 Component | ops_executor·exporter·preview_reader·parser·tool_table_sources·reducer | pytest (+ openpyxl 재로드) | Do |
| L1 Integration | ExcelGenerator 전 경로(가짜 LLM) | pytest | Do |
| MCP | 도구·쿼리 조립·소스 스캔·거부 응답, 로컬 DB 통합(조건부 skip) | pytest (agent_mcp) | Do |
| L3 E2E | 3경로 실 LLM 보고서 생성 + 기대값 대조 | `idt/scripts/e2e_excel_report_sources.py` | Do(module-9) / Check |

### 8.2 Unit / Component 시나리오

| # | 대상 | 시나리오 | 기대 |
|---|------|---------|------|
| U1 | expression_policy | `["a","+","b","*","2"]` 우선순위, 괄호, 왼쪽 결합 `a-b-c` | RPN·결과 정확 |
| U2 | expression_policy | 문법 오류: 연속 연산자, 괄호 불일치, 빈 식, 51토큰, bool 토큰, 없는 컬럼 | 위반 사유 각각 |
| U3 | expression_policy 평가 | §3.1 빈칸 표 6행 전부 | 표대로 |
| U4 | pivot 정적 검증 | index에 columns 포함, values=index, 없는 컬럼, 잘못된 fn·order | 위반 |
| U5 | 와일드카드 | pivot 후 derive가 미정 컬럼 참조 → 정적 통과, select 후 정상 추적 재개 | 통과/위반 |
| U6 | 자연 정렬 | `1월..12월`, `2026-01..12`, 날짜형, `Q1..Q4`, 혼합 | 기대 순서 |
| U7 | formula_policy | `=SUM(B2:B11)`, `=SUM(B2,D2:F2)`, `=B2+C2*2`, `=(B2-C2)/D2`, 0 나누기, 허용 밖 `=VLOOKUP(...)`, 시트 간 참조 `='급여'!B2` | 값 / None |
| U8 | table_extract_policy | 표준 JSON(전체·1단계 중첩·코드펜스), 마크다운(정렬 구분선·이스케이프·폭 불일치), 표 아님(설명문 `|` 한 줄), 상한 절단 | 표 목록 |
| U9 | resolve_total_columns | column_types·와일드카드·무타입 숫자·percent 제외·숫자 0개 | 컬럼 목록 |
| C1 | ops_executor | 긴 표 360행 → pivot(계정) → derive → pivot(기간): 결과가 순수 파이썬 기대값과 일치, 빈 조합 None, 정수 저장 | 일치 |
| C2 | ops_executor | 넓은 표 → derive만 | 일치 |
| C3 | exporter | totals row+column: 재로드(formula 모드) 시 `=SUM` 범위 정확, 라벨 위치, 굵게, number_format, auto_filter가 합계 행 제외 | 확인 |
| C4 | exporter 무회귀 | totals·새 op 없는 기존 테스트 픽스처 → 셀 값·서식 동일 | 동일 |
| C5 | preview_reader | C3 산출 파일 → 합계 셀 문자열이 기대값, 허용 밖 수식은 원문, 엑셀 저장 캐시값 있는 파일은 캐시값 그대로 | 확인 |
| C6 | pandas_excel_parser | C3 산출 파일 재첨부 → 합계 셀 숫자 채워짐, 일반 파일 무변화 | 확인 |
| C7 | tool_table_sources | ToolMessage(문자열·블록 리스트 content), 표 없음(빈 결과), 여러 표, 워커 재호출 교체 | raw_source 목록 |
| C8 | reducer | 분석 워커 → 위키 워커 → 분석 워커 재호출 순서 | 위키 원천 유지, 분석 원천 교체 |
| C9 | run_agent_use_case 캡처 | 델타 2개 수신 → 누적, 스냅샷에 둘 다 | 확인 |
| C10 | _wrap_worker 계약 | 표가 있어도 messages는 AIMessage 1건(기존 계약 테스트 통과) | 확인 |
| I1 | ExcelGenerator | 가짜 LLM이 1차에 pivot 뒤 없는 컬럼 → dry-run 위반 → 재시도 정상 → 파일 | 재시도 1회 |
| I2 | ExcelGenerator | 첨부 + 도구 표 동시 → 카탈로그에 둘 다(§3.9) | 확인 |
| I3 | 로그 | 전 경로 로그 캡처에 금액 문자열 0건 | 확인 |
| S1 | 소스 스캔 | excel_generator·excel_preview·tabular_source 경로에 `eval(`·`.eval(`·`.query(` 0 | 통과 |

### 8.3 MCP 시나리오 (agent_mcp)

| # | 시나리오 | 기대 |
|---|---------|------|
| M1 | 쿼리 조립: 필터 없음/부서만/계정만/둘 다 → SQL 문자열·인자 개수 | 고정 SELECT + 플레이스홀더 수 일치 |
| M2 | 기간 오류(형식·역순·37개월), 모르는 부서·계정, limit 0·5001 | `rejected` |
| M3 | 소스 스캔: `UPDATE/INSERT/DELETE/CREATE/DROP/ALTER` 0, `fetch_all` 외 실행 경로 0 | 통과 |
| M4 | 응답이 `table_payload` 규약 + `truncated`(limit 초과) | 확인 |
| M5 | 통합(로컬 `ledger_demo` 준비 시) 360행 조회 | 기대 행 수 |
| M6 | 레이어 테스트(test_layers 관례) | 통과 |

### 8.4 L3 E2E 시나리오

| # | 경로 | 입력 | 성공 기준 |
|---|------|------|----------|
| E1 | 첨부 | `ledger_demo.xlsx`(긴 표) 첨부 + "2026년 팀별 월별 급여·퇴직급여·인건비합계·경비·판관비합계 엑셀" | 5시트 × (10팀 × 12월 + 연간합계 + 합계행) 전 셀 = expected.json |
| E2 | 위키 | 에이전트 위키에 동일 숫자의 **넓은 표**(부서·기간 행 + 계정별 컬럼, 120행) 문서 → 같은 요청 (v0.4 — 위키 본문 상한 8,000자라 358행 긴 표는 넣을 수 없음) | 동일 |
| E3 | DB | 원장 MCP 등록 에이전트 → 같은 요청 | 동일 |
| E4 | 교차 | E1·E2·E3 산출 셀 비교 | 3자 일치 |

대조 방법: 산출 파일을 formula 모드로 열어 합계 셀이 수식인지 확인(SC-2) → `formula_policy`로 계산한 값과 데이터 셀을 expected.json과 비교(SC-7). 시트 이름·행 순서는 LLM 재량이라 **시트는 이름에 항목명 포함 여부, 행은 부서명 키, 열은 기간 라벨 정규화(1월/2026-01 → 월 번호)**로 맞춘다.

### 8.5 Seed Data

| 산출 | 내용 |
|------|------|
| `scripts/demo_ledger/generate.py` (idt) | 고정 시드, 부서 10개(영업1~3팀·마케팅팀·인사팀·재무팀·IT개발팀·IT운영팀·고객지원팀·리스크관리팀), 기간 2026-01~12, 계정 3개(급여·퇴직급여·경비), 금액 1만원 단위 |
| 빈칸 케이스 | 2개 부서×1개월은 퇴직급여 행 없음 → 빈칸 규칙 검증 |
| 출력 | `ledger_demo.xlsx`(긴 표), `ledger_demo_wiki.md`(마크다운 표 + 설명), `ledger_demo_seed.sql`(§3.10 DDL + INSERT), `expected.json`(5항목 × 부서 × 월 + 연간합계 + 합계행, **pandas·우리 코드 없이 순수 파이썬으로 계산**) |

---

## 9. Clean Architecture

### 9.1 Layer Structure (idt Thin DDD)

| Layer | 이 기능의 책임 | 위치 |
|-------|---------------|------|
| domain | 식 파싱·평가, 수식 파싱·평가, 표 추출, ops·totals 검증, 합계 컬럼 판정, 자연 정렬 키 | `domain/excel_generator/`, `domain/excel_preview/`, `domain/tabular_source/` |
| application | ToolMessage → raw_source 변환, reducer, 캡처 병합 | `application/agent_builder/` |
| infrastructure | pandas 실행, openpyxl 쓰기·읽기, 파서 캐시 채움 | `infrastructure/excel_generator/`, `excel_export/`, `excel/` |

### 9.2 Dependency Rules

- domain 신규 모듈은 표준 라이브러리만 import (`re`, `datetime`, `json`, `dataclasses`).
- application `tool_table_sources`는 domain 정책 + `message_text`만 사용. LangChain 메시지 타입은 덕 타이핑(`getattr(msg, "type")`)으로 판별.
- `verify-architecture`로 확인.

### 9.3 파일 목록

| 파일 | 신규/수정 | PR |
|------|:--:|:--:|
| `idt/src/domain/excel_generator/expression_policy.py` | 신규 | A |
| `idt/src/domain/excel_generator/spec_policies.py` | 수정 (derive·pivot 검증, 와일드카드, totals 검증, `resolve_total_columns`, `natural_sort_key`) | A |
| `idt/src/domain/excel_generator/schemas.py` | 수정 (`totals`) | A |
| `idt/src/domain/excel_generator/policies.py` | 수정 (`validate_plan`이 totals·와일드카드 column_types 검증 호출) | A |
| `idt/src/domain/excel_export/schemas.py` | 수정 (`ExcelSheetData.totals`) | A |
| `idt/src/domain/excel_preview/formula_policy.py` | 신규 | A |
| `idt/src/infrastructure/excel_generator/ops_executor.py` | 수정 (derive·pivot) | A |
| `idt/src/infrastructure/excel_generator/generator.py` | 수정 (dry-run, 프롬프트, totals 전달, 카탈로그 출처, §3.9) | A·B |
| `idt/src/infrastructure/excel_export/styled_excel_exporter.py` | 수정 (totals 수식·서식, 와일드카드 column_types) | A |
| `idt/src/infrastructure/excel/preview_reader.py` | 수정 (수식 셀 계산) | A |
| `idt/src/infrastructure/excel/formula_cache_filler.py` | 신규 (파서용 보조) | A |
| `idt/src/infrastructure/excel/pandas_excel_parser.py` | 수정 (filler 호출) | A |
| `idt/src/domain/tabular_source/__init__.py`, `table_extract_policy.py` | 신규 | B |
| `idt/src/application/agent_builder/tool_table_sources.py` | 신규 | B |
| `idt/src/application/agent_builder/supervisor_state.py` | 수정 (reducer) | B |
| `idt/src/application/agent_builder/workflow_compiler.py` | 수정 (`_wrap_worker` 호출 1줄 + out 키) | B |
| `idt/src/application/agent_builder/run_agent_use_case.py` | 수정 (캡처 병합) | B |
| `agent_mcp/common/src/mcp_shared/schemas/table.py` | 신규 | C |
| `agent_mcp/mcp-ledger-server/**` | 신규 (scaffold) | C |
| `idt/scripts/demo_ledger/generate.py`, `idt/scripts/e2e_excel_report_sources.py` | 신규 | C |

---

## 10. Coding Convention Reference

- 함수 40줄·if 중첩 2단계 이하, print 금지(logger), 예외는 `exception=e`로 스택 포함.
- 코드 주석: 파일 상단 `Design Ref: excel-report-pivot-sources §x.y`, 핵심 분기 `Plan SC: SC-n`.
- 프롬프트 문자열에 업무 용어(급여·인건비) 금지 — 예시는 `매출`·`비용` 같은 중립 이름도 피하고 `<값 컬럼>` 형태로 쓴다(일반화 원칙).
- agent_mcp: 루트 CLAUDE.md 검증 게이트(ruff·mypy·pytest 멤버 루프)에 새 멤버 추가.

---

## 11. Implementation Guide

### 11.1 Implementation Order

1. domain 순수 함수(식·수식·표 추출) — 테스트 먼저, 다른 모듈 의존 없음
2. 검증 정책 확장 → 실행기 → 생성기 dry-run → exporter → 미리보기·파서
3. 표 결과 규약 → 래퍼·reducer·캡처
4. MCP 서버 → 데모 데이터 → E2E

### 11.2 PR 경계

| PR | 브랜치 | 저장소 | 포함 모듈 | 단독 가치 |
|----|--------|--------|-----------|----------|
| PR-A | `feat/excel-report-pivot-sources` | idt | module-1~5 | 첨부 엑셀 보고서 완성 |
| PR-B | 같은 브랜치에서 이어 커밋 → PR-A 머지 후 별도 PR(또는 PR-A base로 쌓기 — 머지 순서·base 확인 필수) | idt | module-6~7 | 위키 표 보고서 |
| PR-C | agent_mcp `feat/mcp-ledger-server` + idt 스크립트 | agent_mcp, idt | module-8~9 | DB 보고서 + E2E |

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | 내용 | 예상 변경 | 의존 |
|--------|-----------|------|----------|------|
| 식 정책 | `module-1` | `expression_policy`(토큰 검증·RPN·평가·빈칸 규칙) + derive 정적 검증 + ops_executor derive | ~250줄(테스트 포함 ~550) | — |
| 피벗 | `module-2` | pivot 정적 검증·와일드카드 추적·자연 정렬 키 + ops_executor pivot + 생성기 dry-run·재사용 | ~300줄(~650) | module-1 |
| 합계 쓰기 | `module-3` | `totals` 스키마·검증·`resolve_total_columns`·column_types `"*"` + exporter 수식·서식 + 생성기 전달 | ~250줄(~550) | module-2 |
| 수식 읽기 | `module-4` | `formula_policy` + preview_reader 이중 로드 + `formula_cache_filler` + 파서 연결 | ~250줄(~550) | module-3(픽스처) |
| 프롬프트·통합 | `module-5` | 계획 프롬프트 갱신, 생성기 통합 테스트(I1·I3·S1), 무회귀 골든 | ~120줄(~400) | module-1~4 |
| 표 추출 | `module-6` | `table_extract_policy` (JSON·마크다운·상한) | ~200줄(~450) | — |
| 원천 배선 | `module-7` | `tool_table_sources` + `_wrap_worker` + reducer + 캡처 병합 + 카탈로그 출처·§3.9 | ~200줄(~500) | module-6 |
| 원장 MCP | `module-8` | mcp_shared `table_payload` + mcp-ledger-server(scaffold, 도구 2개, 소스 스캔, 등록 json) | ~500줄(~900) | — |
| 데모·E2E | `module-9` | 데모 데이터 생성기, 로컬 DB 시드·MCP 기동·등록, 위키 문서, E2E 스크립트 실행·기록 | ~400줄 | module-5·7·8 |

#### Recommended Session Plan

| Session | Scope | 비고 |
|---------|-------|------|
| 1 | `module-1,module-2` | 연산 핵심 |
| 2 | `module-3,module-4` | 수식 쓰기·읽기 |
| 3 | `module-5` + PR-A 생성 | 회귀 전체 실행 |
| 4 | `module-6,module-7` + PR-B | |
| 5 | `module-8` + agent_mcp PR | 검증 게이트 |
| 6 | `module-9` | 실 LLM 비용 발생(3경로 × 1~2회), 사용자가 서버 기동 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — Option C, 빈칸 규칙(덧·뺄셈만 0), 재첨부 파서 계산 포함, 자연 정렬 | 배상규 |
| 0.2 | 2026-12-01 | Do module-2~4 반영: dry-run 실패 로그는 기존 `ExcelGenerator ops failed`(phase=dry_run) 유지. 수식 계산은 행을 읽으며 하지 않고 **미리보기 창의 셀을 다 모은 뒤** `FormulaGrid`(infra `formula_cache_filler.py`)로 계산 — 창 안 아래쪽 참조·수식→수식 참조(메모, 순환은 계산 불가)도 계산됨. 미리보기·파서가 같은 Grid 공유. 기존 테스트 `test_formula_without_cache_serializes_empty`(캐시 없는 `=1+1` → "")는 의도된 동작 변경으로 `"2"` 기대값으로 갱신. 파서 채움은 헤더·행 수가 일치할 때만, 실패 시 원본 유지(module 로거 경고) | 배상규 |
| 0.3 | 2026-12-01 | Do module-6·7 반영 (PR-B, `feat/excel-report-tool-table-sources`, master 기준 독립 브랜치): **collect 노드 추출 추가** — `collect` 카테고리 MCP 도구는 `_wrap_worker`를 거치지 않고, 결과가 임계치를 넘으면 LLM 압축되어 표가 깨지므로 `_BodyOutcome.raw`(압축 전 원문)에서 추출. `TOOL_TABLE_SOURCE_TYPE`은 레이어 방향 때문에 domain(`table_extract_policy`)에 두고 application이 재노출. `RawSourceRef.truncated` 추가, 카탈로그 출처 표기는 `[도구 <이름>]`·`[첨부]`·`[첨부 분석 <워커>]`. 추출 예외는 헬퍼 안에서 경고 후 빈 결과(그래프 비중단) | 배상규 |
| 0.4 | 2026-12-01 | Check(96.6%) 반영: 거부 응답 키 `code`+`message`(§4.2), 마크다운 묶음 판정 "`|` 포함"(§3.7), 로그 필드 `tool_names`·`tool table skipped` 경고 추가(§6.2, PR-B 보완 커밋), 표 추출 경로 eval 스캔 추가(S1 보강), 위키 E2E는 넓은 표(§8.4 E2, 위키 본문 상한 8,000자). 이월: `formula evaluated` debug 로그, MCP 조건부 통합 테스트(M5), 와일드카드 뒤 column_types 명시 컬럼 존재 검사, 코드 연산 성능 측정 | 배상규 |
