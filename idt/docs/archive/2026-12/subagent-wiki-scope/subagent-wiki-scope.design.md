# subagent-wiki-scope 설계 문서

> **요약**: 하위 그래프 실행 구간에만 "위키 조회 기준 에이전트"를 하위 에이전트로 바꾸는 별도 ContextVar 스코프(C안)를 두고, 컴파일 시 하위 에이전트 id로 목차를 주입한다.
>
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-05
> **상태**: Draft v0.1
> **Plan**: `docs/01-plan/features/subagent-wiki-scope.plan.md` (v0.1)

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

### 1.1 설계 목표

- 하위 에이전트는 단독 실행과 같은 위키 범위(자기 승인 위키)를 목차·`wiki_read`·`wiki_list`·위키 우선 검색에서 쓴다.
- `RunContext`와 그 소비처(실행 기록·이미지 생성·시장 분석 포지션)는 바뀌지 않는다.
- 하위 에이전트가 없는 실행은 프롬프트·조회 키가 지금과 똑같다.

### 1.2 설계 원칙

- **조회 키 한 곳**: 위키 조회 기준 에이전트를 정하는 함수는 `current_wiki_agent_id()` 하나뿐이다. 도구 3곳은 이 함수만 부른다.
- **구간 한정**: 값은 하위 그래프 `ainvoke` 구간에서만 바뀌고, `finally`로 반드시 복원한다(`purpose_scope`와 같은 방식).
- **권한 가드 유지**: 소유·승인·만료 가드는 기존 유스케이스(`WikiArticleReadUseCase`, `list_searchable_tree_items`, `WikiFirstSearchUseCase`)가 그대로 맡는다. 바뀌는 것은 가드에 넘기는 에이전트 id뿐이다.

---

## 2. 설계안

### 2.0 비교

| 기준 | A안 최소 | B안 클린 | **C안 실용 (선택)** |
|------|----------|----------|---------------------|
| 방식 | RunContext에 `wiki_agent_id` 필드, 도구마다 대체 로직 | domain 정책·resolver 포트·전략 객체, 도구에 주입 | 별도 ContextVar 스코프 모듈 + 조회 함수 1개 |
| 새 파일 | 0 | 3~4 | 1 |
| 수정 파일 | 5 | 6+ (ToolFactory DI 포함) | 5 |
| RunContext 변경 | 있음(관측성 전용 객체에 권한 범위 값) | 없음 | 없음 |
| 대체 로직 중복 | 3곳 | 없음 | 없음 |
| 확장(연결별 상속) | 어려움 | 쉬움(미리 만듦) | 스코프 값만 바꾸면 됨 |
| 위험 | 낮음 | 과설계, Plan 제외 기능 선반영 | 낮음 |

**선택: C안** (2026-12-05 사용자 선택). 이유: RunContext의 의미를 넓히지 않고, 대체 로직이 한 곳에 모이며, 이미 쓰고 있는 `purpose_scope` 방식과 같다.

### 2.1 구성도

```
WorkflowCompiler.compile(agent_id=부모)
 ├─ _render_prepend_blocks(agent_id=부모) → 부모 목차
 └─ 워커 = 하위 에이전트
     └─ _compile_sub_agent
         ├─ self.compile(..., agent_id=ref_id)   ← 변경 ①: 하위 목차 주입
         └─ _wrap_sub_agent(..., wiki_agent_id=ref_id)
             └─ wrapped(state)
                 with wiki_agent_scope(ref_id):   ← 변경 ②: 구간 전환
                     await sub_graph.ainvoke(...)
                         └─ 하위 워커 도구 호출
                             wiki_read / wiki_list / RunScopedWikiSearch
                               → current_wiki_agent_id()  ← 변경 ③
                                  = 스코프 값(ref_id) 또는 RunContext.agent_id
```

### 2.2 데이터 흐름

1. 최상위 실행: 스코프 값 없음 → `current_wiki_agent_id()` = `RunContext.agent_id` (지금과 같음).
2. 하위 그래프 진입: `wiki_agent_scope(ref_id)`가 ContextVar를 설정한다. LangGraph가 노드 태스크를 만들 때 현재 컨텍스트를 복사하므로 하위 그래프 안의 모든 노드·도구가 같은 값을 본다.
3. 하위 그래프 안에서 또 하위 에이전트를 부르면 스코프가 겹쳐 쌓이고, 가장 안쪽 값이 쓰인다(FR-08).
4. 하위 그래프 종료·예외·취소: `finally`에서 토큰으로 이전 값을 복원한다. 부모 워커의 이후 도구 호출은 부모 id를 쓴다.

### 2.3 의존성

| 대상 | 의존 | 비고 |
|------|------|------|
| `agent_run/wiki_scope.py` | `agent_run/context.get_current_run_context` | 같은 application 레이어 |
| `infrastructure/wiki/wiki_read_tool.py`, `wiki_list_tool.py` | `agent_run/wiki_scope.current_wiki_agent_id` | 지금도 `agent_run.context`를 import함(같은 방향) |
| `application/wiki/run_scoped_wiki_search.py` | 같음 | |
| `workflow_compiler.py` | `agent_run/wiki_scope.wiki_agent_scope` | |

---

## 3. 데이터 모델

### 3.1 새 모듈 `src/application/agent_run/wiki_scope.py`

```python
"""하위 에이전트 실행 구간의 위키 조회 기준 에이전트 (subagent-wiki-scope).

RunContext.agent_id(최상위 에이전트, 실행 기록용)는 바꾸지 않는다.
위키 도구는 current_wiki_agent_id()로만 조회 키를 얻는다.
"""
_wiki_agent_id: ContextVar[str | None] = ContextVar("_wiki_agent_id", default=None)

@contextmanager
def wiki_agent_scope(agent_id: str | None) -> Iterator[None]:
    """agent_id가 비어 있으면 아무것도 바꾸지 않는다."""
    if not agent_id:
        yield
        return
    token = _wiki_agent_id.set(agent_id)
    try:
        yield
    finally:
        _wiki_agent_id.reset(token)

def current_wiki_agent_id() -> str | None:
    """스코프 값 → 없으면 RunContext.agent_id → 둘 다 없으면 None."""
    scoped = _wiki_agent_id.get()
    if scoped:
        return scoped
    ctx = get_current_run_context()
    return getattr(ctx, "agent_id", None) if ctx is not None else None
```

- 동기 `contextmanager`로 충분하다. `async with`가 아니어도 `with` 블록 안의 `await`는 같은 태스크 컨텍스트에서 실행된다.
- RunContext가 없는데 스코프 값만 있는 경우(그래프 밖 호출)는 실제로 생기지 않지만, 생겨도 스코프 값을 쓴다.

### 3.2 DB

변경 없음. 마이그레이션 0.

---

## 4. 인터페이스 변경

API 엔드포인트 변경은 없다. 내부 시그니처만 바뀐다.

| 대상 | 변경 전 | 변경 후 |
|------|---------|---------|
| `_compile_sub_agent` → `self.compile(...)` | `agent_id` 전달 안 함 | `agent_id=ref_id` |
| `_wrap_sub_agent(worker_id, sub_graph, strategy, *, supports_vision, provider, token_limit)` | — | 키워드 인자 `wiki_agent_id: str \| None = None` 추가. 기본값 None이면 스코프를 열지 않는다(`__new__` 픽스처·기존 테스트 호환) |
| `wrapped(state)` | `await sub_graph.ainvoke(...)` | `with wiki_agent_scope(wiki_agent_id): result = await sub_graph.ainvoke(...)` |
| `WikiReadTool._arun` | `getattr(ctx, "agent_id", None)` | `current_wiki_agent_id()` |
| `WikiListTool._arun` | 같음 | `current_wiki_agent_id()` |
| `RunScopedWikiSearch.execute` | 같음 | `current_wiki_agent_id()` |

`compile()`에 `agent_id=ref_id`를 넘기면 바뀌는 곳은 다음 두 곳뿐이다(코드 확인).
- `_render_prepend_blocks`: 목차 주입. 하위 에이전트에 `wiki_read` 워커가 있을 때만 주입한다(기존 조건 그대로).
- `_effective_gate_settings`: 승인 게이트 기본 적용 로그의 `agent_id`. 동작 영향 없음.

---

## 5. UI/UX

해당 없음.

---

## 6. 오류 처리

| 상황 | 처리 |
|------|------|
| 하위 그래프 예외 | `finally`로 스코프 복원 후 예외를 그대로 전파(기존 동작) |
| 취소(`CancelledError`) | 같음. `finally`가 복원 |
| 하위 에이전트 목차 조회 실패 | `WikiTocProvider.render_block`의 기존 처리(빈 블록 + 로그) 그대로 |
| 부모 위키 문서 id로 `wiki_read` 호출 | 하위 id로 소유 가드가 걸려 기존 `FAIL_TEXT` 반환 |
| 스코프 값·RunContext 모두 없음 | `None` → 도구는 기존처럼 `FAIL_TEXT` / 폴백 검색 |

---

## 7. 보안

- 열람 가능 범위는 "현재 실행 중인 에이전트 자신의 승인 위키"다. 하위 에이전트로 실행되면 부모 위키는 보지 못한다. 범위가 넓어지는 변경이 아니라 대상만 바뀐다.
- 하위 에이전트 연결 자체는 기존 권한 체계(도구 권한·순환 참조 정책)를 거친 것이므로, 연결된 하위 에이전트의 위키를 실행 중에 읽는 것은 그 에이전트를 단독 실행할 때와 같은 권한이다.
- 스코프 값은 코드(컴파일러)만 설정한다. LLM 입력이나 도구 인자로 바꿀 수 없다.

---

## 8. 테스트 계획

L1(API)·L2(UI)·L3(E2E 브라우저)는 해당 없음. 단위 테스트 + 로컬 실런으로 검증한다.

### 8.1 단위 테스트

| ID | 파일 | 내용 | 관련 |
|----|------|------|------|
| T-1 | `tests/application/agent_run/test_wiki_scope.py` | 스코프 밖: RunContext.agent_id 반환 / RunContext 없음: None | FR-06 |
| T-2 | 같음 | 스코프 안: 스코프 값 반환, 나오면 이전 값 | FR-02 |
| T-3 | 같음 | 중첩 스코프: 안쪽 값 → 나오면 바깥 값 | FR-08 |
| T-4 | 같음 | 스코프 안 예외·취소(`CancelledError`): 전파되고 값 복원 / `agent_id` 빈 값이면 변경 없음 | FR-02 |
| T-5 | 같음 | 스코프 안에서 `RunContext.agent_id`는 그대로 | FR-07, SC-4 |
| T-6 | 같음 | 실제 LangGraph `StateGraph` 노드(비동기)가 스코프 값을 읽는다(컨텍스트 전파 확인) | SC-2 |
| T-7 | `tests/application/agent_builder/test_sub_agent_wiki_scope.py` | `_compile_sub_agent`가 `compile(agent_id=ref_id)`로 호출 → 페이크 `WikiTocProvider.render_block`이 ref_id로 1회 호출, 하위 supervisor 프롬프트에 목차 포함 | FR-01, SC-1 |
| T-8 | 같음 | 하위 에이전트에 `wiki_read` 워커가 없으면 목차 조회 0회 | FR-01 |
| T-9 | 같음 | `_wrap_sub_agent(wiki_agent_id=X)`의 `wrapped`: 페이크 sub_graph의 `ainvoke` 안에서 `current_wiki_agent_id()==X`, 끝나면 부모 id | FR-02, SC-3 |
| T-10 | 같음 | 페이크 sub_graph가 예외를 던져도 래퍼 종료 후 부모 id | SC-3 |
| T-11 | 같음 | `wiki_agent_id` 미지정(None)이면 스코프 없음 — 기존 동작 | 호환 |
| T-12 | `tests/infrastructure/wiki/test_wiki_read_tool.py` (추가) | 스코프 안에서 `WikiArticleReadUseCase`에 스코프 id 전달 | FR-03 |
| T-13 | `tests/infrastructure/wiki/test_wiki_list_tool.py` (추가) | 스코프 안에서 저장소 조회에 스코프 id 전달 | FR-04 |
| T-14 | `tests/application/wiki/test_run_scoped_wiki_search.py` (추가) | 스코프 안에서 `WikiFirstSearchUseCase`에 스코프 id 전달 | FR-05 |
| T-15 | 같은 3파일 | 스코프 밖에서는 기존처럼 RunContext.agent_id | FR-06 |

### 8.2 회귀

- `tests/application/agent_builder/` 중 하위 에이전트 관련(`test_agent_iteration_limit.py`, `test_agent_token_limit_runtime.py`, `test_sub_agent_image_forward.py`, `test_gated_run_termination.py`, `test_workflow_compiler_memory.py` 등), `tests/infrastructure/wiki/`, `tests/application/wiki/`, `tests/application/agent_run/`.
- 전체 회귀 후 신규 실패 0 확인(master 상시 실패 목록 제외).

### 8.3 로컬 실런 (SC-5·SC-6)

준비(로컬 DB):
1. 하위 에이전트 S: 워커에 `wiki_read` 포함. 승인 위키 문서 1건(예: "부서 기준 — 승인 한도는 X원"이라는 부모 위키에 없는 고유 문구).
2. 부모 에이전트 P: 워커로 S를 연결. 승인 위키 문서 1건(다른 고유 문구).
3. P를 실행해 S의 위키 내용이 필요한 질문을 한다.

확인:
- `ai_tool_call`에서 S 워커 구간의 `wiki_read` 호출 `arguments_json.article_id`가 S 소유 문서 id다.
- 최종 답변에 S 위키의 고유 문구가 들어 있다.
- SC-6: S 그래프 안에서 P 문서 id로 `wiki_read`를 부르면 `FAIL_TEXT`가 돌아온다. 실런으로 유도하기 어려우면 T-12와 같은 조건의 단위 테스트(부모 id 문서는 가드가 거부)로 대신한다.

---

## 9. 레이어 배치

| 구성 | 레이어 | 위치 |
|------|--------|------|
| `wiki_agent_scope`, `current_wiki_agent_id` | application | `src/application/agent_run/wiki_scope.py` |
| 컴파일러 변경 | application | `src/application/agent_builder/workflow_compiler.py` |
| 위키 우선 검색 어댑터 | application | `src/application/wiki/run_scoped_wiki_search.py` |
| 위키 도구 | infrastructure | `src/infrastructure/wiki/wiki_read_tool.py`, `wiki_list_tool.py` |

domain 변경 없음. infrastructure → application(agent_run) 의존은 기존 도구들과 같은 방향이다.

---

## 10. 코딩 규칙

- 함수 40줄 이하, if 중첩 2단계 이하. `wrapped`는 이미 길어서 `with` 한 줄만 추가하고 다른 로직은 넣지 않는다.
- 설계 참조 주석: `# Design Ref: subagent-wiki-scope §2.2 — ...`, `# Plan SC: SC-n`.
- 로그: 스코프 진입·종료에는 로그를 남기지 않는다(노드마다 호출되는 경로). 목차 조회 로그는 `WikiTocProvider` 기존 로그를 그대로 쓴다.
- 도구·어댑터 모듈 docstring의 "RunContext의 agent_id로 자기 위키만" 문구를 "현재 실행 중인 에이전트(current_wiki_agent_id)"로 고친다.
- `_render_prepend_blocks` docstring의 "agent_id(최상위만)"을 고친다.

---

## 11. 구현 가이드

### 11.1 파일

| 구분 | 파일 |
|------|------|
| 신규 | `src/application/agent_run/wiki_scope.py` |
| 신규 테스트 | `tests/application/agent_run/test_wiki_scope.py`, `tests/application/agent_builder/test_sub_agent_wiki_scope.py` |
| 수정 | `src/application/agent_builder/workflow_compiler.py` (`_compile_sub_agent`, `_wrap_sub_agent`, docstring) |
| 수정 | `src/infrastructure/wiki/wiki_read_tool.py`, `src/infrastructure/wiki/wiki_list_tool.py`, `src/application/wiki/run_scoped_wiki_search.py` |
| 테스트 추가 | `tests/infrastructure/wiki/test_wiki_read_tool.py`, `test_wiki_list_tool.py`, `tests/application/wiki/test_run_scoped_wiki_search.py` |
| 테스트 기대값 갱신 | `tests/application/agent_builder/test_workflow_compiler_sub_agent.py` C3 — `_wrap_sub_agent` 호출 인자에 `wiki_agent_id` 추가 (v0.2, analysis G-1) |

예상 변경: 소스 약 60줄, 테스트 약 250줄.

### 11.2 구현 순서 (TDD)

1. T-1~T-6 작성 → 실패 확인 → `wiki_scope.py` 구현 → 통과
2. T-12~T-15 작성 → 실패 → 도구 3곳 조회 키 교체 → 통과
3. T-7~T-11 작성 → 실패 → 컴파일러 2곳 변경 → 통과
4. 회귀(§8.2) → 로컬 실런(§8.3)

### 11.3 세션 가이드

#### 모듈 지도

| 모듈 | 범위 | 테스트 | 의존 |
|------|------|--------|------|
| module-1 | `wiki_scope.py` | T-1~T-6 | 없음 |
| module-2 | 도구 3곳 조회 키 교체 | T-12~T-15 | module-1 |
| module-3 | 컴파일러 목차 주입 + 래퍼 스코프 | T-7~T-11 | module-1 |
| module-4 | 회귀 + 로컬 실런 (SC-5·6·7) | §8.2·8.3 | module-1~3 |

#### 권장 세션

- 세션 1: `/pdca do subagent-wiki-scope --scope module-1,module-2,module-3` (작은 변경이라 한 번에)
- 세션 2: `--scope module-4` (로컬 DB에 시연 에이전트·위키 준비, 백엔드는 사용자가 기동)

작업 위치: worktree `wt/subagent-wiki-scope` (base: master 최신).

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-05 | 첫 작성. C안(별도 ContextVar 스코프) 선택 | 배상규 |
| 0.2 | 2026-12-05 | Check 반영: §11.1에 C3 기대값 갱신 파일 추가, §8.1 T-4에 취소(CancelledError) 복원 테스트 포함 | 배상규 |
