# subagent-wiki-scope 분석 보고서 (Check)

> **분석 대상**: worktree `wt/subagent-wiki-scope` (브랜치 `feat/subagent-wiki-scope`, base `161edd81`, 미커밋)
> **Plan**: `docs/01-plan/features/subagent-wiki-scope.plan.md` v0.1
> **Design**: `docs/02-design/features/subagent-wiki-scope.design.md` v0.1 (C안)
> **작성일**: 2026-12-05
> **일치율**: **99.5%** (런타임 포함 공식)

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

## 전략 정합성

- **푼 문제가 맞는가**: 맞다. 로컬 실런(run `e20558a6`)에서 부모에 연결된 하위 에이전트가 자기 위키 문서를 열람했고, 답변에 하위 위키에만 있는 근거 코드 `KILO-7731`이 들어갔다.
- **설계 결정 준수**: C안(별도 ContextVar 스코프, RunContext 무변경)을 그대로 따랐다. `RunContext.agent_id`는 하위 그래프 안에서도 부모 id로 남는다(T-5, T-9).
- **Plan 범위 밖 구현 없음**: 연결별 상속 설정·화면·마이그레이션 없음.

### 성공 기준

| ID | 기준 | 결과 | 근거 |
|----|------|------|------|
| SC-1 | 하위 에이전트 id로 목차 조회 1회, supervisor 프롬프트에 목차 | ✅ | `test_sub_agent_wiki_scope.py::test_sub_agent_with_wiki_read_gets_own_toc`, 실런 목차 조회 `[부모, 하위]` 각 1회 |
| SC-2 | 하위 그래프 안 도구 3종이 하위 id로 조회 | ✅ | T-6(실제 StateGraph), T-9, T-12~T-14, 실런 depth 1 `wiki_read` |
| SC-3 | 종료·예외 후 부모 id로 복원 | ✅ | T-2·T-4(스코프), T-10(래퍼 예외) |
| SC-4 | `RunContext.agent_id`는 실행 내내 최상위 id | ✅ | T-5, T-9(`seen == [("agent-child", "agent-parent")]`) |
| SC-5 | 로컬 실런: 하위 에이전트가 자기 위키 문서를 열람해 답함 | ✅ | run `e20558a6`: 단계 5 `wiki_read_worker`(depth 1) → `wiki_read {"article_id": "e9a330be…"}`(하위 소유 문서) SUCCESS, 최종 답변에 `KILO-7731` |
| SC-6 | 부모 위키 문서 id 열람은 실패 문구 | ✅ (단위 테스트로 대체) | `test_wiki_read_tool.py::TestSubAgentWikiScope::test_scope_rejects_parent_owned_article`. Design §8.3이 허용한 대체 방식 |
| SC-7 | 기존 테스트 신규 실패 0 | ✅ | 전체 15,938건 중 실패 57 = 상시 실패 55 + worktree venv의 `langchain-anthropic` 1.9.0 환경 차이 2건(`test_large_table_summary::test_anthropic`, `test_llm_factory_anthropic_sampling::test_legacy_model_keeps_temperature`, 메인 venv 1.6.1에서는 통과) |

**성공률: 7/7**

### 결정 기록 확인

| 결정 | 출처 | 지켜졌는가 |
|------|------|-----------|
| 기본 범위는 자기 위키만 | Plan | ✅ 하위 그래프 구간은 하위 id만 사용, 부모 문서 거부 |
| 연결별 상속 설정 없음 | Plan | ✅ |
| 4경로 모두 적용 | Plan | ✅ 목차(컴파일러)·`wiki_read`·`wiki_list`·`RunScopedWikiSearch` |
| C안: 별도 ContextVar 스코프, RunContext 무변경 | Design | ✅ `src/application/agent_run/wiki_scope.py` |

---

## 1. 분석 범위

| 구분 | 파일 |
|------|------|
| 신규 | `src/application/agent_run/wiki_scope.py` |
| 수정 | `src/application/agent_builder/workflow_compiler.py`, `src/infrastructure/wiki/wiki_read_tool.py`, `src/infrastructure/wiki/wiki_list_tool.py`, `src/application/wiki/run_scoped_wiki_search.py` |
| 테스트 신규 | `tests/application/agent_run/test_wiki_scope.py`(9), `tests/application/agent_builder/test_sub_agent_wiki_scope.py`(6) |
| 테스트 추가·수정 | `test_wiki_read_tool.py`(+3), `test_wiki_list_tool.py`(+2), `test_run_scoped_wiki_search.py`(+2), `test_workflow_compiler_sub_agent.py`(C3 기대값 1줄) |

---

## 2. 설계 대비 구현

### 2.1 구조 (Design §4 인터페이스 표)

| 항목 | 설계 | 구현 | 일치 |
|------|------|------|:---:|
| `_compile_sub_agent` → `compile(agent_id=ref_id)` | 있음 | `workflow_compiler.py` `_compile_sub_agent` | ✅ |
| `_wrap_sub_agent(..., wiki_agent_id=None)` | 키워드 인자, 기본 None | 그대로 | ✅ |
| `wrapped`의 `ainvoke`를 `wiki_agent_scope`로 감쌈 | 있음 | 그대로 | ✅ |
| `wiki_read`·`wiki_list`·`RunScopedWikiSearch` 조회 키 | `current_wiki_agent_id()` | 3곳 모두 교체, `get_current_run_context` import 제거 | ✅ |
| `wiki_scope.py` API | `wiki_agent_scope`, `current_wiki_agent_id` | Design §3.1 코드와 동일 | ✅ |
| docstring 갱신(§10) | 도구 3곳 + `_render_prepend_blocks` | 4곳 갱신 | ✅ |

위키 조회 경로가 더 있는지 확인했다: `list_searchable_tree_items`·`search_similar`를 부르는 곳은 `toc_provider`(목차), `wiki_list_tool`, `wiki_first_search_use_case`뿐이고 모두 이번 변경 대상이다.

### 2.2 기능 깊이

- 빈 값(`None`, `""`) 스코프는 아무것도 바꾸지 않는다(T-4 매개변수 테스트).
- 중첩 스코프(하위의 하위)는 가장 안쪽 값을 쓰고 바깥으로 복원된다(T-3).
- LangGraph 노드 태스크로 컨텍스트가 전파된다(T-6, 실제 `StateGraph`).
- 취소(`CancelledError`)는 테스트하지 않았다. `contextmanager`의 `finally`가 예외 종류와 무관하게 복원하므로 동작은 같다(Minor, 아래 G-2).

### 2.3 API 계약

외부 API 변경 없음. 프론트엔드 동기화 대상 없음.

### 2.4 런타임 검증

| 종류 | 결과 |
|------|------|
| 단위 테스트(신규·추가 22건) | 모두 통과 |
| 관련 디렉터리 회귀(2,207건) | C3 기대값 갱신 후 신규 실패 0 |
| 전체 회귀(15,938건) | 실패 57 = 상시 55 + 환경 차이 2, 신규 0 |
| 로컬 실런(인프로세스 TestClient, 실제 DB·LLM) | SC-5 충족. 트레이스는 아래 |

실런 트레이스 요약 (run `e20558a6-7b68-4bb7-90ee-66a04be48a2d`):

```
목차 조회: b52f38dc(부모) 1회, a1903c56(하위) 1회
step 3  sub_agent_[L3]_여신기준(하위)_0  depth 0
step 4  supervisor                     depth 1
step 5  wiki_read_worker               depth 1
        └ wiki_read {"article_id": "e9a330be…"}  (하위 소유 문서) SUCCESS
step 10 final_answer                   depth 0 → "… 근거 코드: KILO-7731"
```

실런용 `[L3]` 에이전트 2개는 실행 후 soft delete했다(위키 문서 2건은 남음).

### 2.5 일치율

| 축 | 점수 |
|----|------|
| 구조 | 100 |
| 기능 깊이 | 98 (취소 경로 테스트 없음) |
| 계약 | 100 (변경 없음) |
| 런타임 | 100 |
| **종합** | 0.15×100 + 0.25×98 + 0.25×100 + 0.35×100 = **99.5%** |

---

## 3. 코드 품질

- `ruff`: 변경 파일에서 master 대비 새 오류 0(신규 파일 3개 통과, 기존 파일은 master와 같은 목록).
- 함수 길이·중첩: `wrapped`에 `with` 한 단계만 추가. 새 함수 2개는 10줄 이하.
- 보안: 열람 범위는 "현재 실행 중인 에이전트 자신의 승인 위키"로 대상만 바뀌었고, 소유·승인·만료 가드는 기존 유스케이스가 그대로 맡는다. 부모 문서 거부를 테스트로 확인했다.

## 4. 아키텍처 준수

- 새 모듈은 application(`agent_run`)에 있다. infrastructure 도구 → application `agent_run` 의존은 기존 도구들이 `agent_run.context`를 import하던 것과 같은 방향이다.
- domain 변경 없음.

---

## 5. 차이 목록

| ID | 심각도 | 내용 | 조치 제안 |
|----|--------|------|-----------|
| G-1 | Minor | Design §11.1 파일 목록에 `test_workflow_compiler_sub_agent.py`(C3 기대값 갱신)가 빠져 있다 | Design 문서에 추가(v0.2) |
| G-2 | Minor | 취소(`CancelledError`) 시 복원 테스트가 없다(동작은 `finally`로 보장) | 선택: 스코프 단위 테스트 1건 추가 |
| G-3 | Info | worktree `.venv`가 `langchain-anthropic` 1.9.0을 설치해 anthropic 테스트 2건이 실패한다(메인 1.6.1은 통과). 이번 변경과 무관 | 별도 이월. lock 파일과 메인 venv 차이 확인 필요 |
| G-4 | Info | SC-6은 실런 대신 단위 테스트로 확인했다(Design §8.3 허용) | 없음 |

Critical·Important 없음.

---

## 6. Act-1 반영 (2026-12-05, 사용자 결정 "지금 모두 수정")

| ID | 조치 | 결과 |
|----|------|------|
| G-1 | Design v0.2 §11.1에 `test_workflow_compiler_sub_agent.py` C3 기대값 갱신 추가 | 해결 |
| G-2 | `test_wiki_scope.py::test_restores_when_cancelled_in_same_task` 추가 — 같은 태스크에서 취소가 스코프를 빠져나가면 즉시 부모 id로 복원(`seen == ["child", "parent"]`) | 해결, `test_wiki_scope.py` 10건 통과 |
| G-3 | 이월(환경) | 남음 |
| G-4 | 조치 없음 | — |

Act-1 후 기능 깊이 100 → **일치율 100%**.

## 7. 다음 단계

- `/pdca report subagent-wiki-scope`

## 버전 이력

| 버전 | 날짜 | 변경 |
|------|------|------|
| 0.1 | 2026-12-05 | 첫 분석 (99.5%) |
| 0.2 | 2026-12-05 | Act-1: G-1·G-2 반영 (100%) |
