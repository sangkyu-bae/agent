# agent-stream-noise-fix Planning Document

> **Summary**: 에이전트 실행 중 채팅 화면에 내부 계획 JSON과 워커가 다시 옮겨 쓴 큰 표가 흐르는 문제를 고친다. 실행 경로 생성기의 내부 LLM 호출에 `INTERNAL_LLM_TAG`를 달고 계약 테스트 범위를 넓힌다. 도구 결과의 큰 표는 워커 LLM에 요약만 보여 주고 전체 표는 원천 추출용으로 따로 보관한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **발견 경위**: excel-report-pivot-sources 화면 시연(2026-12-01, `[시연] 부서별 인건비 보고서`, DB 경로)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 엑셀 보고서를 만드는 동안 채팅 화면에 ① 엑셀 생성기가 쓴 계획 JSON(pivot·derive 명세)과 ② 원장 조회 워커가 358행을 다시 옮겨 쓴 표가 그대로 흐른다. ①은 엑셀 생성기 LLM 호출에 내부 호출 태그가 없어서, ②는 워커 LLM이 받은 큰 표를 답변에 되풀이해서 생긴다. DB 경로 한 번에 입력 74k·출력 12k 토큰을 썼다. |
| **Solution** | ① 실행 경로에서 사람용 문장이 아닌 LLM 호출(엑셀 생성기·문서 추출기 합성기·슬롯 추출기·검색 판정)에 `INTERNAL_LLM_TAG`를 달고, 계약 테스트가 이 모듈들도 검사하게 넓힌다. ② 도구 결과에 큰 표(기본 50행 초과)가 있으면 워커 LLM에는 컬럼·행 수·앞 5행 요약만 보여 주고, 전체 표는 ToolMessage `additional_kwargs["tool_raw_text"]`에 보관해 엑셀 원천 추출에 쓴다. collect 노드는 표가 있으면 LLM 압축 대신 같은 요약을 쓴다. |
| **Function/UX Effect** | 실행 중 화면에는 진행 패널과 짧은 워커 요약만 보이고, 최종 답변·엑셀 결과는 지금과 같다. |
| **Core Value** | 사용자가 보는 화면에서 내부 데이터가 사라지고, 큰 표를 다루는 에이전트의 토큰 비용이 줄어든다. 숫자 정확도(엑셀 계산)는 그대로다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 실행 중 채팅에 내부 계획 JSON·큰 표가 흘러 화면이 어지럽고 토큰이 낭비된다 |
| **WHO** | 에이전트 사용자(채팅 화면), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 요약 때문에 워커가 큰 표의 특정 값을 말로 답하지 못함 ② 원천 추출이 요약본을 읽으면 엑셀 숫자가 틀어짐 ③ 태그 누락이 다른 생성기에 다시 생김 |
| **SUCCESS** | 화면 시연 DB 경로에서 계획 JSON·표 반복 토큰 0, E2E 3경로 숫자 불일치 0 유지, DB·위키 경로 입력 토큰 감소 |
| **SCOPE** | idt 백엔드만. 태그(생성기 4곳 + 계약 테스트) + 큰 표 요약(react 워커 미들웨어 + collect 노드 + 원천 추출이 보관 원문 우선) |

---

## 1. Overview

### 1.1 Background (코드로 확인한 사실, master `c238ec9`)

- 채팅 스트림은 `INTERNAL_LLM_TAG`가 붙은 LLM 호출만 거른다 (`run_agent_use_case.py` `_map_chat_stream`). 나머지 노드의 토큰은 모두 화면에 나간다.
- 태그가 없는 실행 경로 LLM 호출: `infrastructure/excel_generator/generator.py`(`_invoke`), `infrastructure/document_extractor/composer.py`, `infrastructure/document_extractor/slot_extractor.py`, `application/workflows/excel_analysis_workflow.py`. 문서 생성기(`document_generator/generator.py`)는 이미 태그가 있다.
- 계약 테스트 `tests/application/agent_builder/test_internal_llm_stream_contract.py`는 `application/agent_builder`·`application/deep_search`의 구조화 출력만 검사해서 위 infrastructure 모듈을 놓쳤다.
- 워커 LLM 토큰도 채팅에 스트리밍된다. 원장 조회 워커는 358행 표를 답변에 다시 썼다(화면 시연, E2E DB 경로 출력 12k 토큰).
- 표 원천 추출(`tool_table_sources`)은 ToolMessage 본문에서 표를 찾는다. collect 노드는 큰 결과를 LLM으로 압축한다(`_maybe_compress`).

### 1.2 Related
- 선행: `internal-llm-token-leak-fix`(PR #154, 구조화 출력 태그·계약 테스트), excel-report-pivot-sources(표 원천 규약)

---

## 2. Scope

### 2.1 In Scope
- [x] FR-01 엑셀 생성기 계획 호출(1차·재시도)에 `INTERNAL_LLM_TAG`
- [x] FR-02 문서 추출기 합성기·슬롯 추출기 LLM 호출에 태그(기존 LangSmith 태그 유지)
- [x] FR-03 엑셀 분석 워크플로 확인 → Design F-7 판정: `_invoke_llm`은 사람에게 보일 분석 문장이라 **태그 제외**, 같은 워크플로가 부르는 검색 판정(`search_decision` 어댑터 `decide()`, 구조화 출력)에 태그
- [x] FR-04 계약 테스트 확대: 실행 경로 infrastructure 생성기 모듈의 `ainvoke`가 태그를 포함한 config를 넘기는지 검사
- [x] FR-05 표 요약 정책(domain, 순수): 표가 든 도구 결과 텍스트 → LLM용 요약 텍스트(표 부분만 교체, 앞뒤 글 유지). 기준 행 수(기본 50) 이하면 원문 그대로
- [x] FR-06 react 워커 미들웨어(`wrap_tool_call`): 큰 표가 있으면 ToolMessage `content`를 요약으로, 원문을 `additional_kwargs["tool_raw_text"]`에 보관 (Design F-1: MCP 어댑터가 `artifact`를 이미 써서 보관 위치를 바꿈)
- [x] FR-07 원천 추출이 보관 원문을 우선 사용(없으면 content) — 엑셀 숫자는 요약이 아닌 전체 표에서 계산
- [x] FR-08 collect 노드: 표가 있으면 LLM 압축 대신 FR-05 요약을 근거 본문으로 사용(원천은 지금처럼 압축 전 원문)
- [x] FR-09 설정: 기준 행 수·샘플 행 수를 config 값으로(하드코딩 금지)

### 2.2 Out of Scope
- 워커 토큰 스트리밍 자체를 끄는 UX 변경
- 미리보기 숫자 서식(천 단위) 표시
- 다른 노드의 일반 문장 토큰

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01~03 | 실행 경로 내부 LLM 호출 태그 | High |
| FR-04 | 계약 테스트 확대 | High |
| FR-05 | 표 요약 정책(표 부분만 교체, 50행 기준, 앞 5행·컬럼·행 수·"전체 표는 다음 단계 원천으로 전달됨" 문구) | High |
| FR-06 | react 워커 미들웨어(요약 + `additional_kwargs` 원문 보관) | High |
| FR-07 | 원천 추출 보관 원문 우선 | High |
| FR-08 | collect 노드 표 요약 사용 | Medium |
| FR-09 | 기준값 설정 | Medium |

### 3.2 Non-Functional

| 항목 | 기준 |
|------|------|
| 정확도 | E2E 3경로 숫자 불일치 0 유지 |
| 무회귀 | 표가 없거나 작은 도구 결과는 워커 입력 동일 |
| 비용 | DB·위키 경로 워커 입력 토큰 감소(E2E 전후 비교) |

---

## 4. Success Criteria

- [ ] SC-1 단위: 생성기 4곳 호출 config에 태그, 계약 테스트가 태그 누락을 잡음(일부러 뺀 경우 실패)
- [ ] SC-2 단위: 큰 표 → 요약 + 보관 원문, 작은 표·표 없음 → 원문 그대로, 위키처럼 앞뒤 글이 있으면 글 유지
- [ ] SC-3 단위: 원천 추출이 보관 원문의 전체 표(358행)를 쓴다
- [ ] SC-4 E2E 3경로(claude-sonnet-5-5) 숫자 불일치 0, 경로 간 동일
- [ ] SC-5 E2E DB·위키 경로 입력 토큰이 이전(74k·52k)보다 감소
- [ ] SC-6 화면 시연 DB 경로: 실행 중 계획 JSON·358행 표 반복이 채팅에 나오지 않음
- [ ] SC-7 idt 전체 회귀: 기존 실패 목록 외 신규 실패 0

---

## 5. Risks

| Risk | Mitigation |
|------|------------|
| 큰 표에서 특정 값을 말로 묻는 질문에 워커가 답하지 못함 | 요약 문구에 "특정 값이 필요하면 조건을 좁혀 다시 조회" 안내. 필터로 줄인 결과(50행 이하)는 원문 그대로 |
| 원천 추출이 요약본을 읽음 | FR-07 보관 원문 우선 + SC-3 테스트 |
| FR-03 엑셀 분석 워크플로의 최종 문장까지 숨김 | 호출별로 사람용 여부 확인 후 태그(Design에서 목록화) |
| 미들웨어 순서(PII·승인 게이트·호출 예산)와의 상호작용 | 승인 게이트·PII 뒤, 결과 단계에서만 동작. 기존 미들웨어 테스트로 확인 |

---

## 6. Impact Analysis

| Resource | Consumers | Impact |
|----------|-----------|--------|
| react 워커 미들웨어 체인 | 모든 미분류·위키 react 워커 | 표가 없으면 무변화 |
| ToolMessage content | 워커 LLM, 도구 실행 내역 화면(tool trace), 원천 추출 | tool trace 화면에 요약본이 보일 수 있음 — Design에서 확인 |
| collect 노드 근거 본문 | supervisor·final_answer·quality_gate | 표가 있으면 LLM 압축본 대신 결정적 요약 |
| 생성기 LLM config | LangSmith 추적 | 태그만 추가, run_name·metadata 유지 |

---

## 7. Next Steps

1. `/pdca design agent-stream-noise-fix` — 요약 형식, 미들웨어 위치, tool trace 영향, FR-03 호출별 판정
2. 구현 → E2E 3경로 + 화면 시연 재확인

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-01 | 초안 — 사용자 결정: 태그는 실행 경로 생성기 전부 + 계약 테스트 확대, 큰 표는 LLM에 요약만, 검증은 단위+E2E 3경로+화면 |
| 0.2 | 2026-12-01 | Design 결정 반영(Analysis G-8): 원문 보관 위치 artifact → `additional_kwargs`(F-1), FR-03 태그 대상 확정(엑셀 분석 `_invoke_llm` 제외·검색 판정 포함, F-7), FR 구현 체크 |
