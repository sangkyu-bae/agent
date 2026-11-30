# sidebar-agent-folders Analysis Report

> **Analysis Type**: Gap Analysis (Design vs Implementation) + Runtime Verification
>
> **Project**: sangplusbot (Agent Builder)
> **Analyst**: 배상규 (Claude 보조)
> **Date**: 2026-11-30
> **Design Doc**: [sidebar-agent-folders.design.md](../02-design/features/sidebar-agent-folders.design.md)
> **Branch**: `feature/sidebar-agent-folders` (base origin/master `bb986c9`, 커밋 6개 `a3f9d27`~`d6b95b8`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 사이드바가 20개까지만 보여 주고 정리 수단이 없어, 에이전트가 늘면 찾을 수 없다 |
| **WHO** | 에이전트를 여러 개 만들거나 구독한 사용자(P2 KB 운영자·에이전트 소유자 중심) |
| **RISK** | `/agents/my` 기본 동작 변경 시 스토어 "내 에이전트" 탭 페이지네이션이 깨짐 → 사이드바 전용 조회를 분리하고 기존 엔드포인트는 그대로 둔다 |
| **SUCCESS** | 에이전트 21개 이상에서 전부 표시, 즐겨찾기·폴더 지정이 새로고침·다른 브라우저에서 유지, 폴더 삭제 시 에이전트 손실 0 |
| **SCOPE** | 백엔드(V107 마이그레이션 · 도메인 · API) → 프론트(타입·서비스·훅 · 사이드바 그룹 · ⋯ 메뉴 · 검색) |

---

## Strategic Alignment Check

PRD 없음(Plan에서 시작). Plan의 문제 정의 기준으로 판단한다.

| 요소 | 기대 | 상태 |
|------|------|:----:|
| 핵심 문제 | 20개 잘림 해소 + 정리 수단 | ✅ 로컬 사용자 7의 51개 전부 표시, 즐겨찾기·폴더 동작 |
| 대상 사용자 | 에이전트를 많이 가진 P2 | ✅ 소유·포크·구독 모두 같은 방식으로 정리 |
| 위험 회피 | `/agents/my` 무변경 | ✅ 응답 필드·페이지 크기 그대로 (계약 테스트 + L1-6) |

### Success Criteria Status

| # | Criteria (Plan §4.1) | Status | Evidence |
|---|---------------------|:------:|----------|
| SC-1 | 25개 이상에서 전부 표시 | ✅ | 화면 확인: 51개 렌더(이전 20개). `AgentList.test.tsx` F5(25개), `test_get_sidebar_library_use_case.py` 25개·조회 5회 |
| SC-2 | 즐겨찾기가 새로고침·다른 브라우저에서 유지 | ✅ | 화면 확인: 새로고침 후 즐겨찾기 2·폴더 체크 유지. DB 저장이라 브라우저 무관 |
| SC-3 | 폴더 2개 소속 → 둘 다 표시, 즐겨찾기 켜면 즐겨찾기에만 | ✅ | 화면 확인(두 폴더 각 1 → 즐겨찾기 켠 뒤 폴더 0·즐겨찾기 2, 안내 문구). `sidebarGroups.test.ts` F1·F2 |
| SC-4 | 폴더 삭제 시 에이전트 수 불변, 소속 없으면 그 외 | ✅ | 화면 확인: 확인 대화상자 → 삭제 후 51개 유지. L1-5, `AgentList.test.tsx` F11 |
| SC-5 | 구독 해지·에이전트 삭제 후 행이 남지 않고 표시 안 됨 | ✅ | `test_agent_placement_hooks.py`(해지·자동 포크 이동·삭제 순서), `test_placement_service.py`, 조회 필터 B10 |
| SC-6 | 51번째·31자·같은 이름 → 422 + 사유 | ✅ | L1-3(31자 422), 앱 스모크(대소문자만 다른 이름 422), `test_folder_use_cases.py` 51번째 |
| SC-7 | 스토어 탭·게시 모달 기존 동작 | ✅ | `test_my_agents_contract.py`, L1-6(`/agents/my` 20개·필드 불변), 프론트 agent-store 테스트 통과 |
| SC-8 | V107 후 기존 `is_pinned=1` → 즐겨찾기 | ✅ | 로컬 DB 트랜잭션 검증: 고정 구독만 복사·시각 보존, 롤백 후 잔존 0 (로컬엔 실데이터 0건이라 임시 행으로 검증) |

**Success Rate: 8/8**

### Decision Record Verification

| Source | Decision | Followed? | 비고 |
|--------|----------|:---------:|------|
| [Plan] | 신규 테이블 3개, `is_pinned` 값만 복사·컬럼 유지 | ✅ | V107 |
| [Plan] | 폴더 1단계·다중 소속, 즐겨찾기 우선 표시 | ✅ | `utils/sidebarGroups.ts` |
| [Plan] | 전체 로드(상한 500) + 클라이언트 검색 | ✅ | `SidebarLibraryPolicy.MAX_AGENTS`, LIMIT 501 → truncated |
| [Plan] | ⋯ 메뉴 조작, D&D·수동 정렬 제외 | ✅ | `sort_order` 컬럼만 예약 |
| [Design] | Option C (새 모듈 + 사이드바 전용 조회, `/my` 무변경) | ✅ | `agent_library_router.py`, `agent_builder_router` 무수정 |
| [Design] | 자동 포크 시 포크로 이동 | ✅ | `auto_fork_service.py` (기존 포크 보유 시 그 포크로) |
| [Design] | PATCH 구독 → 즐겨찾기 연결 + 컬럼 동시 기록 | ✅ | `subscribe_use_case.update_pin` |
| [Design] | 정리는 같은 요청 세션 | ✅ | `main.py` `make_agent_placement_service(session, …)` |

---

## 1. Analysis Overview

- **범위**: Design §3~§9 전 항목, Plan FR-01~FR-17
- **방법**: 정적 대조(파일·엔드포인트·스키마·타입), 런타임(L1 API 6건 — 앱 인프로세스 + 실제 로컬 MySQL, 실브라우저 화면 확인), 전체 회귀
- **참고**: 독립 검토용 gap-detector 에이전트는 분석을 마쳤으나 보고서 본문이 전달되지 않았다(요약 "약 95%, Minor 7건"만 수신, 근거 없음). 재요청에도 본문을 받지 못해 정적 대조는 메인에서 직접 수행했다. 아래 Gap 목록은 근거를 확인한 항목만 적었다.

## 2. Gap Analysis

### 2.1 API Endpoints (Design §4.1)

| Design | Implementation | Status |
|--------|---------------|:------:|
| GET /agents/my/sidebar | `agent_library_router.py:54` | ✅ |
| PUT·DELETE /agents/{id}/favorite | `:72`, `:82` | ✅ |
| PUT /agents/{id}/folders | `:92` | ✅ |
| POST·PATCH·DELETE /agent-folders | `:108`, `:125`, `:141` | ✅ |
| PATCH /agents/{id}/subscribe (연결) | `subscribe_use_case.update_pin` | ✅ |
| 라우터 등록 순서 | `main.py` agent_library_router → agent_builder_router | ✅ |

### 2.2 Data Model (Design §3.3)

V107 DDL·ORM 모델·복사 SQL 모두 설계와 같다. FK는 `agent_folder_item → agent_folder`만 두고 ORM엔 선언하지 않았으며, 저장소가 소속을 직접 지워 SQLite·MySQL 결과를 같게 했다(설계 범위 안의 구현 선택).

### 2.3 API Contract (3-way)

| 응답 | BE schema | FE type | FE service | Status |
|------|-----------|---------|-----------|:------:|
| SidebarLibraryResponse | agents·folders·total·truncated | 동일 | `getSidebar` | ✅ |
| SidebarAgentSummary | MyAgentSummary + is_favorite·folder_ids | `SidebarAgent extends MyAgent` | — | ✅ |
| FavoriteResponse / AgentFoldersResponse / FolderResponse | 필드 동일 | 동일 | `setFavorite` · `setAgentFolders` · `create/renameFolder` | ✅ |
| 422·404 detail 문구 | Design §6.1 | `ApiError.message` 그대로 표시 | — | ✅ |

### 2.4 Component Structure (Design §5.4)

| Design | Implementation | Status |
|--------|---------------|:------:|
| AgentList (수정) | `sidebar/AgentList.tsx` | ✅ |
| AgentItemMenu | `sidebar/AgentItemMenu.tsx` | ✅ (구조 변경, §3 D-3·D-4) |
| FolderHeaderMenu | `sidebar/FolderHeaderMenu.tsx` | ✅ |
| FolderNameInput | `sidebar/FolderNameInput.tsx` | ✅ |
| buildSidebarGroups | `utils/sidebarGroups.ts` | ✅ |
| (설계 외) SidebarMenuPopover | `sidebar/SidebarMenuPopover.tsx` | ➕ 메뉴 2종 공용 포털·위치 계산 |

### 2.5 Page UI Checklist (Design §5.5)

검색칸·지우기, [+폴더]·새로고침, SUPER 고정, 그룹 헤더(아이콘·개수·폴더 ⋯), 비어 있음, 항목(설명·배지·별·⋯), 메뉴 항목·안내 문구, 폴더 메뉴, 삭제 확인, 검색 결과 없음, 500개 안내, 로딩·오류 문구 — **12/12 구현**. 화면 확인으로 실제 표시를 봤고 768·375px에서 메뉴가 화면 안에 들어온다.

## 3. 설계와 다르게 구현한 점 (의도된 변경)

| # | 내용 | 이유 | Design 반영 |
|---|------|------|:-----------:|
| D-1 | layoutStore 키 교체를 module-4 → module-5로 이동 | AgentList가 구 키를 써서 중간 커밋에서 tsc가 깨짐 | 필요 |
| D-2 | 실패 시 토스트 대신 목록 위 한 줄 안내(role=alert, 4초) | 프로젝트에 공용 토스트 없음 | 필요 |
| D-3 | 변경 훅을 메뉴가 아닌 AgentList가 보유 | 메뉴·폴더 제목이 낙관적 갱신으로 바로 언마운트되면 `mutate` 콜백(실패 안내·접힘 키 정리)이 불리지 않음 — 테스트로 발견 | 필요 |
| D-4 | 항목 메뉴를 AgentList가 하나만 띄움 | 폴더 지정으로 항목이 다른 그룹으로 옮겨져도 메뉴가 열린 채 남아야 함 | 필요 |
| D-5 | 스토어 구독·해지·포크·고정 훅에도 `agent.all` 무효화 | 스토어에서 구독해도 사이드바가 안 바뀌던 기존 문제 — 전체 표시가 되면서 눈에 띔 | 필요 |
| D-6 | 아래 공간 부족 시 메뉴를 위로 펼침 | 화면 확인에서 아래쪽 항목 메뉴가 화면 밖으로 잘림(bottom 842 > 735) | 필요 |

## 4. Gap 목록 (확인된 것만)

| # | 심각도 | 내용 | 근거 |
|---|:------:|------|------|
| G-1 | Minor → **해결** | Design §8.3 F13(채팅 헤더가 새 데이터로 표시) 자동 테스트 없음 | `AgentChatLayout.test.tsx` 3건 추가(25번째 선택 시 헤더가 찾음·사이드바 25개·없는 ID는 첫 에이전트). 20개 제한을 임시로 되살리면 2건 실패함을 확인 |
| G-2 | Minor (수용) | 메뉴 2종·이름 입력 전용 테스트 파일 없음 | `AgentList.test.tsx` 통합 테스트(31건)가 사용 흐름을 덮음. 위치 계산은 `SidebarMenuPopover.test.tsx` |
| G-3 | Minor → **해결** | 응답 `total` 의미가 Design 예시와 다름 — 잘렸을 때 실제 전체 수가 아니라 반환 수(500) | Design v0.2 §4.2에 의미 명시 |
| G-4 | Minor → **해결** | Design 문서가 §3의 D-1~D-6을 반영하지 않음 | Design v0.2 §13 추가 |
| G-5 | 이월 | 배포 의존성 위키(V107)·SOT 문서의 API 목록 미갱신 | 루트 규칙상 위키 갱신은 `/wiki update` 명시 호출 시에만 |
| G-6 | 이월(보고만) | 기존 `ListMyAgentsUseCase` 구독별 개별 조회 | Plan·Design에서 범위 밖으로 둔 항목 |

Critical·Important 없음.

## 5. Runtime Verification

| 단계 | 결과 |
|------|------|
| L1 API (Design §8.4, 6건) | 6/6 통과 — 401, 응답 모양, 31자 422, 타인 폴더 404, 삭제 204·에이전트 수 불변, `/agents/my` 20개·필드 불변 (앱 인프로세스 + 로컬 MySQL, 만든 폴더 정리) |
| 화면 확인 (실브라우저) | SC-1~4 통과, 768·375px 통과, 결함 1건 발견·수정(D-6) |
| 백엔드 pytest 전체 | 55 failed = master 상시 실패와 파일·건수 동일 |
| 프론트 vitest 전체 | 10 failed/5 files = master 상시 실패와 동일 |
| tsc | 212 = master와 목록 동일 / eslint 변경 파일 0 |
| SC-8 마이그레이션 | 트랜잭션 검증·롤백 |

## 6. Match Rate

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 엔드포인트 7·컴포넌트 5·파일 목록 전부 존재 (+공용 팝오버) |
| Functional | 95% → **99%** | FR-01~17 전부 구현. 최초 감점(G-1·G-4) 해결, G-2만 수용(통합 테스트로 대체) |
| Contract | 100% | 3자 대조 일치, L1으로 실제 응답 확인 |
| Runtime | 100% | L1 6/6, 화면 SC-1~4, 회귀 신규 실패 0 |

**최초 Overall = 100×0.15 + 95×0.25 + 100×0.25 + 100×0.35 = 98.75% → 98.8%**
**보완 후 Overall = 100×0.15 + 99×0.25 + 100×0.25 + 100×0.35 = 99.75% → 99.8%**

## 7. 권장 조치

1. ~~G-4·G-3: Design v0.2 반영~~ — 완료
2. ~~G-1: AgentChatLayout 헤더 테스트~~ — 완료
3. G-5: 머지 후 `/wiki update`로 배포 의존성(V107: 미적용 시 사이드바·구독 해지·PATCH 구독 실패)과 SOT API 목록 갱신

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 (98.8%) | 배상규 |
| 0.2 | 2026-11-30 | G-1·G-3·G-4 보완 반영 (99.8%) | 배상규 |
