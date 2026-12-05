# subagent-wiki-scope 완료 보고서

> **기능**: 하위 에이전트로 실행될 때 자기 위키 읽기
> **프로젝트**: sangplusbot (idt 백엔드)
> **작성자**: 배상규
> **작성일**: 2026-12-05
> **상태**: 완료 (Check 99.5% → Act-1 100%)
> **코드 위치**: worktree `wt/subagent-wiki-scope`, 브랜치 `feat/subagent-wiki-scope` (base `161edd81`, 미커밋)

---

## Executive Summary

### 1.1 개요

| 항목 | 내용 |
|------|------|
| 출처 | `docs/proposals/2026-12-05.md` §2-4 (feature-scout 추천 4번) |
| 기간 | 2026-12-05 하루 (Plan → Design → Do → Check → Act-1 → Report) |
| 범위 | 백엔드만. 마이그레이션 0, 화면 0, 외부 API 변경 0 |
| 설계안 | C안: 별도 ContextVar 스코프(`agent_run/wiki_scope.py`), `RunContext` 무변경 |

### 1.2 결과 요약

| 항목 | 결과 |
|------|------|
| 일치율 | 99.5% → **100%** (Act-1 1회) |
| 성공 기준 | **7/7** |
| 소스 변경 | 신규 1, 수정 4 (약 60줄) |
| 테스트 | 신규·추가 23건, 기존 1건 기대값 갱신 |
| 전체 회귀 | 15,938건 중 신규 실패 0 |
| 로컬 실런 | run `e20558a6` — 하위 에이전트가 자기 위키 문서를 열람해 답함 |

### 1.3 전달한 가치

| 관점 | 내용 |
|------|------|
| **문제** | 부모 에이전트에 연결된 하위 에이전트는 위키 목차를 받지 못했고, `wiki_read`·`wiki_list`·위키 우선 검색이 부모 위키를 조회해 하위 에이전트에 등록한 부서 기준이 쓰이지 않았다. |
| **해결** | 하위 에이전트를 컴파일할 때 그 에이전트 id로 목차를 주입하고, 하위 그래프 실행 구간에서만 위키 조회 기준을 하위 에이전트로 바꾼다. 실행 기록에 쓰는 `RunContext.agent_id`는 그대로 둔다. |
| **기능·사용자 효과** | 실런에서 부모 → 하위 위임 시 하위 그래프(depth 1)의 `wiki_read`가 하위 소유 문서를 열람했고, 최종 답변에 하위 위키에만 있는 근거 코드(`KILO-7731`)가 들어갔다. 부모 위키 문서 id는 하위 그래프 안에서 거부된다. |
| **핵심 가치** | 에이전트 소유자(P2)가 에이전트별로 쌓은 위키가 조합 실행에서도 그대로 쓰인다. 부서 기준을 하위 에이전트 지침에 옮겨 적는 우회가 필요 없다. |

## 1.4 성공 기준 최종 상태

| ID | 기준 | 결과 | 근거 |
|----|------|:---:|------|
| SC-1 | 하위 에이전트 id로 목차 조회 1회, 프롬프트에 목차 | ✅ | `test_sub_agent_with_wiki_read_gets_own_toc`, 실런 목차 조회 부모·하위 각 1회 |
| SC-2 | 하위 그래프 안 도구 3종이 하위 id로 조회 | ✅ | `test_langgraph_node_sees_scoped_value`(실제 StateGraph), 도구별 테스트, 실런 |
| SC-3 | 종료·예외·취소 후 부모 id로 복원 | ✅ | `test_restores_when_body_raises`, `test_restores_when_cancelled_in_same_task`, `test_scope_restored_when_sub_graph_raises` |
| SC-4 | `RunContext.agent_id`는 실행 내내 최상위 id | ✅ | `test_run_context_agent_id_is_untouched`, 래퍼 테스트 `seen == [("agent-child", "agent-parent")]` |
| SC-5 | 로컬 실런: 하위 에이전트가 자기 위키 문서로 답함 | ✅ | run `e20558a6`: `wiki_read {"article_id": "e9a330be…"}`(하위 소유) SUCCESS, 답변에 `KILO-7731` |
| SC-6 | 부모 위키 문서 id 열람 거부 | ✅ | `test_scope_rejects_parent_owned_article` (Design §8.3 허용 대체) |
| SC-7 | 기존 테스트 신규 실패 0 | ✅ | 실패 57 = 상시 55 + worktree venv 환경 차이 2 |

**성공률: 7/7**

## 1.5 결정 기록과 결과

| 결정 | 단계 | 따랐는가 | 결과 |
|------|------|:---:|------|
| 기본 범위는 자기 위키만 | Plan | ✅ | 하위 그래프 안에서 부모 문서 거부. 단독 실행과 같은 동작 |
| 연결별 상속 설정은 만들지 않음 | Plan | ✅ | 마이그레이션·화면 0, 크기 S 유지 |
| 4경로(목차·`wiki_read`·`wiki_list`·위키 우선 검색) 모두 적용 | Plan | ✅ | 목차에 있는 문서를 열람할 때 조회 실패가 생기지 않음 |
| 단위 테스트 + 로컬 실런으로 판정 | Plan | ✅ | 실런이 depth 1 `wiki_read` 인자까지 확인 |
| C안: 별도 ContextVar 스코프, `RunContext` 무변경 | Design | ✅ | `RunContext.agent_id`를 읽는 이미지 생성·시장 분석 포지션은 영향 없음 |

---

## 2. 관련 문서

| 단계 | 문서 |
|------|------|
| 제안 | `docs/proposals/2026-12-05.md` §2-4 |
| Plan | `idt/docs/01-plan/features/subagent-wiki-scope.plan.md` v0.1 |
| Design | `idt/docs/02-design/features/subagent-wiki-scope.design.md` v0.2 |
| Check | `idt/docs/03-analysis/subagent-wiki-scope.analysis.md` v0.2 |
| 원설계 | `docs/archive/2026-07/wiki-agentic-navigation/` (목차 주입을 최상위로 한정했던 설계) |

---

## 3. 완료 항목

### 3.1 기능 요구사항

| ID | 요구사항 | 상태 |
|----|----------|:---:|
| FR-01 | 하위 에이전트 컴파일 시 `agent_id=ref_id`로 목차 주입 (`wiki_read` 보유 시) | ✅ |
| FR-02 | 하위 그래프 구간만 위키 조회 기준 전환, 종료·예외·취소 시 복원 | ✅ |
| FR-03 | `wiki_read`가 조회 기준 에이전트의 승인 위키만 열람 | ✅ |
| FR-04 | `wiki_list`가 조회 기준 에이전트의 위키 트리만 표시 | ✅ |
| FR-05 | 위키 우선 검색이 조회 기준 에이전트 위키를 먼저 검색 | ✅ |
| FR-06 | 기준 값이 없으면 기존처럼 `RunContext.agent_id` | ✅ |
| FR-07 | `RunContext` 필드·step 계층 기록 불변 | ✅ |
| FR-08 | 중첩 시 가장 안쪽 에이전트 기준 | ✅ |

### 3.2 비기능 요구사항

| 구분 | 결과 |
|------|------|
| 보안 | 열람 범위는 "현재 실행 중인 에이전트 자신의 승인 위키". 소유·승인·만료 가드는 기존 유스케이스 그대로 |
| 호환 | 하위 에이전트 없는 실행은 조회 키·프롬프트 동일. `_wrap_sub_agent` 새 인자는 기본 None |
| 비용 | 하위 에이전트 1개당 목차 조회 1회 추가 (`wiki_read` 보유 시만) |

### 3.3 산출물

| 구분 | 파일 |
|------|------|
| 신규 | `src/application/agent_run/wiki_scope.py` |
| 수정 | `src/application/agent_builder/workflow_compiler.py`, `src/infrastructure/wiki/wiki_read_tool.py`, `src/infrastructure/wiki/wiki_list_tool.py`, `src/application/wiki/run_scoped_wiki_search.py` |
| 테스트 신규 | `tests/application/agent_run/test_wiki_scope.py`(10), `tests/application/agent_builder/test_sub_agent_wiki_scope.py`(6) |
| 테스트 추가 | `test_wiki_read_tool.py`(+3), `test_wiki_list_tool.py`(+2), `test_run_scoped_wiki_search.py`(+2) |
| 테스트 갱신 | `test_workflow_compiler_sub_agent.py` C3 기대값(+`wiki_agent_id`) |

---

## 4. 미완료 항목

### 4.1 다음으로 넘김

| 항목 | 이유 |
|------|------|
| 부모 위키를 하위 에이전트에 물려주는 연결별 설정 | Plan에서 제외. 필요가 생기면 `wiki_agent_scope`에 넘기는 값만 바꾸면 된다 |
| worktree venv `langchain-anthropic` 1.9.0 vs 메인 1.6.1 차이 | 이번 변경과 무관. anthropic 테스트 2건이 worktree에서만 실패 |
| 실런 위키 문서 2건 정리 | `[L3]` 에이전트는 soft delete 했고 문서 `e9a330be…`·`da4b67ca…`는 남아 있다 |
| 커밋·PR | 아직 하지 않음 |

### 4.2 취소·보류

없음.

---

## 5. 품질 지표

### 5.1 최종 분석 결과

| 축 | 점수 |
|----|------|
| 구조 | 100 |
| 기능 깊이 | 100 (Act-1 후) |
| 계약 | 100 (변경 없음) |
| 런타임 | 100 |
| **종합** | **100%** |

### 5.2 해결한 문제

| ID | 내용 | 해결 |
|----|------|------|
| G-1 | Design 파일 목록에 C3 기대값 갱신 누락 | Design v0.2에 추가 |
| G-2 | 취소(`CancelledError`) 복원 테스트 없음 | 같은 태스크 안 복원 테스트 추가 |

---

## 6. 회고

### 6.1 잘된 점

- `RunContext.agent_id` 소비처를 Plan 단계에서 먼저 찾아(이미지 생성·시장 분석 포지션) 값을 덮어쓰지 않는 방식으로 정했다. 실행 기록이 바뀌는 부작용을 처음부터 피했다.
- 위키 조회 키를 정하는 함수를 하나로 모아 도구 3곳은 한 줄씩만 바뀌었다.
- 실제 `StateGraph` 노드로 ContextVar 전파를 테스트해, LangGraph 태스크 안에서 값이 보이는지를 단위 테스트에서 확인했다.
- 실런에서 `ai_run_step.depth`와 `ai_tool_call.arguments_json`을 함께 보아, 하위 그래프 안의 `wiki_read`가 어느 문서를 열었는지까지 확인했다.

### 6.2 문제였던 점

- 백그라운드 회귀가 도는 중에 린트 기준선 비교를 위해 `git stash`를 해서 첫 회귀 결과를 버리고 다시 돌렸다.
- 취소 테스트 첫 작성본은 자식 태스크가 컨텍스트 사본을 쓰기 때문에 항상 통과하는 테스트였다. 같은 태스크 안에서 값을 기록하도록 고쳤다.

### 6.3 다음에 해볼 것

- 린트 기준선 비교는 stash 대신 master 체크아웃에서 같은 파일 목록으로 돌린 결과와 diff 한다.
- ContextVar 테스트는 "다른 태스크에서 보면 원래 항상 같다"는 점을 먼저 따져 본다.

---

## 7. 과정 개선 제안

| 구분 | 제안 |
|------|------|
| PDCA | feature-scout 제안서의 "근거 경로"가 정확해 Plan 조사가 짧았다. 제안서 형식을 유지한다 |
| 환경 | worktree를 새로 만들 때 `uv` 가 lock과 다른 버전을 설치하는지 확인 필요(`langchain-anthropic`) |

---

## 8. 다음 단계

### 8.1 바로 할 일

- [ ] 코드 커밋·PR (worktree `feat/subagent-wiki-scope`)
- [ ] `/pdca archive subagent-wiki-scope`

### 8.2 다음 사이클 후보

- `docs/proposals/2026-12-05.md`의 다른 후보(예: #6 `feedback-wiki-draft-repo-fix`)
- 제안서 §3에서 "#4 이후 재검토"로 적힌 `wiki-procedure-completion`

---

## 9. 변경 이력

### v1.0.0 (2026-12-05)

- 하위 에이전트 실행 시 자기 위키 목차 주입
- 하위 그래프 구간의 위키 조회 기준 전환(`wiki_agent_scope`, `current_wiki_agent_id`)
- `wiki_read`·`wiki_list`·위키 우선 검색 조회 키 교체
