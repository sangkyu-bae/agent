# attachment-force-once 설계서

> **요약**: 첨부로 인한 분석 워커 강제를 실행당 1회로 제한한다. 판정은 상태의 기존 필드 `forced_worker` 로 한다(A안).
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-31
> **Status**: Draft
> **Plan**: [attachment-force-once.plan.md](../../01-plan/features/attachment-force-once.plan.md)

---

## Context Anchor

| 항목 | 내용 |
|------|------|
| **WHY** | 지난 사이클에서 사유를 전달해 호출을 12회 → 1~3회로 줄였지만, 문구에 따라 3~5회까지 흔들렸다. 원인은 문구가 아니라 강제 경로였다 |
| **WHO** | 엑셀을 첨부해 가공·집계를 요청하는 사용자, 그 비용을 부담하는 에이전트 소유자 |
| **RISK** | 강제 경로는 첨부 분석·차트 기능의 입구다. 조건을 잘못 좁히면 분석 워커가 필요한 때 돌지 않는다 |
| **SUCCESS** | E3b 에서 엑셀 워커 ≤ 2회·분석 워커 1회 (3회 모두), E1·E2·E4 결과 불변 |
| **SCOPE** | `supervisor_hooks.py` 의 첨부 강제 조건, 거부 메모 문구. 총 호출 상한·시각화 강제는 범위 밖 |

---

## 1. 개요

### 1.1 목표

- 첨부가 있는 실행에서 분석 워커가 강제로 도는 횟수를 1회로 만든다.
- 그 결과로 기존 연속 호출 상한이 엑셀 워커에 작동하게 한다. 상한 자체는 고치지 않는다.
- 거부 메모에서 예측("다시 만들어도 같다")을 뺀다.

### 1.2 Plan 의 미확인 항목 — 확인 결과

| 항목 | 결과 |
|------|------|
| "이번 턴에 분석 워커가 돌았는가" 판정 | `is_current_turn_search_result` 는 검색 결과 메시지만 잡는다. 분석 워커 결과는 잡지 않아 쓸 수 없다. 상태의 `forced_worker` 가 강제 시 기록되고 실행 시작 때만 비워진다(`supervisor_nodes.py:443`, `:580`). 읽는 곳은 없다 |
| 엑셀 워커가 2회에서 끊길 때 답변 | `_guard_repeat` 는 `next_worker="__end__"` 만 돌려주고 `limit_reached` 를 세우지 않는다. "실행 반복 한도" 문구(`_LIMIT_NOTICE_CAUSES`)는 `limit_reached` 일 때만 붙는다. 영향 없음 |
| 분석 워커 오류 | 분석 노드는 실패해도 "엑셀 분석 실패: …" 메시지로 정상 종료한다(`workflow_compiler.py:3269`). 상위 판단 LLM 이 다시 고를 수 있다 |

---

## 2. 설계안 비교

| | A. 기존 필드 재사용 | B. 실행 표시 필드 신설 | C. 메시지 훑기 |
|---|---|---|---|
| 판정 | `forced_worker == 분석 워커` | 분석 노드가 세운 `analysis_ran` | 이번 턴 메시지 중 분석 워커 이름 |
| 바뀌는 파일 | 훅 1 (+ 상태 주석) | 훅·상태·초기화·분석 노드 | 훅 1 |
| 재개 실행 | 상태에 남음 | 상태에 남음 | 메시지 복원에 의존 |
| 약점 | 쓰기 전용이던 필드에 의미가 생김 | 결함 크기에 비해 변경이 큼 | 이름이 잘려 저장됨(`clamp_llm_name`), 이전 턴 메시지와 구분 불확실 |

**선택: A** (사용자 결정). 첨부가 있으면 분석 워커는 항상 강제로 먼저 돌기 때문에, "강제한 적 있음"과 "돌았음"이 이 경로에서는 같은 뜻이다.

**분석 워커 실패 시: 다시 강제하지 않는다** (사용자 결정).

---

## 3. 상세 설계

### 3.1 훅 — `src/application/agent_builder/supervisor_hooks.py`

현재:

```python
def force_worker(self, state):
    if not self._analysis_worker_ids:
        return None
    target = self._analysis_worker_ids[0]
    if state.get("last_worker_id") == target:
        return None
    if state.get("visualization_done"):
        return None
    if self._has_routable_attachment(state):
        return target
    if self._viz_intent_with_search_results(state):
        return target
    return None
```

변경 — 첨부 트리거에만 조건을 더한다:

```python
    if self._has_routable_attachment(state) and not self._already_forced(state, target):
        return target
    if self._viz_intent_with_search_results(state):
        return target
    return None

@staticmethod
def _already_forced(state, target: str) -> bool:
    """이번 실행에서 target 을 이미 강제했는가 — 첨부 강제는 실행당 1회."""
    return state.get("forced_worker") == target
```

- 공통 가드 두 줄(직후 재강제 금지, 시각화 완료 후 금지)은 그대로 둔다.
- 시각화 트리거는 조건을 더하지 않는다(FR-03).
- 클래스 설명의 "분석 워커 1회 실행 뒤에는 강제하지 않아" 문장을 실제 동작에 맞게 고친다: 첨부 트리거는 실행당 1회, 시각화 트리거는 직후만 막는다.

### 3.2 상태 — `src/application/agent_builder/supervisor_state.py`

`forced_worker` 필드에 주석을 더한다. 필드·초기값은 바꾸지 않는다.

```
# attachment-force-once: 마지막으로 강제 라우팅한 워커. 실행 시작 때만 비운다.
# AttachmentRoutingHooks 가 "이번 실행에서 이미 강제했는가"를 이 값으로 판정하므로
# LLM 결정 경로에서 비우면 첨부 강제가 되살아난다.
```

### 3.3 `forced_worker` 의 수명

| 시점 | 값 | 근거 |
|------|----|------|
| 실행 시작 | `""` | `_initial_state` (`supervisor_nodes.py:443`) |
| 강제 라우팅 | 강제한 워커 | `supervisor_nodes.py:580` |
| LLM 결정 라우팅 | 그대로 | 반환 dict 에 키가 없다 |
| 새 턴 | `""` | 새 실행이 초기 상태를 만든다 → 첫 강제 유지(FR-02) |
| 승인 대기 뒤 재개 | 그대로 | 상태 스냅샷에 포함 |

시각화 트리거가 먼저 강제한 경우에도 값이 분석 워커가 된다. 그때 분석 워커는 이미 돈 것이므로 첨부 강제를 생략하는 것이 맞다.

### 3.4 수정 뒤의 흐름 (E3b)

```
S(강제) → D → S(LLM) → X → S(LLM) ─┬─ FINISH
                                   └─ X → S(LLM) ─┬─ FINISH
                                                  └─ X 선택 → 연속 상한 → 종료
```

- 엑셀 워커 첫 라우팅에서 연속 횟수 1, 두 번째에서 2.
- 세 번째로 고르면 `repeat_exhausted(X, X, 2, 2)` 가 참 → `__end__`.
- 두 번째 실행 뒤의 결정 프롬프트에는 기존 `[반복 호출 주의]` 블록이 붙는다.

엑셀 워커 최대 2회, 분석 워커 1회.

### 3.5 거부 메모 문구 — `src/infrastructure/excel_generator/generator.py`

현재:

```
처음 계획한 연산은 실행하지 않고 계획을 바꿨습니다(같은 요청으로 다시 만들어도 결과는 같습니다)
```

변경:

```
처음 계획한 연산은 상한을 넘어 실행하지 않았고, 다른 방식으로 파일을 만들었습니다
```

- 괄호의 예측을 뺀다. 계획은 LLM 이 세우므로 "결과가 같다"는 사실이 아니다.
- 무엇을 바꾸면 되는지는 뒤에 붙는 사유가 이미 말한다 — "「기준_중복」의 키 코드가 중복됩니다(…)".
- 문구는 한 번만 바꾼다. 실측에서 호출이 늘어도 다시 조정하지 않고 원인을 본다(지난 사이클의 교훈).

---

## 4. 동작이 바뀌는 경우

| 경우 | 전 | 후 |
|------|----|----|
| 첨부 + 엑셀 워커 | 엑셀 워커 뒤마다 분석 워커 강제 | 분석 워커 1회, 그 뒤는 LLM 판단 |
| 첨부 + 검색 워커 (시각화 의도 없음) | 검색 뒤 분석 워커 강제 | LLM 판단. 분석이 필요하면 LLM 이 고른다 |
| 첨부 + 검색 워커 + 시각화 의도 | 검색 뒤 분석 워커 강제 | 같음 — 시각화 트리거 |
| 첨부 + 분석 워커 실패 | 다른 워커 뒤 재강제 | 재강제 없음 |
| 첨부 없음 | — | 같음 |
| 새 턴 | 첫 강제 | 같음 |

둘째 줄이 유일하게 기능이 줄어드는 경우다. 검증 범위(E1~E4)에 없다. 단위 테스트로 "강제가 없다"만 확인하고, LLM 이 실제로 분석 워커를 다시 고르는지는 확인하지 않는다.

---

## 5. 오류 처리

새 오류 경로 없음.

---

## 6. 보안

해당 없음.

---

## 7. 계층

| 대상 | 계층 | 변경 |
|------|------|------|
| `supervisor_hooks.py` | application | 조건 1개, 정적 메서드 1개 |
| `supervisor_state.py` | application | 주석 |
| `generator.py` | infrastructure | 문구 상수 |

domain 정책으로 빼지 않는다. 판정이 상태 필드 하나의 비교라 옮길 규칙이 없다.

---

## 8. 테스트 계획

### 8.1 단위

`tests/application/agent_builder/test_supervisor_attachment.py` — `TestAttachmentRoutingHooks`

| ID | 사례 | 기대 |
|----|------|------|
| T1 | 첨부, `forced_worker=""`, `last_worker_id=""` | 분석 워커 (기존 `test_forces_analysis_on_excel`) |
| T2 | 첨부, `forced_worker=분석`, `last_worker_id=엑셀 워커` | `None` — **이번 결함** |
| T3 | 첨부, `forced_worker=분석`, `last_worker_id=검색 워커` | `None` |
| T4 | 첨부, `forced_worker=""`, `last_worker_id=분석` | `None` (기존 직후 가드) |
| T5 | 첨부, `forced_worker=다른 워커` | 분석 워커 |

`tests/application/agent_builder/test_supervisor_viz_routing.py`

| ID | 사례 | 기대 |
|----|------|------|
| T6 | 첨부 없음, 시각화 의도 + 이번 턴 검색 결과, `forced_worker=분석`, `last_worker_id=검색 워커` | 분석 워커 — 시각화 트리거 불변 |

`tests/application/agent_builder/test_supervisor_nodes.py` 또는 attachment 파일의 `TestSupervisorForceRouting`

| ID | 사례 | 기대 |
|----|------|------|
| T7 | 첨부 상태로 상위 판단 노드를 두 번 통과: 첫 번째 강제 → 분석 워커 결과 반영 → 엑셀 워커 결과 반영(`last_worker_id=엑셀`) → 다시 통과 | 두 번째는 LLM 이 호출된다(강제 아님) |
| T8 | T7 뒤 LLM 이 엑셀 워커를 세 번째로 고름(`repeat_worker_count=2`) | `next_worker="__end__"`, `limit_reached` 없음 |

`tests/infrastructure/excel_generator/test_generator_multi_source.py`

| ID | 사례 | 기대 |
|----|------|------|
| T9 | 거부 메모 접두 (`_PREFIX` 갱신) | 새 문구, "결과는 같습니다" 없음 |

### 8.2 실측 (인프로세스, 지난 사이클과 같은 방식)

| ID | 시나리오 | 횟수 | 확인 |
|----|----------|:----:|------|
| R1 | E3b — 중복 키 연결 | 3 | 엑셀 워커 ≤ 2, 분석 워커 = 1, 입력 토큰 ≤ 60,000, 답변에 사유·"실행 반복 한도" 없음 |
| R2 | E1 합치기 · E2 연결 · E4 단일 첨부 | 각 1 | 결과 값이 2026-12-30 과 같음, 분석 워커 = 1 |

집계: `ai_run_step` 을 `started_at, step_index` 로 정렬한 워커 순서, `ai_run.prompt_tokens`.

### 8.3 실측 기록

2026-12-31, 인프로세스(worktree 코드, 메인 체크아웃의 `.env`). S=상위 판단, D=분석 워커, X=엑셀 워커.

**R1 — E3b**

| 회 | run | 순서 | 엑셀 워커 | 분석 워커 | 입력 토큰 | 답변 |
|:--:|-----|------|:---------:|:---------:|----------:|------|
| 1 | `69aaffd2` | `SDSXSXS` | 2 | 1 | 54,784 | 상한 사유 있음, "실행 반복 한도" 없음 |
| 2 | `46a42d28` | `SDSXS` | 1 | 1 | 30,615 | 같음 |
| — | (무효) | 워커 없음 | 0 | 0 | — | 실행 중 MySQL 연결이 끊겨(`2013 Lost connection`) 사용자 정보 조회가 실패했고, 익명 처리되어 도구가 모두 제외됐다. 수정과 무관해 다시 돌렸다 |
| 3 | `0ff485d6` | `SDSXSXS` | 2 | 1 | 42,653 | 같음 |

비교: 수정 전(`excel-join-reject-surface` 병합 시점, 같은 시나리오)은 `SDSX` 가 1·1·3회 반복됐고 매 회 분석 워커가 붙었다(38,332 / 38,083 / 93,653 토큰).

**R2 — 회귀**

| 시나리오 | run | 순서 | 입력 토큰 | 결과 |
|----------|-----|------|----------:|------|
| E1 합치기 | `1a58f02b` | `SDSXS` | 36,354 | 합친 원본 20행 + 피벗, 재시도·거부 메모 없음 |
| E2 연결 | `650f361f` | `SDSXS` | 23,250 | 등급별 합계 S 250·A 750·B 900, 짝 없는 코드 6 |
| E4 단일 첨부 | `b33f9e68` | `SDSXS` | 19,070 | 250 / 450 / 300 / 400 / 500 / 999, 합계 2,899 |

2026-12-30 실측과 값이 같다. 정상 시나리오는 수정 전에도 `SDSXS` 였을 것으로 보이나(엑셀 워커 뒤 강제된 분석 워커가 한 번 더 붙었을 수 있다) 그때의 순서는 집계하지 않아 비교하지 못한다.

**관찰**

- 엑셀 워커를 두 번 부른 회차(1·3)는 다운로드 링크가 2개다. 답변이 "같은 내용의 파일이 한 번 더 생성되어 있습니다"라고 적는다.
- 답변 끝의 안내가 회차마다 다르다: "행 상한을 늘려 다시 생성해야 합니다"(1), "기준 파일을 중복 제거하면 8행으로 연결되지만 이번 요청과는 다른 방식입니다"(2), "행 수 제한에 걸리지 않는 방식으로 다시 생성을 시도할 수 있습니다"(3). 1회차의 "상한을 늘려"는 사용자가 할 수 있는 일이 아니다.
- 세 회 모두 연결 결과(22행)를 표로 직접 답했다. 그 수치는 분석 워커의 결과다.


**Act-1 (분석 G-1)** — 거부 사유 끝에 "이 상한은 요청으로 늘릴 수 없습니다. 연결하려면 …에서 같은 키가 한 행만 남도록 줄여야 합니다"를 더한 뒤 E3b 2회: `49e588e7` `SDSXS` 29,014 토큰, `7c8c8d9e` `SDSXS` 29,854 토큰. 두 회 모두 답변이 그 안내를 따랐다. 상세는 분석 §8.

---

## 9. 규칙

- 함수 40줄·if 2단계: `force_worker` 는 조건 한 줄이 늘어난다.
- 설정 추가 없음.

---

## 10. 결정 기록

| 결정 | 선택 | 이유 |
|------|------|------|
| 수정 범위 | 강제 재실행만 | 원인이 하나다. 총 호출 상한은 정상 재호출을 막을 위험이 있다 |
| 판정 방식 | A — `forced_worker` 재사용 | 파일 하나. 이 경로에서 "강제함"과 "돌았음"이 같은 뜻이다 |
| 실패 시 | 재강제 없음 | 같은 파일은 같은 이유로 실패할 가능성이 높고, LLM 이 다시 고를 수 있다 |
| 문구 | 함께 수정, 조정은 한 번만 | 반복이 코드로 멈추면 문구가 호출 수에 영향을 주지 않는다 |
| 검증 | 단위 + E3b 3회 + E1·E2·E4 | 3회 모두 통과를 요구한다 |

---

## 11. 구현 가이드

### 11.1 순서

1. T2·T3·T5 작성 → 실패 확인 → 훅 수정 → 통과
2. T6·T7·T8 작성 — 기존 동작 보존 확인
3. T9 → 문구 수정
4. 회귀 묶음 실행, ruff
5. 실측 R1·R2, §8.3 기록

### 11.2 회귀 묶음

```
OPENAI_API_KEY=dummy PYTHONPATH=. <메인 venv>/python -m pytest \
  tests/application/agent_builder tests/infrastructure/excel_generator \
  tests/application/hallucination -q
```

### 11.3 Session Guide

| 모듈 | 내용 | 파일 |
|------|------|------|
| module-1 | 훅 수정 + T1~T8, 상태 주석 | `supervisor_hooks.py`, `supervisor_state.py`, 테스트 2~3 |
| module-2 | 문구 + T9 | `generator.py`, 테스트 1 |
| module-3 | 실측 R1·R2, §8.3 기록 | 문서 |

권장: `--scope module-1,module-2` 로 한 번, `--scope module-3` 로 한 번.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-31 | 초안 — A안, 실패 시 재강제 없음 | 배상규 |
