# new-chat-session-keep Design Document

> **Summary**: `AgentChatLayout` 에 에이전트마다 한 번 쓰는 "자동 선택 기회"를 두어, 서버 첫 대화 자동 선택이 사용자가 고른 대화(새 대화 포함)를 덮지 않게 한다.
>
> **Project**: sangplusbot (idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **Planning Doc**: [new-chat-session-keep.plan.md](../../01-plan/features/new-chat-session-keep.plan.md)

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

### 1.1 Design Goals
- 서버 첫 대화 자동 선택은 "아직 아무도 고르지 않았을 때, 에이전트마다 한 번".
- 사용자 행동(새 대화, 대화 선택, 딥링크)이 자동 선택보다 항상 우선.
- 바꾸는 곳은 자동 선택 효과와 사용자 행동 핸들러뿐. 외부 계약(outlet context·props) 무변경.

### 1.2 Design Principles
- 렌더에 영향을 주지 않는 플래그는 ref 로(재렌더 없음).
- 새 린트 억제를 추가하지 않는다(React Compiler 억제 함정).

---

## 2. Architecture

### 2.0 Architecture Comparison

| 안 | 내용 | 변경 | 선택 |
|----|------|------|:----:|
| A | '새 대화'로 만든 draft id 만 보호 | 최소 | |
| B | 선택 상태를 `useActiveSession` 훅(순수 reducer)으로 분리 | 3파일, 딥링크·전환 코드 이동 | |
| **C** | **에이전트마다 1회 쓰는 자동 선택 기회(ref)** | **1파일 ~15줄 + 테스트** | ✅ |

A 는 "목록 로드 전에 기존 대화를 고른 경우"가 남는다. B 는 이번 결함 대비 이동이 크다.

### 2.1 현재 흐름과 결함

```
mount → draft D0 선택
serverSessions 변경(처음 로드·답변 완료 invalidate·작업 완료 invalidate·에이전트 전환)
  └─ 효과: 선택이 draft 이면 → serverSessions[0] 선택   ← 매번 실행 (결함)
```

### 2.2 바뀐 흐름

```
autoPickRef = 'pending'                (mount, 에이전트 전환 시 다시 'pending')
사용자 행동(handleNewChat / handleSelectSession / 딥링크 선택) → autoPickRef = 'used'
serverSessions 변경
  └─ 효과: autoPickRef === 'pending' && serverSessions.length > 0
            && 선택이 '진짜 draft'(draftSessions 에 있고 서버 목록에 없음)
         → serverSessions[0] 선택, autoPickRef = 'used'
```

- 첫 응답이 빈 배열이면 기회를 쓰지 않는다(처음 대화하는 사용자는 draft 유지).
- 선택 id 가 서버 목록에 이미 있으면 draft 로 보지 않는다(첫 메시지 후 서버 대화가 된 경우, SC-4).

---

## 3. Data Model

변경 없음. 로컬 ref 1개:

```ts
// 'pending' = 아직 자동 선택도 사용자 선택도 없음, 'used' = 둘 중 하나가 일어남
const autoPickRef = useRef<'pending' | 'used'>('pending');
```

## 4. API Specification

변경 없음.

---

## 5. UI/UX Design

화면 요소 변경 없음. 동작만:

| 상황 | 전 | 후 |
|------|----|----|
| 처음 열고 아무것도 안 함 | 최근 대화 | 최근 대화 |
| 처음 열고 목록 도착 전 '새 대화' | 목록 도착 후 최근 대화로 바뀜 | 새 대화 유지 |
| 대화 중 '새 대화' 후 답변 완료·작업 완료로 목록 갱신 | 최근 대화로 바뀔 수 있음 | 새 대화 유지 |
| 새 대화에서 첫 메시지 → 목록 갱신 | (선택이 draft 로 남아) 첫 서버 대화로 바뀔 수 있음 | 같은 대화 유지 |
| 에이전트 전환 | 새 draft → 목록 오면 최근 대화 | 같음 |
| 딥링크 `?agentId=&sessionId=` | 해당 세션 | 같음 |

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 세션 목록 조회 실패 | 기존대로 패널 오류·재시도. 기회는 'pending' 으로 남고 재시도 성공 시 1회 사용 |
| 빈 목록 | 기회 유지, draft 유지 |

---

## 7. Security Considerations

해당 없음(선택 상태만 변경).

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위/통합 | `AgentChatLayout` 선택 동작 | Vitest + RTL + MSW (기존 `AgentChatLayout.test.tsx`) |
| 화면 | 위키 시연 에이전트 | Chrome + DB `ai_run.conversation_id` |

### 8.2 Test Cases

테스트 Probe 는 outlet context 의 `activeSessionId`·`handleNewChat`·`refetchSessions`·`setActiveSessionId` 를 노출한다. 세션 목록은 MSW `*/api/v1/conversations/agents/:agentId/sessions` 를 테스트마다 덮어쓴다(지연 응답·두 번째 응답 변경). `authStore` 에 user 를 넣어 쿼리를 켠다.

| ID | 시나리오 | 기대 | SC |
|----|---------|------|----|
| T-1 | 목록 [s1, s2] 도착 | 선택 = s1 | SC-1 |
| T-2 | 도착 후 '새 대화' → `refetchSessions()`(같은 목록 새 배열) | 선택 = 새 draft id | SC-2 |
| T-3 | 목록 응답을 지연시키고 도착 전에 '새 대화' → 응답 도착 | 선택 = 새 draft id | SC-3 |
| T-4 | '새 대화'(id=D) → 목록이 [D, s1] 으로 바뀌어 재조회 | 선택 = D | SC-4 |
| T-5 | 목록 [] → 선택 = 처음 draft; 이후 목록 [s1] 재조회 | 선택 = s1 (기회 남아 있음) | SC-1 보조 |
| T-6 | 에이전트 전환(a1→a2) 후 a2 목록 [t1] | 선택 = t1 | SC-5 |
| T-7 | 기존 F13 테스트 3건 | 무회귀 | SC-5·7 |

딥링크는 기존 경로를 건드리지 않으므로 별도 테스트를 늘리지 않고 핸들러에서 `autoPickRef='used'` 만 추가한다(T-7·전체 회귀로 확인).

---

## 9. Clean Architecture

프론트 레이아웃 컴포넌트 내부 변경. 레이어 이동 없음.

## 10. Coding Convention Reference

- 컴포넌트 200줄 이하(현재 189줄 → ~200 이내), Design Ref 주석 1줄.
- `useEffect` 의존성은 실제 읽는 값(`serverSessions`, `draftSessions`, `activeSessionId`)으로 채운다. 기존 효과의 누락 의존성도 이 기회에 채운다(억제 추가 금지).

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt_front/src/components/layout/
├── AgentChatLayout.tsx        (수정)
└── AgentChatLayout.test.tsx   (테스트 추가)
```

### 11.2 Implementation Order

1. [ ] T-1~T-6 테스트 작성 → T-2·T-3·T-4 실패 확인(Red)
2. [ ] `autoPickRef` 추가, 에이전트 전환 효과에서 'pending' 재설정, 딥링크 선택 시 'used'
3. [ ] `handleNewChat`·`handleSelectSession` 에서 'used'
4. [ ] 자동 선택 효과 조건 교체(§2.2) — 진짜 draft 판정은 `draftSessions` 에 있고 `serverSessions` 에 없음
5. [ ] 관련 테스트·린트(변경 파일)·타입 검사

### 11.3 Session Guide

| Module | Scope key | 내용 | 예상 |
|--------|-----------|------|------|
| 레이아웃 수정 + 테스트 | `module-1` | 11.2 의 1~5 | 1 세션 |
| 화면 실측 | `module-2` | SC-6: 열자마자 '새 대화' → 10초 → 질문 → DB `conversation_id` 새 값, 그리고 답변 완료 후에도 새 대화 유지 | 사용자 프론트 재시작 후 |

권장: `/pdca do new-chat-session-keep --scope module-1` → PR 머지 → 화면 실측(module-2).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — C안(자동 선택 기회 ref 1개), T-1~T-7 | 배상규 |
