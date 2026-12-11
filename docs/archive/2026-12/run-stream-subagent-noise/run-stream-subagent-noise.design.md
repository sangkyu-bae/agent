# run-stream-subagent-noise Design Document

> **Summary**: 채팅 토큰 스트림을 "최상위 답변 노드(final_answer·direct_answer)" 토큰으로 한정하는 작은 순수 모듈을 두고, 스튜디오 테스트 탭 답변을 MarkdownRenderer 로 렌더링한다.
>
> **Project**: sangplusbot (Agent Builder) — idt + idt_front
> **Author**: 배상규
> **Date**: 2026-12-10
> **Status**: Draft (v0.1)
> **Planning Doc**: [run-stream-subagent-noise.plan.md](../../01-plan/features/run-stream-subagent-noise.plan.md)
> **선택안**: C안(실용) — 2026-12-10 사용자 선택

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 실행 중 원시 JSON 노출(D-1, E2E P3 재발)과 테스트 탭 링크 미렌더링(D-2)으로 화면 품질이 떨어진다 |
| **WHO** | P2 KB 운영자/에이전트 소유자(스튜디오 테스트·채팅), 에이전트 사용자(채팅·워크스페이스) |
| **RISK** | 답변 노드를 거치지 않는 실행·근거 검사 켜진 실행은 실행 중 본문이 비고 완료 시 한 번에 표시(허용 결정). 하위 에이전트 직답 그래프의 direct_answer 토큰이 이름만으로는 통과함 |
| **SUCCESS** | 하위 에이전트 보고서 실런에서 답변 노드 외 `agent_token` 0건, 원시 JSON 노출 0회, 최종 답변·다운로드 링크 정상, 테스트 탭 링크 클릭 가능 |
| **SCOPE** | module-1 백엔드 스트림 범위 모듈+배선 / module-2 프론트 TestChatView 렌더러 / module-3 실런·화면 확인 |

---

## 1. Overview

### 1.1 Design Goals

- 채팅 본문 토큰은 사람에게 보일 답을 만드는 노드에서만 나간다.
- 하위 그래프(하위 에이전트) 안의 같은 이름 노드는 막는다.
- 답변 노드 이름이 바뀌면 테스트가 깨져 조용한 회귀를 막는다.
- 이벤트 스키마·프론트 타입은 바꾸지 않는다.

### 1.2 Design Principles

- 판정은 순수 함수 1개(입력: astream_events raw dict, 출력: bool).
- 노드 이름은 문자열을 새로 쓰지 않고 기존 상수를 import 한다.
- 내부 LLM 태그(`INTERNAL_LLM_TAG`) 필터는 그대로 둔다(답변 노드 안의 근거 루프 중간본 숨김 유지).

### 1.3 Plan 대비 조정

| Plan | Design | 이유 |
|---|---|---|
| FR-01 "final_answer 노드 토큰만" | **final_answer + direct_answer**, 둘 다 최상위일 때만 | `direct_answer`(reference-direct-answer)는 근거 검사가 꺼지면 태그 없이 사용자 답을 스트리밍한다(`workflow_compiler.py:2187`). 빼면 직답 경로 본문이 비는 새 회귀 |
| FR-03 token_acc 조사 | **제거** | `_StreamState.token_acc` 는 쓰기만 있고 읽는 곳 없음(`run_agent_use_case.py:162·1814`) |

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 정석 | **C: 실용** |
|---|:-:|:-:|:-:|
| 접근 | `_map_chat_stream` 에 이름 if 1줄 | domain 정책 클래스 + 매핑 분리 리팩터 + 프론트 이중 필터 | application 순수 모듈 + 배선 1곳 + 계약 테스트 |
| 새 파일 | 0 | 3+ | 1 (+테스트 1) |
| 하위 direct_answer 차단 | ✗ | ✓ | ✓ |
| 노드 이름 표류 감지 | ✗ | ✓ | ✓ |
| 위험 | 낮음 | 중간(리팩터 범위) | 낮음 |

**선택: C안**

### 2.1 Component Diagram

```
LangGraph astream_events(v2) raw dict
        │ on_chat_model_stream
        ▼
RunAgentUseCase._map_chat_stream
   1) INTERNAL_LLM_TAG → None          (기존)
   2) is_chat_answer_stream(raw) False → None   ← 신규 (chat_stream_scope.py)
   3) message_text → pii_restorer.feed → TOKEN 이벤트 (기존)
        │
        ▼ agent_token (스키마 불변)
useAgentRunStream.tokens → TestChatView / 채팅 화면
                               └ MarkdownRenderer (신규 적용: 테스트 탭)
```

### 2.2 Data Flow — 판정 규칙

```
is_chat_answer_stream(raw):
  meta = raw.metadata or {}
  node = meta.langgraph_node
  if node not in CHAT_ANSWER_NODES: return False     # 워커·supervisor·gate·chart 등
  return is_top_level(meta, raw)                     # 하위 그래프 안이면 False

is_top_level:
  ns = meta.langgraph_checkpoint_ns   (v0.2: checkpoint_ns 대체 금지 — 실측상 부모 값만 담김)
  ns 가 문자열이면 → "|" 가 없을 때 최상위 (중첩 그래프는 "부모노드:id|자식노드:id")
  ns 가 없으면     → True (메타 누락 시 기존 동작 유지 — 단위 테스트 fixture 호환)

T-5 실측(2026-12-10, 중첩 그래프 + GenericFakeChatModel):
  부모 final_answer : langgraph_checkpoint_ns="final_answer:<id>",            checkpoint_ns 동일, parent_ids 2
  부모 worker_x     : langgraph_checkpoint_ns="worker_x:<id>",                checkpoint_ns 동일, parent_ids 2
  하위 direct_answer: langgraph_checkpoint_ns="worker_x:<id>|direct_answer:<id>", checkpoint_ns="worker_x:<id>", parent_ids 4
```

`CHAT_ANSWER_NODES = frozenset({FINAL_ANSWER_NODE, DIRECT_ANSWER_NODE})`

- `DIRECT_ANSWER_NODE` 는 `direct_answer_node.py:31` 기존 상수.
- `final_answer` 는 지금 문자열 리터럴(`workflow_compiler.py:1413·1507·2090`, `run_agent_use_case.py:247·262`). 이번에 `chat_stream_scope.py` 에 `FINAL_ANSWER_NODE = "final_answer"` 를 두고 **새 코드만** 이를 쓴다. 기존 리터럴 치환은 범위 밖(계약 테스트가 일치를 고정).

> ✅ v0.2: T-5 실측으로 `langgraph_checkpoint_ns` 의 `|` 판정을 확정했다. v0.1 의 "`checkpoint_ns` 대체"는 중첩을 놓치므로 삭제.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|---|---|---|
| `chat_stream_scope.py` | `direct_answer_node.DIRECT_ANSWER_NODE` | 노드 이름 단일 출처 |
| `run_agent_use_case._map_chat_stream` | `chat_stream_scope.is_chat_answer_stream` | 필터 |
| `TestChatView.tsx` | `components/chat/MarkdownRenderer` | 링크·표·JWT 다운로드 |

---

## 3. Data Model

변경 없음. `_StreamState.token_acc` 필드 삭제(내부 상태, 영속 아님).

## 4. API Specification

변경 없음. `agent_token` 이벤트 payload `{chunk, node_name}` 동일 — 발행 범위만 줄어든다. api-contract-sync 불필요.

---

## 5. UI/UX Design

### 5.1 TestChatView

| 위치 | 현재 | 변경 |
|---|---|---|
| assistant 메시지 (`TestChatView.tsx:118-120`) | `<p className="whitespace-pre-wrap">{m.content}</p>` | `<MarkdownRenderer content={m.content} />` |
| 스트리밍 중 (`:123-130`) | `<p>{liveText}<span>▍</span></p>` | `<MarkdownRenderer content={liveText} />` + 커서 span 은 렌더러 밖 별도 줄 유지 |
| user 메시지 | pre-wrap | 그대로 |
| 오류 문구(`⚠ 실행 실패: …`) | assistant 메시지 content | 마크다운으로 렌더돼도 같은 글자 — 그대로 |
| 미리보기 모달 (v0.3, Check G-3) | ChatPage 에만 마운트 → 테스트 탭 "미리보기" 버튼이 스토어만 열고 화면 무반응 | TestChatView 에 `ExcelPreviewModal`·`DocumentPreviewModal` 마운트 |

### 5.2 User Flow

테스트 탭 입력 → 실행 중 단계 표시(+최종 답변 노드 토큰이 있으면 그 토큰) → 완료 시 답변 마크다운 렌더 → 다운로드 링크 클릭 → JWT 다운로드(채팅과 동일 처리).

### 5.4 Page UI Checklist

#### 스튜디오 테스트 탭
- [ ] 완료 답변의 `[파일](url)` 이 `<a>` 로 보인다
- [ ] 링크 클릭 시 채팅과 같은 방식으로 내려받기
- [ ] 표·목록이 마크다운으로 보인다
- [ ] 실행 중 원시 JSON 이 보이지 않는다
- [ ] 사용자 메시지는 줄바꿈 유지 평문

#### 에이전트 채팅
- [ ] 실행 중 원시 JSON 0회, 단계 표시는 그대로
- [ ] 완료 후 답변·링크 기존과 동일

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| metadata 없음/형식 이상 | 노드 이름 없음 → False(토큰 숨김). ns 만 없으면 최상위로 간주 |
| 답변 노드 없이 종료(supervisor FINISH 직행, 승인 대기 종료, 하위만 실행 후 종료 등) | 실행 중 토큰 0 → `ANSWER_COMPLETED`/완료 시 `stream.answer` 로 표시(허용 결정). 프론트 `stream.answer ?? stream.tokens` 폴백은 tokens 가 비어도 answer 가 있으면 정상 |
| 근거 검사 켜짐 | final_answer·direct_answer 도 INTERNAL 태그 → 실행 중 0 (기존과 동일) |

### 6.1 답변 노드를 거치지 않는 경로 (SC-7 초기 목록, 실측으로 보완)

| 경로 | 근거 | 실행 중 본문 |
|---|---|---|
| supervisor 가 워커 없이 FINISH → `__end__` | `workflow_compiler.py:1462` | 없음 (supervisor 는 원래 INTERNAL) |
| 승인 대기 워커 → END | `:1487` route_after_gated_worker | 없음 → 결정적 안내문 |
| 근거 검사·인용 켜진 final_answer / direct_answer | `:2147·2161·2240` | 없음 (기존과 동일) |
| 생성기 워커(문서·엑셀) 결과 후 final_answer | — | final_answer 토큰만 |

---

## 7. Security Considerations

- PII 원복: 걸러진 호출은 `pii_restorer.feed` 에 들어가지 않으므로 보류 버퍼도 생기지 않는다. `on_chat_model_end` flush 는 해당 run_id 버퍼가 없어 빈 결과 → 이벤트 없음 (T-4 로 고정).
- 하위 에이전트의 도구 결과(종목·공시 원문)가 네트워크로 나가지 않는다 — 노출면 감소.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|---|---|---|
| 단위 | `chat_stream_scope` 판정 | pytest |
| 단위 | `_map_event` 스트림 매핑 | pytest (기존 `test_run_agent_use_case_stream.py` 패턴) |
| 통합(인프로세스) | 실제 중첩 LangGraph 의 metadata 형식 | pytest + GenericFakeChatModel |
| 계약 | 노드 이름 일치 | pytest |
| 컴포넌트 | TestChatView 마크다운 | Vitest + RTL |
| 실런 | 하위 에이전트 보고서 실행 이벤트 | 인프로세스 스크립트 / WS 로그 |
| 화면 | 채팅·테스트 탭 | 브라우저 |

### 8.2 백엔드 테스트 케이스

| ID | 내용 | 기대 |
|---|---|---|
| T-1 | 최상위 `final_answer` (ns `final_answer:abc`) | True |
| T-2 | 최상위 `direct_answer` | True |
| T-3 | 워커 노드 / supervisor / quality_gate / chart_builder | False |
| T-4 | 하위 그래프 안 `direct_answer` (ns `worker_x:abc\|direct_answer:def`) | False |
| T-5 | 실제 부모 그래프 노드 안에서 자식 그래프 `ainvoke`, 양쪽 노드에서 FakeChatModel 스트리밍 → 부모 답변 노드 토큰만 True | 실측으로 ns 형식 확정 |
| T-6 | metadata 없음 / langgraph_node 없음 | False |
| T-7 | ns 없음 + 노드 `final_answer` | True (기존 fixture 호환) |
| T-8 | `_map_event`: 워커 노드 `on_chat_model_stream` → None, final_answer → TOKEN | 매핑 |
| T-9 | PII 원복 켜짐 + 워커 노드 스트림 후 `on_chat_model_end` → 이벤트 없음 | flush 없음 |
| T-10 | 계약: `FINAL_ANSWER_NODE` ∈ `_collect_node_names(...)` 결과, `CHAT_ANSWER_NODES` == {FINAL_ANSWER_NODE, DIRECT_ANSWER_NODE} | 이름 표류 감지 |
| T-11 | 기존 `test_run_agent_use_case_stream.py`·`test_pii_masking_run_agent.py` 무수정 통과 | 회귀 0 |

### 8.3 프론트 테스트 케이스

| ID | 내용 | 기대 |
|---|---|---|
| F-1 | 완료 답변 `[보고서.docx](/api/v1/files/…)` | role=link 로 렌더 |
| F-2 | 완료 답변 마크다운 표 | `table` 렌더 |
| F-3 | 사용자 메시지 `**굵게**` | 문자 그대로(평문) |
| F-4 | 스트리밍 중 liveText 마크다운 렌더 + 커서 표시 | 커서 존재 |
| F-5 | 기존 `TestChatView.test.tsx` 통과 | 회귀 0 |
| F-6 (v0.3) | 실제 산출 경로 링크 클릭 → `downloadGeneratedFile` 호출(F-1 보강), 미리보기 버튼 → 테스트 탭에 마운트된 모달·스토어 열림 | JWT 다운로드·미리보기 동작 |

### 8.4 L3 실런 (module-3)

12-07 구성(부모 문서생성기 + 공시·시세 하위) 또는 로컬 동일 구성 에이전트로 "삼성전자 보고서" 실행:
- 이벤트 로그에서 `agent_token.node_name` 집합 ⊆ {final_answer, direct_answer}
- 토큰 본문에 `"symbol"`·`"rcept_no"`·`"stck_prpr"` 0회
- `ANSWER_COMPLETED` 답변·다운로드 링크 존재
- 화면: 채팅·스튜디오 테스트 탭 (서버 기동은 사용자)

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `is_chat_answer_stream`, `CHAT_ANSWER_NODES`, `FINAL_ANSWER_NODE` | Application (agent_builder 실행 스트림 규칙, LangGraph 메타 형식을 앎) | `idt/src/application/agent_builder/chat_stream_scope.py` |
| 필터 배선 | Application | `run_agent_use_case.py` `_map_chat_stream` |
| TestChatView | Presentation | `idt_front/src/components/agent-builder/TestChatView.tsx` |

domain 에 두지 않는 이유: LangGraph 메타데이터 키(`langgraph_node`, checkpoint_ns)를 해석하므로 프레임워크 지식이 들어간다.

---

## 10. Coding Convention Reference

- 백엔드 테스트: `uv run python -m pytest` (worktree 는 `OPENAI_API_KEY=sk-dummy`)
- 함수 40줄 이하, 설계 참조 주석 `# Design Ref: run-stream-subagent-noise §2.2`
- 프론트: 컴포넌트 파일에서 런타임 상수 export 금지, prettier 일괄 실행 금지, 회귀 `npx vitest run --no-file-parallelism`, 린트는 master 와 비교
- React Compiler 린트 억제 주석 금지

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/application/agent_builder/chat_stream_scope.py          (신규, ~40줄)
idt/src/application/agent_builder/run_agent_use_case.py         (수정: import·필터 2줄·token_acc 제거)
idt/tests/application/agent_builder/test_chat_stream_scope.py   (신규: T-1~7, T-10)
idt/tests/application/agent_builder/test_run_agent_use_case_stream.py (추가: T-8)
idt/tests/application/agent_builder/test_pii_masking_run_agent.py     (추가: T-9)
idt_front/src/components/agent-builder/TestChatView.tsx         (수정)
idt_front/src/components/agent-builder/TestChatView.test.tsx    (추가: F-1~4)
```

### 11.2 Implementation Order

1. [ ] worktree `wt/run-stream-subagent-noise` (branch `fix/run-stream-subagent-noise`), idt_front node_modules junction
2. [ ] T-5 먼저 작성·실행 → checkpoint_ns 실측, 필요 시 §2.2 갱신
3. [ ] T-1~7·T-10 Red → `chat_stream_scope.py` Green
4. [ ] T-8·T-9 Red → `_map_chat_stream` 배선 Green, `token_acc` 제거
5. [ ] 백엔드 회귀(agent_builder·agent_run 묶음)
6. [ ] F-1~4 Red → TestChatView Green, 프론트 회귀·린트 비교
7. [ ] 실런 이벤트 집계 → 화면 확인

### 11.3 Session Guide

#### Module Map

| Module | 내용 | 파일 | 예상 |
|---|---|---|---|
| module-1 | 백엔드 스트림 범위 모듈 + 배선 + 테스트 (T-1~11) | chat_stream_scope.py, run_agent_use_case.py, 테스트 3 | ~150줄 |
| module-2 | 테스트 탭 MarkdownRenderer (F-1~5) | TestChatView.tsx, 테스트 | ~60줄 |
| module-3 | 실런 이벤트 집계·화면 확인, §6.1 경로 목록 보완 | scratchpad 스크립트 | — |

#### Recommended Session Plan

한 세션: module-1 → module-2 → module-3 (`/pdca do run-stream-subagent-noise`). 나눌 경우 `--scope module-1,module-2` 후 서버 재시작 뒤 `--scope module-3`.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-10 | 초안 — C안, 답변 노드 2개(final_answer·direct_answer)+최상위 판정, token_acc 제거, 테스트 탭 MarkdownRenderer | 배상규 |
| 0.2 | 2026-12-10 | Do T-5 실측 반영 — 최상위 판정은 `langgraph_checkpoint_ns` 만 사용(`checkpoint_ns` 대체 삭제) | 배상규 |
| 0.3 | 2026-12-10 | Check Act-1 — metadata dict 가드(G-5), `_token_event` 미사용 인자 제거(G-4), 테스트 탭 미리보기 모달 마운트·F-6(G-3) | 배상규 |
