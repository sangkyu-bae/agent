# sub-agent-reference-integrity 설계서

> **요약**: 삭제된 하위 에이전트를 지침 생성 전에 걸러 내고, 별도 필드로 알리며, 편집 저장과 삭제 확인창에서도 같은 상태를 보여 준다
>
> **프로젝트**: sangplusbot (idt + idt_front)
> **작성자**: 배상규
> **작성일**: 2026-12-30
> **상태**: 초안 (C안 선택)
> **계획서**: [sub-agent-reference-integrity.plan.md](../../01-plan/features/sub-agent-reference-integrity.plan.md)

---

## 핵심 맥락 (Context Anchor)

| 항목 | 내용 |
|---|---|
| **WHY** | 하위 하나가 삭제되면 상위 실행 전체가 실패하고, 편집 저장까지 막혀 소유자가 원인을 알기 어렵다 |
| **WHO** | P2(에이전트 소유자). 상위 에이전트를 쓰는 사용자도 실행 실패를 겪는다 |
| **RISK** | 하위가 빠진 불완전한 답을 온전한 답으로 오해하는 것. 남의 비공개 에이전트 이름이 삭제 확인창에 드러나는 것 |
| **SUCCESS** | 삭제된 하위가 있어도 실행·저장이 되고, 빠진 하위가 답변과 편집 화면에 표시된다. 끊긴 참조가 없는 에이전트의 동작은 그대로다 |
| **SCOPE** | module-1 실행 → module-2 편집·저장 → module-3 삭제 경고 → module-4 화면 확인. DB 변경 없음 |

---

## 1. 개요

### 1.1 설계 목표

- 끊긴 참조가 없으면 지침 문자열, 응답 필드, DB 조회 횟수가 변경 전과 같다
- 삭제된 하위는 조립 전에 한 번만 걸러 낸다. 이후 단계는 처음부터 없었던 것처럼 동작한다
- 기존 도구 권한 제외(`tool-access-control`)의 코드와 문구는 고치지 않는다

### 1.2 조사로 확인한 사실

| 사실 | 설계에 준 영향 |
|---|---|
| 수퍼바이저 지침은 워커 조립 전에 만들어진다(`workflow_compiler.py` `effective_supervisor_prompt`) | 삭제 여부를 `_compile_sub_agent` 안에서 확인하면 안내문에 넣을 수 없다. 조회를 앞으로 옮긴다 |
| 기존 테스트 여러 개가 `_compile_sub_agent` 를 직접 부르거나 `agent_repository=None` 으로 조립한다 | 함수의 기존 호출 방식과 오류를 유지한다 |
| 상태의 `available_workers` 는 저장만 되고 읽는 곳이 없다. LLM 이 보는 담당 목록은 `workflow.workers` 에서 나온다 | FR-02 는 `workflow.workers` 에서 빼는 것으로 충족된다. 상태 값은 일관성을 위해 맞춘다 |
| 저장할 때 하위의 `worker_id` 는 항상 이름과 순번으로 다시 만든다 | 보존하는 참조도 같은 규칙을 쓴다. `uq_agent_worker` 와 충돌하지 않는다 |
| `agent_tool.ref_agent_id` 에 외래 키가 있고, 앱은 에이전트 행을 지우지 않는다 | 끊긴 참조는 `status='deleted'` 인 행으로만 생긴다. 삭제된 에이전트의 이름을 항상 읽을 수 있다 |
| 채팅 기록을 다시 불러오면 기존 제외 도구 안내도 나오지 않는다 | 새 안내도 같은 범위로 맞춘다. 저장 형식은 바꾸지 않는다 |

---

## 2. 구조

### 2.0 설계안 비교

| 기준 | A. 최소 변경 | B. 전면 분리 | **C. 절충 (선택)** |
|---|---|---|---|
| 제외 정보 | `excluded_tools` 에 사유 추가 | 공통 제외 모델 신설, 기존 권한 제외 이전 | 별도 필드 `missing_sub_agents` |
| 삭제 판단 | 컴파일러에 직접 | 전용 서비스와 포트 | 순수 함수와 작은 조회 함수 |
| 기존 권한 기능 | 문구·타입 수정 | 구조 변경 | 변경 없음 |
| 새 파일(테스트 제외) | 약 1개 | 약 9개 | 6개 |
| 주요 위험 | 백엔드가 먼저 배포되면 "권한이 없어"로 잘못 안내 | 정상 기능의 회귀 | 비슷한 흐름이 하나 더 생김 |

**선택 이유**: 정상 동작하는 권한 기능을 건드리지 않고, 배포 순서가 어긋나도 잘못된 안내가 나오지 않는다.

### 2.1 실행 흐름

```
stream() / _resume_graph()
   └─ compile(depth=0)
        ├─ 도구 권한 제외            (기존)
        ├─ resolve_sub_agents()      ← 신규: 하위를 한 번씩 조회
        │     ├─ 정상   → 정의를 들고 있음
        │     └─ 삭제됨 → workflow.workers 에서 제외, missing_sink 에 추가, 경고 로그
        ├─ 지침 = prefix + 권한 안내 + 삭제 안내 + 원래 지침
        └─ 워커 조립
              └─ _compile_sub_agent(resolved=정의)   ← 다시 조회하지 않음
                    └─ compile(depth=1, 같은 missing_sink)
```

### 2.2 편집 저장 흐름

```
PATCH /agents/{A}  sub_agent_configs=[B(삭제됨), C]
   └─ _apply_sub_agents
        kept = 저장된 A 의 현재 하위 ref_agent_id 집합   (요청 값이 아님)
        └─ SubAgentWorkerBuilder.build(kept_ref_ids=kept)
              ├─ B: 삭제됨 + kept 에 있음 → 접근·순환 검증 없이 보존
              ├─ B: 삭제됨 + kept 에 없음 → 422 (지금은 404, §6)
              └─ C: 기존 검증 그대로
```

### 2.3 삭제 확인 흐름

```
삭제 버튼 → 확인창 열림 → GET /agents/{B}/usages
   ├─ 조회 중 → "사용 중인 에이전트를 확인하고 있습니다", 삭제 버튼 비활성
   ├─ 성공    → 내 에이전트 이름, 다른 사람의 수
   └─ 실패    → "확인하지 못했습니다", 삭제 버튼 활성
```

---

## 3. 데이터와 내부 계약

DB 변경과 마이그레이션은 없다.

### 3.1 도메인 — `src/domain/agent_builder/sub_agent_reference.py` (신규)

```python
@dataclass(frozen=True)
class MissingSubAgent:
    """삭제되어 이번 실행에서 뺀 하위 에이전트."""
    worker_id: str
    ref_agent_id: str
    name: str
    depth: int          # 0 = 최상위 에이전트가 직접 참조


@dataclass(frozen=True)
class AgentUsageRef:
    """이 에이전트를 하위로 쓰는 활성 에이전트."""
    agent_id: str
    name: str
    owner_id: str


def is_missing(agent: AgentDefinition | None) -> bool:
    return agent is None or agent.status == "deleted"


def split_usages(
    refs: Iterable[AgentUsageRef], viewer_user_id: str
) -> tuple[list[AgentUsageRef], int]:
    """(내 에이전트, 다른 사람의 에이전트 수)."""
```

`interfaces.py` 에 `SubAgentUsageReaderInterface.find_parents(agent_id, request_id) -> list[AgentUsageRef]` 를 추가한다. 큰 저장소 인터페이스에 메서드를 더하지 않는 것은 구현체와 가짜 객체를 모두 고치지 않기 위해서다. `KbAgentUsageReader` 와 같은 방식이다.

### 3.2 응용 — `src/application/agent_builder/sub_agent_references.py` (신규)

```python
@dataclass(frozen=True)
class SubAgentResolution:
    workers: list[WorkerDefinition]            # 삭제된 하위를 뺀 목록. 순서 유지
    definitions: dict[str, AgentDefinition]    # worker_id → 조회한 하위 정의
    missing: list[MissingSubAgent]


async def resolve_sub_agents(
    repository, workers, *, depth: int, visited: set[str], request_id: str,
) -> SubAgentResolution: ...

def missing_sub_agents_notice(missing) -> str: ...   # 없으면 ""
def missing_names(missing) -> list[str]: ...         # 이름 중복 제거, 순서 유지. 숨길 하위는 끝에 개수로 (§7)
```

규칙:

- `CircularReferencePolicy.validate_no_cycle` 을 조회보다 먼저 부른다. 지금 순서와 같다
- 저장소 예외는 잡지 않는다. DB 오류를 '삭제됨'으로 바꾸지 않는다
- `agent is None` 이면 이름 대신 `worker_id` 를 쓴다. 외래 키 때문에 정상적으로는 생기지 않는다
- 하위가 하나도 없으면 저장소를 부르지 않는다

안내문:

```
## 사용할 수 없는 하위 에이전트
다음 하위 에이전트는 삭제되어 이번 실행에서 제외되었다: B.
아래 지침이 이 에이전트에 일을 맡기라고 해도 맡길 수 없다. 이 에이전트가 필요한 요청이면 해당 부분을 수행할 수 없다고 사용자에게 안내하고, 결과를 추측해서 채우지 마라.
```

### 3.3 컴파일러 — `workflow_compiler.py`

| 위치 | 변경 |
|---|---|
| `compile()` 인자 | `missing_sink: list \| None = None` 추가 |
| 권한 제외 다음 | 새 메서드 `_drop_missing_sub_agents(...)` 호출. 직답 모드이거나 `_agent_repository` 가 없으면 건너뛴다 |
| 지침 | `prefix + excluded_notice + missing_notice + workflow.supervisor_prompt` |
| 하위 조립 | `_compile_sub_agent(..., resolved=definitions.get(worker_id), missing_sink=missing_sink)` |
| `_compile_sub_agent` | `resolved` 가 있으면 그것을 쓰고, 없으면 지금처럼 조회하고 예외를 낸다 |

모든 하위가 빠지면 `workflow.workers` 가 빈다. "모든 워커 실패" 검사는 `workflow.workers` 가 있을 때만 동작하므로 대화형으로 조립된다(FR-03).

`_drop_missing_sub_agents` 는 제외가 있을 때 경고 로그를 한 번 남긴다: `request_id`, `run_id`, `depth`, `ref_agent_ids`.

### 3.4 실행 유스케이스 — `run_agent_use_case.py`

| 위치 | 변경 |
|---|---|
| `_StreamState` | `missing_sub_agents: list` 추가 |
| `_prepare_graph` | `missing_sink` 를 받아 `compile` 에 전달. `None` 이면 인자를 넘기지 않는다 |
| 초기 상태 | `available_workers` 에서 `depth == 0` 인 항목만 추가로 뺀다. 중첩 단계의 같은 `worker_id` 가 상위의 정상 담당을 빼지 않는다 |
| 답변 이벤트 2곳(정상·한도 강등) | `missing_sub_agents=missing_names(...)`. 비어 있으면 키를 넣지 않는다 |
| `execute()` | 이벤트에서 읽어 `RunAgentResponse` 에 담는다 |
| `_resume_graph` | `missing_sink` 를 넘기지 않는다. 제외·안내문·로그는 컴파일러가 처리한다 |

승인 재개 답변은 문자열로만 저장되므로 화면 안내 칸이 없다. LLM 안내문으로 답변에 포함되게 하고, 강제로 문구를 붙이지는 않는다. 계획서 FR-06 의 범위(FR-01~04)와 같다.

### 3.5 저장 보존 — `sub_agent_worker_builder.py`, `update_agent_use_case.py`

`build()` 에 `kept_ref_ids: frozenset[str] = frozenset()` 를 추가한다. `_validate_candidate` 는 조회한 하위가 `deleted` 이고 `kept_ref_ids` 에 있으면 접근 권한·순환·깊이 검증 없이 돌려준다. 자기 자신 참조 검사는 그 앞에 그대로 둔다.

`_apply_sub_agents` 가 `agent.workers`(DB 에서 읽은 값)로 `kept_ref_ids` 를 만든다. 생성 경로는 넘기지 않으므로 항상 막힌다(FR-10).

보존한 참조도 하위 3개 상한에 포함된다.

### 3.6 사용처 조회 — `sub_agent_usage_reader.py` (신규)

```sql
SELECT DISTINCT p.id, p.name, p.user_id
FROM agent_tool t JOIN agent_definition p ON p.id = t.agent_id
WHERE t.ref_agent_id = :agent_id AND t.worker_type = 'sub_agent'
  AND p.status <> 'deleted'
ORDER BY p.name, p.id
```

`idx_agent_tool_ref_agent` 를 쓴다. 직접 참조하는 에이전트만 찾고, 그 위의 상위는 찾지 않는다.

---

## 4. API

### 4.1 목록

| 메서드 | 경로 | 변경 |
|---|---|---|
| POST | `/api/v1/agents/{agent_id}/run` | 응답에 `missing_sub_agents: string[]` (기본 `[]`) |
| 이벤트 | `agent_answer_completed` | `missing_sub_agents?: string[]`. 없으면 키 생략 |
| GET | `/api/v1/agents/{agent_id}` | `workers[].ref_agent_deleted: boolean` (기본 `false`) |
| PATCH | `/api/v1/agents/{agent_id}` | 요청·응답 형식 그대로. 기존의 삭제된 하위를 허용 |
| GET | `/api/v1/agents/{agent_id}/usages` | **신규** |

`missing_sub_agents` 는 이름만 싣는다. 화면에 필요하지 않은 ID 는 노출하지 않는다.

### 4.2 `GET /api/v1/agents/{agent_id}/usages`

```json
{
  "owned": [{ "agent_id": "…", "name": "시장 조사 도우미" }],
  "other_count": 2
}
```

| 상태 | 조건 |
|---|---|
| 200 | 삭제 권한이 있는 사람. 쓰는 곳이 없으면 `owned: []`, `other_count: 0` |
| 401 | 로그인하지 않음 |
| 403 | 삭제 권한 없음(`VisibilityPolicy.can_delete`, 삭제 API 와 같은 판정) |
| 404 | 에이전트가 없거나 이미 삭제됨 |

관리자에게도 다른 사람의 에이전트는 수만 준다.

---

## 5. 화면

### 5.1 문구와 위치

| 화면 | 표시 |
|---|---|
| 채팅 답변 아래 | `삭제되어 사용하지 않은 하위 에이전트: B`. 권한 안내와 같은 경고 모양, 별도 줄 |
| 편집 화면 하위 목록, 관리 창 | 이름 옆 `삭제됨` 배지. 목록 아래 `삭제된 에이전트는 실행할 때 제외됩니다. 제거하거나 다른 에이전트로 바꿔 주세요.` |
| 시각 편집기 | 이름 앞 `(삭제됨)` (긴 이름이 잘려도 보이게) |
| 워크스페이스 하위 목록 | 이름 뒤 `(삭제됨)` |
| 삭제 확인창 | 아래 5.2 |

Fix 탭이 LLM 에 보내는 '현재 담당' 목록에서는 삭제된 하위를 뺀다. 없는 담당을 전제로 지침을 고치지 않게 하기 위해서다.

### 5.2 삭제 확인창

```
┌ 에이전트 삭제 ─────────────────────────────┐
│ B 에이전트를 삭제하시겠습니까?              │
│ 이 작업은 되돌릴 수 없습니다.               │
│                                            │
│ ⚠ 이 에이전트를 하위로 쓰는 에이전트가      │
│   있습니다. 삭제하면 그 에이전트들은         │
│   이 에이전트 없이 실행됩니다.              │
│   · 내 에이전트: 시장 조사 도우미, 주간 보고 │
│   · 다른 사람의 에이전트 2개                │
│                          [취소]  [삭제]     │
└────────────────────────────────────────────┘
```

- 내 에이전트 이름은 5개까지 보여 주고 나머지는 `외 N개` 로 쓴다
- 쓰는 곳이 없으면 지금과 같은 화면이다
- 조회는 창을 열 때마다 새로 하고 재시도하지 않는다
- 공용 `ConfirmDialog` 에 선택 속성 `confirmDisabled` 를 추가한다. 기존 `isPending` 은 처리 중 표시까지 함께 켜므로 쓰지 않는다. 취소 버튼은 계속 누를 수 있다

### 5.3 화면 점검 목록

- [ ] 채팅: 삭제된 하위 안내, 권한 안내와 함께 나올 때 두 줄
- [ ] 편집: 배지, 안내 문장, 제거 버튼, 제거 뒤 저장
- [ ] 관리 창: 배지, 제거 버튼
- [ ] 시각 편집기·워크스페이스: `(삭제됨)`
- [ ] 삭제 확인창: 조회 중·있음·없음·실패 네 상태

---

## 6. 오류 처리

| 상황 | 처리 |
|---|---|
| 하위가 삭제됨 | 제외하고 계속. 경고 로그 |
| 하위 조회 중 DB 오류 | 지금처럼 실행 실패 |
| 순환 참조·깊이 초과 | 지금처럼 예외 |
| 하위의 모델·도구 조립 실패 | 지금과 같음(범위 밖) |
| 삭제된 에이전트를 새로 붙임 | 422 "삭제된 에이전트는 서브에이전트로 추가할 수 없습니다". 기존 문구의 "찾을 수 없"은 라우터가 404 로 바꾸므로 문구를 나눴다. 행이 아예 없으면 기존대로 404 (구현 때 확인, 2026-12-30) |
| 사용처 조회 실패 | 화면에 알리고 삭제는 허용 |

---

## 7. 보안과 개인정보

- 다른 사람의 에이전트는 이름·ID·소유자를 응답에 넣지 않는다. 분리는 서버에서 한다
- 사용처 조회는 삭제 권한이 있는 사람만 할 수 있다
- 보존 여부는 DB 값으로 판단한다. 요청을 조작해 삭제된 에이전트를 붙일 수 없다
- 상위가 직접 붙인 하위의 이름은 실행하는 사람에게 보인다. 이 이름은 실행 단계 표시(`worker_id`)에 이미 나온다
- 그 아래 단계의 하위는 실행 단계에 나오지 않는다. 실행자가 볼 수 있는 것(본인 소유·공개·소속 부서)만 이름을 밝히고, 나머지는 `비공개 하위 에이전트 N개` 로 표시한다. LLM 지침에도 같은 문구를 쓴다. 실행자를 모르거나 행이 없으면 숨긴다 (분석 G3 에서 결정)
- 안내문에 들어가는 이름은 사용자가 지은 값이다. 줄바꿈을 공백으로 바꾸고 100자로 자른다. 지침에 새 문단을 끼워 넣지 못하게 하기 위해서다

---

## 8. 테스트 계획

### 8.1 단위·조립 (pytest)

| ID | 내용 | SC |
|---|---|---|
| U1 | `resolve_sub_agents`: 정상·삭제·없음, 순서 유지, 하위 없으면 조회 0회 | |
| U2 | 저장소 예외와 순환 참조는 그대로 올라온다 | |
| U3 | 안내문: 비면 `""`, 줄바꿈·긴 이름 처리, "권한" 문구 없음 | |
| U4 | `split_usages`: 내 것과 남의 것 분리 | SC-6 |
| C1 | B 삭제된 A 를 실제로 조립해 실행. 지침에 안내문, 담당 목록에 B 없음 | SC-1 |
| C2 | A→B→C 에서 C 삭제. A 실행, `depth=1` 로 수집 | SC-2 |
| C3 | 하위만 있던 에이전트의 하위가 모두 삭제돼도 조립·실행 | SC-3 |
| C4 | 끊긴 참조가 없으면 지침이 바이트 단위로 같고 `find_by_id` 횟수도 같다 | SC-7 |
| C5 | 직답 모드는 조회와 안내가 없다 | |
| R1 | 스트림·한도 강등·`execute()` 에 이름이 실리고, 없으면 키가 없다 | SC-1 |
| R2 | 상위와 하위에 같은 `worker_id` 가 있을 때 상위의 정상 담당이 남는다 | |
| R3 | 승인 재개가 삭제된 하위로 실패하지 않는다 | SC-3 |

`_compile_sub_agent` 를 가짜로 바꾸지 않는다. LLM 과 저장소만 가짜를 쓴다.

### 8.2 저장·API

| ID | 내용 | SC |
|---|---|---|
| W1 | 기존의 삭제된 하위가 있는 상태에서 이름만 수정 → 성공, 참조·설명 유지 | SC-4 |
| W2 | 삭제된 하위 + 정상 하위 추가 → 둘 다 저장, `worker_id` 중복 없음 | SC-4 |
| W3 | 붙어 있지 않던 삭제된 에이전트 추가 → 422. 생성도 422 | SC-5 |
| W4 | 상세 응답 `ref_agent_deleted` true/false | SC-4 |
| A1 | usages: 내 것 이름, 남의 것 수, 삭제된 상위 제외, 중복 제거 | SC-6 |
| A2 | usages 응답 전체 문자열에 남의 이름·ID 가 없다 | SC-6 |
| A3 | usages 401·403·404 | |

### 8.3 프론트 (Vitest + MSW)

| ID | 내용 |
|---|---|
| F1 | 이벤트 → 메시지 → 안내 문구. 필드가 없으면 표시 없음 |
| F2 | 권한 안내와 삭제 안내가 함께 있을 때 둘 다 표시 |
| F3 | 상세 매핑과 배지, 제거 뒤 저장 요청에 B 없음 |
| F4 | 삭제된 하위를 둔 채 저장하면 요청에 B 가 남음 |
| F5 | 삭제 확인창 네 상태, 실패해도 삭제 가능 |
| F6 | Fix 요청의 담당 목록에 삭제된 하위 없음 |

### 8.4 화면 확인 (module-4)

시험용 에이전트 A·B 를 새로 만든다. ① B 를 하위로 둔 A 를 만든다 ② B 삭제 확인창에서 A 이름을 본다 ③ B 를 삭제하고 A 를 실행한다 ④ A 의 이름을 바꿔 저장한다 ⑤ B 를 제거하고 저장한다. 남의 에이전트 수 표시는 API 테스트로 확인한다. 기존 에이전트는 삭제하지 않는다.

확인 결과(2026-12-31): ①~⑤ 통과. 비주얼 탭은 긴 이름이 잘려 뒤에 붙인 표시가 보이지 않아 `(삭제됨)`을 이름 앞으로 옮겼다. 워크스페이스는 이름 뒤 그대로다.

---

## 9. 계층 배치

| 구성 | 계층 | 파일 |
|---|---|---|
| `MissingSubAgent`, `AgentUsageRef`, `is_missing`, `split_usages` | domain | `domain/agent_builder/sub_agent_reference.py` |
| `SubAgentUsageReaderInterface` | domain | `domain/agent_builder/interfaces.py` |
| `resolve_sub_agents`, 안내문 | application | `application/agent_builder/sub_agent_references.py` |
| `GetAgentUsagesUseCase` | application | `application/agent_builder/get_agent_usages_use_case.py` |
| `SubAgentUsageReader` | infrastructure | `infrastructure/agent_builder/sub_agent_usage_reader.py` |
| 라우트, DI | api | `agent_builder_router.py`, `main.py` |
| 문구·표시 판단 | 프론트 utils | `utils/subAgentReference.ts` |
| 사용처 안내 | 프론트 컴포넌트 | `components/agent-builder/AgentUsageWarning.tsx` |

---

## 10. 코딩 규칙

- 함수 40줄 이하, if 중첩 2단계 이하. 이미 긴 `compile` 에는 호출 몇 줄만 더한다
- 근거 주석: `# Design Ref: sub-agent-reference-integrity §3.2`
- 컴포넌트 파일에서 런타임 상수를 내보내지 않는다. 문구 함수는 `utils` 에 둔다
- 린트 자동 수정은 바꾼 파일에만 한다
- 새 환경 변수는 없다

---

## 11. 구현 안내

### 11.1 바뀌는 파일

| 구분 | 신규 | 수정 |
|---|---|---|
| 백엔드 | 9절의 domain·application·infrastructure 4개 | `workflow_compiler`, `run_agent_use_case`, `schemas`, `get_agent_use_case`, `sub_agent_worker_builder`, `update_agent_use_case`, `interfaces`, `agent_builder_router`, `main` |
| 프론트 | `subAgentReference.ts`, `AgentUsageWarning.tsx` | 타입 4개(`websocket`·`chat`·`agentStore`·`agentBuilder`), `useAgentRunStream`, `ChatPage`, `MessageBubble`, `agentDetailMapping`, `LeftConfigPanel`, `SubAgentManagerModal`, `buildGraph`, `FixAgentPanel`, `AgentWorkspacePage`, `AgentBuilderPage`, `ConfirmDialog`, `useAgentBuilder`, `agentBuilderService`, `api.ts`, `queryKeys` |

### 11.2 순서

1. 시작 전에 관련 테스트를 한 번 실행해 기존 실패 목록을 남긴다
2. 모듈마다 테스트 → 실패 확인 → 구현 → 통과
3. PR 전에 최신 master 와 합치고 다시 테스트한다. `excel-join-reject-surface` 가 `workflow_compiler.py` 를 함께 고치고 있다

### 11.3 세션 안내

| 모듈 | 범위 키 | 내용 | 테스트 | 앞선 모듈 |
|---|---|---|---|---|
| 실행 | `module-1` | §3.1~3.4, 채팅 안내 | U1~3, C1~5, R1~3, F1~2 | 없음 |
| 편집·저장 | `module-2` | §3.5, 상세 응답, 배지, Fix 탭 | W1~4, F3·4·6 | module-1 의 `is_missing` |
| 삭제 경고 | `module-3` | §3.6, §4.2, 확인창 | U4, A1~3, F5 | module-1 의 도메인 파일 |
| 확인 | `module-4` | 화면 확인, 전체 회귀 비교 | §8.4 | 1~3 |

권장: 세션 1 `module-1`, 세션 2 `module-2,module-3`, 세션 3 `module-4`.

### 11.4 배포와 되돌리기

백엔드 → 프론트 순서다. 응답 필드는 추가뿐이라 순서가 바뀌어도 오류가 나지 않는다. 프론트가 먼저 나가면 삭제 확인창에 "확인하지 못했습니다"가 보인다. 마이그레이션이 없어 코드만 되돌리면 된다.

---

## 12. 요구사항 추적

| 요구사항 | 설계 | 테스트 |
|---|---|---|
| FR-01, FR-02 | §3.2, §3.3, §3.4 | U1, C1, C2, R2 |
| FR-03 | §3.3 | C3 |
| FR-04 | §3.2 안내문 | U3, C1 |
| FR-05 | §3.4, §5.1 | R1, F1, F2 |
| FR-06 | §3.4 | R3 |
| FR-07 | §3.3 로그 | C1 |
| FR-08 | §4.1, §5.1 | W4, F3 |
| FR-09, FR-10 | §3.5 | W1, W2, W3, F4 |
| FR-11 | §3.6, §4.2 | U4, A1, A2, A3 |
| FR-12 | §5.2 | F5 |

계획서와 다른 점: 계획서 5절은 `available_workers` 때문에 정상 담당이 빠질 위험을 '높음'으로 적었으나, 이 값을 읽는 코드가 없어 실제 영향은 없다. 상태가 어긋나지 않도록 R2 는 그대로 둔다.

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|---|---|---|---|
| 0.1 | 2026-12-30 | 초안. C안 선택 반영 | 배상규 |
