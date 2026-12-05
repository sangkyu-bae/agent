# subagent-wiki-scope 계획 문서

> **요약**: 하위 에이전트로 실행될 때도 그 에이전트 자신의 승인 위키를 목차·열람·목록·위키 우선 검색에 사용하게 한다.
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-05
> **상태**: Draft v0.1
> **출처**: `docs/proposals/2026-12-05.md` §2-4 (기준 커밋 `161edd81`)

---

## Executive Summary

| 관점 | 내용 |
|------|------|
| **문제** | 여러 에이전트를 조합하면 하위 에이전트에 등록한 위키(부서 기준·절차)가 쓰이지 않는다. 하위 에이전트에는 위키 목차가 주입되지 않고, `wiki_read`·`wiki_list`·위키 우선 검색은 최상위(부모) 에이전트의 위키를 조회한다. |
| **해결** | 하위 에이전트를 컴파일할 때 그 에이전트 id로 목차를 주입한다. 하위 그래프를 실행하는 동안에는 위키 조회 기준 에이전트를 하위 에이전트로 바꿔서 도구 3종이 하위 에이전트 자신의 위키를 조회하게 한다. 실행 기록에 쓰는 `RunContext.agent_id`는 바꾸지 않는다. |
| **기능·사용자 효과** | 하위 에이전트를 단독으로 실행할 때와 부모에 연결해 실행할 때 같은 위키를 본다. 부서 기준을 하위 에이전트 지침에 옮겨 적는 우회가 필요 없어진다. |
| **핵심 가치** | 에이전트 소유자(P2)가 에이전트별로 쌓은 위키가 조합 실행에서도 그대로 쓰인다. S2 "wiki-first" 단계가 하위 에이전트에도 적용된다. |

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 하위 에이전트로 실행되면 자기 위키 목차가 없고, 위키 도구는 부모 위키를 조회해 등록한 부서 기준이 무시된다 |
| **WHO** | P2(KB 운영자·에이전트 소유자): 에이전트를 조합해 부서 업무를 맡기는 사람 |
| **RISK** | `RunContext.agent_id`를 그대로 바꾸면 이미지 생성 기록·시장 분석 포지션의 소유 에이전트가 달라진다 → 위키 조회 전용 키를 따로 둔다 |
| **SUCCESS** | 로컬 실런에서 하위 에이전트가 자기 위키 문서를 목차에서 골라 열람해 답하고, 부모 위키 id 열람은 거부된다 |
| **SCOPE** | 백엔드만: 컴파일러 목차 주입 1곳 + 하위 그래프 실행 중 위키 조회 키 전환 + 도구 3종 조회 키 교체. 마이그레이션 0, 화면 0 |

---

## 1. 개요

### 1.1 목적

에이전트가 하위 에이전트로 실행될 때도 단독 실행과 같은 위키 범위(자기 승인 위키)를 쓰게 한다.

### 1.2 배경

- wiki-agentic-navigation(2026-07)이 위키 목차 주입을 최상위 에이전트로 한정했다. `workflow_compiler.py:1546` docstring에 "agent_id(최상위만)"이라고 적혀 있다.
- `_compile_sub_agent`(`workflow_compiler.py:1572`)는 `self.compile(...)`에 `agent_id`를 넘기지 않는다. 그래서 `_render_prepend_blocks`(:1558)의 조건 `agent_id`가 거짓이 되어 하위 에이전트에는 목차가 주입되지 않는다.
- 위키를 조회하는 경로 3곳이 모두 `RunContext.agent_id`(최상위 에이전트)를 쓴다.
  - `src/infrastructure/wiki/wiki_read_tool.py:65`
  - `src/infrastructure/wiki/wiki_list_tool.py:92`
  - `src/application/wiki/run_scoped_wiki_search.py:38` (`internal_document_search`의 위키 우선 검색)
- 하위 에이전트에 목차만 주입하고 도구를 그대로 두면, 목차에 있는 하위 에이전트 문서 id를 `wiki_read`가 부모 소유로 조회해 "찾을 수 없음"으로 실패한다. 그래서 4곳을 함께 바꿔야 한다.
- 시연에서는 부서 기준을 하위 에이전트 지침에 직접 넣어 우회했다.

### 1.3 관련 문서

- 제안: `docs/proposals/2026-12-05.md` §2-4
- 원설계: `docs/archive/2026-07/wiki-agentic-navigation/` (루트 docs)
- 하위 에이전트 입력 범위: subagent-context-scope (`resolve_strategy`, `workflow_compiler.py` FR-09)
- 유저 시나리오: `docs/USER-SCENARIOS.md` P2 · S2

---

## 2. 범위

### 2.1 포함

- [ ] `_compile_sub_agent`가 하위 에이전트 id(`ref_id`)로 위키 목차를 주입한다 (하위 에이전트에 `wiki_read` 워커가 있을 때만, 기존 조건 그대로)
- [ ] 하위 그래프를 실행하는 동안 위키 조회 기준 에이전트를 하위 에이전트로 바꾸고, 끝나면(예외 포함) 원래 값으로 되돌린다
- [ ] `wiki_read`·`wiki_list`·`RunScopedWikiSearch`가 위키 조회 기준 에이전트를 쓴다. 값이 없으면 기존처럼 `RunContext.agent_id`를 쓴다
- [ ] 하위 에이전트가 다시 하위 에이전트를 부르는 중첩 구조에서도 가장 안쪽 에이전트 기준으로 동작한다
- [ ] 단위 테스트 + 로컬 실런 검증

### 2.2 제외

- 부모 위키를 하위 에이전트에 물려주는 연결별 설정 (후속 후보)
- 부모 위키와 하위 위키를 합쳐 보여주는 방식
- 메모리 블록 주입 범위 (지금처럼 하위 에이전트에는 넣지 않음)
- 위키 승인·만료·소유 가드 로직 변경 (`WikiArticleReadUseCase` 그대로)
- General Chat 경로, 화면, DB 마이그레이션
- `RunContext.agent_id` 의미 변경 (실행 기록·이미지 생성·시장 분석 포지션은 계속 최상위 에이전트 기준)

---

## 3. 요구사항

### 3.1 기능 요구사항

| ID | 요구사항 | 우선순위 | 상태 |
|----|----------|----------|------|
| FR-01 | 하위 에이전트 컴파일 시 `agent_id=ref_id`로 목차를 주입한다. 하위 에이전트에 `wiki_read` 워커가 없으면 주입하지 않는다 | High | Pending |
| FR-02 | 하위 그래프 실행 구간에서만 위키 조회 기준 에이전트가 하위 에이전트 id가 된다. 종료·예외·취소 시 이전 값으로 복원한다 | High | Pending |
| FR-03 | `wiki_read`는 위키 조회 기준 에이전트의 승인 위키만 열람한다. 부모 위키 문서 id를 주면 기존 실패 문구를 반환한다 | High | Pending |
| FR-04 | `wiki_list`는 위키 조회 기준 에이전트의 위키 트리만 보여준다 | High | Pending |
| FR-05 | `internal_document_search`의 위키 우선 검색은 위키 조회 기준 에이전트의 승인 위키를 먼저 검색한다 | High | Pending |
| FR-06 | 위키 조회 기준 값이 없으면(최상위 실행·기존 호출) 지금과 똑같이 `RunContext.agent_id`를 쓴다 | High | Pending |
| FR-07 | `RunContext.agent_id`·`user_id`·`run_id`·step 계층 기록은 바뀌지 않는다 | High | Pending |
| FR-08 | 중첩(하위의 하위)에서는 가장 안쪽 에이전트가 기준이 되고, 바깥으로 나오면 바깥 에이전트 기준으로 돌아간다 | Medium | Pending |

### 3.2 비기능 요구사항

| 구분 | 기준 | 확인 방법 |
|------|------|-----------|
| 보안 | 다른 에이전트 위키를 열람하지 못하는 가드(수평 권한 상승 차단)를 유지한다. 열람 가능 범위는 "현재 실행 중인 에이전트 자신의 승인 위키"뿐이다 | 부모 문서 id 거부 테스트 |
| 호환 | 하위 에이전트가 없는 에이전트·General Chat의 동작·프롬프트는 바이트 단위로 같다 | 기존 컴파일러·위키 도구 테스트 회귀 |
| 비용 | 하위 에이전트 1개당 목차 조회 1회가 늘어난다 (`wiki_read` 워커가 있을 때만) | 실런 로그 |

---

## 4. 성공 기준

| ID | 기준 | 확인 방법 |
|----|------|-----------|
| SC-1 | 하위 에이전트(`wiki_read` 보유)를 컴파일하면 그 에이전트 id로 목차 조회가 1회 일어나고 supervisor 프롬프트에 목차가 들어간다 | 단위 테스트 |
| SC-2 | 하위 그래프 안에서 호출된 `wiki_read`·`wiki_list`·`RunScopedWikiSearch`가 하위 에이전트 id로 조회한다 | 단위 테스트 |
| SC-3 | 하위 그래프가 끝나거나 예외를 던진 뒤 부모 워커의 위키 도구는 다시 부모 id로 조회한다 | 단위 테스트 |
| SC-4 | 실행 중 `RunContext.agent_id`는 처음부터 끝까지 최상위 에이전트 id다 | 단위 테스트 |
| SC-5 | 로컬 실런: 부모·하위 에이전트에 서로 다른 승인 위키를 등록하고 실행하면, 하위 에이전트가 자기 위키 문서를 열람해(`ai_tool_call`의 article_id 확인) 그 내용으로 답한다 | 로컬 실런 |
| SC-6 | 로컬 실런: 하위 에이전트가 부모 위키 문서 id로 `wiki_read`를 호출하면 실패 문구가 돌아온다 (또는 단위 테스트로 같은 조건 확인) | 실런 또는 단위 테스트 |
| SC-7 | 관련 기존 테스트 신규 실패 0 (master 상시 실패 목록 제외) | `uv run python -m pytest` |

### 4.1 완료 조건

- [ ] FR-01~08 구현, 테스트 먼저 작성(TDD)
- [ ] SC-1~7 충족
- [ ] 변경 파일만 ruff 통과

---

## 5. 위험과 대응

| 위험 | 영향 | 가능성 | 대응 |
|------|------|--------|------|
| `RunContext.agent_id`를 바꾸면 이미지 생성 기록(`image_generation/use_case.py:155`)·시장 분석 포지션(`market_analysis/positions.py:306,374`)의 에이전트가 하위 에이전트로 바뀐다 | High | 높음(그대로 바꿀 경우) | `agent_id`는 두고 위키 조회 전용 값을 따로 둔다 (FR-07, SC-4) |
| 위키 조회 기준 복원 누락 시 부모 워커가 하위 위키를 보게 된다 | Medium | 중간 | ContextVar 토큰 기반 set/reset을 `try/finally`로 감싼다 (SC-3) |
| step 추적(`step_tracking.py:257`)이 RunContext를 `replace`로 다시 만들 때 새 값이 빠지거나 덮어써진다 | Medium | 중간 | 설계 단계에서 RunContext 필드로 둘지 별도 ContextVar로 둘지 정하고, step 진입·종료를 거친 뒤에도 값이 유지되는지 테스트한다 |
| 하위 에이전트 목차가 부모 supervisor에는 보이지 않는데 부모가 하위 위키 내용을 기대해 위임 판단이 달라질 수 있다 | Low | 낮음 | 부모 위임은 기존처럼 하위 에이전트 설명으로 판단한다. 동작 변경 없음 |
| 하위 에이전트마다 목차 조회가 늘어 지연이 생긴다 | Low | 낮음 | 기존 `WikiTocProvider` 조회 1회. 실런에서 지연 확인 |

---

## 6. 영향 분석

### 6.1 바뀌는 자원

| 자원 | 종류 | 변경 내용 |
|------|------|-----------|
| `WorkflowCompiler._compile_sub_agent` | 애플리케이션 | 하위 `compile()`에 `agent_id=ref_id` 전달 |
| `WorkflowCompiler._wrap_sub_agent` (`wrapped`) | 애플리케이션 | 하위 그래프 `ainvoke` 구간에서 위키 조회 기준 에이전트를 설정·복원 |
| 위키 조회 기준 에이전트 값 | 런타임 컨텍스트 | 신규. RunContext 필드 또는 별도 ContextVar (Design에서 결정) |
| `WikiReadTool._arun`, `WikiListTool._arun`, `RunScopedWikiSearch.execute` | 도구·어댑터 | 조회 키를 "위키 조회 기준 → 없으면 `RunContext.agent_id`"로 교체 |

### 6.2 현재 사용처

| 자원 | 동작 | 코드 경로 | 영향 |
|------|------|-----------|------|
| `compile(agent_id=...)` | 목차 주입 | `_render_prepend_blocks` (:1558) | 하위 에이전트에도 주입됨 (의도한 변경) |
| `compile(agent_id=...)` | 로그 | `_effective_gate_settings` (:1722) 승인 게이트 기본 적용 로그 | 하위 컴파일 로그에 하위 id가 찍힘. 동작 영향 없음 |
| `RunContext.agent_id` | 읽기 | `image_generation/use_case.py:155` | 영향 없음 (바꾸지 않음) |
| `RunContext.agent_id` | 읽기 | `market_analysis/positions.py:306,374` | 영향 없음 |
| `RunContext.agent_id` | 읽기 | `wiki_read_tool.py:65`, `wiki_list_tool.py:92`, `run_scoped_wiki_search.py:38` | 조회 키 교체 대상 |
| `RunContext` 재생성 | 쓰기 | `step_tracking.py:257~` (step 진입 시 `set_current_run_context`) | 새 값 보존 여부 확인 필요 |
| `RunContext` 생성 | 쓰기 | `run_agent_use_case.py:1052`, `general_chat/use_case.py:292` | 기본값 없음 → 기존 동작 |

### 6.3 확인

- [ ] 위 사용처 전부 회귀 테스트로 확인
- [ ] General Chat 경로(하위 에이전트 없음) 영향 없음 확인

---

## 7. 아키텍처 고려사항

- 레이어: application(컴파일러·위키 검색 어댑터) + infrastructure(위키 도구) + application/agent_run(컨텍스트). domain 변경 없음.
- 위키 조회 기준 값을 어디에 둘지(RunContext 필드 vs 별도 ContextVar vs 도구 생성 시 주입)는 Design에서 3안을 비교해 정한다. 제약: 도구는 `ToolFactory` 싱글톤이라 생성 시 주입은 하위 에이전트마다 도구를 새로 만들어야 한다.
- 기본 범위는 "자기 위키만"으로 고정한다. 연결별 상속 설정은 만들지 않는다.

---

## 8. 규칙 전제

- `idt/CLAUDE.md` TDD: 테스트 먼저 작성
- 테스트 실행은 `uv run python -m pytest`
- ruff는 변경 파일 목록에만 실행 (`src` 전체에 `--fix` 금지)
- 작업은 worktree(`wt/subagent-wiki-scope`)에서 진행

---

## 9. 다음 단계

1. [ ] `/pdca design subagent-wiki-scope`
2. [ ] `/pdca do subagent-wiki-scope`
3. [ ] `/pdca analyze subagent-wiki-scope`

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-05 | 첫 작성. 결정: 기본 범위 자기 위키만, 연결별 설정 없음, 4경로 모두 적용, 단위 테스트 + 로컬 실런 | 배상규 |
