# sidebar-agent-folders Completion Report

> **Summary**: 채팅 사이드바 에이전트 목록을 즐겨찾기 · 사용자 폴더 · 그 외로 나누고, 20개에서 잘리던 목록을 전부(상한 500) 보여 준다. 정리 상태는 DB에 사용자별로 저장한다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Completed (Match Rate 99.8%)
> **Branch**: `feature/sidebar-agent-folders` — base origin/master `bb986c9`, 커밋 7개(`a3f9d27`~`7033b99`), 미push

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| 기능 | 사이드바 즐겨찾기·폴더·전체 표시 |
| 기간 | 2026-11-30 (Plan → Design → Do 6모듈 → Check) |
| 규모 | 백엔드 38파일, 프론트 27파일, 마이그레이션 V107 |
| 설계안 | Option C — 새 모듈 `agent_folder` + 사이드바 전용 조회, 기존 `/agents/my` 무변경 |

### 1.2 Results Summary

| 지표 | 결과 |
|------|------|
| Match Rate | 98.8% → 보완 후 **99.8%** |
| Success Criteria | **8/8** |
| L1 API | 6/6 |
| 화면 확인 | SC-1~4, 768·375px 통과 / 결함 1건 발견·수정 |
| 회귀 | pytest 55·vitest 10·tsc 212 — 모두 master 상시 실패와 동일(신규 0) |

### 1.3 Value Delivered

| 관점 | 내용 |
|------|------|
| **Problem** | 사이드바가 `/agents/my` 첫 페이지(20개)만 받아 오래된 에이전트가 사라졌고, 고정은 구독 에이전트에만 저장돼 화면에서 켤 방법도 없었다. 로컬 사용자 기준 51개 중 31개가 보이지 않았다. |
| **Solution** | 사용자별 즐겨찾기·폴더·폴더 소속 테이블(V107)과 사이드바 전용 조회(`GET /agents/my/sidebar`, 조회 5회 고정)를 추가하고, 항목·폴더 ⋯ 메뉴로 정리하게 했다. 구독 해지·삭제·자동 포크 때 정리 행이 따라가도록 기존 유스케이스 3개에 연결했다. |
| **Function/UX Effect** | 51개 전부 표시, 즐겨찾기 → 폴더(이름순) → 그 외 순서, 이름·설명 검색, 한 에이전트를 여러 폴더에, 폴더 삭제 시 에이전트는 그대로. 새로고침·다른 브라우저에서도 같은 상태. |
| **Core Value** | 에이전트 소유자(P2)가 업무 단위로 에이전트를 정리해 두고 찾는 시간을 줄인다. 스토어 탭 등 기존 화면은 그대로 둔 채 사이드바만 바꿨다. |

## 1.4 Success Criteria Final Status

| # | 기준 | 결과 | 근거 |
|---|------|:----:|------|
| SC-1 | 25개 이상 전부 표시 | ✅ | 화면 51개(이전 20), F5·AgentChatLayout 테스트(25개) |
| SC-2 | 새로고침·다른 브라우저 유지 | ✅ | 화면 확인(새로고침 후 즐겨찾기·폴더 체크 유지), DB 저장 |
| SC-3 | 여러 폴더 표시, 즐겨찾기 우선 | ✅ | 화면 확인 + `sidebarGroups.test.ts` |
| SC-4 | 폴더 삭제 시 손실 0 | ✅ | 화면 확인(51 유지), L1-5, F11 |
| SC-5 | 해지·삭제 후 행 정리 | ✅ | `test_agent_placement_hooks.py`, 조회 필터 B10 |
| SC-6 | 51번째·31자·같은 이름 422 | ✅ | L1-3, 앱 스모크, 유스케이스 테스트 |
| SC-7 | 스토어 탭·게시 모달 무변경 | ✅ | 계약 테스트, L1-6(`/agents/my` 20개·필드 불변) |
| SC-8 | `is_pinned=1` → 즐겨찾기 복사 | ✅ | 로컬 DB 트랜잭션 검증 후 롤백 (실데이터 0건이라 임시 행 사용) |

**8/8 충족**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|------|------|:------:|------|
| Plan | 신규 테이블 3개, `is_pinned`는 값만 복사·컬럼 유지 | ✅ | 롤백 여지 유지, 기존 `/my` 응답과 값 일치 |
| Plan | 폴더 1단계·다중 소속, 즐겨찾기 우선 표시 | ✅ | 규칙을 순수 함수 하나(`buildSidebarGroups`)에 모아 테스트 10건으로 고정 |
| Plan | 전체 로드(500) + 클라이언트 검색 | ✅ | 501건 조회로 잘림 감지 |
| Plan | ⋯ 메뉴, D&D·수동 정렬 제외 | ✅ | `sort_order` 컬럼만 예약 |
| Design | Option C, `/my` 무변경 | ✅ | 기존 구독별 무거운 조회를 피하고 스토어 탭 회귀 0 |
| Design | 자동 포크 시 즐겨찾기·폴더를 포크로 이동 | ✅ | 이미 포크를 가진 구독자는 그 포크로 |
| Design | PATCH 구독을 즐겨찾기로 연결 | ✅ | 화면에서 쓰지 않던 `useTogglePin` 삭제 |
| Do | 변경 6가지(D-1~D-6) | — | Design v0.2 §13에 기록 |

## 2. Related Documents

| 문서 | 경로 |
|------|------|
| Plan | `docs/01-plan/features/sidebar-agent-folders.plan.md` |
| Design (v0.2) | `docs/02-design/features/sidebar-agent-folders.design.md` |
| Analysis (v0.2) | `docs/03-analysis/sidebar-agent-folders.analysis.md` |

## 3. Completed Items

### 3.1 Functional Requirements

FR-01 ~ FR-17 전부 완료. 근거는 Analysis §2·§4.

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|------|------|
| 조회 수 고정 | 사이드바 조회 5회(에이전트 수 무관) — 테스트로 고정, reader는 1쿼리 |
| 낙관적 갱신·실패 시 되돌림 | 즐겨찾기·폴더 지정·폴더 삭제 — 훅 테스트 |
| 보안 | 모든 변경은 `user_id` 범위, 타 사용자 자원은 404 — L1-4 |
| 접근성 | ⋯ 메뉴 키보드 열기·Escape·포커스 복귀, `menuitemcheckbox` — F9 |
| 호환 | `/agents/my` 응답 필드·페이지 크기 불변 — 계약 테스트 |

### 3.3 Deliverables

| 구분 | 내용 |
|------|------|
| DB | `V107__create_agent_folder_and_favorite.sql` (로컬 적용됨) |
| 백엔드 | `domain/agent_folder`, `application/agent_folder`(유스케이스 4 + 정리 서비스), `infrastructure/agent_folder`(저장소 2 + reader), `api/routes/agent_library_router.py`(엔드포인트 7), `main.py` DI, 기존 유스케이스 3개 선택 주입 |
| 프론트 | 타입·서비스·훅(6개)·그룹 함수, `AgentList` 재구성, ⋯ 메뉴 2종, 폴더 이름 입력, 메뉴 팝오버, `layoutStore` 키 교체, `AgentChatLayout` 교체 |
| 테스트 | 백엔드: 도메인·SQLite 실세션 저장소·유스케이스·라우터·계약. 프론트: 그룹 함수·훅(MSW)·AgentList 통합 31건·팝오버 위치·레이아웃 |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 |
|------|------|
| 배포 의존성 위키·SOT API 목록 갱신 | 위키는 `/wiki update` 명시 호출 시에만 갱신(루트 규칙). 내용: **V107 미적용 시 사이드바뿐 아니라 구독 해지·PATCH 구독도 실패** |
| 운영 배포 시 V107 적용 | 운영 Flyway. V106은 master에 이미 있어 순서 문제 없음 |
| 드래그 앤 드롭, 수동 정렬 | Plan에서 범위 밖 |
| 기존 `ListMyAgentsUseCase` 구독별 개별 조회 | 범위 밖(보고만) |
| 메뉴 2종 전용 테스트 파일 | 통합 테스트로 수용(G-2) |

### 4.2 Cancelled/On Hold

없음.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | 점수 |
|----|:----:|
| Structural | 100% |
| Functional | 99% |
| Contract | 100% |
| Runtime | 100% |
| **Overall** | **99.8%** |

### 5.2 Resolved Issues

| 문제 | 발견 | 해결 |
|------|------|------|
| ⋯ 메뉴가 화면 아래로 잘림(bottom 842 > 735) | 화면 확인 | 아래 공간 부족 시 위로 펼침 + 테스트 3건 (`d6b95b8`) |
| 메뉴·폴더 제목이 낙관적 갱신으로 사라지면 실패 안내·접힘 키 정리가 안 됨 | AgentList 테스트 | 변경 훅을 항상 마운트된 AgentList로 이동 |
| 폴더 지정으로 항목이 그룹을 옮기면 메뉴가 닫힘 | 설계 검토 | 메뉴를 AgentList가 하나만 띄움 |
| 스토어에서 구독해도 사이드바가 안 바뀜(기존 문제) | Do 중 코드 확인 | 스토어 훅에 `agent.all` 무효화 |
| 에이전트를 새로 만들어도 사이드바가 안 바뀜(기존 문제) | Design 중 코드 확인 | 생성·삭제 훅에 무효화 |
| MSW 시드가 테스트 상수를 오염 | 전체 실행에서만 실패 | 시드 시 객체 복사 |
| 채팅 헤더 자동 테스트 없음(G-1) | Check | 테스트 3건, 20개 제한을 되살리면 실패함을 확인 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 저장소를 SQLite 실세션으로 테스트하고, 같은 코드를 로컬 MySQL에서 트랜잭션 롤백 스모크로 한 번 더 돌렸다. 대소문자 무시 중복(콜레이션)과 savepoint 동작을 실제 DB로 확인했다.
- 그룹 규칙을 순수 함수 하나로 모아 UI 테스트가 단순해졌다.
- 회귀 판정을 건수가 아니라 실패 목록 대조로 했다(pytest·vitest·tsc 모두).
- 화면 확인에서 테스트가 못 잡은 결함(메뉴 잘림)을 찾았다.

### 6.2 What Needs Improvement (Problem)

- 독립 검토용 gap-detector가 보고서 본문을 돌려주지 않았다(요약 한 줄만, 재요청도 실패). 정적 대조를 직접 했다.
- jsdom 테스트는 화면 크기를 다루지 않아 메뉴 잘림을 못 잡았다.
- 낙관적 갱신 + 언마운트 조합에서 `mutate` 콜백이 불리지 않는 점을 처음 설계에서 놓쳤다.
- 화면 확인 중 사용자가 같은 Chrome에서 직접 조작해 상태가 섞였다 — 예상 밖 상태면 먼저 물어보는 것으로 해결.

### 6.3 What to Try Next (Try)

- 낙관적 갱신으로 자신이 사라질 수 있는 컴포넌트에서는 변경 훅을 상위(항상 마운트)로 두는 것을 설계 단계 체크 항목으로.
- 포털 메뉴는 처음부터 위아래 펼침을 기본으로.
- 서브에이전트에는 Write 가능한 타입으로 파일 출력을 지시하거나, 정적 대조는 직접 수행.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- Do 단계 화면 확인을 Check 이전 필수 단계로 둔 것이 효과적이었다(결함 1건 발견).
- 모듈 경계에서 tsc가 깨지는 순서 문제(D-1)는 Design의 모듈 맵 작성 시 "어떤 파일이 어떤 키·타입을 쓰는지"까지 보고 나누면 피할 수 있다.

### 7.2 Tools/Environment

- worktree 백엔드는 메인 venv python 전체 경로로 기동(시스템 python에는 uvicorn이 없음). 메모리에 레시피 기록.
- master vite가 5173을 잡고 있으면 worktree vite가 5174로 밀려 CORS로 막힌다.

## 8. Next Steps

### 8.1 Immediate

1. 브랜치 push 및 PR 생성 (사용자 승인 후)
2. 머지 후 `/wiki update`로 배포 의존성(V107)·SOT API 목록 갱신
3. `/pdca archive sidebar-agent-folders`

### 8.2 Next PDCA Cycle 후보

- 드래그 앤 드롭 정리, 폴더·에이전트 수동 정렬(`sort_order` 사용)
- 기존 `/agents/my` 구독별 개별 조회 개선

## 9. Changelog

### v1.0.0 (2026-11-30)

**Added**
- 사이드바 즐겨찾기·사용자 폴더(다중 소속)·검색·500개까지 전체 표시
- `GET /api/v1/agents/my/sidebar`, `PUT·DELETE /agents/{id}/favorite`, `PUT /agents/{id}/folders`, `POST·PATCH·DELETE /agent-folders`
- Flyway V107

**Changed**
- `PATCH /agents/{id}/subscribe`의 `is_pinned`가 즐겨찾기를 바꾼다(요청·응답 모양 동일)
- 구독 해지·에이전트 삭제·자동 포크 시 즐겨찾기·폴더 소속을 정리·이동
- 에이전트 생성·삭제, 스토어 구독·해지·포크 후 사이드바 갱신

**Removed**
- 사이드바 출처 그룹(고정됨/내 에이전트/구독/포크) → 항목 배지로 대체
- 화면에서 쓰지 않던 `useTogglePin`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-11-30 | 완료 보고서 | 배상규 |
