# builder-save-robustness Analysis Report

> **Analysis Type**: Gap Analysis (Design vs Implementation) + Runtime 검증
>
> **Project**: sangplusbot (idt / idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-11
> **Design Doc**: [builder-save-robustness.design.md](builder-save-robustness.design.md)
> **Plan Doc**: [builder-save-robustness.plan.md](builder-save-robustness.plan.md)
> **구현 위치**: worktree `wt/builder-save-robustness`, 브랜치 `fix/builder-save-robustness`(base b3474c0c), 미커밋 22파일 + 신규 테스트 3파일

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드·Fix 로 만든 에이전트가 저장 단계에서 막히거나 이후 수정이 500 으로 깨지고, 저장 후 바로 테스트할 수 없다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 에이전트를 만들고 고치는 사람) |
| **RISK** | 상한을 올리면 기존 4,000자 전제 코드가 어긋남 / E-2 원인이 다른 수정 경로에도 영향 / 저장 후 화면 전환이 ?edit·returnTo 흐름과 충돌 |
| **SUCCESS** | 4,785자 위저드 지침 저장 200, 연속 수정 200(중복 행 0), 목록 조회 실패 시 모델 빈 폼이 열리지 않음, 저장 후 '테스트하기'로 테스트 탭 진입 |
| **SCOPE** | ① 지침 상한 8,000 통일 → ② E-2 원인 수정·저장 직전 중복 제거 → ③ 초안 적용 보류·다시 시도 → ④ 저장 완료 대화상자 분기 |

---

## Strategic Alignment Check

### PRD Alignment

PRD 없음(Plan 이 `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` 순서 4 를 출처로 삼음). 해결 대상 4건(E-1 지침 상한, E-2 수정 500, E-3 목록 실패 중 초안 적용, D-3 저장 후 테스트 진입)이 모두 구현·검증됐다.

### Success Criteria Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 4,785자 저장 200 / 8,001자 422 | ✅ | `tests/domain/agent_builder/test_policies.py`(8000/8001/4785), 실측(worktree 코드, 임시 8019): 4,785자 생성 201·수정 200, 8,001자 생성·수정 422 |
| SC-2 Fix 4,000자 초과 허용·출력 미절단 | ✅ | `test_compose_schemas.py::TestComposeCurrentConfigPromptCap`, `test_compose_agent_use_case.py::TestComposePromptClamp`(5,000자 미절단, 8,001자 → 8,000 절단) |
| SC-3 두 표기 PATCH 뒤 수정 200·중복 0 | ✅ | `tests/api/test_agent_builder_di_wiring.py`(create/update/delete scope="function"), 저장소 중복 제거 테스트 3건, 실측: 연속 PATCH 2회 반복 전부 200·직후 GET 최신 12/12·생성 직후 GET 200, 서버 로그 IntegrityError 0 |
| SC-4 목록 실패 시 초안 보류·재조회 후 적용 | ✅ | `index.test.tsx` F-6/F-7·F-6b, 화면: 모델 목록 강제 실패 → 보류 안내 → [다시 시도] 후 지침·이름·모델 적용 |
| SC-5 '테스트하기'·'목록으로' | ✅ | F-4·F-5·F-5c·C9·C9b, 화면: 생성·수정 저장 각각 확인 |
| SC-6 8,000자 초과 사전 차단 | ✅ | F-3·F-3b, 화면: 8,001자 저장 시 요청 0건 |
| SC-7 회귀 신규 실패 0 | ✅ | 백엔드 전체 54 실패 = 상시 목록(stream 9·general_chat 7·pymupdf4llm 21·parent_child 7·collection_embedding 4·ws_auth 2·test_main·test_main_logging·es_client·module_boundaries), 프론트 1,682/1,684(실패 2건 DatasetsTab 업로드·KB 상세 업로드는 master 동일), eslint 신규 0, tsc 215 = master |

**7/7 충족.**

### Decision Record Verification

| 결정 | 지켰나 | 결과 |
|---|:-:|---|
| [Plan] 원인 수정 + 저장 단계 방어 | ✅ | DI scope="function"(원인) + `_unique_workers`(방어) |
| [Design] Option C — 에이전트 생성·수정·삭제만 scope 변경 | ✅ | get·list 는 기본 scope 유지(계약 테스트로 고정), 다른 기능 변경 API 는 이월 X-1 |
| [Design] 상한 도메인 상수 1개 | ✅ | `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH=8000` 를 스키마 3종·Fix 스키마·Fix 절단이 참조, `test_spec` 계약 확장 |
| [Design] 공용 컴포넌트는 선택 prop 만 | ✅ | `ConfirmDialog.onCancel?`, `AgentTestPanel.tab?/onTabChange?` — 기존 호출부 무변경 |

---

## 1. Analysis Overview

- 대상: Design §4(API 변경)·§5.3(컴포넌트)·§5.4(UI 체크리스트)·§6(오류 처리)·§8(테스트 B-1~B-8, F-1~F-8)·§9(계층)·§10.4(규칙)·§11.1(파일 목록)
- 방법: 변경 파일 대조, 테스트 존재·통과 확인, 실서버 실측(B-7·B-8), 화면 확인(worktree 프론트 `[::1]:5175` → 사용자 백엔드 8000)
- 참고: gap-detector 서브에이전트는 결과 본문 없이 끝나 직접 대조했다.

## 2. Gap Analysis (Design vs Implementation)

### 2.1 API

| 대상 | Design | 구현 | 상태 |
|---|---|---|:-:|
| POST/PATCH/DELETE `/api/v1/agents` 커밋 시점 | 응답 전 커밋 | `idt/src/api/main.py` create/update/delete_uc_factory `Depends(get_session, scope="function")` | ✅ |
| Create/UpdateAgentRequest.system_prompt | 8000, 상수 참조 | `application/agent_builder/schemas.py` `_PROMPT_CAP` | ✅ |
| NewSubAgentRequest.system_prompt | 4000 → 8000 | 같은 파일 `_PROMPT_CAP` | ✅ |
| ComposeCurrentConfig.system_prompt | 4000 → 8000 | `application/agent_composer/schemas.py` 상수 참조 | ✅ |
| Fix 출력 절단 | 8,000 | `compose_agent_use_case.py` 기존 상수 참조 그대로(값만 8000) | ✅ |

### 2.2 Data Model

변경 없음(마이그레이션 0) — Design 과 일치.

### 2.3 Component Structure

| Component | Design 변경 | 구현 | 상태 |
|---|---|---|:-:|
| ConfirmDialog | `onCancel?` | 취소 버튼 `onCancel ?? onClose`, ESC·바깥은 onClose | ✅ |
| AgentTestPanel | `tab?`·`onTabChange?` 제어 모드 | 제어/비제어 겸용 + 탭 버튼 `aria-pressed` | ✅ |
| StudioLayout | 두 prop 전달 | `rightTab`·`onRightTabChange` | ✅ |
| LeftConfigPanel | `N / 8,000자`, 초과 강조 | `text-danger` | ✅ |
| AgentBuilderPage | 사전 차단·보류·대화상자 분기·rightTab | 모두 구현 | ✅ |
| AgentDefinitionRepository | `_sync_workers` 중복 제거 + warning | `_unique_workers` 를 `save`·`_sync_workers` 둘 다 적용 | ✅ (범위 확장, 문제 없음) |

### 2.4 Functional Depth / 2.5 Page UI Checklist

| 항목 | 상태 | 근거 |
|---|:-:|---|
| 지침 글자 수 `N / 8,000자` | ✅ | F-8, 화면 `34 / 8,000자` |
| 8,001자 저장 → 서버 호출 없이 인라인 오류 | ✅ | F-3, 화면 요청 0건 |
| 성공 대화상자 버튼 '목록으로'·'테스트하기' | ✅ | F-4, 화면 |
| '테스트하기' → 테스트 탭 + 수정 화면 | ✅ | F-4·C9b, 화면. 단 Design 의 "제목 '에이전트 수정'" 표현은 실제 헤더(에이전트 이름 표시)와 다름 — 문서 표현 문제(G-3) |
| '목록으로' → 목록 / returnTo | ✅ | F-5·C9 |
| 실패 대화상자 '확인' → 화면 유지 | ✅ | `handleSaveResultClose`(실패면 agentId 없음 → 닫기만) |
| 초안 보류 안내 + '다시 시도'(role=status) | ✅ | F-6, 화면 |
| 보류 중 생성 폼이 열리지 않음 | ✅ | F-6(지침 입력란 없음) |
| 닫기(ESC) → 머무름, 생성이면 저장 에이전트 수정 화면 | ✅ | F-5c, 화면(수정 저장 후 ESC) |

### 2.6 API Contract

- 백엔드 상한: `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH`(domain) ← application 스키마 3종·Fix 스키마·Fix 절단. `PipelinePolicy.PROMPT_MAX_CHARS`·`prompt_composer` 스키마(기존 8000)와의 일치는 `test_spec::test_prompt_length_caps_agree_across_layers` 가 강제.
- 프론트: `MAX_SYSTEM_PROMPT_CHARS = 8000`(`types/agentBuilder.ts`), `MAX_ASSEMBLED_CHARS = MAX_SYSTEM_PROMPT_CHARS`(`types/agentPipeline.ts`).
- 남은 4000 표기: `prompt_composer_router.py:139` docstring "assembled 1~4000자", `market_analysis/criteria_block.py:5` 주석 "4,000자 상한" — 동작 영향 없는 낡은 문구(G-1). `middleware_agent/policies.py` 4000·`interfaces/schemas/agent_pipeline.py` instruction 4000·`verdict_parser` 4000 은 다른 필드라 범위 밖.

### 2.7 Runtime Verification

| 종류 | 결과 |
|---|---|
| 백엔드 대상 테스트 | 21 + 62 passed |
| 백엔드 전체 | 16,436 passed, 54 failed(전부 상시 목록) |
| 실측 B-7(임시 uvicorn 8019, worktree 코드) | 연속 PATCH 2회 반복 전부 200, PATCH 직후 GET 최신 12/12, 생성 직후 GET 200, IntegrityError 0, 중복 제거 warning 0 |
| 실측 B-8 | 4,785자 생성 201·수정 200, 8,001자 생성·수정 422 |
| 프론트 대상 4파일 | 104 passed |
| 프론트 회귀 | 1,682 passed, 2 failed(master 동일) |
| 화면(L2/L3 수동) | 8,000자 차단·대화상자 3분기·초안 보류/다시 시도 확인, 캡처 5장 |

Playwright 미사용 — 화면 확인은 브라우저 수동 조작으로 대신했다.

### 2.8 Match Rate Summary

| 축 | 점수 | 감점 |
|---|:-:|---|
| Structural | 100% | — (§11.1 파일·B-1~B-6·F-1~F-8 모두 존재) |
| Functional | 97% | G-3 문서 표현, G-2 설계 대비 판정 조건 변경(개선) |
| Contract | 97% | G-1 낡은 4000 문구 2곳 |
| Runtime | 100% | 단위·회귀·실측·화면 모두 통과 |

**Overall = 100×0.15 + 97×0.25 + 97×0.25 + 100×0.35 = 98.5%**

### Gap 목록

| # | 심각도 | 확신 | 내용 | 근거 | 제안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 95% | 상한 8000 인데 4000 으로 적힌 낡은 문구 2곳 | `idt/src/api/routes/prompt_composer_router.py:139`, `idt/src/application/market_analysis/criteria_block.py:5` | 문구만 고침(동작 무관) 또는 그대로 |
| G-2 | Minor(의도된 편차) | 90% | 보류 판정이 Design 의 "조회 실패(isError)" 대신 `errorUpdateCount > 0 && !data` | `idt_front/src/pages/AgentBuilderPage/index.tsx`(toolsUnavailable·modelsUnavailable) | 수용 — [다시 시도] 재조회 중 TanStack 상태가 pending 으로 바뀌어 isError 가 풀리고, 모델 없는 초안이 적용되는 결함을 테스트가 잡았다. Design v0.2 에 반영 |
| G-3 | Minor(문서) | 90% | Design F-4 "aria-selected"·UI 체크리스트 "제목 '에이전트 수정'" 이 실제와 다름 | 탭은 `role` 없는 버튼이라 `aria-pressed` 가 맞음, 헤더는 에이전트 이름 표시 | Design v0.2 문구 수정 |

Critical·Important 없음.

## 3. Code Quality

- eslint: 변경 파일 신규 오류 0(기존 `set-state-in-effect` 2건은 master 와 같은 줄). 테스트 헬퍼가 `use*` 훅 이름 함수를 부르던 1건은 Do 중 수정.
- tsc: 215 = master(`LeftConfigPanel.test.tsx` 기존 오류 포함, 신규 0).
- ruff: master 대비 신규 0.
- 보안: 권한·검증 경로 변경 없음. 커밋 시점만 응답 앞으로.

## 5. Test Coverage

| 영역 | 테스트 |
|---|---|
| DI scope 계약 | `tests/api/test_agent_builder_di_wiring.py`(신규) |
| 상한 | `test_policies.py`, `test_spec.py`, `test_compose_schemas.py`, `test_compose_agent_use_case.py`, `test_default_prompts.py` |
| 중복 제거 | `test_agent_definition_repository.py` 3건 |
| 프론트 | `ConfirmDialog.test.tsx`(신규), `AgentTestPanel.test.tsx`(신규), `LeftConfigPanel.test.tsx`, `AgentBuilderPage/index.test.tsx`(F-3~F-7·C9b) |

미검증: 운영 Flyway 기준 DB 에서의 경합 재현(로컬 DB 는 옛 `uq_agent_tool` 잔존, 이월 X-2).

## 6. Clean Architecture Compliance

application → domain 상수 참조만 추가(허용 방향). 중복 제거는 infrastructure, scope 는 API DI. 위반 없음.

## 7. Convention Compliance

- 프론트 상수는 `src/types/agentBuilder.ts`(컴포넌트 파일 런타임 export 없음) ✅
- 로그 LOG-001: warning 에 request_id·agent_id·worker_ids ✅
- Design Ref 주석: `main.py`(§1.3), 프론트 `builder-save-robustness §5` ✅
- prettier 미사용 ✅

## 8. 이월·보고

| # | 내용 |
|---|---|
| X-1 | 다른 기능의 변경 API 도 기본 scope — 같은 "200 직후 옛 상태" 위험. 전수 점검은 별도 사이클 |
| X-2 | 로컬 DB `agent_tool` 옛 `uq_agent_tool` 잔존 — 사용자 판단, 손대지 않음 |
| X-3 | `?edit` 진입 중 목록 조회 실패 시 프라임 품질 |
| X-4 | AgentBuilderPage 테스트의 기존 `LLM_MODELS` MSW 핸들러가 배열을 그대로 반환(실제 응답은 `{ models }`) — 기존 테스트에서 모델 목록이 늘 비어 있음. 새 테스트만 실제 형태로 맞춤 |
| X-5 | 로컬 DB 검증 에이전트 `[검증] 저장 흐름 확인` 1개 남음 |

## 9. 결론

Match Rate **98.5%**, SC 7/7. Critical·Important 갭 없음. 다음 단계 `/pdca report builder-save-robustness`.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | 최초 분석 | 배상규 |
