# new-chat-session-keep Planning Document

> **Summary**: 채팅에서 '새 대화'를 누른 뒤 세션 목록이 다시 오면 직전 대화로 저절로 바뀌는 문제를 고친다. 서버 첫 대화 자동 선택은 에이전트마다 처음 한 번만 하고, 사용자가 고른 대화는 유지한다.
>
> **Project**: sangplusbot (idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | '새 대화'를 누르고 몇 초 뒤, 사용자가 아무것도 하지 않아도 직전 대화로 바뀐다. 그 상태로 보내면 질문이 이전 대화(`conversation_id`)에 이어 붙어 이력까지 입력에 들어간다(실측 49~66k 토큰). |
| **Solution** | `AgentChatLayout` 의 "세션 목록이 오면 새 대화를 서버 첫 대화로 바꾸는" 효과를 에이전트마다 처음 목록이 왔을 때 한 번만, 그리고 사용자가 아직 고르지 않았을 때만 실행한다. |
| **Function/UX Effect** | 새 대화는 목록 재조회(첫 로드 지연, 답변 완료 후 갱신, 작업 완료 후 갱신)에도 그대로 남고, 첫 메시지를 보내면 같은 id 로 서버 대화가 된다. 처음 열 때 최근 대화를 보여주는 동작은 그대로다. |
| **Core Value** | 사용자가 새로 시작한 대화가 새 대화로 저장된다. 이전 대화가 섞이지 않아 답변 정확도와 토큰 비용이 예측 가능해진다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 새 대화가 이전 대화로 바뀌어 질문이 이전 이력에 이어 붙음 |
| **WHO** | 에이전트 채팅 사용자(P1·P2), 화면 실측을 하는 개발자 |
| **RISK** | ① 처음 열 때 최근 대화 자동 선택이 사라짐 ② 딥링크·에이전트 전환 동작 변경 ③ 첫 메시지 후 서버 대화로 넘어갈 때 선택이 풀림 |
| **SUCCESS** | 새 대화 후 목록 재조회에도 유지, 첫 메시지 뒤 같은 대화 유지, 처음 열면 최근 대화, 화면 재현에서 DB `conversation_id` 가 새 값 |
| **SCOPE** | idt_front `AgentChatLayout` 한 곳(+테스트). 백엔드·API 변경 없음 |

---

## 1. Overview

### 1.1 Background (코드·화면으로 확인한 사실, master `4e9d076`)

- `AgentChatLayout.tsx:104-111` 효과: `serverSessions` 가 바뀔 때마다, 지금 고른 세션이 draft 이면 `serverSessions[0]` 으로 바꾼다. 의존성은 `serverSessions` 하나다.
- `serverSessions` 는 `useAgentSessions`(staleTime 60초) 결과이며 다음 때 다시 온다: 처음 로드, 답변 완료(`ChatPage` 400행 `invalidateQueries(agentHistory)`), 백그라운드 작업 완료(250행), 에이전트 전환.
- 화면 재현(2026-12-04): `/chatpage` 를 열고 바로 '새 대화' → 4초 뒤에는 새 대화가 선택돼 있다가, 이후 손대지 않았는데 직전 대화 "대출 실적 합계가 가장 큰 지점은…"(메시지 10개)으로 바뀜.
- 백엔드는 `session_id` 를 그대로 `conversation_id` 로 쓴다(`run_agent_use_case.py:1025`). 그래서 프론트 선택이 바뀌면 이전 대화에 이어 쓴다.
- 관측 이력: followup-reinjection-trim 재실측·table-compute-worker 화면 실측에서 두 번 `d37ab557` 에 이어 씀.

### 1.2 Related
- background-jobs(딥링크 `?agentId=&sessionId=`), sidebar-agent-list(에이전트 전환 리셋)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 서버 첫 대화 자동 선택은 에이전트마다 세션 목록이 처음 비어 있지 않게 왔을 때 한 번만
- [ ] FR-02 사용자가 '새 대화'를 누르거나 대화를 고른 뒤에는 목록 재조회가 선택을 바꾸지 않음(자동 선택 전이라도)
- [ ] FR-03 draft 에서 첫 메시지를 보내 서버 대화가 되면 같은 id 가 계속 선택됨
- [ ] FR-04 에이전트 전환 시 새 draft + 자동 선택 1회 기회 다시 부여, 딥링크 세션 선택은 그대로

### 2.2 Out of Scope
- 처음 열 때 새 대화로 시작하는 동작 변경(현행 유지: 최근 대화)
- 백엔드 세션·대화 API
- 빈 draft 정리, 세션 목록 정렬

---

## 3. Requirements

| ID | 요구 | Priority |
|----|------|:--------:|
| FR-01 | 자동 선택 1회 | High |
| FR-02 | 사용자 선택 유지 | High |
| FR-03 | 첫 메시지 후 유지 | High |
| FR-04 | 에이전트 전환·딥링크 무변경 | High |

### 3.1 Non-Functional
- 컴포넌트 200줄 이하 유지, 상태 추가는 ref 또는 로컬 state 최소, React Compiler 린트 억제 추가 금지(기존 억제 1줄 외)

---

## 4. Success Criteria

- [ ] SC-1 단위: 처음 목록이 오면 최근 대화(첫 서버 세션)가 선택된다
- [ ] SC-2 단위: '새 대화' 후 목록이 다시 와도(새 배열) 새 대화가 선택돼 있다
- [ ] SC-3 단위: 목록 로드 전에 '새 대화'를 누르면 목록이 와도 새 대화가 유지된다(오늘 재현 경로)
- [ ] SC-4 단위: 새 대화 id 가 서버 목록에 들어와도(첫 메시지 후) 그 id 가 선택돼 있다
- [ ] SC-5 단위: 에이전트 전환 시 다시 한 번 자동 선택, 딥링크는 해당 세션 선택(기존 테스트 무회귀)
- [ ] SC-6 화면: 위키 시연 에이전트에서 열자마자 '새 대화' → 10초 대기 → 질문 1개 → DB `ai_run.conversation_id` 가 기존 대화들과 다른 새 값
- [ ] SC-7 idt_front 관련 테스트·린트·타입 검사 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | 대응 |
|------|------|
| 처음 열 때 최근 대화가 안 뜸 | SC-1 로 고정 |
| 딥링크·에이전트 전환 깨짐 | 기존 경로 그대로 두고 SC-5 |
| 목록 첫 응답이 빈 배열 | 비어 있으면 자동 선택 기회를 소모하지 않음(그 사이 사용자 선택이 있으면 그것이 우선) |
| 린트 억제로 오류 가림 | 메모리 교훈: 억제 추가 대신 의존성 정리 |

## 6. Impact Analysis

| 영역 | 변경 |
|------|------|
| `components/layout/AgentChatLayout.tsx` | 자동 선택 효과에 "1회·사용자 미선택" 조건 |
| `components/layout/AgentChatLayout.test.tsx` | SC-1~5 테스트 추가 |

## 7. Architecture Considerations
- 조건을 ref(자동 선택 완료·사용자 선택 여부)로 둘지, 선택 출처를 state 로 둘지 Design 에서 결정.

## 8. Convention Prerequisites
- TDD(Vitest+RTL+MSW), 프론트 회귀는 `--no-file-parallelism` 재실행 허용, prettier 일괄 실행 금지.

## 9. Next Steps
- `/pdca design new-chat-session-keep`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 화면 재현으로 원인 확인, 사용자 선택 유지·처음 열 때 최근 대화 유지 | 배상규 |
