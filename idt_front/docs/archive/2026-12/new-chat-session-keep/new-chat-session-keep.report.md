# new-chat-session-keep Completion Report

> **Summary**: 채팅에서 '새 대화'를 누른 뒤 세션 목록이 다시 오면 직전 대화로 저절로 바뀌던 문제를 고쳤다. 서버 첫 대화 자동 선택을 에이전트마다 1회로 제한하고, 사용자가 고른 대화를 우선한다.
>
> **Project**: sangplusbot (idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Completed
> **PR**: #234 (module-1), #235 (Check)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | new-chat-session-keep |
| 발견 경위 | table-compute-worker 이월 — 화면 실측 두 번 '새 대화'가 직전 대화 `d37ab557` 에 이어 씀 |
| 기간 | 2026-12-04 |
| 변경 규모 | 수정 1파일(`AgentChatLayout.tsx` 189→197줄) + 테스트 6건. 백엔드·API 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | **100%** |
| Success Criteria | **7/7 충족** |
| 반복 | Act 없음 |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | '새 대화'를 누르고 몇 초 뒤 손대지 않아도 직전 대화로 바뀌었다. 그 상태로 보내면 백엔드가 `session_id` 를 그대로 `conversation_id` 로 써서 이전 대화에 이어 붙었고, 이력까지 입력에 들어가 49~66k 토큰이 됐다. |
| **Solution** | 세션 목록이 올 때마다 draft 를 서버 첫 대화로 바꾸던 효과를, 에이전트마다 1회만 쓰는 자동 선택 기회(`autoPickRef`)로 제한했다. 새 대화·대화 선택·딥링크가 먼저 있으면 기회를 쓰지 않고, 서버 목록에 이미 있는 id 는 draft 로 보지 않는다. |
| **Function/UX Effect** | 화면 실측: 열자마자 '새 대화' → 10초 뒤에도 유지 → 질문이 새 `conversation_id`(`a9ccf911`, 그 대화 run 1건)로 저장, 답변 완료 후에도 선택 유지, 입력 27.4k. 처음 열 때 최근 대화 표시·에이전트 전환·딥링크는 그대로. |
| **Core Value** | 새로 시작한 질문이 새 대화로 저장돼 이전 이력이 섞이지 않는다. 화면 실측 조건(새 대화)도 믿을 수 있게 됐다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 처음 목록이 오면 최근 대화 선택 | ✅ | T-1, T-5 |
| SC-2 | 새 대화 후 목록 재조회에도 유지 | ✅ | T-2(수정 전 실패) |
| SC-3 | 목록 도착 전 새 대화 유지 | ✅ | T-3(수정 전 실패, 화면 재현 경로) |
| SC-4 | 첫 메시지 후 같은 대화 유지 | ✅ | T-4(수정 전 실패) |
| SC-5 | 에이전트 전환·딥링크 무회귀 | ✅ | T-6, 기존 F13 3건 |
| SC-6 | 화면: 새 `conversation_id` | ✅ | run `297145c4` → `a9ccf911`(run 1건) |
| SC-7 | 테스트·린트·타입 신규 실패 0 | ✅ | 관련 135/136(TC-FE-2 master 동일 실패), eslint 변경 파일 0(기존 경고 1 해소), tsc 변경 파일 0 |

**Success Rate: 7/7.**

## 1.5 Decision Record Summary

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 사용자가 고른 대화 유지, 처음 열 때 최근 대화는 현행 유지 | Plan | ✅ | 체감 동작 변화 없이 결함만 제거 |
| 검증 = 단위 + 화면 재현 | Plan | ✅ | 수정 전 화면 재현 → 같은 순서로 수정 후 확인 |
| C안: 자동 선택 기회 ref 1개 | Design | ✅ | 1파일, outlet context·props 무변경 |
| 진짜 draft = draftSessions 에 있고 서버 목록에 없음 | Design §2.2 | ✅ | 첫 메시지 후 선택이 풀리던 잠재 경로(T-4)도 막음 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | `idt_front/docs/01-plan/features/new-chat-session-keep.plan.md` |
| Design | `idt_front/docs/02-design/features/new-chat-session-keep.design.md` |
| Check | `idt_front/docs/03-analysis/new-chat-session-keep.analysis.md` |
| Report | 이 문서 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01 | 자동 선택 1회 | ✅ |
| FR-02 | 사용자 선택 유지 | ✅ |
| FR-03 | 첫 메시지 후 유지 | ✅ |
| FR-04 | 에이전트 전환·딥링크 무변경 | ✅ |

### 3.2 Non-Functional

| 항목 | 결과 |
|------|------|
| 컴포넌트 200줄 이하 | 197줄 |
| 린트 억제 추가 | 0 (오히려 기존 exhaustive-deps 경고 해소) |

### 3.3 Deliverables

| 구분 | 위치 |
|------|------|
| 컴포넌트 | `src/components/layout/AgentChatLayout.tsx` |
| 테스트 | `src/components/layout/AgentChatLayout.test.tsx` (T-1~T-6) |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 | 다음 |
|------|------|------|
| 새 대화 첫 턴 값 질문 답변 | run `297145c4`: `table_compute_worker` 는 강남 예금 합계 7,367 을 계산했지만 최종 답변이 무시하고 위키 미리보기 5행만 인용해 "미확인". table-compute-worker 는 후속 턴만 화면 확인했었음 | 별도 사이클 1순위 |
| 빈 draft 남음 | 페이지를 열 때 만든 빈 '새 대화'가 목록에 남음(기존 동작) | 요청 시 |
| outlet `setActiveSessionId` | 하위 페이지가 직접 선택을 바꾸면 `autoPickRef` 를 건드리지 않음(현재 호출자 없음) | 하위 페이지에서 쓰게 될 때 |
| 배포 | idt_front 만, 설정·마이그레이션 없음 | 다음 배포 |

## 5. Quality Metrics

| 축 | 결과 |
|----|:----:|
| Structural | 100% |
| Functional | 100% |
| Contract | 100% |
| Runtime | 100% |
| **Overall** | **100%** |

## 6. Lessons Learned

### 6.1 Keep
- 계획 전에 화면에서 결함을 직접 재현해 원인 후보(효과 한 곳)를 사실로 좁혔다.
- 테스트의 재조회는 "같은 데이터"가 아니라 "내용이 바뀐 목록"으로 만들었다. TanStack Query 는 같은 데이터면 배열 참조를 유지해 효과가 돌지 않으므로, 같은 데이터로는 결함이 재현되지 않는다(T-2 첫 작성이 통과해 버린 이유).

### 6.2 Problem
- 두 사이클 동안 화면 실측이 이 결함 위에서 진행됐다(이전 대화 이력이 섞인 입력 토큰 수치).

### 6.3 Try
- 화면 실측의 첫 run 마다 `conversation_id` 가 새 값인지 DB 로 먼저 확인한다.
- 기능의 화면 확인은 "새 대화 첫 턴"과 "후속 턴"을 모두 포함한다(이번에 드러난 표 계산 답변 결함).

## 7. Next Steps

- [ ] `/pdca archive new-chat-session-keep`
- [ ] worktree `wt/new-chat-session-keep`(node_modules junction 먼저 제거)·브랜치 정리
- [ ] 새 대화 첫 턴 값 질문 답변 결함 Plan

## 8. Changelog

### v1.0.0 (2026-12-04)
- **Fixed**: '새 대화'가 세션 목록 재조회(첫 로드 지연·답변 완료·작업 완료) 때 직전 대화로 바뀌던 문제

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-04 | 완료 보고서 — 100%, SC 7/7 | 배상규 |
