# excel-multi-source-join Planning Document

> **Summary**: 채팅에 엑셀 파일을 최대 5개까지 한 번에 첨부하고, 분석 엑셀을 만들 때 여러 원천 시트를 이어 붙이거나(union) 키 컬럼으로 연결(join)한 뒤 기존 가공(필터·집계·계산 컬럼·피벗·합계)을 이어서 적용한다. 값은 계속 코드가 옮기고 계산한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-11
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 엑셀은 한 턴에 1개만 첨부되고, 새로 올리면 앞 파일이 교체된다. 분석 엑셀의 결과 시트 하나는 원천 시트 하나에서만 만들어져서, 월별 파일 5개를 합친 추이나 고객 파일과 거래 파일을 고객번호로 묶은 집계를 만들 수 없다. 이런 요청은 LLM이 값을 직접 적는 시트(300행 상한)로 빠져 숫자가 틀릴 수 있다. |
| **Solution** | ① 채팅 입력에서 엑셀을 최대 5개까지 첨부한다. ② 분석 워커와 엑셀 생성기가 첨부 전부를 원천 카탈로그에 올린다. ③ 시트 계획의 raw 시트 `ops`에 `union`(같은 모양 시트 이어 붙이기, 출처 컬럼 추가)과 `join`(다른 원천을 키 컬럼으로 연결, left/inner)을 추가한다. |
| **Function/UX Effect** | "1~5월 파일을 합쳐 지점별 월 추이 피벗", "거래 파일에 고객 파일의 등급을 붙여 등급별 합계" 같은 요청이 한 번에 파일로 나온다. 연결 결과에는 기존 ops를 그대로 이어 쓴다. |
| **Core Value** | 여러 파일을 사람이 엑셀에서 VLOOKUP·복사 붙여넣기로 합치던 일을 에이전트가 맡는다. LLM은 연산 명세만 쓰고 숫자는 코드가 계산한다는 원칙을 유지한다. |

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

### 1.1 Purpose

여러 엑셀 파일을 한 번에 받아, 파일·시트를 이어 붙이거나 키로 연결한 분석 엑셀을 만든다. 연결 뒤에는 이미 있는 가공 연산을 그대로 쓴다.

### 1.2 Background

현재 코드 기준 사실(2026-12-11 확인):

| 항목 | 현재 | 위치 |
|------|------|------|
| 채팅 엑셀 첨부 수 | 턴당 1개, 새로 올리면 교체. 엑셀 input에 `multiple` 없음 | `idt_front/src/pages/ChatPage/index.tsx:408`, `components/chat/ChatInput.tsx:211` |
| WS subscribe 첨부 | 목록으로 받음(`attachments: [{type, file_id}]`) | `idt/src/api/routes/ws_router.py:218`, `ws_schemas.py:22` |
| 업로드 API | 파일 1개씩 `POST /api/v1/agent/attachments`, 10 MiB 상한 | `agent_attachment_router.py`, `config.py:250` |
| 분석 워커 | 첨부 중 **첫 번째 엑셀만** 분석·원천 등록 | `workflow_compiler.py:3189` |
| 생성기 카탈로그 | 분석 원천이 있으면 첨부를 다시 파싱하지 않음 → 분석 워커가 1개만 올리면 나머지는 빠짐 | `excel_generator/generator.py:251` |
| 파일 안 시트 | 모든 시트를 읽어 시트마다 카탈로그 항목 1개 | `pandas_excel_parser.py:104`, `generator.py:276` |
| 허용 ops | select, filter, sort, top, groupby, derive, pivot — 전부 원천 1개 안에서만 | `domain/excel_generator/spec_policies.py:16` |
| 결과 시트 원천 | `source: "raw:<번호>"` 1개 또는 `"llm"`(LLM 직접 작성, 300행) | `domain/excel_generator/schemas.py:28`, `policies.py:13` |
| 이전 턴 원천 복원 | 최근 2개 턴, raw 전용 8,000자 | `config.py:205·212` |

그래서 파일 5개를 다섯 턴에 나눠 올려도 3개는 복원되지 않고, 한 턴에 올릴 방법은 없다. 원천끼리 합치는 연산도 없다.

### 1.3 Related Documents

- 생성기 원설계: `idt/docs/archive/2026-08/excel-generator-node/`
- 생성기 ops 설계: `idt/docs/archive/2026-11/excel-generator-spec-ops/`, `docs/archive/2026-12/excel-report-pivot-sources/` (derive·pivot·totals)
- 원천 이어받기: `docs/archive/2026-12/analysis-source-carryover/`
- 표 계산 워커(파일 없는 계산): `docs/archive/2026-12/table-compute-worker/`
- 첨부 원설계: `docs/archive/2026-06/ws-agent-excel-attachment/`, `idt/docs/archive/2026-11/chat-image-attachment/` (이미지 다중 첨부 선례)
- 판단 기준: `docs/USER-SCENARIOS.md` (일반화 우선 — 업무 용어를 프롬프트·코드에 넣지 않음)

---

## 2. Scope

### 2.1 In Scope

- [ ] **S1 다중 엑셀 첨부**: 채팅 입력에서 엑셀을 최대 5개 선택·드롭·추가 첨부, 칩 개별 삭제, 6개째는 안내 후 거부. 백엔드도 턴당 엑셀 수를 같은 상한으로 검증
- [ ] **S2 분석 워커 다중 처리**: 첨부 엑셀 전부를 파싱해 원천(`raw_source`)으로 올림. 분석 문장은 파일별 요약 + 공통 컬럼 안내 수준
- [ ] **S3 생성기 카탈로그**: 모든 첨부의 모든 시트를 카탈로그에 올리고, 항목에 파일명·시트명을 함께 표시
- [ ] **S4 union op**: 여러 원천을 세로로 이어 붙임. 컬럼은 이름 기준으로 맞추고(없으면 빈칸), 출처 컬럼(파일명/시트명)을 추가할 수 있음
- [ ] **S5 join op**: 다른 원천을 키 컬럼(1개 이상)으로 연결, `left`/`inner`. 키 값 정규화(앞뒤 공백, 숫자형 문자열), 같은 이름 컬럼 충돌 시 접미사, 결과 행 상한
- [ ] **S6 검증·프롬프트**: `validate_ops`에 union/join 규칙(참조 원천 존재, 키 존재, 순서), 시트 계획 규칙에 사용법 추가(업무 용어 없이 일반 규칙만), 결과 시트에 사용자가 알 수 있는 경고(연결 안 된 행 수, 잘림)
- [ ] **S7 실측**: 파일 5개 시나리오 E2E(union 추이, join 등급 집계, 혼합)

### 2.2 Out of Scope

- CSV·구글 시트 등 엑셀 외 형식 첨부
- 이전 턴 원천 복원 개수(retention 2) 변경 — 같은 턴에 5개를 올리는 것으로 해결
- 유사 문자열(퍼지) 매칭 join, right/outer join, 3개 이상 원천을 한 op에서 join(연속 join으로 처리)
- 시트 간 수식 참조(VLOOKUP 수식을 파일에 남기는 것) — 값으로 계산해 넣는다
- 위키·KB 업로드 경로의 다중 엑셀(별도 기능)
- 파일 크기 상한(10 MiB) 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 채팅 입력의 엑셀 첨부가 여러 파일 선택·드롭·추가를 받는다. 턴당 엑셀 최대 5개(설정값), 이미지 첨부와 함께 쓸 수 있다 | High | Pending |
| FR-02 | 6개 이상이면 업로드 전에 안내하고 초과분을 받지 않는다. 백엔드도 같은 상한으로 거부한다(WS 첨부 검증) | High | Pending |
| FR-03 | 첨부 칩을 파일별로 보여 주고 개별 삭제한다. 업로드 실패한 파일은 칩에 사유를 표시하고 나머지는 유지한다 | Medium | Pending |
| FR-04 | 분석 워커가 첨부 엑셀 전부를 파싱해 원천으로 올린다. 한 파일 파싱 실패는 그 파일만 제외하고 사유를 분석 문장에 남긴다 | High | Pending |
| FR-05 | 생성기 카탈로그 항목에 파일명과 시트명이 모두 보인다(LLM이 원천을 구분할 수 있게). 분석 원천에 빠진 첨부가 있으면 생성기가 직접 파싱해 보충한다 | High | Pending |
| FR-06 | `union` op: `{"op":"union","sources":["raw:<번호>",...],"origin_column":"<이름>"}` 형태(최종 형태는 Design). 현재 원천 뒤에 이어 붙이고, 컬럼은 이름으로 맞추며 없는 값은 빈칸 | High | Pending |
| FR-07 | `join` op: `{"op":"join","source":"raw:<번호>","on":[...],"how":"left|inner"}` 형태(최종 형태는 Design). 키 이름이 다르면 좌·우 키를 따로 지정할 수 있다 | High | Pending |
| FR-08 | join 키 비교 전 정규화: 앞뒤 공백 제거, `"001"`·`1`·`1.0` 같은 숫자형 비교 규칙을 Design에서 확정 | High | Pending |
| FR-09 | join 결과 행 수가 왼쪽 원천의 N배(설정값)를 넘으면 실행하지 않고 사유를 반환한다(키 중복 폭증 방지) | High | Pending |
| FR-10 | union/join 뒤에 기존 ops(filter·groupby·derive·pivot 등)와 totals·column_types를 그대로 적용할 수 있다. 시트당 ops 상한 10개 유지 | High | Pending |
| FR-11 | 시트 계획 규칙(`_PLAN_GUIDELINES`)에 union/join 사용법과 "여러 원천을 합칠 때 llm 시트로 값을 옮겨 적지 마라"를 추가한다. 업무 용어 금지 | High | Pending |
| FR-12 | 결과 안내에 연결되지 않은 행 수(left join), 잘린 행, 제외된 파일을 사용자에게 알린다 | Medium | Pending |
| FR-13 | 단일 첨부·첨부 없음·도구 표 원천만 있는 기존 흐름은 결과가 바뀌지 않는다 | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | 10 MiB × 5개 첨부의 파싱+생성이 단일 첨부 대비 선형 수준(파일별 파싱은 스레드 오프로드) | 로컬 실측 로그 시간 |
| Memory | join 결과 상한(FR-09)과 시트 최대 행(1,048,575)으로 메모리 폭증 차단 | 단위 테스트(폭증 입력) |
| Accuracy | union/join 결과가 같은 입력의 pandas `concat`/`merge` 결과와 일치 | 단위 테스트 기준값 비교 |
| Security | 첨부 file_id는 업로더 본인 것만 사용(기존 규칙 유지), 파일 경로를 LLM·화면에 노출하지 않음 | 기존 테스트 + 신규 소유자 테스트 |
| Token | 카탈로그는 원천마다 컬럼·행 수·샘플 5행만 노출. 원천 수가 늘어도 프롬프트 증가는 원천 수에 비례 | 카탈로그 길이 로그 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 채팅에서 엑셀 5개를 한 번에 첨부해 전송된다. 6번째는 거부 안내가 뜬다
- [ ] SC-2: 같은 컬럼의 월별 파일 5개 → "합쳐서 지점별 월 추이" 요청에 union+pivot 시트가 생성되고, union 행 수 = 다섯 원천 행 수의 합
- [ ] SC-3: 고객 파일 + 거래 파일 → "거래에 고객 등급 붙여 등급별 합계" 요청에 join+groupby 시트가 생성되고, 합계가 pandas 기준값과 일치
- [ ] SC-4: SC-2·SC-3 요청에서 `"source": "llm"` 시트가 만들어지지 않는다(생성 로그의 used_raw_source 확인)
- [ ] SC-5: 키 중복으로 결과가 상한을 넘는 입력에서 join이 실행되지 않고 사유가 답변에 나온다
- [ ] SC-6: 단일 첨부 기존 E2E(엑셀 spec-ops·피벗 시나리오)의 결과가 바뀌지 않는다
- [ ] SC-7: 백엔드 pytest·프론트 vitest 신규 테스트 통과, master 상시 실패 목록 외 회귀 0

### 4.2 Quality Criteria

- [ ] 도메인 정책(union/join 검증)은 외부 의존 없이 순수 함수, 함수 40줄·중첩 2단계 규칙 준수
- [ ] 프론트 tsc·eslint 오류 증가 0 (master 대비)
- [ ] Design 단계에서 Match Rate 90% 이상

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| join 키 중복으로 행 폭증(다대다) | High | Medium | FR-09 결과 행 상한, 실행 전 예상 행 수 계산, 초과 시 사유 반환 |
| 키 형식 불일치로 연결 0건(`"001"` vs `1`, 공백, 날짜 형식) | High | High | FR-08 정규화, 결과 안내에 "연결 안 된 행 N건" 표시, Design에서 정규화 규칙 표로 확정 |
| LLM이 원천 번호를 잘못 고름(파일 5개 × 시트 여러 개) | Medium | Medium | 카탈로그에 파일명·시트명·컬럼 표시, 검증 실패 시 기존 재요청(retry) 경로 사용 |
| 같은 이름 컬럼 충돌로 값이 덮어써짐 | Medium | Medium | join 시 오른쪽 컬럼에 접미사(규칙은 Design), select로 정리하도록 규칙 안내 |
| 5개 동시 파싱 지연·메모리 | Medium | Low | 파일별 파싱 오프로드, 파일 크기 상한 유지, 실측 |
| 분석 워커가 파일 5개 요약을 길게 써 토큰 증가 | Medium | Medium | 분석 문장은 파일별 짧은 요약으로 제한, 원천 값은 카탈로그로만 전달 |
| 다음 턴 원천 복원 예산(raw 8,000자)에 5개가 다 못 들어감 | Low | High | 복원은 미리보기로 바뀌는 기존 동작 수용(Out of Scope), 같은 턴 생성에는 영향 없음 |
| 기존 "첫 엑셀만" 가정 코드가 다른 곳에도 있음 | Medium | Medium | §6.2 소비자 전수 확인, Design에서 grep 목록 고정 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `ChatPage/index.tsx` 엑셀 대기 첨부 | Frontend state | 턴당 1개 교체 → 최대 5개 누적 |
| `ChatInput.tsx` 엑셀 input·드롭 처리 | Frontend UI | `multiple`, 파일별 칩·실패 표시 |
| 프론트 첨부 상수 | Frontend const | 엑셀 최대 개수 상수(`src/types` 또는 constants 규칙 준수) |
| WS subscribe 첨부 검증 | API (WS) | 엑셀 개수 상한 검증 추가 (스키마 형태 불변) |
| `AttachmentPolicy` | Domain policy | 엑셀 개수 검증(이미지 `validate_count` 선례) |
| `config.py` | Config | 엑셀 첨부 최대 개수, join 결과 배수 상한 |
| `workflow_compiler._create_analysis_node` | Application | 첫 엑셀만 → 전체 엑셀 |
| `ExcelGenerator._build_catalog` | Infrastructure | 빠진 첨부 보충, 카탈로그 표시에 파일명 |
| `spec_policies.ALLOWED_OPS`·`validate_ops` | Domain policy | union/join 검증 |
| `ops_executor.apply_ops` | Infrastructure | 다른 원천 접근 필요 → 시그니처에 원천 저장소 전달 |
| `_PLAN_GUIDELINES` | Prompt | union/join 규칙 추가 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| 엑셀 대기 첨부 | READ | `ChatPage/index.tsx:120` 전송 시 attachments 조립 | Needs verification (목록 그대로 전송) |
| 엑셀 대기 첨부 | UPDATE | `ChatPage/index.tsx:408·441` 업로드·드롭 | Breaking (교체 → 누적) |
| 이미지 첨부 테스트 | READ | `ChatPage/imageAttachment.test.tsx` (엑셀 1 + 이미지 N 가정) | Needs verification |
| `attachments` 상태 | READ | `run_agent_use_case._has_excel_attachment`(`:268`), `_snapshot_items`(`:1882`) | None (any 판정) |
| `attachments` 상태 | READ | `supervisor_nodes._render_attachment_block`(`:31`) | None (이미 목록 표기) |
| `attachments` 상태 | READ | `supervisor_hooks._ROUTABLE_TYPES`(`:59`) 분석 워커 강제 라우팅 | None (1회 강제 유지) |
| 분석 워커 | READ | `workflow_compiler.py:3189` `next(...)` 첫 엑셀 | Breaking (의도된 변경) |
| `analysis_source` | READ | `generator._build_catalog`, `run_agent_use_case` 스냅샷 병합(`:1846`) | Needs verification (원천 여러 개) |
| `analysis_source` | READ | `supervisor_nodes.py:354` 원천 시트 요약 | Needs verification |
| `apply_ops` | CALL | `generator._sheet_rows`, `generator.compute`(표 계산 워커) | Needs verification (시그니처 변경) |
| `validate_ops` | CALL | 생성기 계획 검증·재요청 경로 | None (기존 op 규칙 불변) |
| 스냅샷 raw 직렬화 | READ | `analysis_snapshot_policy.render_raw_source` | Needs verification (원천 5개 예산) |

### 6.3 Verification

- [ ] 위 소비자 전부를 Design에서 다시 grep해 목록 고정
- [ ] 첨부 소유자 검증(본인 file_id만) 경로가 다중 첨부에서도 파일마다 적용되는지 확인
- [ ] 표 계산 워커(`compute`)가 join/union을 써도 상한(50행·10열) 규칙이 그대로인지 확인

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps | ☐ |
| **Enterprise** | Strict layer separation, DI | Complex architectures | ☑ (Thin DDD) |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 합치기 표현 위치 | (a) raw 시트 `ops` 안의 op / (b) 새 `source` 형식(`"join:..."`) / (c) 분석 워커에서 미리 합침 | (a) 잠정 | 기존 ops 체인 뒤에 바로 filter·pivot을 이어 쓸 수 있고, 검증·재요청 경로를 재사용. Design에서 3안 비교 후 확정 |
| 계산 주체 | LLM 값 작성 / 코드(pandas) | 코드 | "LLM은 명세만, 숫자는 코드" 원칙 유지 |
| 키 정규화 | 원값 비교 / 정규화 후 비교 | 정규화 후 비교 | 엑셀에서 숫자·문자 혼재가 흔함 |
| 다중 첨부 상한 | 하드코딩 / 설정값 | 설정값(기본 5) | config 하드코딩 금지 규칙 |
| 프론트 첨부 상태 | 기존 대기 첨부 배열 확장 / 별도 스토어 | 기존 배열 확장 | 이미지 다중 첨부와 같은 구조 |
| Testing | pytest / Vitest+RTL+MSW | 둘 다 | TDD 공통 원칙 |

### 7.3 Clean Architecture Approach

```
Selected Level: Thin DDD (idt) + React SPA (idt_front)

idt/
  domain/excel_generator/spec_policies.py   ← union/join 검증 (순수)
  domain/agent_attachment/policies.py       ← 엑셀 개수 검증 (순수)
  application/agent_builder/workflow_compiler.py ← 분석 노드 다중 엑셀
  infrastructure/excel_generator/ops_executor.py ← union/join 실행 (pandas)
  infrastructure/excel_generator/generator.py    ← 카탈로그·프롬프트
  api/routes/ws_router.py / ws_schemas.py        ← 첨부 개수 검증 연결
idt_front/
  pages/ChatPage/index.tsx, components/chat/ChatInput.tsx, types|constants
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종 (루트·idt·idt_front) 코딩 규칙
- [x] `idt/docs/rules/` 세부 규칙 (testing, logging, tool-and-mcp)
- [x] ESLint (`idt_front`) — prettier 일괄 적용 금지(기존 결정)
- [x] TypeScript 설정

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 프론트 상수 위치 | exists | 런타임 상수는 컴포넌트 파일에서 export 금지, `as const`는 `src/types/*.ts` | High |
| 내부 LLM 호출 태그 | exists | 시트 계획 호출은 기존 INTERNAL_LLM_TAG 유지 | High |
| 프롬프트 일반화 | exists | 업무 용어(지점·고객 등) 금지, `<컬럼A>` 형식 일반 규칙만 | High |
| 에러 처리 | exists | 파일별 실패는 warning + 스택, 그래프 비중단 | Medium |

### 8.3 Environment Variables Needed

| Variable | Purpose | Scope | To Be Created |
|----------|---------|-------|:-------------:|
| `AGENT_ATTACHMENT_MAX_EXCEL_COUNT` (가칭) | 턴당 엑셀 첨부 상한(기본 5) | Server | ☐ |
| `EXCEL_JOIN_MAX_ROW_RATIO` (가칭) | join 결과 행 수 / 왼쪽 행 수 상한 | Server | ☐ |

마이그레이션: 없음 (DB 스키마 변경 0).

---

## 9. Next Steps

1. [ ] `/pdca design excel-multi-source-join` — 합치기 표현 3안(ops / source 형식 / 워커 선합침) 비교, union/join JSON 형태·키 정규화 표·컬럼 충돌 규칙·상한 확정
2. [ ] Design에서 정할 미결 사항
   - union 컬럼이 서로 다를 때: 합집합(빈칸 채움) vs 교집합
   - join 결과 상한 기본 배수(예: 왼쪽의 2배)와 초과 시 동작(거부 vs 잘라서 경고)
   - 분석 워커 다중 파일 분석 문장 형식과 길이 상한
   - 프론트 엑셀 칩 순서·6번째 파일 안내 문구
3. [ ] 모듈 분할(잠정): ① 다중 첨부(프론트+WS+정책) ② 분석 워커·카탈로그 ③ union ④ join ⑤ 프롬프트·E2E
4. [ ] E2E 실측은 OpenAI 크레딧 상태 확인 후 진행

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | Initial draft | 배상규 |
