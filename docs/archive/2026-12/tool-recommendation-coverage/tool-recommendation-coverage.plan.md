# tool-recommendation-coverage Planning Document

> **Summary**: 위저드 도구 추천에서 모델이 긴 MCP 도구 id 를 지어내 추천이 버려지고(③ 6/6), 필요한 도구를 고르지 않는 누락을 줄인다. 프롬프트 id 를 짧은 번호로 바꾸고, 후보를 서버별로 묶어 서버 이름과 함께 보여주며, 빌더 추천 상한을 12개로 올리고, 도구 카드에 같은 서버 도구를 접힌 묶음으로 제안한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft
> **출발점**: [nl-agent-builder-e2e-2026-12-05.md](../../../03-analysis/nl-agent-builder-e2e-2026-12-05.md) P1-4, [wizard-role-subagents](../wizard-role-subagents/wizard-role-subagents.report.md) 이월

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드 도구 추천이 복합 요청에서 핵심 도구를 놓친다. 기준선에서 ③ 종목 보고서는 6번 모두 실패했다. 모델이 `mcp:<서버UUID>:get_financials` 대신 `internal:get_financials` 를 지어내 전부 버려졌고, 고유번호 조회·현재가는 아예 고르지 않았다. |
| **Solution** | 셀렉터 프롬프트에 도구를 짧은 번호(t1…)로 보여주고 서버가 실제 id 로 되돌린다. 후보를 서버별로 묶어 서버 이름을 붙이고 설명 요약을 다듬는다. 빌더 추천 상한을 8→12개로 올리고, 도구 카드에 추천된 서버의 나머지 도구를 접힌 묶음으로 제안한다. |
| **Function/UX Effect** | 위저드에서 "종목 보고서" 같은 요청을 하면 공시·재무·시세·문서 도구가 함께 추천되고, 빠진 도구는 같은 서버 묶음을 펼쳐 바로 켤 수 있다. |
| **Core Value** | P2(에이전트 소유자)가 도구 목록을 뒤지지 않고도 요청대로 동작하는 에이전트를 만든다. 역할 분담·문서 유형 등 뒤 단계 품질이 추천 도구에 달려 있어 효과가 연쇄된다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드 도구 추천이 id 형식 오류와 누락으로 복합 요청의 핵심 도구를 빠뜨려, 뒤 단계(역할 분담·실행)가 빈손으로 진행됨 |
| **WHO** | P2 에이전트 소유자(위저드로 업무 에이전트를 만드는 사람). 일반 채팅 도구 선별(같은 셀렉터)도 간접 수혜 |
| **RISK** | ① 번호 매핑 오류로 엉뚱한 도구가 붙음 ② 서버 묶음·설명 확대로 프롬프트 토큰·지연 증가 ③ 상한 12 로 과잉 추천 ④ 일반 채팅 선별 회귀 ⑤ 특정 서버(DART 등) 하드코딩 유혹 |
| **SUCCESS** | 4종 × 10회 프로브에서 id 형식 때문에 버려지는 추천 0건, 4종 평균 재현율 ≥ 0.9, ③ 재현율 ≥ 0.8, 추천 수 ≤ 12, 화면 위저드 ③ 1회 확인 |
| **SCOPE** | 공용 셀렉터(번호 id·서버 묶음·설명 요약) + 파이프라인 후보 서버 이름 + 빌더 top_k 12 + 위저드 도구 카드 같은 서버 묶음 제안. 생성 프롬프트 인자 안내·Fix 탭 도구 제거는 제외 |

---

## 1. Overview

### 1.1 Purpose

위저드(에이전트 자연어 생성)의 도구 추천 단계가 요청에 필요한 도구를 빠짐없이, 올바른 id 로 고르게 한다.

### 1.2 Background — 기준선 (2026-12-07, gpt-4o-mini, 후보 69개, top_k 8, 시나리오당 6회)

| 시나리오 | 기대 도구 전부 포함 | 재현율 | 관측 |
|---|:-:|:-:|---|
| ① 여신 규정 상담 | 5/6 | 0.83 | 1회 LLM 시간 초과 → 추천 비움 |
| ② 예금금리 엑셀 | 0/6 | 0.67 | `data_analysis` 매번 누락 |
| ③ 종목 투자 보고서 | 0/6 | 0.17 | `internal:get_financials`·`internal:list_disclosures`·`internal:get_price_history` 를 지어내 sanitize 에서 전부 버림. `find_corp`·`get_quote` 는 고르지 않음 |
| ④ 고객 문의 답변 | 4/6 | 0.92 | `list_inquiries` 2회 누락 |

추가 관측:
- 화면 실측(2026-12-06)에서는 모델이 서버 UUID 만(`dab84266-…`), `document_generator` 처럼 접두 없이 출력해 추천이 0건(empty_selection)이 된 사례도 있었다.
- 파이프라인 후보는 `server_name=None` 으로 들어가 모델이 같은 서버 도구 관계를 볼 수 없다(일반 채팅 선별은 서버 이름을 넣는다).
- MCP 도구 설명(400~2,300자)이 200자에서 잘려 인자·용도 정보가 사라진다.
- 프로브 스크립트: scratchpad `selector_baseline.py`(같은 4종 문장·기대 도구로 재측정).

### 1.3 Related Documents

- E2E 보고서 P1-4: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md`
- 셀렉터: `idt/src/infrastructure/tool_selection/{llm_tool_selector.py,prompts.py}`, `idt/src/domain/tool_selection/policies.py`
- 파이프라인 후보: `idt/src/infrastructure/agent_create_pipeline/adapters.py`
- 위저드 도구 카드: `idt_front/src/pages/AgentCreateEntryPage/components/ToolsStep.tsx`

---

## 2. Scope

### 2.1 In Scope

- [ ] 공용 셀렉터 프롬프트를 짧은 번호 id(t1…)로 바꾸고 응답 번호를 실제 tool_id 로 되돌림(목록 밖 번호는 기존처럼 버림)
- [ ] 후보를 서버(MCP 서버·내부 도구) 단위로 묶어 서버 이름과 함께 표시
- [ ] 도구 설명 요약 규칙 조정 — 용도·핵심 인자가 남도록(상한은 Design 에서 토큰 실측으로 결정)
- [ ] 파이프라인 후보에 서버 이름 채우기(카탈로그 + MCP 서버 등록 정보)
- [ ] 빌더 추천 상한 `AGENT_PIPELINE_SELECTOR_TOP_K` 8 → 12
- [ ] 위저드 도구 카드: 추천된 MCP 서버마다 "같은 서버 도구 N개 더 보기" 접힌 묶음(해제 상태 체크박스). 기존 도구 목록 데이터 사용, 백엔드 응답 변경 없음
- [ ] 일반 채팅 도구 선별에도 번호 id·서버 묶음 적용(공용 코드), 회귀 확인

### 2.2 Out of Scope

- 생성 프롬프트의 도구 인자 안내 오류("종목명을 입력하여 조회") — 별도 사이클 후보
- Fix 탭 재요청이 도구를 말없이 빼는 문제 — 별도 사이클 후보(문서생성기 유지는 builder-doc-type-guard 에서 일부 처리)
- 추천 LLM 시간 초과 재시도(① 1/6) — 이번에는 측정만
- 특정 서버·도구 이름을 코드에 넣는 규칙(예: DART 면 find_corp 추가) — "일반화가 이긴다" 원칙
- 셀렉터 모델 교체

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 셀렉터 프롬프트는 후보를 `t1`, `t2` … 번호로 표시하고, 모델 출력의 번호를 실제 tool_id 로 변환한다. 목록 밖 번호·형식 오류는 버리고 dropped 로 기록 | High | Pending |
| FR-02 | 번호 변환 뒤 기존 화이트리스트 검증(sanitize)·필수 도구 병합(merge)·상한 자르기 계약은 그대로 | High | Pending |
| FR-03 | 후보 목록을 서버 단위로 묶어 `[서버 이름]` 머리말 아래 표시. 내부 도구는 하나의 묶음. 묶음 순서·묶음 안 순서는 결정적 | High | Pending |
| FR-04 | 설명 요약은 기존 규칙(Args 블록 앞 용도 문장, 200자) 유지 — v0.3: 시제품에서 400자로 늘려도 재현율 향상 없음(Design §1.3). 서버 묶음 머리말에 서버 설명 120자 추가 | Medium | Done |
| FR-05 | 파이프라인 후보(`CatalogCandidateReader`)에 MCP 서버 이름·설명을 채운다. 이름이 없으면 프롬프트는 "MCP 도구 n", 화면 묶음은 서버 id 로 표시(v0.3) | High | Done |
| FR-06 | 빌더 추천 상한 기본값 12(설정값) | Medium | Pending |
| FR-07 | 위저드 도구 카드: 추천 도구가 속한 MCP 서버마다 나머지 도구를 접힌 묶음으로 보여주고, 펼치면 해제 상태 체크박스로 켤 수 있다. 내부 도구 묶음은 제안하지 않는다 | Medium | Pending |
| FR-08 | 일반 채팅 도구 선별도 FR-01~03 을 공유하고 기존 동작 계약(필수 도구 보존, 실패 시 전량 바인딩)을 유지 | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement |
|----------|----------|-------------|
| 비용·지연 | 셀렉터 입력 토큰이 기준선 대비 +50% 이내, 지연 중앙값 +1초 이내 | 프로브 로그(토큰·elapsed_ms) |
| 결정성 | 같은 후보 집합이면 번호 배정·묶음 순서가 동일 | 단위 테스트 |
| 보안 | 목록 밖 도구로 나갈 수 없음(화이트리스트 유지) | 기존 sanitize 테스트 + 번호 변환 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1 4종 × 10회 프로브에서 id 형식 때문에 버려지는 추천 0건(dropped 에 형식 오류 없음)
- [ ] SC-2 4종 평균 재현율 ≥ 0.9 (기준선 0.65)
- [ ] SC-3 ③ 종목 보고서 재현율 ≥ 0.8 (기준선 0.17)
  - v0.2 기대 집합: ③ 시세는 `get_quote`·`get_quotes`·`get_price_history` 중 하나면 충족, ② `data_analysis` 는 선택(있으면 좋음). 대체 가능한 도구 선택을 누락으로 세지 않는다(Design §1.3 시제품 근거)
- [ ] SC-4 추천 수 ≤ 12, ①④ 처럼 단순한 요청의 추천 수가 기준선 대비 크게 늘지 않음(평균 +2 이내)
- [ ] SC-5 위저드 화면 ③ 1회: 추천 카드에 핵심 도구 포함 + 같은 서버 묶음 펼쳐 빠진 도구를 켤 수 있음
- [ ] SC-6 일반 채팅 도구 선별 기존 테스트·회귀 0

### 4.2 Quality Criteria

- [ ] 셀렉터·파이프라인·일반 채팅 관련 테스트 통과, 백엔드 전체 회귀 신규 실패 0
- [ ] 프론트 위저드·도구 카드 테스트 통과, tsc 오류 수 master 이하

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 번호 매핑 오류로 다른 도구가 붙음 | High | Low | 번호 ↔ id 매핑은 한 요청 안에서만 만들고 버림, 목록 밖 번호 버림, 단위 테스트로 왕복 검증 |
| 서버 묶음·설명 확대로 토큰·지연 증가 | Medium | Medium | 설명 상한을 실측으로 결정, NFR +50% 상한, 프로브로 확인 |
| 상한 12 로 과잉 추천 | Medium | Medium | SC-4 로 단순 요청 추천 수 감시, 사용자는 카드에서 해제 가능 |
| 일반 채팅 선별 회귀 | High | Low | 공용 계약 테스트 유지, 일반 채팅 테스트 전부 회귀 |
| 서버 이름 조회 실패 | Low | Low | 서버 id 로 대체(FR-05), 후보 로딩 실패는 기존처럼 degraded |
| 특정 서버 규칙 하드코딩 | Medium | Low | 범위 밖 명시, 리뷰 체크 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `LLMToolSelector` / `prompts.py` | 공용 셀렉터 | 번호 id·서버 묶음·설명 요약 |
| `tool_selection/policies.py` | domain | 번호 변환 정책(순수 함수) 추가 가능 |
| `CatalogCandidateReader` | 파이프라인 어댑터 | 서버 이름 채움 |
| `AgentPipelineConfig.AGENT_PIPELINE_SELECTOR_TOP_K` | 설정 | 8 → 12 |
| 위저드 `ToolsStep` | 프론트 | 같은 서버 접힌 묶음 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| LLMToolSelector | select | 위저드 파이프라인 `_run_tools` | 개선 대상 |
| LLMToolSelector | select | 일반 채팅 `LangChainToolFilter` | 같은 개선 적용, 회귀 확인 |
| tool_selection 모듈 | import | `test_module_boundaries.py` 선언 소비자 | 새 소비자 생기면 선언 |
| 파이프라인 응답 | recommended/final_tool_ids | 위저드 화면 | 형식 변경 없음 |

### 6.3 Verification

- [ ] 공용 셀렉터 계약 테스트(필수 도구 보존·sanitize·상한) 유지
- [ ] 일반 채팅 선별 테스트 전부 통과
- [ ] 위저드 응답 필드 변경 없음(프론트 타입 변경 불필요)

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise 계열(Thin DDD) 기존 구조 유지. 새 레이어·외부 의존 없음.

### 7.2 Key Decisions (Plan 단계 사용자 결정)

| Decision | Selected | Rationale |
|----------|----------|-----------|
| id 형식 오류 대책 | 짧은 번호 id | 모델이 id 를 베낄 필요가 없어 구조적으로 제거, 토큰도 감소 |
| 누락 대책 | 서버 묶음 표시 + 같은 서버 도구 제안 + 상한 12 | 특정 서버 규칙 없이 일반 방식으로 관계를 드러냄 |
| 같은 서버 제안 표시 | 접힌 묶음(해제 상태) | 큰 서버(16개)도 카드가 길어지지 않음, 백엔드 변경 없음 |
| 적용 범위 | 위저드 + 일반 채팅(공용 셀렉터) | 같은 위험이 일반 채팅에도 있음 |
| P1-4 나머지(a)(b) | 제외 | 별도 사이클 |
| 성공 기준 | 형식 오류 0 + 평균 재현율 0.9 + ③ 0.8 | LLM 편차를 감안한 측정 가능 기준 |

---

## 8. Convention Prerequisites

- 백엔드 TDD(pytest), 레이어 규칙(domain 순수 함수, infrastructure 에 LLM), 설정값 하드코딩 금지
- 프론트 Vitest + RTL + MSW(formData 금지), prettier 금지, `--no-file-parallelism`
- tool_selection 모듈 소비자 선언 테스트(`test_module_boundaries.py`)

---

## 9. Next Steps

1. [ ] `/pdca design tool-recommendation-coverage` — 번호 표기·묶음 형식·설명 상한(토큰 실측)·프론트 묶음 UI
2. [ ] 구현(TDD) → 프로브 4종 × 10회 + 화면 ③ 확인

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 초안 — 기준선 측정, 사용자 결정(번호 id·서버 묶음·같은 서버 제안·top_k 12·공용 적용·성공 기준) 반영 | 배상규 |
| 0.2 | 2026-12-07 | Design 시제품 결과로 기대 집합 조정 — ③ 시세 도구 대체 인정, ② data_analysis 선택 | 배상규 |
| 0.3 | 2026-12-07 | Check 반영 — FR-04(설명 규칙 유지)·FR-05(이름 없을 때 표기) 문구를 구현 결정에 맞춤 | 배상규 |
