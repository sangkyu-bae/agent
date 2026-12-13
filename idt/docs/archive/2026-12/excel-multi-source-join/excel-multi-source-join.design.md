# excel-multi-source-join Design Document

> **Summary**: 엑셀 최대 5개 동시 첨부 → 분석 워커가 전부 파싱해 원천 1건(시트 키 = "파일명 / 시트명")으로 합치고 LLM 분석은 1회 → 생성기 ops에 `union`·`join`을 추가해 다른 원천을 번호로 참조한다. 값은 코드(pandas)가 옮기고 계산한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-12
> **Status**: Draft
> **Planning Doc**: [excel-multi-source-join.plan.md](../../01-plan/features/excel-multi-source-join.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 여러 엑셀을 합치거나 연결하는 분석 엑셀을 만들 수 없고, 시도하면 LLM이 값을 직접 적는 경로로 빠진다 |
| **WHO** | 채팅에서 엑셀을 올려 보고서 파일을 받는 사용자, 엑셀 분석 에이전트를 만드는 운영자(P2) |
| **RISK** | join 키 중복으로 행이 폭증, 키 형식 불일치(문자 "001" vs 숫자 1)로 연결 0건, 첨부 5개 동시 파싱 시간·메모리 |
| **SUCCESS** | 파일 5개 첨부 → union 결과 행 수 = 원천 행 합, join 결과가 pandas 기준값과 일치, LLM 직접 작성 시트로 빠지지 않음, 기존 단일 첨부 동작 불변 |
| **SCOPE** | ① 다중 첨부(프론트·WS·분석 워커·생성기) ② union op ③ join op + 상한·검증 ④ 프롬프트 규칙·E2E 실측 |

---

## 1. Overview

### 1.1 Design Goals

1. 한 턴에 엑셀 최대 5개(설정값)를 받는다.
2. 분석 워커는 파일 수와 상관없이 LLM 분석 워크플로를 **1번만** 돌린다.
3. 결과 시트가 여러 원천을 쓸 수 있게 하되, 검증·dry-run·재요청 경로는 기존 것을 그대로 쓴다.
4. 단일 첨부·첨부 없음·도구 표 원천만 있는 흐름은 바이트 단위로 바뀌지 않는다(FR-13).

### 1.2 Design Principles

- **LLM은 명세만, 숫자는 코드**: union/join도 `ops` 명세로만 표현한다. 값을 LLM이 옮겨 적는 경로는 늘리지 않는다.
- **원천 1건 = 워커 1개 유지**: `analysis_source`의 origin(워커) 단위 규약을 깨지 않는다. 파일 5개는 원천 1건 안에 시트 5개 이상으로 들어간다. 그래서 원천 이어받기(carryover)·스냅샷·reducer 코드는 수정하지 않는다.
- **일반 규칙만**: 프롬프트와 코드에 업무 용어(고객·지점 등)를 쓰지 않는다.
- **실패는 파일 단위**: 파일 하나를 파싱하지 못해도 나머지로 계속하고, 제외된 이유를 답변에 남긴다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: Minimal | Option B: Clean | Option C: Pragmatic |
|----------|:-:|:-:|:-:|
| **Approach** | ops에 union/join 추가, 분석 워크플로를 파일마다 5번 실행 | 시트 계획에 `inputs`+`combine` 필드 신설, 합치기 서비스·다중 분석 서비스 신설 | ops에 union/join 추가, 실행기가 다른 원천을 번호로 조회, 분석은 파싱 5회 + 병합 + LLM 1회 |
| **New Files** | 1 | 6 | 3 |
| **Modified Files** | 10 | 14 | 12 |
| **Complexity** | Low | High | Medium |
| **LLM 호출(분석)** | 파일 수 × 최대 3회 | 1회(+재시도) | 1회(+재시도) |
| **Maintainability** | Medium | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | 토큰·지연 폭증, origin 중복으로 carryover 충돌 | 검증·dry-run·재요청 경로를 새로 만들어야 하고 프롬프트 규칙도 두 갈래가 된다 | 실행기 시그니처 변경(호출처 2곳) |

**Selected**: Option C — 기존 ops 체인 뒤에 filter·pivot을 그대로 이어 쓸 수 있고, `validate_ops`·dry-run·재요청 1회 경로를 재사용한다. 분석 LLM 호출이 파일 수에 비례해 늘지 않는다. (2026-12-12 사용자 선택)

### 2.1 Component Diagram

```
[ChatInput] ─files(≤5 excel)→ [ChatPage.uploadExcels] ─POST /agent/attachments ×N→ file_id[]
     │
     └─ WS subscribe {attachments:[{type:excel,file_id}×N, image×M]}
                 │
        ws_router._resolve_ws_attachments ── resolver.resolve_many (+file_name for excel)
                 │
        RunAgentUseCase.precheck_attachments ── ExcelAttachmentPolicy.validate_count (신규)
                 │
        SupervisorState.attachments
                 │
   analysis_node ──excel 전부──▶ ExcelAnalysisWorkflow.run(file_paths=[...])
                                   parse ×N → merge_excel_data (domain) → LLM 분석 1회
                                   → analysis_source = [{origin, kind:raw_source, excel: merged}]
                 │
   excel_generator_node ─▶ ExcelGenerator
        _build_catalog: 병합 원천의 시트마다 catalog 항목 (sheet_name="파일 / 시트")
        _plan_sheets: LLM → {"source":"raw:0","ops":[{"op":"union","sources":["raw:1",...]}, ...]}
        validate_plan → validate_ops(ops, columns, catalog=...)  (union/join 검증)
        _dry_run → run_ops(columns, rows, ops, lookup=sheet_store 조회)  (상한 위반 = 재요청 사유)
        → xlsx + notes(연결 안 된 행·제외 파일) → 답변
```

### 2.2 Data Flow

```
파일 선택 → (프론트) 개수·형식 사전 검증 → 파일별 업로드 → 칩 N개
→ 전송 → (서버) 개수 재검증 → 파일별 파싱(실패 파일 제외·사유 기록)
→ 병합 원천 1건 → LLM 분석 1회(입력 예산 초과 시 시트 요약)
→ 생성기 카탈로그(시트별) → LLM 시트 계획(ops에 union/join) → 정적 검증 → dry-run
→ 엑셀 저장 → 답변(다운로드 + 경고)
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `analysis_node` | `ExcelAnalysisWorkflow` | 다중 파일 파싱·병합·분석 |
| `ExcelAnalysisWorkflow._parse_excel_node` | `domain/excel/services/excel_merge.py` (신규) | 파일별 ExcelData → 병합 dict |
| `ExcelGenerator` | `spec_policies.validate_ops`, `ops_executor.run_ops` | union/join 검증·실행 |
| `ops_executor._apply_join` | `domain/excel_generator/join_key_policy.py` (신규) | 키 정규화(순수 규칙) |
| `RunAgentUseCase.precheck_attachments` | `ExcelAttachmentPolicy` (신규 클래스, 기존 policies.py) | 개수 상한 |

---

## 3. Data Model

DB 변경 없음. 바뀌는 것은 메모리 구조(dict)와 LLM 명세뿐이다.

### 3.1 resolver 출력 — 엑셀에도 `file_name`

```python
# application/agent_attachment/resolver.py — 기존 이미지 분기와 같은 방식(additive)
{"type": "excel", "file_path": "...", "user_id": "...", "file_name": "1월.xlsx"}
```

`file_name`은 화면·카탈로그 표시용이다. 경로는 계속 LLM·화면에 노출하지 않는다.

### 3.2 병합 원천 (`analysis_source` 항목, 형태 불변)

```python
{
  "origin": "<분석 워커 id>",
  "kind": "raw_source",
  "excel": {
    "file_id": "",                     # 병합본은 단일 file_id 없음
    "filename": "1월.xlsx 외 4개",      # 표시용
    "sheets": {                        # 키 = "<파일명> / <시트명>"
      "1월.xlsx / Sheet1": {...SheetData.to_dict()},
      "2월.xlsx / Sheet1": {...},
      ...
    },
    "metadata": {...},                 # 첫 파일 metadata + "files": [...파일명], "skipped": [{"file":..., "reason":...}]
  },
}
```

- **파일이 1개면 병합하지 않는다.** 기존 `ExcelData.to_dict()`를 그대로 쓰고 시트 키도 그대로 둔다(FR-13, 바이트 동일).
- 같은 파일명이 두 번 오면 두 번째부터 `"이름 (2).xlsx"`처럼 번호를 붙인다(시트 키 충돌 방지).
- 병합 함수 `merge_excel_data(parts: list[tuple[str, dict]]) -> dict`는 domain 순수 함수다(외부 의존 0).

### 3.3 `union` op

```json
{"op": "union", "sources": ["raw:1", "raw:2"], "label_column": "출처", "labels": ["1월", "2월", "3월"]}
```

| 필드 | 필수 | 규칙 |
|------|:---:|------|
| `sources` | ✅ | 현재 시트 뒤에 이어 붙일 원천 목록. 1~9개, `raw:<번호>` 형식, 카탈로그 범위 안, 현재 원천 자신·중복 금지 |
| `label_column` | | 있으면 맨 앞에 출처 컬럼을 추가한다. 이미 있는 컬럼 이름이면 위반 |
| `labels` | | 길이 = 1 + len(sources) (현재 원천 먼저). 없으면 카탈로그 시트 이름("1월.xlsx / Sheet1")을 쓴다 |

- **컬럼 = 합집합** (사용자 선택): 현재 원천 컬럼 순서 뒤에 새로 나온 컬럼을 원천 순서대로 붙인다. 없는 값은 빈칸(None).
- 컬럼 이름은 앞뒤 공백만 제거해 비교한다(대소문자·띄어쓰기 차이는 같은 컬럼으로 보지 않음 → 필요하면 LLM이 select로 정리).
- `union`은 ops의 **첫 연산**이어야 한다(앞 연산 결과에 다른 원천 원본을 붙이면 컬럼 의미가 섞인다). 위반 시 재요청.
- 결과 컬럼 추적(검증용) = `[label_column?] + 합집합`.

### 3.4 `join` op

```json
{"op": "join", "source": "raw:3", "on": ["고객번호"], "how": "left", "columns": ["등급"]}
{"op": "join", "source": "raw:3", "left_on": ["코드"], "right_on": ["고객번호"], "how": "inner"}
```

| 필드 | 필수 | 규칙 |
|------|:---:|------|
| `source` | ✅ | 오른쪽 원천 1개, 범위 안 |
| `on` 또는 `left_on`+`right_on` | ✅ | 둘 중 하나만. 길이 같음, 1~3개. 왼쪽 키는 현재 컬럼에, 오른쪽 키는 그 원천 컬럼에 있어야 함 |
| `how` | | `left`(기본) \| `inner` |
| `columns` | | 오른쪽에서 가져올 컬럼(키 제외). 없으면 키를 뺀 전부 |

- **결과 컬럼** = 왼쪽 컬럼 전부 + 오른쪽 가져올 컬럼. 이름이 왼쪽과 겹치면 오른쪽 컬럼에 `_2`, 그래도 겹치면 `_3`... 을 붙인다. 오른쪽 키 컬럼은 넣지 않는다(왼쪽 키와 값이 같음).
- 연속 join 가능(ops 상한 10개 안에서). `join` 위치 제한 없음(앞에서 filter·groupby한 결과에 붙여도 됨).

### 3.5 키 정규화 (`join_key_policy.normalize_key`)

| 입력 | 정규화 결과 | 비고 |
|------|------|------|
| `None`, `""`, 공백만, NaN | 매칭 안 함(키 없음) | 빈 키끼리 연결하지 않는다 |
| `" A01 "` | `"A01"` | 앞뒤 공백 제거 |
| `1`, `1.0`, `"1"`, `"001"`, `"1.0"` | `"1"` | 정수 값인 숫자·숫자 문자열은 앞자리 0 제거 후 정수 문자열 |
| `1.5`, `"1.50"` | `"1.5"` | 소수는 불필요한 0 제거 |
| `"1,000"` | `"1,000"` | **쉼표 숫자는 문자 그대로** (코드값 오판 방지) |
| `datetime(2026,1,5)`, `"2026-01-05"`, `"2026.1.5"` | `"2026-01-05"` | 날짜는 `parse_date_text` 재사용 |
| 그 밖의 문자열 | 공백 제거한 원문 | 대소문자 구분 |

- 복합 키는 정규화 값 튜플로 비교한다. 튜플 안에 빈 키가 하나라도 있으면 매칭하지 않는다.
- **알려진 한계**: `"001"`과 `"01"`은 같은 키가 된다. 숫자 코드에서 앞자리 0이 의미를 가지는 데이터는 Out of Scope로 두고, §5 답변 안내에 적는다.

### 3.6 join 결과 상한 (사용자 선택: 실행 거부 + 사유)

```
예상 행 수 = Σ(왼쪽 각 행) max(오른쪽 같은 키 개수, how=="left" ? 1 : 0)
상한 = max(왼쪽 행 수 × EXCEL_JOIN_MAX_ROW_RATIO, 왼쪽 행 수 + 1)
```

- 실제 merge **전에** 키 개수로 계산한다(메모리 폭증 전에 거부).
- 초과 시 `ValueError("join 결과가 {예상}행으로 상한 {상한}행을 넘습니다 — 원천 {source}의 키 {키}가 중복됩니다(최다 '{값}' {n}건). 키를 더 지정하거나 연결 없이 시트를 나누세요")`.
- dry-run에서 이 오류는 기존 규칙대로 재요청 사유가 된다. 재요청 뒤에도 실패하면 `ExcelGenerateError` → 기존 안내 노옵.
- `EXCEL_JOIN_MAX_ROW_RATIO` 기본 2 (설정 `excel_join_max_row_ratio`, 정수 1~100).

### 3.7 실행 결과 메모 (`notes`)

| 상황 | 메모 |
|------|------|
| left join에서 연결 안 된 왼쪽 행 > 0 | `시트 '{시트}': {원천} 연결 — 왼쪽 {N}행 중 {k}행은 짝이 없어 가져온 컬럼이 비어 있습니다` |
| inner join으로 빠진 행 > 0 | `시트 '{시트}': {원천} 연결 — 짝이 없는 {k}행이 빠졌습니다` |
| 연결된 행 0건 | `⚠️ 시트 '{시트}': '{원천}' 연결 — 키 {키}로 연결된 행이 없습니다. 키 형식을 확인하세요` (재요청 사유는 아님, ⚠️ 는 답변 렌더링이 붙임) |
| 분석 단계에서 제외된 파일 | `⚠️ 「{파일}」은 읽지 못해 제외했습니다: {사유}` |

`ExcelGenerateResult.notes: tuple[str, ...] = ()` 를 추가하고 `_render_result`(workflow_compiler)가 경고 줄로 붙인다.

---

## 4. API Specification

새 엔드포인트 없음. 기존 계약의 변경점만 적는다.

### 4.1 Endpoint / Message List

| Method | Path | 변경 |
|--------|------|------|
| POST | `/api/v1/agent/attachments` | 없음 (파일 1개씩 업로드, 프론트가 N번 호출) |
| WS | `/ws/agent/{run_id}` subscribe | `attachments`의 엑셀 항목이 여러 개일 수 있다. 상한 초과 시 오류 |

### 4.2 WS 오류

| 상황 | code | message |
|------|------|---------|
| 엑셀 첨부 > 상한 | `ATTACHMENT_LIMIT_EXCEEDED` (이미지와 같은 코드 재사용) | `엑셀은 최대 {n}개까지 첨부할 수 있습니다` |

- 검사 위치: `RunAgentUseCase.precheck_attachments` (이미지 개수 검사 옆). 지금 `ws_router`는 이미지가 있는 턴에만 사전 검사를 부른다(`_has_image_attachment`, `ws_router.py:139`). 호출 조건을 "이미지 또는 엑셀 2개 이상"으로 넓히고, 엑셀 1개 이하·이미지 없음 턴은 지금처럼 호출하지 않는다(기존 경로 바이트 동일). 이미지 검사(비전 지원 여부 등)는 이미지가 있을 때만 수행한다.
- 프론트 `idt_front/src/types/agentAttachment.ts`의 오류 메시지 표는 code가 같으므로 이미지·엑셀 공용 문구로 바꾼다(§5.4).

---

## 5. UI/UX Design

### 5.1 Screen Layout

```
┌──────────────────────────────────────────────────────────┐
│ [📄 1월.xlsx ×] [📄 2월.xlsx ×] [📄 3월.xlsx ×] [🖼 a.png ×] │  ← 첨부 칩(엑셀 먼저, 올린 순서)
│ ⚠️ 엑셀은 최대 5개까지 첨부할 수 있습니다. (6.xlsx 제외)       │  ← attachmentNotice
│ ┌──────────────────────────────────────────────────────┐ │
│ │ 메시지 입력                                           │ │
│ └──────────────────────────────────────────────────────┘ │
│ [문서 검색] [📎 엑셀] [🖼 이미지] [effort]          [전송] │
└──────────────────────────────────────────────────────────┘
```

### 5.2 User Flow

엑셀 버튼(다중 선택) 또는 드롭/붙여넣기 → 사전 검증(형식·크기·남은 개수) → 통과분 순차 업로드 → 칩 추가 → (실패 파일은 안내, 나머지 유지) → 전송.

### 5.3 Component List

| Component | Location | 변경 |
|-----------|----------|------|
| `ChatInput` | `src/components/chat/ChatInput.tsx` | 엑셀 input에 `multiple`, 버튼 title에 최대 개수 |
| `ChatPage` | `src/pages/ChatPage/index.tsx` | `uploadExcel` → `uploadExcels(files)`: 누적·개수 검증·순차 업로드, `handleAttachFiles`가 엑셀 **전부** 전달 |
| `excelAttachmentValidators` (신규) | `src/utils/excelAttachmentValidators.ts` | `validateExcelFiles(files, currentCount)` → `{accepted, rejected}` (이미지 검증기와 같은 형태) |
| `EXCEL_ATTACHMENT_LIMITS` | `src/types/agentAttachment.ts` | `{ maxCount: 5, maxBytes: 10 MiB, extensions: ['.xlsx','.xls'] } as const` (상수 export 규칙: types 파일) |
| `AttachmentChip` | 기존 | 변경 없음(엑셀 칩 이미 있음) |

### 5.4 Page UI Checklist

- [ ] 엑셀 버튼으로 여러 파일을 한 번에 고르면 칩이 파일 수만큼 생긴다
- [ ] 이미 3개 있을 때 3개를 더 고르면 2개만 올라가고 "최대 5개" 안내가 뜬다
- [ ] 칩 ×로 하나를 지우면 나머지는 그대로이고, 다시 1개를 추가할 수 있다
- [ ] 엑셀과 이미지를 같이 드롭하면 둘 다 들어간다
- [ ] 한 파일 업로드가 실패해도(크기 초과 등) 다른 파일 칩은 남고 실패 사유가 안내된다
- [ ] 업로드 중에는 엑셀·이미지 버튼이 비활성이다(기존 동작)
- [ ] 전송 후 칩이 모두 비워진다(기존 동작)
- [ ] 오류 문구: `ATTACHMENT_LIMIT_EXCEEDED`는 "첨부 개수 상한을 넘었습니다. 엑셀은 최대 5개, 이미지는 최대 5장입니다."로 공용화

---

## 6. Error Handling

### 6.1 Error Cases

| # | 상황 | 처리 | 사용자에게 |
|---|------|------|-----------|
| 1 | 프론트 6개째 선택 | 업로드 전 거부 | 안내 문구 |
| 2 | WS에 엑셀 > 상한(프론트 우회) | `precheck_attachments`에서 거부 | `ATTACHMENT_LIMIT_EXCEEDED` |
| 3 | 파일 1개 파싱 실패 | 그 파일만 제외, `metadata.skipped`에 기록, warning 로그(스택 포함) | 답변 경고 줄 |
| 4 | 전부 파싱 실패 | 기존 동작(분석 실패 문구, 원천 없음) | 기존 문구 |
| 5 | union/join 정적 검증 위반 | 기존 재요청 1회 | (재요청 성공 시 없음) |
| 6 | join 상한 초과(dry-run) | 재요청 사유 → 재실패 시 `ExcelGenerateError` | 기존 생성 실패 안내 + 사유 |
| 7 | join 연결 0건 | 파일은 만든다 + 경고 | §3.7 경고 |
| 8 | 분석 입력 예산 초과 | 시트 요약 모드로 분석(§6.2) | 없음 |

### 6.2 분석 프롬프트 입력 예산

- 현재 `_build_analysis_prompt`는 `excel_data` 전체를 문자열로 넣는다(파일 1개 기준 동작, 바꾸지 않음).
- **병합 원천(파일 2개 이상)일 때만**: `str(excel_data)` 길이가 `excel_analysis_input_max_chars`(기본 60,000)를 넘으면 시트마다 `컬럼·타입·행 수·앞 20행`만 담은 요약 dict로 바꿔 넣는다. 요약은 domain 순수 함수 `summarize_for_prompt(excel_dict, head_rows)`.
- 할루시네이션 평가(`_evaluate_node`)의 `documents`도 같은 입력을 쓴다(분석에 쓴 것과 평가 기준을 맞춤).
- 원천(`analysis_source`)에는 요약이 아니라 전체 병합 dict가 들어간다 — 생성기는 전체 값으로 계산한다.

---

## 7. Security Considerations

- [ ] 엑셀마다 `resolver.resolve`의 소유자 검사(업로더 = 뷰어)를 그대로 거친다 — `resolve_many`가 이미 항목별 호출
- [ ] `file_path`는 LLM·화면·답변에 넣지 않는다. 카탈로그·경고에는 `file_name`만
- [ ] 파일명은 업로드 시 경로 컴포넌트가 제거된 값(`store.py:61`)만 쓴다
- [ ] 문자열 평가(`DataFrame.query/eval`) 금지 유지 — join은 키 dict 매칭으로 구현
- [ ] join 상한으로 메모리 폭증형 입력을 실행 전에 막는다

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| L0 Unit (domain) | `merge_excel_data`, `summarize_for_prompt`, `normalize_key`, `validate_ops`(union/join), `ExcelAttachmentPolicy` | pytest | Do |
| L0 Unit (infra) | `run_ops` union/join·상한·notes, generator 카탈로그·dry-run·notes | pytest + pandas 기준값 | Do |
| L0 Unit (app) | analysis_node 다중 엑셀, workflow 다중 파싱·부분 실패, precheck 개수 | pytest | Do |
| L0 Front | `validateExcelFiles`, ChatPage 다중 업로드·누적·삭제, ChatInput `multiple` | Vitest + RTL + MSW | Do |
| L1 API | WS subscribe 엑셀 6개 → `ATTACHMENT_LIMIT_EXCEEDED` | TestClient | Check |
| L3 E2E | 파일 5개 시나리오 3종 | 실서버 + 브라우저 | Check (크레딧 확인 후) |

### 8.2 핵심 단위 테스트 케이스

| # | 케이스 | 기대 |
|---|--------|------|
| U1 | union 3원천, 컬럼 동일 | 행 수 = 합, 순서 = 원천 순서 |
| U2 | union 컬럼 일부 다름 | 컬럼 = 합집합(첫 원천 순서 우선), 없는 값 None |
| U3 | union `label_column`+`labels` | 첫 컬럼에 라벨, labels 길이 불일치 → 검증 위반 |
| U4 | union이 첫 연산이 아님 | 검증 위반 |
| U5 | join left, 1:1 | pandas `merge(how="left")` 와 값 동일 |
| U6 | join 키 `"001"` vs `1`, `" A1"` vs `"A1"`, 날짜 문자열 vs datetime | 연결됨 |
| U7 | join 빈 키 | 연결 안 됨, left면 왼쪽 행 유지 |
| U8 | join 오른쪽 키 중복으로 예상 행 > 상한 | ValueError, 메시지에 최다 키·건수 |
| U9 | join 컬럼 이름 충돌 | 오른쪽 `_2` 접미사, 검증기 결과 컬럼과 실행 결과 컬럼 일치 |
| U10 | join → groupby → pivot 체인 | 결과 합계 = pandas 기준값 |
| U11 | 단일 첨부 | 병합 안 함, 원천 dict 바이트 동일(기존 픽스처 비교) |
| U12 | 파일 2개 중 1개 파싱 실패 | 원천 1건(시트 = 성공 파일), skipped 기록, notes 경고 |
| U13 | 같은 파일명 2개 | 시트 키 `"a.xlsx / S1"`, `"a (2).xlsx / S1"` |
| U14 | 병합 입력 > 예산 | 프롬프트에 요약 dict, 원천은 전체 |
| U15 | 기존 ops만 쓰는 계획 | `apply_ops` 결과 변경 없음(기존 테스트 전부 통과) |

### 8.3 L1: API Test Scenarios

| # | Endpoint | Input | Expected |
|---|----------|-------|----------|
| 1 | WS subscribe | 엑셀 5개 | 실행 시작 |
| 2 | WS subscribe | 엑셀 6개 | `ATTACHMENT_LIMIT_EXCEEDED` |
| 3 | WS subscribe | 남의 file_id 포함 | `ATTACHMENT_ACCESS_DENIED` (기존) |

### 8.4 L3: E2E Scenarios (SC-1~SC-6)

| # | Scenario | Steps | Success Criteria |
|---|----------|-------|-----------------|
| E1 | 월별 5개 합치기 | 같은 컬럼 파일 5개 첨부 → "다섯 파일 합쳐서 <구분>별 월 추이 피벗" | union+pivot 시트, union 행 = 합, llm 시트 0 |
| E2 | 두 파일 연결 | 기준 파일+거래 파일 → "거래에 기준 파일의 <등급>을 붙여 등급별 합계" | join+groupby, 합계 = pandas |
| E3 | 키 중복 | 오른쪽 키 중복 파일 → 연결 요청 | 거부 사유가 답변에 나옴 |
| E4 | 회귀 | 기존 단일 첨부 spec-ops·피벗 시나리오 | 결과 동일 |

### 8.5 Seed Data

`tests/fixtures/excel_multi/` 에 작은 xlsx 생성 스크립트(openpyxl) — 월별 5개(컬럼 1개씩 다른 파일 1개 포함), 기준 파일(키 `"001"` 형식), 거래 파일(키 숫자), 키 중복 파일. 업무 용어 없는 일반 컬럼명(`<구분>`,`<코드>`,`<금액>`)을 쓴다.

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `merge_excel_data`, `summarize_for_prompt` | Domain | `src/domain/excel/services/excel_merge.py` (신규) |
| `normalize_key`, `JOIN_MAX_ROW_RATIO` 기본값 | Domain | `src/domain/excel_generator/join_key_policy.py` (신규) |
| union/join 검증, `parse_raw_index`(policies.py 에서 이동·재수출) | Domain | `src/domain/excel_generator/multi_source_policy.py` (신규, Do 단계 결정 — spec_policies 비대화 방지. `validate_ops`는 여기로 위임) |
| `ExcelAttachmentPolicy.validate_count` | Domain | `src/domain/agent_attachment/policies.py` |
| resolver `file_name` | Application | `src/application/agent_attachment/resolver.py` |
| 다중 파싱·병합 호출 | Application | `src/application/workflows/excel_analysis_workflow.py` |
| analysis_node 다중 엑셀 | Application | `src/application/agent_builder/workflow_compiler.py` |
| 개수 사전 검사 | Application | `src/application/agent_builder/run_agent_use_case.py` |
| `run_ops`, `_apply_union`, `_apply_join` | Infrastructure | `src/infrastructure/excel_generator/ops_executor.py` |
| 카탈로그·dry-run·notes·프롬프트 규칙 | Infrastructure | `src/infrastructure/excel_generator/generator.py` |
| 설정 | Config | `src/config.py`, `src/api/main.py`(주입) |

domain → infrastructure 참조 없음. `normalize_key`는 날짜 해석에 domain의 `parse_date_text`만 쓴다.

---

## 10. Coding Convention Reference

### 10.3 Environment Variables

| Variable | 기본값 | 용도 |
|----------|-------|------|
| `AGENT_ATTACHMENT_EXCEL_MAX_COUNT` | 5 | 턴당 엑셀 첨부 상한 (`agent_attachment_excel_max_count`) |
| `EXCEL_JOIN_MAX_ROW_RATIO` | 2 | join 결과 행 상한 배수 |
| `EXCEL_ANALYSIS_INPUT_MAX_CHARS` | 60000 | 병합 원천 분석 프롬프트 예산 |

`.env.example`에 3개 추가. 프론트 상한(5)은 `EXCEL_ATTACHMENT_LIMITS.maxCount`와 백엔드 기본값을 주석으로 서로 가리킨다(이미지 상한과 같은 방식).

### 10.4 This Feature's Conventions

| Item | Convention |
|------|-----------|
| 함수 길이 | 40줄 이하 — `_apply_join`은 키 색인·예상 행 계산·병합·notes를 작은 함수로 나눈다 |
| 로깅 | 파일 단위 실패는 `logger.warning(..., exception=e)`, join 거부는 `logger.error`(dry-run 기존 경로) |
| 내부 LLM 태그 | 분석·계획 호출 태그 변경 없음 |
| 프롬프트 규칙 | `_PLAN_GUIDELINES`에 아래 3줄 추가(업무 용어 없음) |
| Design 참조 주석 | `# Design Ref: excel-multi-source-join §3.x` |

`_PLAN_GUIDELINES` 추가 규칙(초안):

```
   - {"op": "union", "sources": ["raw:<번호>", ...], "label_column": "<출처 컬럼>", "labels": ["<라벨>", ...]}
     — 같은 모양의 다른 원천을 아래로 이어 붙인다. ops의 첫 연산으로만 쓴다. 컬럼은 이름으로 맞추고 없는 값은 빈칸.
   - {"op": "join", "source": "raw:<번호>", "on": ["<키>"], "how": "left | inner", "columns": ["<가져올 컬럼>"]}
     — 다른 원천의 컬럼을 키로 붙인다. 키 이름이 다르면 left_on·right_on. 겹치는 이름은 뒤에 _2가 붙는다.
     오른쪽 원천에 같은 키가 여러 번 나오면 키를 더 지정하라. 그래도 겹치면 연결하지 말고 시트를 나눠라.
9. 여러 원천을 합치거나 연결해야 하면 union·join을 써라. 값을 llm 시트로 옮겨 적지 마라.
```

(join 오른쪽 집계 후 연결은 이번 범위에서 "오른쪽 원천에 ops 적용"이 없으므로, 중복 키는 키 추가 지정 또는 거부로 처리한다. 오른쪽 사전 집계는 §11 후속 후보.)

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/
├── domain/
│   ├── agent_attachment/policies.py          (수정: ExcelAttachmentPolicy)
│   ├── excel/services/excel_merge.py         (신규)
│   └── excel_generator/
│       ├── join_key_policy.py                (신규)
│       ├── multi_source_policy.py            (신규: union/join 검증·parse_raw_index)
│       ├── spec_policies.py                  (수정: validate_ops catalog 인자·위임)
│       ├── policies.py                       (수정: validate_plan → catalog 전달)
│       └── schemas.py                        (수정: ExcelGenerateResult.notes)
├── application/
│   ├── agent_attachment/resolver.py          (수정: excel file_name)
│   ├── agent_builder/run_agent_use_case.py   (수정: 엑셀 개수 precheck)
│   ├── agent_builder/workflow_compiler.py    (수정: 다중 엑셀, notes 렌더)
│   └── workflows/excel_analysis_workflow.py  (수정: file_paths 파싱·병합·예산)
├── infrastructure/excel_generator/
│   ├── ops_executor.py                       (수정: run_ops, union, join)
│   └── generator.py                          (수정: 카탈로그 origin, lookup, notes, 규칙)
├── config.py / api/main.py                   (수정: 설정 3개 주입)
idt_front/src/
├── types/agentAttachment.ts                  (수정: EXCEL_ATTACHMENT_LIMITS, 문구)
├── utils/excelAttachmentValidators.ts        (신규)
├── components/chat/ChatInput.tsx             (수정: multiple)
└── pages/ChatPage/index.tsx                  (수정: uploadExcels)
```

### 11.2 Implementation Order

1. [ ] domain: `join_key_policy`, `excel_merge`, `ExcelAttachmentPolicy` (테스트 먼저)
2. [ ] domain: `validate_ops` union/join + `validate_plan` catalog 전달
3. [ ] infra: `run_ops`(notes 포함) + `apply_ops` 호환 래퍼 + union
4. [ ] infra: join(정규화·상한·접미사·notes)
5. [ ] infra: generator 카탈로그·dry-run lookup·notes·프롬프트 규칙
6. [ ] application: resolver file_name, workflow 다중 파싱·예산, analysis_node, precheck, notes 렌더
7. [ ] config·main 주입, `.env.example`
8. [ ] front: 상수·검증기·ChatInput·ChatPage + 테스트
9. [ ] 회귀: 백엔드 excel·agent_builder 묶음, 프론트 ChatPage 묶음(`--no-file-parallelism`)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 키 정규화·병합·개수 정책 | `module-1` | domain 순수 함수 3종 + 테스트 | 20-25 |
| union | `module-2` | 검증·실행·`run_ops`·notes 뼈대 | 25-30 |
| join | `module-3` | 검증·실행·상한·충돌·notes | 30-40 |
| 생성기·분석 워커 배선 | `module-4` | resolver·workflow·analysis_node·generator·precheck·config | 35-45 |
| 프론트 다중 첨부 | `module-5` | 상수·검증기·ChatInput·ChatPage | 25-30 |
| E2E | `module-6` | 픽스처 xlsx·E1~E4 실측(크레딧 확인 후) | 20-30 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Plan + Design | 전체 | 완료 |
| Session 2 | Do | `--scope module-1,module-2` | 45-55 |
| Session 3 | Do | `--scope module-3` | 30-40 |
| Session 4 | Do | `--scope module-4` | 35-45 |
| Session 5 | Do | `--scope module-5` | 25-30 |
| Session 6 | Check + E2E | `module-6` + analyze | 30-40 |

### 11.4 후속 후보 (이번 범위 밖)

- join 오른쪽 원천에 ops 먼저 적용(오른쪽 집계 후 연결)
- 앞자리 0이 의미 있는 코드 키 옵션(`"key_mode": "text"`)
- 다음 턴 원천 복원 예산을 병합 원천 기준으로 재조정

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-12 | Initial draft — Option C, union 합집합, join 상한 초과 시 거부 | 배상규 |
| 0.2 | 2026-12-12 | module-1·2 Do: 다른 원천 참조 검증을 `multi_source_policy.py`로 분리, `run_ops`/`OpsOutcome` 신설(`apply_ops` 호환 유지) | 배상규 |
| 0.3 | 2026-12-12 | module-3 Do: join 검증·결과 컬럼 계산(`join_result_columns`)을 `multi_source_policy.py`에 두어 검증기·실행기가 같은 함수를 씀. 실행은 pandas merge 대신 정규화 키 dict 매칭, `run_ops(join_max_row_ratio=)` 인자. 메모 문구는 시트 이름 없이 만들고 시트 접두는 생성기(module-4)가 붙임 | 배상규 |
| 0.4 | 2026-12-12 | module-4 Do: 생성기 원천 목록을 `_SheetStore`(list 하위, `labels`·`notes`)로 두어 기존 (컬럼, 행) 모양 유지. 제외 파일 안내 문구는 `excel_merge.skipped_note(s)` 한 곳에서 만들어 분석 답변·엑셀 결과가 공유. 시트 메모의 ⚠️ 는 생성기가 떼고 답변 렌더링(`_render_excel_summary`)이 한 번만 붙임. 분석 노드는 `_run_excel_analysis(excels=)` 인자 추가(1개면 초기 상태 동일). 표 계산(compute) 경로는 notes 를 답변에 싣지 않음(이월) | 배상규 |
| 0.5 | 2026-12-12 | module-5 Do: 엑셀 거절 사유 상수는 `EXCEL_REJECT_REASON`(이미지와 같은 값)으로 따로 두고, `isExcelFile`은 기존 위치(`imageAttachmentValidators.ts`)에 두되 확장자는 `EXCEL_ATTACHMENT_LIMITS.extensions`를 씀. `uploadExcels`는 파일별 try/catch — 한 파일 실패해도 나머지를 올리고 첫 사유만 안내 | 배상규 |
| 0.6 | 2026-12-13 | Check Act: §3.7 연결 0건 메모 문구를 구현 문구로 맞춤(G-4), `precheck_attachments` 개수 검사를 `_validate_attachment_counts`로 분리(G-1) | 배상규 |
