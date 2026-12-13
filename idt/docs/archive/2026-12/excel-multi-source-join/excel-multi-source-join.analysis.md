# excel-multi-source-join Analysis Report

> **Feature**: excel-multi-source-join (엑셀 최대 5개 첨부 + union·join)
> **Date**: 2026-12-13
> **Design**: `idt/docs/02-design/features/excel-multi-source-join.design.md` (v0.5)
> **Plan**: `idt/docs/01-plan/features/excel-multi-source-join.plan.md`
> **Worktree**: `wt/excel-multi-source-join` (브랜치 `feat/excel-multi-source-join`, 미커밋)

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

## Strategic Alignment Check

### 핵심 문제(WHY) 해결 여부

- 여러 파일을 합치고 연결하는 계산은 코드(`run_ops`의 union·join)가 맡고, 계획 프롬프트 규칙 9가 "원천 데이터를 llm 시트로 옮겨 적지 마라"를 지시한다. 값 오류 경로(LLM 직접 작성)를 막는 구조는 갖췄다.
- 실제 LLM이 union·join을 고르는지(SC-4)는 실측 전이다. OpenAI 유틸리티 모델 크레딧 소진으로 E1~E4를 돌리지 못했다.

### Success Criteria Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 엑셀 5개 첨부·6번째 거부 | ⚠️ | 프론트 `excelAttachment.test.tsx`(5개 상한·누적), 백엔드 L1 실측(6개 → `ATTACHMENT_LIMIT_EXCEEDED`). 화면 확인은 안 함 |
| SC-2 | 월별 5개 union 행 수 = 합 | ⚠️ | 단위: `test_generator_multi_source.py::test_union_sheet`, `test_ops_executor_union.py`. 실측 E1 미실행 |
| SC-3 | join+groupby 합계 = pandas | ⚠️ | 단위: `test_union_then_join_then_groupby`, `test_ops_executor_join.py`. 실측 E2 미실행 |
| SC-4 | llm 시트 0 | ⚠️ | 규칙 9·union/join 사용법이 프롬프트에 있음(`test_prompt_has_union_join_rules`). 실측 미실행 |
| SC-5 | 상한 초과 시 실행 거부 + 사유 | ⚠️ | 단위: `test_join_ratio_from_constructor`(재요청 사유에 "상한", 재실패 시 `ExcelGenerateError`). 답변은 `엑셀 생성 실패: …상한…`. 실측 E3 미실행 |
| SC-6 | 단일 첨부 결과 불변 | ⚠️ | 단위: `merge_excel_data` 1개면 같은 객체 반환, 기존 생성기 테스트 128건·회귀 5,793건 통과, 단일 첨부 카탈로그 표기 `[첨부]` 유지 테스트. 실측 E4는 크레딧 오류로 중단 |
| SC-7 | 신규 테스트 통과, 상시 실패 외 회귀 0 | ✅ | 백엔드 5,793 passed, 실패 11건은 상시 목록(stream 9·ws_router_auth_context 2, 변경 전에도 실패 확인). 프론트 2,625 passed, 실패 10건은 상시 목록과 동일 |

**1/7 Met, 6/7 Partial(코드·단위 테스트 완료, 실측 대기), 0 Not Met.**

### Decision Record Verification

| 결정 | 출처 | 구현 |
|------|------|------|
| C안: 원천 1건(시트 키 "파일 / 시트")으로 병합, reducer·carryover 무수정 | Design §2, §3.2 | ✅ `excel_merge.merge_excel_data`, 분석 워크플로 `_parse_files` |
| union 컬럼은 합집합 + 빈칸 | 사용자 결정 | ✅ `union_columns`, `_apply_union` |
| join 상한 초과는 잘라내지 않고 실행 거부 + 사유 | 사용자 결정 | ✅ `_check_join_limit`(행 생성 전), 메시지에 최다 중복 키 표시 |
| 파일 1개면 병합하지 않음(FR-13) | Design §3.2 | ✅ 같은 객체 반환, 분석 노드 초기 상태 동일, 카탈로그 출처 `[첨부]` 유지 |
| 프롬프트 예산 60,000자 초과 시 병합 원천만 요약 | Design §6.2 | ✅ `select_prompt_view`, 분석·평가 노드 공통 |

---

## 1. Analysis Overview

### 1.1 Analysis Purpose

module-1~6 구현이 Design v0.5와 일치하는지 확인하고, 실측 전 남은 위험을 정리한다.

### 1.2 Analysis Scope

- 백엔드: domain(join_key_policy, multi_source_policy, excel_merge, agent_attachment), infrastructure(ops_executor, generator), application(분석 워크플로, workflow_compiler, run_agent_use_case, resolver), api(ws_router, main, config)
- 프론트: `types/agentAttachment.ts`, `utils/excelAttachmentValidators.ts`, `ChatInput.tsx`, `ChatPage/index.tsx`
- 정적 대조 + 테스트 실행 결과 + 인프로세스 실측(L1)

---

## 2. Gap Analysis (Design vs Implementation)

### 2.1 API / 메시지 계약

| 항목 | Design | 구현 | 상태 |
|------|--------|------|:----:|
| WS subscribe 엑셀 > 상한 | `ATTACHMENT_LIMIT_EXCEEDED` 재사용 | `ws_router` 가 `TooManyExcelsError`도 같은 코드로 매핑, 사전 검사 조건 = 이미지 있음 또는 엑셀 ≥2 | ✅ |
| resolver 엑셀 출력 | `file_name` 추가 | `resolver.resolve` | ✅ |
| 업로드 API | 변경 없음(파일 1개씩, 프론트가 N번) | 변경 없음 | ✅ |

### 2.2 Data Model

| 항목 | 구현 | 상태 |
|------|------|:----:|
| 병합 원천 dict(`files`, `skipped`) | `excel_merge.py` | ✅ |
| `ExcelGenerateResult.notes` | `domain/excel_generator/schemas.py` | ✅ |
| 설정 3개(`agent_attachment_excel_max_count=5`, `excel_join_max_row_ratio=2`, `excel_analysis_input_max_chars=60000`) | `config.py`, `main.py` 4곳 주입, `.env.example` | ✅ (`test_config_excel_multi_source.py`) |
| DB 스키마 | 변경 없음 | ✅ |

### 2.3 Component Structure

Design §11 파일 트리의 신규 3개(domain)·수정 파일·프론트 4개·픽스처 스크립트가 모두 있다. 구조 일치 100%.

### 2.4 Functional Depth

| 기능 | 상태 | 비고 |
|------|:----:|------|
| union: ops 맨 앞만, sources 1~9, 자기 참조·중복 금지, label_column·labels | ✅ | `validate_union` |
| join: on / left_on·right_on, 키 ≤3, how left·inner, columns 검증, `_2` 접미사 | ✅ | `validate_join`, `join_result_columns` 공유 |
| 키 정규화("001"=1="1.0", 날짜 ISO, 빈 키 불일치) | ✅ | `normalize_key` |
| 상한 max(left×ratio, left+1), 행 생성 전 계산 | ✅ | `_check_join_limit` |
| 짝 없음·inner 제외·연결 0건 메모 | ✅ | 문구는 §3.7과 어순이 조금 다름(G-4) |
| 파일별 파싱 실패 → 제외·기록·로그(스택 포함), 전부 실패 → 예외 | ✅ | `_parse_files` |
| 제외 파일 안내: 분석 답변 끝 + 엑셀 결과 notes | ✅ | `skipped_note(s)` 공용 |
| 표 계산(compute) 경로 notes 표시 | ❌ | G-2 (이월 결정) |

### 2.5 Page UI Checklist (§5.4)

| 항목 | 상태 | 근거 |
|------|:----:|------|
| 여러 파일 선택 → 칩 N개 | ✅ | `excelAttachment.test.tsx` 1 |
| 3개 + 3개 → 2개만 + "최대 5개" | ✅ | 테스트 2 |
| 칩 하나 삭제 후 재추가 | ✅ | 테스트 3 |
| 엑셀·이미지 함께 드롭 | ✅ | 기존 `imageAttachment.test.tsx` 1 + `handleAttachFiles` 분기 |
| 한 파일 실패해도 나머지 칩 유지·사유 안내 | ✅ | 테스트 4 |
| 업로드 중 버튼 비활성·전송 후 칩 비움 | ✅ | 기존 동작 유지 |
| `ATTACHMENT_LIMIT_EXCEEDED` 공용 문구 | ✅ | 검증기 테스트 |

### 2.6 Contract (프론트 ↔ 백엔드)

| 항목 | 상태 |
|------|:----:|
| `EXCEL_ATTACHMENT_LIMITS.maxCount`(5) = `agent_attachment_excel_max_count` 기본값, 주석으로 서로 가리킴 | ✅ |
| `maxBytes`(10MiB) = `agent_attachment_max_bytes` | ✅ |
| subscribe `attachments` 형식 불변(엑셀 N건) | ✅ |

### 2.7 Runtime Verification

| 단계 | 결과 |
|------|------|
| L1 WS 엑셀 6개 | ✅ `ATTACHMENT_LIMIT_EXCEEDED` "엑셀은 최대 5개까지 첨부할 수 있습니다" (인프로세스 TestClient) |
| L1 WS 엑셀 5개 실행 시작 | ⏸ E1과 함께 이월 |
| L3 E1~E4 | ⏸ 분석 워크플로 유틸리티 LLM(openai gpt-4o-mini)이 `429 credit_balance_exhausted`. 에이전트 모델(anthropic)은 정상. 실측 스크립트·픽스처 준비 완료 |

### 2.8 Match Rate Summary (정적 공식 — 실측 미완)

| 축 | 점수 |
|----|-----:|
| Structural | 100% |
| Functional | 96% (compute 경로 notes 미표시, 메모 문구 어순) |
| Contract | 100% |
| **Overall** = 0.2×100 + 0.4×96 + 0.4×100 | **98.4%** |

---

## 3. Gap List

| ID | 심각도 | 확신 | 내용 | 위치 | 제안 |
|----|:------:|:----:|------|------|------|
| G-1 | Minor | 100% | `precheck_attachments`가 40줄 → 46줄(CLAUDE.md 함수 40줄 규칙). 엑셀 개수 검사 4줄 + docstring이 늘었다 | `run_agent_use_case.py:908` | 엑셀 개수 검사를 `_validate_excel_count(attachments)` 보조 함수로 분리 |
| G-2 | Minor | 100% | 값 질문 표 계산(compute) 경로는 제외 파일·join 메모를 답변에 싣지 않는다. Design §3.7은 `_render_result`만 명시 | `generator.compute`, `_render_table_compute` | 이월(Design v0.4에 기록). 원하면 `TableComputeResult`에 notes 추가 |
| G-3 | Minor | 90% | Plan FR-05 "빠진 첨부를 생성기가 직접 파싱해 보충"·FR-03 "칩에 실패 사유"는 Design에서 각각 "분석 단계 제외 + 안내", "실패 사유 안내 문구"로 좁혀졌는데 Plan 본문은 그대로 | Plan §3 | Report에서 Plan 대비 변경으로 기록 |
| G-4 | Minor | 100% | 연결 0건 메모 문구가 §3.7과 어순이 다름(`⚠️ 시트 'x': '원천' 연결 — 키 [...]로 연결된 행이 없습니다. 키 형식을 확인하세요`) | `ops_executor._join_notes` | Design 표를 구현 문구로 맞춤(의미 동일) |
| G-5 | Important | — | E1~E4 실측 미실행 → SC-2~6이 단위 테스트 근거뿐 | — | OpenAI 크레딧 충전 또는 유틸리티 모델 변경 후 `scratchpad/e2e_multi.py` 재실행 |

Critical 0건.

---

## 4. Act-1 (2026-12-13, 사용자 선택: G-1·G-4만 수정)

| ID | 처리 |
|----|------|
| G-1 | ✅ 엑셀·이미지 개수 검사를 `_validate_attachment_counts`로 분리 → `precheck_attachments` 40줄 이하. 관련 테스트 42건 통과 |
| G-4 | ✅ Design §3.7 표를 구현 문구로 맞춤(v0.6) |
| G-2 | 이월(표 계산 경로 notes) |
| G-3 | Report에서 Plan 대비 변경으로 기록 |
| G-5 | 크레딧 확보 후 E1~E4 실측 |

Functional 96 → 97%(G-4 해소), Overall **98.8%**.

## 5. 다음 단계

1. G-1 수정(5분) — 선택 시 `/pdca iterate`
2. 실측 조건이 되면 E1~E4 → SC-2~6 갱신
3. `/pdca report excel-multi-source-join`
