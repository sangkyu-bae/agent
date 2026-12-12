# builder-save-robustness Design Document

> **Summary**: Agent Builder 저장 흐름 결함 4건을 고친다. E-2 는 재현으로 원인을 확정했다 — 에이전트 생성·수정·삭제 세션이 **응답을 보낸 뒤 커밋**해 연속 요청이 경합한다. 변경 API 세션을 응답 전 커밋으로 바꾸고, 지침 상한을 도메인 상수 8,000 하나로 묶고, 목록 조회 실패 중 초안을 보류하고, 저장 완료 대화상자를 '테스트하기'·'목록으로'로 나눈다.
>
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Date**: 2026-12-11
> **Status**: Draft
> **Planning Doc**: [builder-save-robustness.plan.md](builder-save-robustness.plan.md)
> **Architecture**: Option C — 균형안 (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드·Fix 로 만든 에이전트가 저장 단계에서 막히거나 이후 수정이 500 으로 깨지고, 저장 후 바로 테스트할 수 없다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 에이전트를 만들고 고치는 사람) |
| **RISK** | 상한을 올리면 기존 4,000자 전제 코드(Fix 출력 절단·하위 에이전트 생성)가 어긋남 / E-2 원인이 캐시라면 다른 수정 경로에도 영향 / 저장 후 화면 전환이 ?edit·returnTo 흐름과 충돌 |
| **SUCCESS** | 4,785자 위저드 지침 저장 200, 두 표기 PATCH 뒤 이어지는 수정 200(중복 행 0), 목록 조회 실패 시 모델 빈 폼이 열리지 않음, 저장 후 '테스트하기'로 테스트 탭 진입 |
| **SCOPE** | ① 지침 상한 8,000 통일(백엔드 정책·Fix·하위 + 화면 사전 차단) → ② E-2 재현·원인 수정·저장 직전 중복 제거 → ③ 초안 적용 보류·다시 시도 → ④ 저장 완료 대화상자 분기 |

---

## 1. Overview

### 1.1 Design Goals

- 에이전트 저장 API 가 200 을 돌려준 시점에는 DB 에 이미 반영돼 있게 한다(연속 요청·직후 조회가 옛 상태를 보지 않음).
- 지침 상한은 도메인 상수 하나만 바꾸면 모든 계층이 따라오게 하고, 계약 테스트로 강제한다.
- 화면은 서버가 거부할 입력(8,000자 초과)과 불완전한 초안(모델 목록 없음)을 저장·적용 전에 막는다.
- 저장 직후 "테스트"까지 한 흐름으로 이어지게 한다.

### 1.2 Design Principles

- 이미 검증된 처방 재사용: document-theme 의 `Depends(get_session, scope="function")` + DI 계약 테스트.
- 원인 수정 + 저장 단계 방어(사용자 결정): 원인은 세션 경계, 방어는 저장소의 worker_id 중복 제거.
- 공용 컴포넌트는 선택 prop 으로만 확장(기존 호출부 무변경).

### 1.3 E-2 원인 확정 (재현 기록)

| 실행 | 결과 |
|---|---|
| TestClient 인프로세스(master): 생성 → 두 표기 PATCH → 이름 PATCH ×2 | 전부 200, `agent_tool` 중복 0 — **재현 안 됨** |
| 실서버(uvicorn 127.0.0.1:8019, master, httpx 순차): 생성 → 즉시 GET | **404** (생성 커밋 전 조회) |
| 같은 서버: 두 표기 PATCH(200) → 즉시 이름 PATCH | **500** `IntegrityError 1062 Duplicate entry '<agent>-document_generator' for key 'agent_tool.uq_agent_tool'` |
| 같은 서버: 이름 PATCH 200 → 즉시 GET | 6회 중 4회 **이전 이름**(builder-doc-type-guard R-4 와 같은 증상) |

원인:

1. `get_session()` 은 `async with session.begin(): yield session` — 커밋이 의존성 종료 시점에 일어난다.
2. FastAPI 0.141 의 yield 의존성 기본 scope 는 `"request"` 로, **종료 코드가 응답 전송 뒤에 실행**된다. 프로젝트에도 실측 기록이 있다(`src/api/main.py:6408` document-theme 주석, `tests/api/test_document_theme_di_wiring.py:47`).
3. 에이전트 팩토리 `create_uc_factory`·`update_uc_factory`·`delete_uc_factory`(`src/api/main.py:3697,3739,3879`)는 기본 scope 를 쓴다.
4. 수정은 `_sync_workers` 가 워커 행을 지우고 다시 넣는다. 앞 요청이 커밋 전이면, 뒤 요청은 옛 행을 보고 삭제(앞 요청 잠금 대기 → 0행)한 뒤 같은 키로 삽입해 중복 키 500 이 난다.
5. TestClient 는 앱 호출이 끝날 때(커밋 후)까지 기다려 응답을 돌려주므로 경합이 없다 → 인프로세스 재현 불가, "재시작하면 해소"는 타이밍 차이였다.
6. "두 표기"는 원인이 아니다 — 요청 단계 `normalize_tool_id` 가 이미 하나로 합친다(인프로세스 결과로 확인).

부수 발견(범위 밖, 보고만): 로컬 DB `agent_tool` 에 V010 이 지웠어야 할 `uq_agent_tool (agent_id, tool_id)` 가 남아 있다(`SHOW CREATE TABLE`). 운영 Flyway 기준 DB 에서는 같은 경합이 `uq_agent_worker` 위반으로 나타난다. 로컬 DB 를 고치지 않는다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 정리안 | C: 균형안 |
|----------|:-:|:-:|:-:|
| **Approach** | 수정 경로만 scope=function, 4000 숫자 3곳 교체, 패널 key 재마운트 | 쓰기 세션 의존성 신설 + 전 변경 API 적용·라우트 전수 계약, 상한 전용 모듈, 보류 전용 훅 | 에이전트 생성·수정·삭제 scope=function + 계약 테스트, 도메인 상수 1개 참조, 저장 직전 중복 제거, 공용 컴포넌트 선택 prop |
| **New Files** | 0 | 3~4 | 0 (테스트 파일만) |
| **Modified Files** | ~5 | ~20+ | ~10 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Low (숫자 분산, 생성 직후 404 잔존) | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | 테스트·Fix 대화 초기화 | 다른 기능 회귀 | Low |

**Selected**: Option C — 원인(세션 경계)을 에이전트 저장 경로 전체에 고치되 다른 기능의 변경 API 는 건드리지 않는다. 다른 변경 API 의 같은 위험은 이월로 기록한다.

### 2.1 Component Diagram

```
[AgentBuilderPage] ── save ──▶ PATCH/POST /api/v1/agents ─▶ update/create_uc_factory
   │  (8,000자 사전 차단)            (Depends(get_session, scope="function") → 응답 전 커밋)
   │                                     └─▶ UseCase ─▶ AgentDefinitionRepository._sync_workers
   │                                                      (worker_id 중복 제거 + warning)
   ├─ intent 소비 effect: 목록 조회 실패면 보류 + [다시 시도]
   └─ 저장 결과 ConfirmDialog: [목록으로](onCancel) / [테스트하기](onConfirm) / 닫기(onClose=머무름)
          └─ 테스트하기 → editingId=저장 id, view='edit', rightTab='test'
```

### 2.2 Data Flow

- 저장: 화면 검증(이름·지침 필수·**지침 ≤ 8,000**) → API → 정책 검증(`MAX_SYSTEM_PROMPT_LENGTH=8000`) → 저장소 → **커밋** → 응답 → 화면 대화상자.
- 초안: 위저드/진입 화면 → `pendingIntent` 보관 → 스튜디오 effect: 로딩 중 대기, **실패면 보류(소비 안 함)**, 성공이면 소비·적용.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| agent_builder schemas, agent_composer schemas | `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH` | 상한 단일 출처 (application → domain) |
| `compose_agent_use_case` | 같은 상수 (기존) | Fix 출력 절단 |
| 프론트 `types/agentBuilder.ts` | — | `MAX_SYSTEM_PROMPT_CHARS = 8000` (서버 상수와 동일) |

---

## 3. Data Model

DB 스키마 변경 없음(지침 컬럼은 Text). 마이그레이션 0.

---

## 4. API Specification

엔드포인트·요청/응답 형식 변경 없음. 바뀌는 것:

| 대상 | 변경 |
|---|---|
| `POST /api/v1/agents`, `PATCH /api/v1/agents/{id}`, `DELETE /api/v1/agents/{id}` | 커밋이 응답 전에 끝난다(커밋 실패도 응답 500 으로 드러남) |
| `CreateAgentRequest`/`UpdateAgentRequest.system_prompt` | max_length 8000 (값 동일, 상수 참조로 변경) |
| `NewSubAgentRequest.system_prompt` | max_length 4000 → **8000** |
| `ComposeCurrentConfig.system_prompt` (Fix 탭) | max_length 4000 → **8000** |
| 생성·수정 정책 검증 | 4,000 → **8,000** 초과 시 422(기존 매핑 그대로, 메시지 숫자만 8000) |
| Fix 출력 | 8,000자 초과 시 절단(기존 4,000) — 안내 문구는 상수를 그대로 씀 |

---

## 5. UI/UX Design

### 5.1 Screen Layout

**지침 입력(LeftConfigPanel)** — 글자 수 표시를 `N / 8,000자` 로 바꾸고, 초과 시 빨간 글씨.

**저장 결과 대화상자(성공)**:
```
┌ 에이전트 등록 완료 ─────────────────────┐
│ 에이전트가 성공적으로 등록되었습니다.   │
│                     [목록으로] [테스트하기] │
└─────────────────────────────────────────┘
```
실패 대화상자는 지금처럼 [취소][확인] — 둘 다 닫고 화면에 머문다.

**초안 보류 안내** (위저드/진입 화면에서 넘어왔는데 도구·모델 목록 조회 실패):
```
  모델·도구 목록을 불러오지 못해 초안을 아직 적용하지 않았습니다.
  초안은 그대로 보관돼 있습니다.            [다시 시도]
```

### 5.2 User Flow

- 저장 성공 → [테스트하기] → 같은 화면이 저장한 에이전트의 수정 화면이 되고 오른쪽 패널이 '테스트' 탭.
- 저장 성공 → [목록으로] → 기존 동작(returnTo 있으면 그곳, 아니면 목록).
- 저장 성공 → 닫기(ESC·바깥 클릭) → 화면에 머문다(수정 화면이면 그대로, 생성 화면이면 저장한 에이전트 수정 화면으로 전환 — 다시 저장 시 중복 생성 방지).
- 초안 보류 → [다시 시도] → 실패한 목록만 재조회 → 성공하면 초안 적용·생성 화면.

### 5.3 Component List

| Component | Location | Change |
|-----------|----------|--------|
| `ConfirmDialog` | `components/common/ConfirmDialog.tsx` | 선택 prop `onCancel?` — 있으면 취소 버튼이 호출, 없으면 `onClose`(기존 동작) |
| `AgentTestPanel` | `components/agent-builder/AgentTestPanel.tsx` | 선택 prop `tab?`·`onTabChange?` — 있으면 제어 모드, 없으면 내부 상태(기존) |
| `StudioLayout` | `components/agent-builder/StudioLayout.tsx` | 위 두 prop 전달 |
| `LeftConfigPanel` | `components/agent-builder/LeftConfigPanel.tsx` | `N / 8,000자`, 초과 시 강조 |
| `AgentBuilderPage` | `pages/AgentBuilderPage/index.tsx` | 8,000 사전 차단, 초안 보류, 대화상자 분기, rightTab 상태 |

### 5.4 Page UI Checklist

#### AgentBuilderPage (스튜디오)

- [ ] 지침 글자 수: `N / 8,000자` 표시
- [ ] 지침 8,001자 이상 + 저장 → 서버 호출 없이 `지침은 8,000자 이하로 입력해주세요 (현재 N자)` 인라인 오류
- [ ] 저장 성공 대화상자: 버튼 '목록으로'·'테스트하기' 2개
- [ ] '테스트하기' → 오른쪽 패널 '테스트' 탭 선택 + 수정 화면(제목 '에이전트 수정')
- [ ] '목록으로' → 목록(또는 returnTo 경로)
- [ ] 저장 실패 대화상자: '확인' → 화면 유지
- [ ] 초안 보류 안내 문구 + '다시 시도' 버튼(role=status 영역)
- [ ] 보류 중 생성 폼(모델 빈 값)이 열리지 않음

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 지침 8,000자 초과(화면) | 저장 차단, `promptError` 인라인 |
| 지침 8,000자 초과(서버 직접 호출) | 스키마 422 (기존 매핑) |
| 커밋 실패 | 이제 응답이 500 으로 드러남(이전엔 200 후 조용히 롤백) |
| 저장소에 같은 worker_id 둘 이상 도달 | 첫 항목만 저장 + `warning("duplicate worker_id dropped", agent_id, worker_ids)` |
| 목록 조회 실패 + 보류 중 초안 | 소비하지 않음, 안내·다시 시도 |
| 목록 조회 실패 + 보류할 초안 없음 | 기존 동작(목록 화면 + 패널 안의 기존 재시도 UI) |

---

## 7. Security Considerations

- 권한 판정·입력 검증 경로 변경 없음. 커밋 시점만 앞당긴다.
- 지침 상한 상향(4,000→8,000)은 생성·수정 스키마가 이미 허용하던 범위로 맞추는 것이다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 백엔드 단위 | 정책 상한, 스키마 상한, 저장소 중복 제거, DI scope | pytest |
| 백엔드 실측 | 실서버 연속 PATCH·생성 직후 GET | uvicorn 임시 포트 + httpx (`bsr_e2_live.py`) |
| 프론트 | 8,000 차단, 대화상자 분기, 초안 보류, 제어 탭 | Vitest + RTL + MSW |
| 화면 | E-3·D-3 | 사용자 기동 서버 + 브라우저 |

### 8.2 백엔드 테스트 (TDD Red 먼저)

| # | 파일 | 테스트 | 기대 |
|---|---|---|---|
| B-1 | `tests/domain/agent_builder/test_policies.py` | 8000 통과, 8001 → ValueError("8000") (기존 4000/4001 케이스 교체) | SC-1 |
| B-2 | 같은 파일 | `UpdateAgentPolicy.validate_update(system_prompt="a"*4785)` 통과 | SC-1 |
| B-3 | `tests/domain/agent_create_pipeline/test_spec.py::test_prompt_length_caps_agree_across_layers` | `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH`·`NewSubAgentRequest`·`ComposeCurrentConfig` 상한도 8000 | FR-01 계약 |
| B-4 | `tests/application/agent_composer/` (compose use case) | 4,785자 current_config 요청 검증 통과, 5,000자 출력이 잘리지 않음, 8,001자 출력은 8,000 절단 | SC-2 |
| B-5 | `tests/api/test_agent_builder_di_wiring.py` (신규) | `create_uc_factory`·`update_uc_factory`·`delete_uc_factory` 의 session 기본값 `scope == "function"` | SC-3 원인 |
| B-6 | `tests/infrastructure/agent_builder/test_agent_definition_repository*.py` | `_sync_workers` 에 같은 worker_id 2개 → 1행만 추가 + warning 로그 | FR-04 |
| B-7 | 실측 `bsr_e2_live.py` (worktree 코드, 임시 포트) | 생성 직후 GET 200, 두 표기 PATCH → 이름 PATCH ×6 전부 200, GET 이 새 이름 6/6, `agent_tool` worker_id 중복 0 | SC-3 |
| B-8 | 실측 | 4,785자 지침 생성 201·수정 200, 8,001자 422 | SC-1 |

### 8.3 프론트 테스트

| # | 파일 | 테스트 | 기대 |
|---|---|---|---|
| F-1 | `components/common/ConfirmDialog.test.tsx` | onCancel 있으면 취소 버튼이 onCancel, ESC/바깥은 onClose / 없으면 기존대로 onClose | 하위 호환 |
| F-2 | `components/agent-builder/AgentTestPanel.test.tsx` | tab prop 주면 그 탭 표시, 탭 클릭 시 onTabChange 호출 / 없으면 기존 내부 상태 | 제어 모드 |
| F-3 | `pages/AgentBuilderPage/*.test.tsx` | 지침 8,001자 저장 → API 미호출 + 오류 문구 | SC-6 |
| F-4 | 같은 곳 | 생성 성공 → '테스트하기' → 수정 화면 + 테스트 탭 선택(aria-selected) | SC-5 |
| F-5 | 같은 곳 | 생성 성공 → '목록으로' → 목록 / returnTo 있으면 navigate(returnTo) | SC-5 |
| F-6 | 같은 곳 | 모델 목록 500 + pendingIntent → 생성 폼 안 열림, 보류 안내·다시 시도 표시, 스토어 intent 유지 | SC-4 |
| F-7 | 같은 곳 | F-6 뒤 다시 시도 → 모델 200 → 초안 적용, 모델 필드가 초안 모델 | SC-4 |
| F-8 | `LeftConfigPanel.test.tsx` | `N / 8,000자` 표시, 초과 시 강조 클래스 | FR-02 |

### 8.4 회귀

- 백엔드: agent_builder·agent_composer·agent_create_pipeline·prompt_composer·api 묶음 + 전체(상시 실패 55건 대조, worktree 는 samples 복사).
- 프론트: agent-builder·pages·common `--no-file-parallelism`, 수정 파일 lint·tsc 신규 오류 0.

### 8.5 Seed Data

- 실측 에이전트는 `[E2]` 접두로 만들고 끝에 DELETE(soft delete). 문서생성기는 `document_generation_type` 필수.

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `MAX_SYSTEM_PROMPT_LENGTH = 8000` | Domain | `src/domain/agent_builder/policies.py` |
| 요청 스키마 상한 참조 | Application | `src/application/agent_builder/schemas.py`, `src/application/agent_composer/schemas.py` |
| worker_id 중복 제거 | Infrastructure | `src/infrastructure/agent_builder/agent_definition_repository.py` |
| 세션 scope | API(DI) | `src/api/main.py` `create_agent_builder_factories` |

의존 방향: application → domain 상수 참조만 추가(허용 방향).

---

## 10. Coding Convention Reference

### 10.4 This Feature's Conventions

| Item | Convention Applied |
|------|-------------------|
| 프론트 상수 | `MAX_SYSTEM_PROMPT_CHARS` 는 `src/types/agentBuilder.ts` (컴포넌트 파일 런타임 상수 export 금지) |
| 기존 `MAX_ASSEMBLED_CHARS` | `types/agentPipeline.ts` 에서 `= MAX_SYSTEM_PROMPT_CHARS` 로 재정의(값 동일, 출처 하나) |
| 로그 | LOG-001 — warning 에 agent_id·worker_ids, 스택트레이스 불필요 |
| 주석 | `Design Ref: builder-save-robustness §x` |
| 포맷 | idt_front prettier 금지 |

---

## 11. Implementation Guide

### 11.1 File Structure (변경)

```
idt/
  src/domain/agent_builder/policies.py                       # 4000 → 8000
  src/application/agent_builder/schemas.py                   # Create/Update/NewSubAgent → 상수 참조
  src/application/agent_composer/schemas.py                  # ComposeCurrentConfig → 상수 참조
  src/application/agent_create_pipeline/events.py            # 주석 4000 → 상수
  src/infrastructure/agent_builder/agent_definition_repository.py  # _sync_workers 중복 제거
  src/api/main.py                                            # create/update/delete_uc_factory scope="function"
  tests/... (B-1~B-6)
idt_front/src/
  types/agentBuilder.ts, types/agentPipeline.ts
  components/common/ConfirmDialog.tsx (+test)
  components/agent-builder/AgentTestPanel.tsx, StudioLayout.tsx, LeftConfigPanel.tsx (+tests)
  pages/AgentBuilderPage/index.tsx (+tests)
```

### 11.2 Implementation Order

1. [ ] B-5 → `main.py` scope="function" (E-2 원인)
2. [ ] B-6 → `_sync_workers` 중복 제거
3. [ ] B-1~B-4 → 상한 상수 8000·스키마 참조
4. [ ] 백엔드 회귀 + 실측 B-7·B-8 (임시 포트, 끝나면 종료)
5. [ ] F-1·F-2 → ConfirmDialog onCancel·AgentTestPanel 제어 탭·StudioLayout 전달
6. [ ] F-8·F-3 → 상수·글자 수·사전 차단
7. [ ] F-4·F-5 → 대화상자 분기
8. [ ] F-6·F-7 → 초안 보류·다시 시도
9. [ ] 프론트 회귀·lint·tsc, 화면 확인(사용자 기동 서버)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 백엔드 세션·저장 방어 | `module-1` | scope=function(B-5), worker_id 중복 제거(B-6) | 10~15 |
| 백엔드 지침 상한 | `module-2` | 상수 8000·스키마 참조·Fix(B-1~B-4) + 회귀 + 실측 B-7·B-8 | 15~20 |
| 프론트 공용 확장·상한 | `module-3` | ConfirmDialog·AgentTestPanel 제어·글자 수·사전 차단(F-1·F-2·F-3·F-8) | 15~20 |
| 프론트 흐름 | `module-4` | 대화상자 분기·초안 보류(F-4~F-7) + 회귀 + 화면 확인 | 20~25 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` (worktree 생성 포함) | 30~35 |
| Session 2 | Do | `--scope module-3,module-4` | 35~45 |
| Session 3 | Check + Report | 전체 | 30~40 |

---

## 12. 이월·보고 (범위 밖)

| # | 내용 |
|---|---|
| X-1 | 다른 기능의 변경 API(구독·포크·스케줄·KB 등)도 기본 scope 라 같은 "200 직후 옛 상태" 위험이 있다. 전수 점검은 별도 사이클 후보 |
| X-2 | 로컬 DB `agent_tool` 에 옛 `uq_agent_tool` 잔존(V010 부분 미적용). 코드·운영과 어긋남 — 사용자 판단 필요, 이 사이클은 손대지 않음 |
| X-3 | `?edit` 진입 중 목록 조회 실패 시 폼 프라임 품질(E-3 와 같은 계열)은 이번 범위 밖 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | 초안: E-2 실서버 재현으로 원인 확정(응답 후 커밋 경합), Option C | 배상규 |
