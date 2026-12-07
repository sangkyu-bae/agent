# agent-run-memory-extraction Planning Document

> **Summary**: 에이전트 실행(대화 라우트)의 정상 답변 뒤에 일반 채팅과 같은 메모리 후보 추출을 호출하고, 경로별 정밀도를 집계하는 조회 스크립트를 낸다
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft (v0.2)
> **Base**: master `42c55b9a`
> **출처**: `docs/proposals/2026-12-05.md` §2-5

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 메모리 자동 추출은 일반 채팅에서만 돈다. 부서에 배포한 에이전트와의 대화에서는 소속·용어 선호 같은 메모리 후보가 쌓이지 않아, 성장 로드맵 Phase 3 검증 목표("자동 축적된 메모리의 정밀도")를 주 경로에서 잴 수 없다 |
| **Solution** | `RunAgentUseCase` 가 정상 답변 저장 뒤 기존 `MemoryExtractionService.kickoff` 를 호출한다. 호출 범위는 메모리 주입과 같은 `inject_memory`(대화 라우트만)로 묶고, 비정상 턴은 뺀다. `source_run_id` 로 경로별 승인·거절 수를 내는 조회 전용 스크립트를 함께 낸다 |
| **Function/UX Effect** | 화면 변화 없음. 전역 플래그를 켜면 에이전트 대화 뒤 메모리 화면의 승인 대기 목록에 후보가 생기고, 사용자가 승인해야 다음 대화에 주입된다 |
| **Core Value** | "모델은 고정, 데이터가 성장" 원칙을 일반 채팅뿐 아니라 실제 업무 경로인 에이전트 대화에서도 동작하게 하고, 켤지 판단할 근거(정밀도)를 숫자로 남긴다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 에이전트 경로에 추출 호출이 0건이라 Phase 3 "자동 축적 메모리 정밀도"를 주 경로에서 측정할 수 없다 |
| **WHO** | P1 에이전트 사용자(대화로 메모리가 쌓임), 운영자(켤지 판단) |
| **RISK** | 웹훅·스케줄 결과가 소유자 메모리 후보로 새어 들어감 / 데이터 위주 답변에서 엉뚱한 후보 / 답변 지연 |
| **SUCCESS** | 대화 라우트 정상 턴만 kickoff 1회, 백그라운드·비정상 턴 0회, 플래그 off 면 no-op, 답변 이벤트 지연 0, 경로별 집계 출력 |
| **SCOPE** | 백엔드만: RunAgentUseCase 호출 1곳 + DI + 계약 테스트 + 조회 스크립트. 마이그레이션·화면 0 |

---

## 1. Overview

### 1.1 Purpose

에이전트 대화에서도 메모리 후보가 쌓이게 하고, 전역 플래그를 켤지 판단할 정밀도 근거를 만든다.

### 1.2 Background

- `idt/src/application/general_chat/use_case.py:590-596` — 답변 확정 후 `self._memory_extractor.kickoff(...)`. 에이전트 경로(`idt/src/application/agent_builder/run_agent_use_case.py`)에는 0건
- `idt/src/application/memory/extraction_service.py` — kickoff 는 sync 즉시 반환(fire-and-forget), `enabled=False` 면 no-op, 실패는 warning 격리, pending 상한(20)·턴당 3개, `source_run_id` 저장
- 메모리 주입(agent-memory-injection)은 `inject_memory` 호출자 opt-in 으로 대화 라우트 3곳(`agent_builder_router.py:322,384`, `ws_router.py:298`)만 True. 웹훅·백그라운드·스케줄·시장 분석은 False(fail-closed)
- 추출 LLM 은 이미 보조 LLM 공급자(`get_utility_llm_provider()`) 경유(`main.py:2864`)
- `ai_run.agent_id` — 일반 채팅은 `"general-chat"`(`general_chat/use_case.py:105`), 에이전트는 실제 agent id → `agent_memory.source_run_id` 로 경로를 나눌 수 있다
- 승인·거절은 `crud_use_case.approve/reject` 와 메모리 화면이 이미 있다

### 1.3 Related Documents

- 제안: `docs/proposals/2026-12-05.md` §2-5
- 비전: `idt/docs/architecture/growing-agent-vision.md` §5 Phase 3
- 선행: `idt/docs/archive/2026-10/agent-memory-injection/` (후속 후보로 이 작업 명시, report:138)
- 호출자 opt-in 규약: 메모리 `run-agent-caller-optin-gating`

---

## 2. Scope

### 2.1 In Scope

- [ ] `RunAgentUseCase` 에 추출 서비스 선택 주입, 정상 답변 저장 뒤 kickoff
- [ ] 호출 조건: `inject_memory=True` 이고 정상 턴일 때만
- [ ] main.py DI 연결(기존 `get_memory_extraction_service()` 싱글턴 재사용)
- [ ] 계약 테스트: 백그라운드 호출자(웹훅·스케줄·잡·시장 분석·RAGAS)는 kickoff 0회
- [ ] 조회 전용 집계 스크립트 `idt/scripts/memory_extraction_precision.py`: 경로(일반 채팅/에이전트)별 승인·거절·대기·삭제 수와 승인률

### 2.2 Out of Scope

- 에이전트별 추출 on/off 설정(마이그레이션 필요) — 정밀도 실측 후 필요하면 다음 사이클
- 관리자 대시보드 카드
- 추출 프롬프트·정책 변경(추출기 품질 개선)
- 전역 플래그 기본값 변경(기본 off 유지)
- 하위 에이전트 내부 턴 추출(부모 런의 최종 답변 1회만)
- 부서(org) 메모리 추출 — 기존 추출은 user scope 후보만 만든다

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | `RunAgentUseCase` 는 정상 답변을 저장한 뒤 `memory_extractor.kickoff(user_id, 질문, 답변, run_id, request_id)` 를 1회 호출한다(stream·execute 공통 경로) | High | Pending |
| FR-02 | `inject_memory=False` 인 호출(웹훅·백그라운드 잡·스케줄·시장 분석·RAGAS 등)은 kickoff 하지 않는다 — 주입과 같은 fail-closed | High | Pending |
| FR-03 | 비정상 턴은 kickoff 하지 않는다: 승인 대기(approval_pending), 반복 한도 도달(limit_reached), 가드 차단, 실행 실패·취소, 대화 저장 안 함(`persist_conversation=False`), 빈 답변 | High | Pending |
| FR-04 | 추출 서비스 미주입(None)이면 기존과 같이 동작한다(테스트·DI 누락 안전) | Medium | Pending |
| FR-05 | kickoff 는 ANSWER_COMPLETED 이벤트 전후 어디서 불러도 답변 송출을 지연시키지 않는다(sync 즉시 반환, 예외 전파 없음) | High | Pending |
| FR-06 | 전역 `memory_extraction_enabled=False`(기본)면 서비스 내부 no-op — 운영 동작 변화 0 | High | Pending |
| FR-07 | 집계 스크립트: `agent_memory.source_run_id` → `ai_run.agent_id` 로 경로(general-chat / agent)를 나누고, 상태별(pending·active·rejected·expired) 건수(삭제는 행 삭제라 집계 밖)와 승인률(승인/(승인+거절))을 기간 인자와 함께 출력. 읽기 전용(SELECT 만) | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 지연 | 답변 이벤트 지연 0(kickoff 는 create_task 만) | 단위 테스트: kickoff 가 동기 반환, 이벤트 순서 불변 |
| 격리 | 추출 실패가 실행 결과·ai_run 상태에 영향 없음 | 서비스 예외 주입 테스트 |
| 보안 | 외부 발송 결과(웹훅·스케줄)가 사용자 메모리 후보가 되지 않음 | AST 계약 테스트(호출자별 inject_memory) |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 대화 라우트(WS·REST·SSE) 정상 턴에서 kickoff 가 정확히 1회, 인자에 사용자 질문·최종 답변·run_id 가 들어간다(단위 테스트)
- [ ] SC-2: `inject_memory=False` 호출과 FR-03 비정상 턴 6종에서 kickoff 0회(단위·계약 테스트)
- [ ] SC-3: 플래그 off(기본)로 기존 에이전트 실행 테스트 회귀 0
- [ ] SC-4: 로컬에서 플래그 on + 에이전트 대화 1회 → `agent_memory` 에 `source_run_id` 가 그 run 인 pending 후보가 생긴다(후보가 없을 수 있으면 로그 "memory candidates extracted" 또는 빈 후보 로그로 호출 확인)
- [ ] SC-5: 집계 스크립트가 로컬 DB 에서 경로별 표를 출력하고 쓰기 쿼리가 없다

### 4.2 Quality Criteria

- [ ] 관련 테스트 통과, 신규 실패 0(master 상시 실패 제외)
- [ ] ruff 신규 오류 0

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 웹훅·스케줄 결과가 소유자 메모리 후보로 들어감 | High | Low | `inject_memory` 재사용(대화 라우트만 True) + 호출자 계약 테스트 |
| 데이터 조회 위주 답변(재무·시세)에서 사용자 선호가 아닌 사실이 후보로 나옴 | Medium | Medium | 후보는 pending — 사람이 승인해야 주입. 집계 스크립트로 에이전트 경로 승인률을 보고 켤지 판단(에이전트별 off 는 다음 사이클) |
| 답변 지연 | Medium | Low | kickoff 는 sync 즉시 반환, 저장 뒤 호출 |
| 추출 LLM 비용 증가(에이전트 턴마다 1회) | Medium | Medium | 기본 off 유지, pending 상한 20 에서 자동 중단(기존), 켤 때 비용 확인 |
| 같은 대화 반복 질문으로 중복 후보 | Low | Medium | 기존 dedup(활성·대기 내용 비교) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `RunAgentUseCase.__init__` | 생성자 | `memory_extractor=None` 선택 인자 추가 |
| `RunAgentUseCase.stream` | 메서드 | 정상 답변 저장 뒤 조건부 kickoff |
| `src/api/main.py` RunAgentUseCase 생성 지점 | DI | `get_memory_extraction_service()` 주입 |
| `idt/scripts/memory_extraction_precision.py` | 신규 | 조회 전용 집계 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `RunAgentUseCase.stream/execute` | 대화 | `agent_builder_router.py:322,384`, `ws_router.py:298` (inject_memory=True) | 추출 대상 — 플래그 on 시 후보 생성 |
| `RunAgentUseCase.execute` | 백그라운드 | 웹훅·스케줄·백그라운드 잡·시장 분석·RAGAS (inject_memory 기본 False) | 영향 없음 — 계약 테스트로 고정 |
| `RunAgentUseCase` 생성 지점 | DI | main.py 내 여러 팩토리, `__new__` 픽스처(테스트) | 선택 인자라 기존 생성 호환. `__new__` 픽스처는 속성 누락 시 1줄 보정 필요할 수 있음 |
| `MemoryExtractionService` | 싱글턴 | 일반 채팅·평가 환류 | 변경 없음(공유) |

### 6.3 Verification

- [ ] 모든 RunAgentUseCase 생성 지점에서 주입 여부 확인(미주입은 None 으로 안전)
- [ ] `tests/contracts/` 의 inject_memory 호출자 계약에 추출 조건 추가 또는 같은 근거로 충분함을 확인
- [ ] `__new__` 로 만드는 테스트 픽스처가 새 속성 없이 깨지지 않는지

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

Enterprise 구조(idt Thin DDD) 그대로.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 호출 범위 | inject_memory 재사용 / 별도 extract_memory 플래그 | **inject_memory 재사용** | 사용자 결정. 대화 라우트 판정 근거가 같고 플래그를 늘리지 않음 |
| 제외 턴 | 비정상 턴 모두 제외 / 답변 있으면 추출 | **모두 제외** | 사용자 결정. 승인 대기·한도 도달 답변은 사용자 선호를 담지 않음 |
| 끄는 단위 | 전역만 / 에이전트별 | **전역만** | 사용자 결정. 후보는 pending, 실측 후 판단 |
| 정밀도 측정 | 조회 스크립트 / 대시보드 / 범위 밖 | **조회 스크립트** | 사용자 결정. 화면 0 |
| 서비스 | 재사용 / 에이전트 전용 추출기 | 재사용 | 같은 정책(dedup·상한·격리)을 두 경로가 공유 |

### 7.3 Clean Architecture Approach

application 계층(RunAgentUseCase)이 application 서비스(MemoryExtractionService, `MemoryExtractorInterface` 경유)를 선택 주입으로 쓴다. 도메인 변경 없음. 스크립트는 `scripts/` 조회 전용(기존 `scan_hidden_template_tokens.py` 형태).

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `idt/CLAUDE.md`, TDD(Red→Green), `uv run python -m pytest`
- [x] 호출자 opt-in 기능은 기본 False + AST 계약 테스트(메모리 `run-agent-caller-optin-gating`)
- [x] 로그는 LoggerInterface, request_id 포함

### 8.2 Conventions to Define/Verify

| Category | Rule |
|----------|------|
| 스크립트 | `uv run python -m scripts.memory_extraction_precision [--days N]`, DB 접속은 `DATABASE_URL` |

### 8.3 Environment Variables Needed

없음(기존 `MEMORY_EXTRACTION_ENABLED` 사용, 기본 off).

---

## 9. Next Steps

1. [ ] `/pdca design agent-run-memory-extraction`
2. [ ] Do: worktree `../wt/agent-run-memory-extraction`
3. [ ] 로컬 플래그 on 실측(SC-4·5)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.2 | 2026-12-07 | Check 반영 — FR-07 상태 이름 정정(deleted→expired) | 배상규 |
| 0.1 | 2026-12-07 | 초안 — inject_memory 재사용·비정상 턴 제외·전역 플래그만·조회 스크립트로 정밀도 측정 | 배상규 |
