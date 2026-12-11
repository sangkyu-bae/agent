# run-stream-subagent-noise Planning Document

> **Summary**: 에이전트 실행 중 채팅 본문에 최종 답변 토큰만 흘리고, 워커·하위 에이전트의 원시 출력(도구 결과 JSON 등)은 내보내지 않는다. 스튜디오 테스트 탭 답변은 채팅과 같은 마크다운 렌더러로 표시한다.
>
> **Project**: sangplusbot (Agent Builder) — idt + idt_front
> **Author**: 배상규
> **Date**: 2026-12-10
> **Status**: Draft (v0.1)
> **출처**: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` §2 D-1·D-2, §3 순서 5

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 실행 중 채팅에 하위 에이전트·워커가 만든 원시 JSON(공시 목록·주가 수만 자)이 흘러나왔다가 완료 후 사라진다(D-1). 스튜디오 테스트 탭은 다운로드 링크를 `[파일](url)` 글자 그대로 보여 준다(D-2). |
| **Solution** | 백엔드 스트림 매핑(`_map_chat_stream`)에서 `final_answer` 노드 토큰만 `agent_token` 으로 내보낸다. 프론트 `TestChatView` 답변을 `MarkdownRenderer` 로 렌더링한다. |
| **Function/UX Effect** | 실행 중에는 단계 표시만 보이고, 본문에는 사용자에게 보여 줄 최종 답변만 나타난다. 테스트 탭에서 생성 파일 링크를 바로 누를 수 있다. |
| **Core Value** | 에이전트 소유자(P2)가 역할 분담 에이전트를 시험·운영할 때 화면이 내부 데이터로 덮이지 않아 결과를 바로 판단할 수 있다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 실행 중 원시 JSON 노출(D-1, E2E P3 재발)과 테스트 탭 링크 미렌더링(D-2)으로 화면 품질이 떨어진다 |
| **WHO** | P2 KB 운영자/에이전트 소유자(스튜디오 테스트·채팅), 에이전트 사용자(채팅·워크스페이스) |
| **RISK** | 최종 답변 노드를 거치지 않는 실행·근거 검사 켜진 실행은 실행 중 본문이 비고 완료 시 한 번에 표시됨(허용 결정). 토큰 누적(`token_acc`) 소비처가 깨지지 않아야 함 |
| **SUCCESS** | 하위 에이전트 보고서 실런에서 `final_answer` 외 노드의 `agent_token` 0건, 원시 JSON 노출 0회, 최종 답변·다운로드 링크 정상, 테스트 탭 링크 클릭 가능 |
| **SCOPE** | 백엔드 스트림 매핑 필터 1곳 + 테스트 → 프론트 TestChatView 마크다운 렌더 + 테스트 → 실런 재현·화면 확인 |

---

## 1. Overview

### 1.1 Purpose

에이전트 실행 스트림에서 사람에게 보일 문장(최종 답변)과 실행 내부 출력(워커·하위 그래프 LLM 출력)을 구분해, 채팅 본문에는 최종 답변만 보이게 한다.

### 1.2 Background

코드 확인 결과(2026-12-10):

- `idt/src/application/agent_builder/run_agent_use_case.py:1784` `_map_chat_stream` 은 `INTERNAL_LLM_TAG` 가 붙은 호출만 거르고, 나머지 `on_chat_model_stream` 은 노드와 상관없이 모두 `TOKEN`(`agent_token`) 으로 내보낸다.
- 하위 에이전트는 부모 워커 노드 안에서 `sub_graph.ainvoke` 로 실행된다(`workflow_compiler.py:3496` `_wrap_sub_agent`). 콜백이 전파되어 하위 그래프 워커 LLM 토큰도 부모 스트림에 섞인다. 하위 그래프에는 `final_answer` 가 없으므로(final-answer-node D4) 하위 토큰은 전부 워커 출력이다.
- 단일 에이전트(E2E ③)에서도 부모 워커 토큰이 흘러 같은 현상이 있었다 → 하위 그래프만 거르는 것으로는 부족하다.
- 프론트 `idt_front/src/hooks/useAgentRunStream.ts:163` 은 받은 토큰을 모두 이어 붙여 보여 주고, `ANSWER_COMPLETED` 에서 최종 답변으로 바꾼다 → "흘러나왔다가 사라짐".
- `idt_front/src/components/agent-builder/TestChatView.tsx:114-125` 는 답변을 `<p className="whitespace-pre-wrap">` 로 출력한다. 채팅은 `src/components/chat/MarkdownRenderer.tsx` 를 쓴다.

선행 사이클 agent-stream-noise-fix(#190)는 내부 LLM 호출 태그 규약과 큰 표 요약으로 계획 JSON·토큰량을 줄였지만, 워커 출력 자체를 본문에서 빼지는 않았다.

### 1.3 Related Documents

- 문제 정리: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` (D-1·D-2)
- E2E: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` P3
- 선행: `docs/archive/2026-12/agent-stream-noise-fix/`
- 규약: `idt/src/domain/hallucination/grounding.py` `INTERNAL_LLM_TAG`, `test_internal_llm_stream_contract.py`

---

## 2. Scope

### 2.1 In Scope

- [ ] FR-01 스트림 매핑: `agent_token` 은 `langgraph_node == "final_answer"` 인 LLM 호출 토큰만 내보낸다 (부모 워커·하위 그래프·기타 노드 제외)
- [ ] FR-02 PII 원복(`pii_restorer`)·꼬리 flush 경로가 필터와 일관되게 동작 (걸러진 호출은 보류 버퍼도 만들지 않음)
- [ ] FR-03 `token_acc` 등 토큰 누적 소비처 영향 확인 후 유지 또는 조정
- [ ] FR-04 스튜디오 테스트 탭 답변을 `MarkdownRenderer` 로 렌더링 (링크·표·목록)
- [ ] FR-05 실런 재현: 12-07 구성(부모 문서생성기 + 공시·시세 하위) "삼성전자 보고서" 실행에서 이벤트 로그 확인 + 채팅·테스트 탭 화면 확인
- [ ] final_answer 를 거치지 않는 실행 경로를 실측해 목록으로 남긴다(실행 중 본문 비고 완료 시 표시)

### 2.2 Out of Scope

- 워커 출력을 접힌 진행 영역으로 보여 주는 UI (결정: 숨김)
- final_answer 없는 경로에 워커 토큰을 예외로 흘리는 판정 로직 (결정: 완료 시 한 번에 표시 허용)
- 일반 채팅(`useChatStream`, 에이전트 실행 아님)
- D-3 저장 완료 대화상자 동작, E-* 저장 견고성 (builder-save-robustness 사이클)
- 하위 결과 길이·절단(C-1·C-2, sub-agent-handoff-quality 사이클)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | `_map_chat_stream` 이 `final_answer` 노드 토큰만 `TOKEN` 이벤트로 매핑한다. 다른 노드(워커·supervisor·quality_gate·하위 그래프 노드)는 `None` | High | Pending |
| FR-02 | 걸러진 호출은 `pii_restorer.feed` 를 거치지 않고, `on_chat_model_end` flush 도 빈 결과로 끝난다 | High | Pending |
| FR-03 | `state.token_acc` 를 쓰는 곳을 조사해, 단계 기록 등에 워커 텍스트가 필요하면 누적만 유지하고 이벤트만 막는다 | Medium | Pending |
| FR-04 | `TestChatView` assistant 메시지와 스트리밍 중 토큰을 `MarkdownRenderer` 로 표시한다(사용자 메시지·오류 문구는 기존 유지) | High | Pending |
| FR-05 | `INTERNAL_LLM_TAG` 필터는 그대로 둔다 (final_answer 안의 근거 루프 중간본도 계속 숨김) | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호환성 | WS/SSE 이벤트 스키마 변경 없음 (프론트 타입 변경 없음) | 타입·계약 테스트 통과 |
| 회귀 | 백엔드 에이전트 실행·스트림 관련 테스트 신규 실패 0 (master 상시 실패 목록 제외) | `uv run python -m pytest` 대상 묶음 |
| 회귀 | 프론트 TestChatView·채팅 관련 테스트 통과, 린트 오류 증가 0 | `npx vitest run --no-file-parallelism`, `npm run lint` 비교 |

---

## 4. Success Criteria

| ID | Criteria | 측정 |
|----|----------|------|
| SC-1 | 단위: final_answer 외 노드의 `on_chat_model_stream` 은 이벤트를 만들지 않고, final_answer 토큰은 그대로 나간다 | pytest |
| SC-2 | 단위: PII 원복이 켜진 상태에서 걸러진 호출의 꼬리가 flush 되지 않는다 | pytest |
| SC-3 | 실런: 하위 에이전트 보고서 실행에서 `agent_token` 의 `node_name` 이 모두 `final_answer` (또는 0건), 원시 JSON 문자열(`"symbol"`, `"rcept_no"` 등) 0회 | 이벤트 로그 집계 |
| SC-4 | 실런: 최종 답변·다운로드 링크가 기존과 같게 `ANSWER_COMPLETED` 로 도착 | 이벤트 로그 + 화면 |
| SC-5 | 화면: 채팅에서 실행 중 JSON 노출 0회 | 브라우저 확인 |
| SC-6 | 화면: 스튜디오 테스트 탭에서 다운로드 링크가 링크로 렌더링되고 클릭 시 내려받기 | 브라우저 확인 |
| SC-7 | final_answer 를 거치지 않는 경로 목록과 해당 경로의 완료 시 표시 동작을 문서에 기록 | Analysis 문서 |

### 4.1 Definition of Done

- [ ] FR-01~05 구현, 테스트 먼저 작성(Red → Green)
- [ ] SC-1~7 충족
- [ ] 백엔드·프론트 회귀 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| final_answer 를 거치지 않는 실행(생성기 직답, 승인 대기 종료 등)은 실행 중 본문이 빈다 | Medium | High | 결정상 허용. 단계 표시(`agent_step`)는 그대로라 진행은 보임. 경로 목록을 SC-7 로 기록 |
| 근거 검사가 켜지면 final_answer 도 `INTERNAL_LLM_TAG` 라 실행 중 토큰이 0 | Low | High | 기존 동작과 같음(변경 없음). 문서에 명시 |
| `token_acc` 를 단계 출력·기록이 쓰고 있어 워커 텍스트가 비게 됨 | Medium | Medium | FR-03 에서 소비처를 먼저 조사, 필요하면 누적은 유지하고 이벤트만 막음 |
| 하위 그래프 안에서도 `langgraph_node` 가 `final_answer` 로 찍히는 경우 | Low | Low | 하위 그래프엔 final_answer 를 등록하지 않음(D4) — 필요 시 `langgraph_checkpoint_ns` 깊이로 보강, Design 에서 실측 |
| `TestChatView` 에 MarkdownRenderer 를 쓰면 스트리밍 중 미완성 마크다운이 깜박임 | Low | Medium | 채팅과 같은 렌더러를 쓰므로 동일 수준. 화면 확인 |
| 다운로드 링크가 인증 필요 경로라 테스트 탭에서 새 탭 열기 시 실패 | Medium | Low | 채팅의 링크 처리(MarkdownRenderer 링크 컴포넌트)를 그대로 재사용, SC-6 실측 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `RunAgentUseCase._map_chat_stream` | Application (stream mapping) | 노드 필터 추가 |
| `agent_token` 이벤트 | WS/SSE 이벤트 | 스키마 동일, 발행 범위 축소 |
| `TestChatView.tsx` | 프론트 컴포넌트 | 답변 렌더러 교체 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `agent_token` | READ | `idt_front/src/hooks/useAgentRunStream.ts` (채팅·워크스페이스·스튜디오 테스트) | 실행 중 토큰 감소, 완료 처리 동일 |
| `agent_token` | READ | 웹훅·백그라운드 실행(스트림 미소비) | None — Design 에서 확인 |
| `state.token_acc` | READ | `run_agent_use_case.py` 내부 (단계 기록 후보) | Needs verification (FR-03) |
| `_map_chat_stream` | 호출 | `run_agent_use_case.py:1383` | None |
| `MarkdownRenderer` | READ | 채팅 페이지, AgentWorkspacePage | None (재사용만) |

### 6.3 Verification

- [ ] 위 소비처 전부 변경 후 동작 확인
- [ ] 이벤트 스키마·프론트 타입 변경 없음 확인 (api-contract-sync 불필요)

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

Enterprise (기존 idt Clean Architecture: domain / application / infrastructure / api). 프론트는 기존 컴포넌트 구조.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 본문 토큰 범위 | 최종 답변만 / 하위만 숨김 / 접힌 영역 | 최종 답변만 | 단일 에이전트 재발(E2E ③)까지 한 번에 막음, 프론트 변경 최소 |
| final_answer 없는 경로 | 완료 시 한 번에 / 워커 토큰 예외 | 완료 시 한 번에 | 판정 로직을 늘리지 않음 |
| 필터 위치 | 백엔드 매핑 / 프론트 필터 | 백엔드 매핑 | 데이터가 네트워크로 나가지 않음, 모든 화면에 일괄 적용 |
| 테스트 탭 렌더러 | MarkdownRenderer 재사용 / 별도 | 재사용 | 채팅과 같은 링크 처리 |
| Testing | pytest / Vitest + RTL | 둘 다 | TDD 원칙 |

### 7.3 Clean Architecture Approach

필터 판정(노드 이름 → 본문 표시 여부)은 작은 순수 함수 또는 정책 상수로 두고, `_map_chat_stream` 이 호출한다. 위치(application 헬퍼 vs domain 정책)는 Design 에서 3안 비교 후 결정.

---

## 8. Convention Prerequisites

- 백엔드: `idt/CLAUDE.md`, 테스트 실행은 `uv run python -m pytest` (worktree 는 `OPENAI_API_KEY=sk-dummy`)
- 프론트: `idt_front/CLAUDE.md`, 런타임 상수는 컴포넌트 파일에서 export 금지, 회귀는 `--no-file-parallelism`, prettier 일괄 실행 금지
- 작업은 worktree(`wt/run-stream-subagent-noise`)에서, node_modules 는 junction

---

## 9. Next Steps

1. [ ] `/pdca design run-stream-subagent-noise` — 필터 위치 3안, token_acc 조사 결과, final_answer 없는 경로 목록
2. [ ] Do: 백엔드 테스트 → 필터 → 프론트 테스트 → 렌더러
3. [ ] 실런 재현·화면 확인 → Check

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-10 | 초안 — 최종 답변 토큰만, D-2 포함, final_answer 없는 경로 완료 시 표시, 단위+실런 검증 | 배상규 |
