# new-chat-session-keep Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 화면 실측
>
> **Project**: sangplusbot (idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-04
> **Design Doc**: [new-chat-session-keep.design.md](../02-design/features/new-chat-session-keep.design.md)
> **대상 코드**: master `a36f88c` (PR #234)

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

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 변경 파일 2개, 설계 위치 그대로 |
| Functional | 100% | `autoPickRef`·사용자 행동 3곳·전환 시 재부여·진짜 draft 판정 모두 §2.2 대로 |
| Contract | 100% | outlet context·props·API 변경 없음 |
| Runtime | 100% | T-1~T-6 + 기존 3건 9/9, 화면 SC-6 충족 |
| **Overall** | **100%** | 15 + 25 + 25 + 35 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 처음 목록이 오면 최근 대화 선택 | ✅ | T-1, T-5 |
| SC-2 | 새 대화 후 목록 재조회(내용 변경)에도 유지 | ✅ | T-2(수정 전 실패 확인) |
| SC-3 | 목록 도착 전 새 대화 유지 | ✅ | T-3(수정 전 실패 확인, 화면 재현 경로) |
| SC-4 | 새 대화가 서버 목록에 들어와도 유지 | ✅ | T-4(수정 전 실패 확인) |
| SC-5 | 에이전트 전환 재선택, 딥링크·기존 동작 무회귀 | ✅ | T-6, 기존 F13 3건 |
| SC-6 | 화면: 열자마자 새 대화 → 10초 → 질문 → 새 `conversation_id` | ✅ | §2.1 |
| SC-7 | 테스트·린트·타입 신규 실패 0 | ✅ | 관련 묶음 135/136(실패 1 TC-FE-2 는 master 동일), eslint 변경 파일 0(기존 경고 1 해소), tsc 변경 파일 0 |

### 2.1 화면 실측 (2026-12-04, 수정 코드 반영된 dev 서버)

| 단계 | 결과 |
|------|------|
| `/chatpage` 열자마자 '새 대화' → 10초 | 빈 새 대화 선택 유지(수정 전 같은 순서에서 직전 대화로 바뀜) |
| 질문 "강남 지점 예금 실적의 상반기 합계는 얼마야?" | run `297145c4`, `conversation_id` `a9ccf911` — 이 대화의 run 은 1건 |
| 답변 완료(세션 목록 invalidate) 뒤 | 방금 대화가 선택 유지, 직전 대화로 바뀌지 않음 |
| 입력 토큰 | 27,443 (이전 대화에 이어 쓰던 실측 49~66k) |

---

## 3. 설계 대조

| # | 설계 | 구현 | 상태 |
|---|------|------|:----:|
| §2.2 | `autoPickRef` 'pending'/'used' | `AgentChatLayout.tsx:53` | ✅ |
| §2.2 | 새 대화·대화 선택·딥링크(같은 에이전트/전환) → 'used' | `handleNewChat`·`handleSelectSession`·딥링크 2곳 | ✅ |
| §2.2 | 에이전트 전환 → 'pending' 재부여 | 전환 효과 | ✅ |
| §2.2 | 빈 목록이면 기회 유지, 진짜 draft 만 교체 | 자동 선택 효과 | ✅ |
| §10 | 200줄 이하, 억제 추가 없음, 누락 의존성 채움 | 197줄, 억제 0, deps `[serverSessions, draftSessions, activeSessionId]` | ✅ |
| §8 | T-1~T-7 | 같음(T-2 는 refetch 목록 순서를 바꿔 실제 invalidate 와 같게) | ✅ |

## 4. Gap 목록

Critical·Important·Minor: **없음**.

## 5. 범위 밖 관찰

- **빈 draft 남음**: 페이지를 열 때 만든 빈 '새 대화'가 목록에 남는다(기존 동작, Plan §2.2 범위 밖).
- **outlet `setActiveSessionId` 는 기회를 건드리지 않음**: 지금 호출하는 하위 페이지가 없어 영향 없음. 나중에 하위 페이지가 직접 선택을 바꾸면 `autoPickRef` 도 'used' 로 해야 한다.
- **(다른 기능 결함) 새 대화 첫 턴 값 질문 답변**: 같은 실측 run `297145c4` 에서 `table_compute_worker` 는 강남 예금 합계 7,367 을 정확히 계산했지만(단계 출력), 최종 답변은 위키 미리보기 5행만 인용하고 "미확인"으로 답했다. table-compute-worker 화면 확인은 후속 턴만 했고 "같은 턴에 위키 열람 → 표 계산" 경로는 보지 않았다. 별도 사이클 후보.

## 6. 결론

Match Rate **100%**. SC 7/7. Gap 없음.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 100%, SC 7/7, 범위 밖 관찰 3건 | 배상규 |
