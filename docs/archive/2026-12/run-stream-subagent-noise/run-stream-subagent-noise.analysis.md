# run-stream-subagent-noise 갭 분석 (PDCA Check)

> 분석일: 2026-12-10 · 대상 worktree: `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise`
> Plan: `docs/01-plan/features/run-stream-subagent-noise.plan.md` (v0.1) · Design: `docs/02-design/features/run-stream-subagent-noise.design.md` (v0.2, C안)
> 실행 근거로는 호출자가 이미 측정한 결과를 그대로 썼습니다(테스트 회귀, 실런 d197b9d0). 화면 확인(SC-5, SC-6)은 아직 하지 않았습니다.

## Context Anchor

| Key | Value |
|---|---|
| WHY | 실행 중 원시 JSON 노출(D-1)과 테스트 탭 링크 미렌더링(D-2) |
| WHO | P2 에이전트 소유자(스튜디오 테스트·채팅), 에이전트 사용자 |
| RISK | 답변 노드를 거치지 않는 실행과 근거 검사가 켜진 실행은 실행 중 본문이 비고, 완료 시 한 번에 표시됨(허용 결정) |
| SUCCESS | 답변 노드 외 `agent_token` 0건, JSON 노출 0회, 답변·다운로드 링크 정상, 테스트 탭 링크 클릭 가능 |
| SCOPE | module-1 백엔드 범위 모듈+배선 / module-2 TestChatView 렌더러 / module-3 실런·화면 |

---

## 1. 점수

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 100% | Design §11.1 파일 7개가 모두 있음 |
| Functional | 97% | FR-01~05와 T-1~11, F-1~5 구현됨. 감점: F-1이 실제 다운로드 경로를 검증하지 않음, 쓰지 않는 인자 1개, metadata 형식 이상 방어 일부 누락 |
| Contract | 100% | `agent_token` payload `{chunk, node_name}` 그대로. 프론트 타입 변경 없음. 모든 소비처가 `node_name`에 의존하지 않음 |
| **정적 Match Rate** (S×0.2 + F×0.4 + C×0.4) | **98.8%** | 20 + 38.8 + 40 |
| Runtime(참고) | 약 80% | 자동 테스트는 신규 실패 0. 실런 SC-3은 조건상 통과지만 변별력이 없음. 화면 2건은 아직 안 함 |
| **실행 근거 포함 Overall** (S×0.15 + F×0.25 + C×0.25 + R×0.35) | **약 92.3%** | Success Criteria는 7개 중 4개 충족(✅ 3 + ⚠️ 2×0.5), SC-5·SC-6 대기 |

---

## 2. Plan 요구사항 검증

### 2.1 FR

| ID | 판정 | 근거 |
|---|:-:|---|
| FR-01 답변 노드 토큰만 TOKEN | ✅ | `run_agent_use_case.py:1794-1795`에서 `is_chat_answer_stream`이 False면 None을 반환. 판정 함수는 `chat_stream_scope.py:22-31`. 범위를 final_answer와 direct_answer로 넓힌 것은 Design §1.3에서 승인된 조정임 |
| FR-02 걸러진 호출은 PII 버퍼를 만들지 않음 | ✅ | 필터(:1794)가 `pii_restorer.feed`(:1809)보다 앞에 있음. flush는 버퍼가 없으면 빈 결과를 내고(`stream_restorer.py:37`) 이벤트도 없음(:1833-1834). T-9로 고정함 |
| FR-03 `token_acc` | ✅ (제거) | master에서는 쓰기(:1814)만 있고 읽는 곳이 없었음. worktree에는 `src` 안에 `token_acc`가 0건(`_StreamState` :159-187) |
| FR-04 TestChatView MarkdownRenderer | ✅ | `TestChatView.tsx:3` import, assistant 메시지 :119-122, 스트리밍 중 :125-130. 사용자 메시지는 pre-wrap 그대로(:115) |
| FR-05 `INTERNAL_LLM_TAG` 필터 유지 | ✅ | `run_agent_use_case.py:1790-1791`, 새 필터보다 먼저 검사함 |
| (2.1 마지막 항목) 답변 노드 없는 경로 목록 | ✅ | Design §6.1 초기 목록을 아래 §5에서 코드 근거로 보완함 |

### 2.2 Success Criteria

| ID | 판정 | 근거 |
|---|:-:|---|
| SC-1 단위: 답변 노드 외 이벤트 0, final_answer는 그대로 | ✅ | `test_chat_stream_scope.py:34-55`(T-1~4·6·7), `test_run_agent_use_case_stream.py:479-502`(T-8). 기존 테스트 :456-476도 통과 |
| SC-2 단위: PII 켜짐 상태에서 걸러진 호출의 꼬리 flush 없음 | ✅ | `test_pii_masking_run_agent.py:164-172`(T-9) |
| SC-3 실런: node_name이 모두 답변 노드이거나 0건, JSON 0회 | ⚠️ | run d197b9d0에서 `agent_token` 0건, JSON 마커 0회로 조건은 충족함. 다만 final_answer가 근거 루프 때문에 INTERNAL로 숨겨진 상태였고, 바뀌기 전과 비교한 누출 수는 재지 않았음. 그래서 이 실런만으로는 새 필터가 실제로 무엇을 막았는지 확인되지 않음(G-1) |
| SC-4 실런: 답변·다운로드 링크가 ANSWER_COMPLETED로 도착 | ⚠️ | 이벤트 로그는 ✅(보고서와 docx 링크 포함). 화면 확인은 아직 안 함 |
| SC-5 화면: 채팅 실행 중 JSON 0회 | ⏳ | 하지 않음(사용자가 서버를 재시작해야 함) |
| SC-6 화면: 테스트 탭 링크 렌더·내려받기 | ⏳ | 하지 않음. 단위 테스트 F-1은 실제 다운로드 경로 분기를 검증하지 않음(G-3) |
| SC-7 답변 노드 없는 경로 목록을 문서에 기록 | ✅ | 이 문서 §5 |

비기능 요구사항:
- 회귀: 백엔드 6897건 통과, 실패 30건은 모두 원래 실패하던 목록. 프론트 관련 테스트 779/780 통과(SchedulePanel 1건은 단독 실행 시 통과).
- 린트: 오류 1건이 master에도 있는 것이라 증가 0.
- 스키마 변경 없음 ✅.

---

## 3. Design 결정 검증

| 항목 | 판정 | 근거 |
|---|:-:|---|
| §1.3 direct_answer 포함 | ✅ | `CHAT_ANSWER_NODES = frozenset({FINAL_ANSWER_NODE, DIRECT_ANSWER_NODE})` `chat_stream_scope.py:16`. `DIRECT_ANSWER_NODE`는 기존 상수를 import함(:12) |
| §1.3 token_acc 제거 | ✅ | 위 FR-03 |
| §2.2 노드 이름 판정 | ✅ | :25-26 |
| §2.2 v0.2: `langgraph_checkpoint_ns`만 사용, `\|`가 있으면 하위 그래프 | ✅ | `_NS_KEY = "langgraph_checkpoint_ns"`(:18), `_NS_SEPARATOR not in namespace`(:31). `checkpoint_ns`로 대체하지 않음 |
| §2.2 ns가 없으면 최상위로 봄 | ✅ | :29-30 |
| §2.2 `FINAL_ANSWER_NODE`는 새 코드에만 사용 | ✅ | `_collect_node_names`(:262)와 `_node_type_for`(:247)의 리터럴은 그대로 둠(범위 밖). T-10이 이름 일치를 고정함 |
| §5.1 assistant 메시지와 스트리밍을 MarkdownRenderer로, 커서는 렌더러 밖 | ✅ | `TestChatView.tsx:127-128`. 렌더러가 block `div`라 커서가 다음 줄에 나옴 |
| §5.1 사용자 메시지 평문, 오류 문구 그대로 | ✅ | :115, :44-46 |
| §6 metadata 없음이면 False | ✅ | T-6 |
| §6 metadata "형식 이상"이면 False | ⚠️ | metadata가 dict가 아닌 truthy 값이면 `.get`에서 AttributeError가 남(:24-25). LangGraph는 항상 dict를 주므로 실제 영향은 낮음(G-5) |
| §7 PII 보류 버퍼 미생성 | ✅ | T-9 |
| §9.4 계층: application | ✅ | `idt/src/application/agent_builder/chat_stream_scope.py`, LangGraph 메타 키를 해석하므로 domain에 두지 않음 |
| §10 함수 40줄 이하 | ✅ | `is_chat_answer_stream` 10줄, `_map_chat_stream` 29줄(:1784-1812) |
| §10 Design Ref 주석 | ✅ | `chat_stream_scope.py:3`, `run_agent_use_case.py:1792`, `TestChatView.tsx:119`, 테스트 docstring |
| §10 컴포넌트 파일 런타임 상수 export 금지, React Compiler 린트 억제 금지 | ✅ | TestChatView에 해당 없음 |

### 3.1 테스트 ID

| ID | 판정 | 위치 |
|---|:-:|---|
| T-1 / T-2 | ✅ | `test_chat_stream_scope.py:34-38` |
| T-3 (worker / supervisor / quality_gate / chart_builder) | ✅ | :40-44 |
| T-4 (하위 그래프 direct_answer) | ✅ | :46-48 |
| T-5 (실제 중첩 LangGraph + GenericFakeChatModel) | ✅ | :66-107. 통과는 "final"뿐이고, "child"와 "worker"는 차단됨 |
| T-6 / T-7 | ✅ | :50-55 |
| T-8 | ✅ | `test_run_agent_use_case_stream.py:479-502`. 워커 JSON과 하위 그래프 direct_answer는 차단, 최상위 직답과 최종 답변만 통과 |
| T-9 | ✅ | `test_pii_masking_run_agent.py:164-172` |
| T-10 | ✅ | `test_chat_stream_scope.py:110-126`. 집합 동일성, 컴파일러 `add_node("final_answer"` 정규식, `_collect_node_names` 포함 여부까지 3건 |
| T-11 기존 테스트 무수정 | ✅ | master와 비교: 기존 케이스 metadata가 이미 `final_answer`였음. PII 헬퍼의 `node` 인자도 master에 이미 있었음 |
| F-1 링크 렌더 | ✅ (⚠️) | `TestChatView.test.tsx:72-78`. 다만 href가 `/api/v1/files/abc`라 MarkdownRenderer의 JWT 다운로드 분기(`/api/v1/document-extractor/files/`)를 거치지 않음(G-3) |
| F-2 표 / F-3 사용자 평문 / F-4 스트리밍+커서 | ✅ | :80-99 |
| F-5 기존 테스트 통과 | ✅ | 7/7 통과 |

---

## 4. 실제 결함 탐색 결과

### 4.1 사용자에게 보이는 답을 스트리밍하던 노드 중 이번에 침묵하게 되는 것이 있는가 — 없음

- 그래프는 두 종류뿐입니다: supervisor 그래프(`workflow_compiler.py:1370-1520`)와 직답 그래프(`_compile_direct` :1919-1949). `create_react_agent`나 다른 컴파일 경로는 없습니다.
- 태그 없이 사용자 답을 스트리밍하는 호출은 두 곳뿐입니다.
  - final_answer 일반 경로: `workflow_compiler.py:2221`
  - direct_answer 판정 생략 경로: `workflow_compiler.py:2187`
  - 둘 다 `CHAT_ANSWER_NODES`에 들어 있습니다.
- supervisor는 원래 INTERNAL입니다(`supervisor_nodes.py:653`). 워커를 한 번도 안 쓰고 FINISH하면 supervisor 답이 ANSWER_COMPLETED로 나가므로 동작이 바뀌지 않습니다.
- 다음은 원래 태그가 없어 새고 있었고, 이번에 막혔습니다(의도한 개선).
  - `chart_router`의 분류기 LLM(`LangChainVisualizationClassifier`, :1435)
  - `chart_builder` LLM(:1444-1456): 차트 config JSON
  - 워커 react LLM
  - 하위 에이전트 그래프 전체
- 하위 에이전트는 부모 워커 노드 안에서 `sub_graph.ainvoke`로 실행됩니다(`workflow_compiler.py:3497`). T-5가 이 구조를 그대로 재현해 ns에 `|`가 붙는 것을 확인했습니다.
- 백엔드 다른 대기열 경로(deep_search, research_agent 등)는 RunAgentUseCase 스트림이 아니므로 영향이 없습니다.

### 4.2 `agent_token` 소비처 — 노드 이름에 의존하는 곳 없음

| 소비처 | 사용 | 영향 |
|---|---|---|
| `useAgentRunStream.ts:159-165` | `chunk`만 이어 붙임, `node_name` 무시 | 없음 |
| `ChatPage/index.tsx:358-363, 383-396` | tokens로 placeholder를 갱신하고, 완료 시 `view.answer`로 교체 | 실행 중 본문이 비어 있을 수 있음(허용 결정) |
| `TestChatView.tsx:46` `stream.answer ?? stream.tokens` | `isDone`은 `agent_run_completed`나 `agent_run_failed`에서만 켜짐. 성공 경로에서는 ANSWER_COMPLETED가 항상 먼저 옴(`run_agent_use_case.py:545-559`) → 완료 시점에 answer가 null인 경우 없음. 실패는 error 분기 | 회귀 없음 |
| `AgentRunProgress.tsx:56-60` | tokens를 `<pre>`로 표시 | 답변 노드 토큰만 보임. 개선 |
| `RunAgentUseCase.run()` `:630-646` (동기·웹훅·백그라운드) | TOKEN을 읽지 않고 ANSWER_COMPLETED만 사용 | 없음 |
| `ws_adapter.py:22` | 이벤트 종류 매핑만 함 | 스키마 동일 |

### 4.3 기타
- 바뀐 동작은 아니지만 기록해 둡니다. `ChatPage`는 `view.answer`가 빈 문자열이면 placeholder 상태를 바꾸지 않습니다. 이전에는 워커 토큰이라도 남았지만, 이제는 빈 말풍선이 됩니다. 빈 답변은 드문 경우이고, 원래 있던 분기입니다. 화면 확인 때 함께 보는 것을 권합니다.

---

## 5. 답변 노드를 거치지 않거나 실행 중 본문이 비는 경로 (SC-7)

| # | 경로 | 코드 근거 | 실행 중 본문 | 완료 시 표시 |
|---|---|---|---|---|
| 1 | 워커 0회 + supervisor가 답을 가진 FINISH → `__end__` | `supervisor_nodes.py:822-831`, `workflow_compiler.py:1462` | 없음(supervisor INTERNAL :653) | ANSWER_COMPLETED의 supervisor 답 |
| 2 | 승인 대기 → END (워커 뒤 / supervisor FINISH) | `workflow_compiler.py:1485-1488`, `supervisor_nodes.py:808-809` | 없음 | 결정적 안내문(`_resolve_answer` :2254-2265) |
| 3 | prompt-guard 차단 | `run_agent_use_case.py:462-472` | 그래프 미실행 | 결정적 안내문(guard_blocked) |
| 4 | 실패·한도 초과로 강등 | `run_agent_use_case.py:843-884` | 강등 전 답변 노드 토큰만 | 강등 안내 |
| 5 | 근거 루프가 켜진 final_answer / direct_answer | `workflow_compiler.py:2240`(`_run_grounded`) | 없음(INTERNAL, 기존과 동일) | 최종본. **이 환경에서 가장 흔한 경로이며 실런 d197b9d0도 여기에 해당** |
| 6 | 인용 검증이 켜진 final_answer (근거 루프가 꺼져 있어도) | `workflow_compiler.py:2146, 2160` | 없음(INTERNAL) | 인용 정리본 |
| 7 | 생성기 워커(문서·엑셀) 뒤 final_answer, 근거 루프 꺼짐 | `:2221` | final_answer 토큰만 | 답변 + 링크 보강(`_append_turn_file_links`) |
| 8 | 직답 그래프, 판정 생략(off / disabled / no_sources) | `:2185-2187` | direct_answer 토큰 | 직답 |
| 9 | 하위 에이전트 안의 direct_answer / 워커 | ns에 `\|` 포함 | 차단 | 부모 final_answer가 종합 |

---

## 6. 갭 목록

| ID | 심각도 | 확신도 | 내용 | 권장 조치 |
|---|:-:|:-:|---|---|
| G-1 | Important | 높음 | SC-3 실런이 필터 효과를 보여 주지 못함. 근거 루프가 final_answer를 INTERNAL로 숨겨 토큰이 0이었고, 새 필터가 몇 건을 막았는지는 재지 않았음 | 같은 인프로세스 스크립트로 raw `on_chat_model_stream` 중 "INTERNAL이 아니면서 `is_chat_answer_stream`이 False인" 청크 수와 그 안의 JSON 마커 수를 셈(코드 변경 없음). 또는 해당 에이전트의 근거 검사를 끄고 다시 실행해 `node_name ⊆ {final_answer}`와 토큰 1건 이상을 확인 |
| G-2 | Important (대기) | 높음 | SC-5(채팅 JSON 0회), SC-6(테스트 탭 링크 클릭·내려받기) 화면 확인을 아직 안 함 | 서버 재시작 후 브라우저 확인 |
| G-3 | Minor | 높음 | F-1 href가 `/api/v1/files/abc`라 실제 산출 파일 경로(`/api/v1/document-extractor/files/`, `MarkdownRenderer.tsx:25,79-124`)의 JWT 다운로드·미리보기 분기를 검증하지 않음 | F-1 href를 실제 경로로 바꾸고, 클릭 시 `downloadGeneratedFile` 또는 미리보기 store가 호출되는지 확인 |
| G-4 | Minor | 높음 | `token_acc`를 지운 뒤에도 `_token_event`에 `state` 인자가 남아 있으나 쓰이지 않음(`run_agent_use_case.py:1814-1821`) | 인자 제거 또는 그대로 둠(호출부 2곳) |
| G-5 | Minor | 중간 | Design §6 "metadata 형식 이상 → False"가 dict가 아닌 값에는 지켜지지 않음(`chat_stream_scope.py:24-25`) | `isinstance(metadata, dict)` 가드 1줄 추가(선택) |
| G-6 | Minor (문서) | 높음 | Plan FR-01과 SC-3은 여전히 "final_answer만"이라고 적혀 있음. Design §1.3에서 direct_answer까지 넓힌 내용이 Plan에 반영되지 않음 | Report에 조정 사항으로 기록 |
| G-7 | 관찰 | 높음 | 근거 루프가 켜진 환경에서는 워커가 있는 대부분의 실행이 실행 중 본문 0토큰이 됨(이전에는 워커 출력이라도 흐름). Plan에서 허용한 결정이지만 체감 변화가 큼 | 화면 확인 때 단계 표시만으로 진행이 충분히 보이는지 판단. 후속 후보: 접힌 진행 영역(이번 범위 밖) |

Critical 갭은 없습니다. Critical과 Important를 통틀어 코드 수정이 필요한 갭은 0건이고, G-1과 G-2는 검증이 남은 항목입니다.

---

## 7. 결론

- 정적 Match Rate는 **98.8%**, 실행 근거를 포함하면 **약 92.3%**입니다. 90% 기준을 넘으므로 Act 반복은 필요 없습니다.
- Report로 가기 전 남은 일:
  1. G-1: 필터가 실제로 막은 청크 수를 집계(실런 스크립트 보강)
  2. G-2: SC-5와 SC-6 화면 확인(서버 재시작 필요)
- 선택 정리: G-3(F-1 href를 실제 경로로), G-4(쓰지 않는 인자), G-5(metadata 가드).

## Runtime Verification Plan

| 층 | 항목 | 기대 |
|---|---|---|
| L1 (인프로세스) | 에이전트 cb91fc48 "삼성전자 보고서"에서 raw 이벤트를 집계: 차단 청크 수 / 차단 텍스트 안 `"symbol"`·`"rcept_no"`·`"stck_prpr"` 수 / 내보낸 `agent_token.node_name` 집합 | 차단 1건 이상(필터 동작 증명), 내보낸 토큰의 JSON 마커 0, 이름 집합 ⊆ {final_answer, direct_answer} |
| L1 대조 | 같은 에이전트에서 근거 검사를 끄고 실행 | `agent_token` 1건 이상, 모두 final_answer |
| L2 화면 | 채팅에서 같은 질의 실행 | 실행 중 JSON 0회, 단계 표시 유지, 완료 후 답변과 docx 링크 |
| L2 화면 | 스튜디오 테스트 탭에서 같은 질의 실행 | `[...docx](/api/v1/document-extractor/files/…)`가 링크로 보이고, 클릭 시 미리보기 또는 내려받기 |

관련 파일:
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt\src\application\agent_builder\chat_stream_scope.py`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt\src\application\agent_builder\run_agent_use_case.py`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt\tests\application\agent_builder\test_chat_stream_scope.py`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt\tests\application\agent_builder\test_run_agent_use_case_stream.py`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt\tests\application\agent_builder\test_pii_masking_run_agent.py`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt_front\src\components\agent-builder\TestChatView.tsx`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt_front\src\components\agent-builder\TestChatView.test.tsx`
- `C:\Users\tkdrb\project\agent\wt\run-stream-subagent-noise\idt_front\src\components\chat\MarkdownRenderer.tsx` (G-3 참고)
---

## 8. Act-1 (2026-12-10, "지금 모두 수정")

| 갭 | 조치 | 근거 |
|---|---|---|
| G-1 | 실런에서 필터를 감싸 차단 청크를 집계(코드 무변경, scratchpad `rsn_run2.py`) | 하위 에이전트 안 워커 모델(`model (nested)`) 청크 **5,638개·13,451자 차단**, 그 안에 `"rcept_no"` 57회·`"symbol"`·`"corp_code"` 각 1회·`":` 351회. 내보낸 `agent_token` 0건·JSON 0회. 12-07 화면의 공시 JSON(`{"symbol": "005930", "corp_code": …, "items": [...]}`)과 같은 내용이 막힘 → **SC-3 ✅** |
| G-1 부수 | 이 2차 실행은 하위 워커의 OpenAI 스트리밍 중 `httpcore.ReadError`로 실패(외부 네트워크, 1차 실런 d197b9d0 은 같은 코드로 정상 완료) | 집계는 실패 시점까지 유효. 기동 시 정리 작업 UPDATE 는 0행 |
| G-3 | 테스트 탭에 `ExcelPreviewModal`·`DocumentPreviewModal` 마운트 — 기존엔 ChatPage 에만 있어 "미리보기" 버튼이 무반응이고 스토어에 열림 상태가 남았음(추가 발견). F-1 을 실제 경로 `/api/v1/document-extractor/files/` 로 바꾸고 클릭 시 `downloadGeneratedFile` 호출 확인, F-6 신규 | `TestChatView.tsx` 모달 마운트, `TestChatView.test.tsx` 8/8 |
| G-4 | `_token_event` 의 쓰지 않는 `state` 인자 제거(호출부 2곳) | `run_agent_use_case.py` |
| G-5 | `metadata` 가 dict 가 아니면 False (테스트 추가 후 수정) | `chat_stream_scope.py`, `test_malformed_metadata_blocked` |
| G-6 | Plan FR-01/SC-3 의 "final_answer 만" 은 Design §1.3 조정(+direct_answer)으로 대체 — Report 에 기록 | — |
| G-2 | 화면 확인 SC-5·6 (2026-12-10, worktree 서버 8000·5173) | **SC-5 ✅** 채팅: 약 5분 실행 동안 MutationObserver JSON 감지 0회, 완료 후 답변·docx 링크·"미리보기" 버튼 표시. **SC-6 ✅** 스튜디오 테스트 탭(에이전트 cb91fc48, "삼성전자 투자 검토 보고서 작성해줘"): 약 6분 동안 JSON 0회, 실행 중 본문은 커서만 보임. 완료 후 제목·목록이 마크다운으로 렌더되고, `[…docx](/api/v1/document-extractor/files/368b…)` 는 원문 텍스트가 아니라 링크로 표시됨. "미리보기" 클릭 시 `DocumentPreviewModal` 이 열리고 docx 본문이 보임 = 인증 파일 조회 성공. 디스크 저장 다운로드는 실행하지 않음(링크 클릭 → `downloadGeneratedFile` 연결은 F-1 단위 테스트로 확인) |

재검증: 프론트 agent-builder·AgentBuilderPage 32파일 356/356 통과, TestChatView 린트 증가 0. 백엔드 tests/application/agent_builder 1679/1679 통과.

**Act-1 후 Match Rate:** 정적 100%(G-3·4·5 해소), 실행 근거 포함 SC 7/7 충족(SC-1~4·7 + 화면 SC-5·6) → **약 98%**.

관찰(범위 밖, 기존 결함): 채팅에서 `**사내 템플릿 구조(섹션 제목·표 형식)**` 처럼 닫는 `**` 앞이 문장부호이고 뒤가 한글이면 굵게가 안 되고 별표가 그대로 보임(CommonMark 강조 규칙). G-7 은 화면에서 실행 중 본문이 수 분간 커서만 보이는 것으로 확인됨 → 후속 후보 "접힌 진행 영역".
