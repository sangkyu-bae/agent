# ma-round-stall-guard Design Document

> **Summary**: 회차 안전망이 취소 예외까지 잡아 회차를 failed 로 닫게 하고, 스케줄러 감시 태스크가 회차 전체 상한을 강제한다. 브리프·보유 관리·스캔 묶음·종목 분석은 공용 `bounded()` 헬퍼로 단계 상한을 두어 걸리면 건너뛴다. 단계 로그와 이벤트 루프 멈춤 감지로 다음 멈춤의 원인을 남긴다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **Planning Doc**: [ma-round-stall-guard.plan.md](../../01-plan/features/ma-round-stall-guard.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 외부 호출의 취소가 끝나지 않으면 회차가 무한히 멈추고, 재시작 전까지 다음 회차도 막힌다 |
| **WHO** | 시장 분석 운영자(P2) — 수동·자동 회차를 돌리고 결과를 보는 사람 |
| **RISK** | 유예 뒤 버린 작업이 뒤에서 계속 돌며 연결·DB 세션을 잡고 있을 수 있다. 상한이 너무 짧으면 정상 회차의 느린 단계까지 잘린다 |
| **SUCCESS** | 응답 없는 MCP 서버·취소를 무시하는 작업 재현 테스트에서 회차가 상한+유예 안에 끝남, 실회차 1회 정상 완료(단계 시간 기록), 기존 회차 시간 회귀 없음 |
| **SCOPE** | 원인 재현·수정 → 유예 헬퍼 → 회차 단계·전체 상한과 건너뛰기 → 기록·로그 → 실회차 확인 |

---

## 1. Overview

### 1.1 재현 실험 결과 (2026-12-04) — Plan 가설 정정

응답하지 않는 SSE MCP 서버(도구 `hang`: 결과를 보내지 않음, `stubborn`: 서버 쪽에서 취소를 삼킴)를 띄우고 실제 `MCPCallClient` 를 `total=3초` 로 불렀다(scratchpad `stall/hang_server.py`·`repro_client.py`).

| 도구 | 결과 |
|---|---|
| `ok` | 0.5초에 정상 반환 |
| `hang` | **3.0초에 `TimeoutError`** |
| `stubborn` | **3.0초에 `TimeoutError`** |

- Plan §1.2 의 추정("300초 상한 뒤 SSE 세션 정리가 끝나지 않음")은 **틀렸다.** 호출 코어는 상한에 정확히 돌아온다. 시장 분석 경로의 실제 상한은 300초가 아니라 `APPROVAL_EXEC_TOTAL_TIMEOUT` 기본 **60초**다(`main.py` 의 `ApprovalExecutionConfig().get_timeout()`).
- 스캔은 묶음을 순서대로 부르므로(`candidates.py`) 한 묶음이 60초에 돌아오면 회차는 계속돼야 한다. 그런데 451 은 12:25:02 이후 KIS 호출이 하나도 없었다.

### 1.2 코드에서 확인한 더 유력한 원인

1. **회차 안전망이 취소 예외를 못 잡는다.** `round_runner._run_guarded` 는 `except Exception` 만 잡는다. `asyncio.CancelledError` 는 `BaseException` 이라 그대로 통과하고, 회차 행은 `running` 으로 남는다.
2. **회차 태스크의 끝을 아무도 보지 않는다.** `scheduler.run_now`·`tick` 이 `asyncio.create_task` 로 띄운 뒤 결과를 확인하지 않아, 태스크가 죽어도 로그가 없다.
3. **회수가 늦다.** `RoundRecoveryPolicy.STALE_AFTER` = 30분 무활동이고 ticker 가 돌 때만 회수된다(로컬은 자동 회차 꺼짐). 그동안 `any_running` 가드가 다음 회차를 막는다.
4. 474: 브리프 에이전트 실행이 `CancelledError` 로 FAILED 기록된 뒤 호출이 하나도 없었다 — 1번과 맞는다. 취소가 **어디서 새어 나왔는지**는 서버 로그가 없어 확정하지 못했다. 그래서 진단 장치(§3.5·§3.6)를 같이 넣는다.

### 1.3 Design Goals

- 어떤 이유로든 회차는 `회차 상한 + 유예` 안에 `done` 또는 `failed` 로 닫힌다(루프가 살아 있는 한).
- 한 단계의 멈춤이 회차 전체를 잃게 하지 않는다(브리프·보유 관리·스캔 묶음·종목).
- 다음 멈춤 때 단계·소요·새어 나온 예외·루프 멈춤 스택이 로그에 남는다.
- 공용 MCP 호출 코어(`MCPCallClient`)는 **바꾸지 않는다** — 재현으로 문제가 없음을 확인했다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 구조 개편 | C: 절충 |
|---|:-:|:-:|:-:|
| 내용 | 안전망 BaseException + 감시 태스크 | RoundSupervisor·감독 단계 목록으로 round_runner 재구성 | A + `bounded()` 단계 상한 + 단계 로그 + 루프 멈춤 감지 |
| 새 파일 | 0 | 3+ | 2 |
| 수정 파일 | 2 | 5+ (round_runner 대폭) | 5 |
| 한 단계 멈춤 시 | 회차 전체 잃음 | 단계만 건너뜀 | 단계만 건너뜀 |
| 원인 진단 | 없음 | 일부 | 단계 로그 + 루프 스택 |
| 회귀 위험 | Low | High | Medium |

**Selected**: C (Checkpoint 3, 사용자 선택)

### 2.1 Component Diagram

```
scheduler.run_now / tick
  ├─ task = create_task(runner.run(...))
  ├─ task.add_done_callback(_on_round_done)          ← §3.3 끝 확인·로그
  └─ create_task(_watch_round(round_id, task))        ← §3.4 회차 전체 상한
        wait(task, ROUND_MAX_S) → cancel → wait(GRACE) → rounds.fail_if_running(round_id, "ROUND_TIMEOUT(<stage>)")

round_runner.run → _run_guarded
  try _run(...)
  except CancelledError → fail_if_running("ROUND_CANCELLED" | "ROUND_INNER_CANCELLED") → raise   ← §3.2
  except Exception     → (기존) finish_round(FAILED, "ROUND_ERROR: ...")

_run: 단계마다 `async with self._stage(round_id, "<단계>")` (§3.5 로그·현재 단계)
  ①-1 브리프       bounded(BRIEF_MAX_S)   → 걸리면 빈 브리프
  ②   보유 관리    bounded(MANAGE_MAX_S)  → 걸리면 ManageResult() + 로그
  ③④⑤ 스캔 묶음    bounded(SCAN_CHUNK_MAX_S) per chunk → 걸리면 그 묶음만 실패
  ⑥   종목 분석    bounded(STOCK_MAX_S) per stock → 걸리면 그 종목 item failed

app lifespan
  └─ LoopLagMonitor.start()   ← §3.6 루프가 N초 안 돌면 메인 스레드 스택 로그
```

### 2.2 Dependencies

| Component | Depends On | Purpose |
|---|---|---|
| `bounded()` | asyncio 만 | 단계 상한·유예 |
| round_runner | `bounded`, `StallBudget` | 단계 상한 |
| macro_brief | `bounded` | `wait_for` 대체 |
| candidates.scan_candidates | `bounded` | 묶음 상한 |
| scheduler | `RoundRepository.fail_if_running`(신규 포트 메서드), runner `current_stage` | 감시 |
| LoopLagMonitor | threading·sys·traceback, logger | 진단 (infrastructure) |

---

## 3. Detailed Design

### 3.1 `bounded()` — `src/application/market_analysis/bounded.py` (신규)

```python
class BoundedStatus(StrEnum):
    OK = "ok"
    TIMEOUT = "timeout"            # 상한 → 취소 → 유예 안에 끝남
    ABANDONED = "abandoned"        # 유예 안에도 안 끝남 — 버리고 반환
    INNER_CANCELLED = "inner_cancelled"  # 우리가 취소하지 않았는데 CancelledError 로 끝남
    FAILED = "failed"              # 그 밖의 예외

@dataclass(frozen=True)
class Bounded(Generic[T]):
    status: BoundedStatus
    value: T | None = None
    error: BaseException | None = None
    elapsed_s: float = 0.0

async def bounded(work: Awaitable[T], *, limit_s: float, grace_s: float,
                  label: str, logger: LoggerInterface, request_id: str) -> Bounded[T]: ...
```

- `asyncio.ensure_future(work)` → `asyncio.wait({task}, timeout=limit_s)`.
- 끝났으면: 결과 / 예외 분류(`CancelledError` 인데 우리가 취소 안 했으면 INNER_CANCELLED).
- 안 끝났으면: `task.cancel()` → `asyncio.wait({task}, timeout=grace_s)` → 끝났으면 TIMEOUT, 아니면 ABANDONED(태스크는 버린다 — `add_done_callback` 으로 나중에 끝나면 로그).
- **호출한 쪽이 취소되면**(감시 태스크·종료) 안쪽 태스크도 취소하고 `CancelledError` 를 그대로 올린다 — 바깥 취소를 삼키지 않는다.
- 로그: OK 가 아닐 때 `warning`("market_analysis bounded {status}", label·limit_s·elapsed_s·request_id, 예외는 `exception=`).
- 함수 40줄 제한 — 분류는 `_classify(task, cancelled_by_us)` 로 분리.

### 3.2 회차 안전망 — `round_runner._run_guarded`

```python
try:
    await self._run(...)
except asyncio.CancelledError:
    external = (asyncio.current_task().cancelling() > 0)
    reason = "ROUND_CANCELLED" if external else "ROUND_INNER_CANCELLED"
    self._logger.error("market_analysis round cancelled", ..., reason=reason, stage=self.current_stage(round_id))
    await self._rounds.fail_if_running(round_id=round_id, error=f"{reason}({stage})", request_id=request_id)
    raise
except Exception as e:  # 기존 그대로
```

- `fail_if_running` 은 `status='running'` 일 때만 failed 로 바꾼다(감시 태스크·회수와 경쟁해도 한 번만) — **신규 포트 메서드**, 구현은 `abandon_rounds` 와 같은 조건부 UPDATE.
- 취소 중 DB 쓰기: `CancelledError` 를 잡은 뒤의 `await` 는 다시 취소되지 않는다(취소는 한 번 전달). 그래도 감시 태스크가 다시 취소할 수 있으므로 `asyncio.shield` 로 감싼다.

### 3.3 끝 확인 — `scheduler._on_round_done(task)`

- `task.cancelled()` → warning, `task.exception()` 있으면 error(스택 포함), 정상은 info.
- 콜백은 동기라 DB 쓰기는 하지 않는다(그건 §3.2·§3.4 몫).

### 3.4 회차 전체 상한 — `scheduler._watch_round(round_id, task, request_id)`

- `asyncio.wait({task}, timeout=budget.round_max_s)` → 끝났으면 종료.
- 아니면 `stage = runner.current_stage(round_id)`, error 로그 → `task.cancel()` → `asyncio.wait({task}, timeout=budget.round_grace_s)` → `fail_if_running(round_id, f"ROUND_TIMEOUT({stage})")`(§3.2 가 먼저 닫았으면 아무 일 없음).
- `self.running` 은 지금처럼 `self._task.done()` 기준 — 유예 뒤에도 안 끝난 태스크는 `self._task = None` 으로 놓아 다음 회차가 막히지 않게 한다(버린 태스크는 로그).

### 3.5 단계 기록 — `round_runner._stage(round_id, name)`

- `@asynccontextmanager`: 들어갈 때 `self._stages[round_id] = name`, info 로그(started), 나올 때 소요와 결과(ok / exception 이름)로 info 로그. 회차가 끝나면 `_stages.pop(round_id)`.
- 단계 이름: `regime`, `brief`, `manage`, `scan`, `cap`, `sectors`, `analyze`, `performance`.
- `current_stage(round_id) -> str` 공개(스케줄러용).

### 3.6 이벤트 루프 멈춤 감지 — `src/infrastructure/runtime/loop_lag_monitor.py` (신규)

- 루프 안 하트비트 태스크가 1초마다 `self._beat = time.monotonic()`.
- 데몬 스레드가 1초마다 확인 — `now - beat > lag_s`(기본 10초)이면 메인(루프) 스레드의 `sys._current_frames()[loop_thread_id]` 스택을 `traceback.format_stack` 으로 **한 번** warning 로그(사건마다 1회, 회복되면 "recovered" + 멈춘 초).
- app lifespan 에서 시작·정지. 설정 `LOOP_LAG_MONITOR_ENABLED`(기본 true), `LOOP_LAG_WARN_S`(기본 10).
- 시장 분석 전용이 아니라 앱 전체 — 하지만 로그만 남기고 동작을 바꾸지 않는다.

### 3.7 단계 상한 적용

| 단계 | 상한(기본) | 유예 | 걸리면 | 근거 |
|---|---|---|---|---|
| 브리프 | 90초 (`MACRO_TIMEOUT_S` 유지) | 10초 | 빈 브리프 (지금 의도) | 실측 33초, 장중 90초 초과 사례 있음 — 값 유지 |
| 보유 관리 | 600초 | 15초 | `ManageResult()` + error 로그 (매도 판단 건너뜀 — 다음 회차에서 다시) | 보유 종목 수 × 매도 판단 |
| 스캔 묶음 | 90초 | 10초 | 그 묶음 실패(`STAGE_TIMEOUT`) — 전부 실패면 기존 `SCAN_FAILED` | 실측 최대 32초, MCP 60초 상한 위 |
| 종목 분석 | 900초 | 15초 | 그 종목 item `failed`(`STOCK_TIMEOUT`) | 회차 98 실측 에이전트 6분 |
| 회차 전체 | 3600초 | 30초 | 회차 `failed`(`ROUND_TIMEOUT(<단계>)`) | 정상 5~8분, 종목 상한·동시 실행 고려 |

- 값은 `StallBudget`(frozen dataclass, application) 하나로 묶어 생성자 주입. DI(`market_analysis_di.py`)에서 환경변수(`MA_ROUND_MAX_S` 등)를 읽는 config 클래스로 만든다 — config 하드코딩 금지 규칙. DB 설정(`ma_setting`)은 바꾸지 않는다(마이그레이션 없음).
- 종목 분석 실패 기록은 `_analyze_stock` 의 기존 실패 경로(`update_item(... FAILED ...)`)를 재사용한다 — Do 에서 함수 확인.

---

## 4. API / Data

- HTTP API 변경 없음. DB 스키마 변경 없음.
- 포트 추가: `RoundRepository.fail_if_running(*, round_id, error, request_id) -> bool`.
- 회차 `error` 컬럼에 새 사유: `ROUND_CANCELLED(<단계>)`, `ROUND_INNER_CANCELLED(<단계>)`, `ROUND_TIMEOUT(<단계>)`. item `error`: `STOCK_TIMEOUT`. 스캔 묶음 오류 코드: `STAGE_TIMEOUT`.
- 프론트는 `error` 문자열을 그대로 보여 주므로 변경 없음(화면 확인만).

---

## 5. UI

변경 없음. 회차 목록·상세에서 새 사유 문자열이 보이는지 확인만 한다.

---

## 6. Error Handling

| 상황 | 처리 | 결과 |
|---|---|---|
| 단계 상한(협조적 취소) | bounded → TIMEOUT | 단계별 건너뛰기 |
| 단계 상한(취소 무시) | bounded → ABANDONED, 버린 태스크 로그 | 단계별 건너뛰기 |
| 안쪽에서 새어 나온 CancelledError | bounded → INNER_CANCELLED / 안전망 → `ROUND_INNER_CANCELLED` | 단계 건너뛰기 또는 회차 failed |
| 회차 전체 상한 | 감시 태스크 cancel → 유예 → fail_if_running | 회차 failed, 다음 회차 가능 |
| 서버 종료(lifespan 취소) | 안전망 → `ROUND_CANCELLED` 후 재전파 | 재기동 후 회수 불필요 |
| 루프 블로킹 | 감시 불가 — LoopLagMonitor 가 스택 로그 | 원인 파악용 |

---

## 7. Security

해당 없음(로그에 인자·비밀값을 새로 남기지 않는다 — 단계 이름·초·예외 이름만).

---

## 8. Test Plan

### 8.1 단위 — `tests/application/market_analysis/test_bounded.py`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | 상한 안에 끝남 | OK, value |
| 2 | 협조적 sleep, limit 0.2 | TIMEOUT, 0.2~0.4초 |
| 3 | 취소를 삼키는 작업, limit 0.2 grace 0.2 | ABANDONED, ≤ 0.4+0.5초 |
| 4 | 안쪽에서 `raise CancelledError` | INNER_CANCELLED |
| 5 | 안쪽 예외 | FAILED, error |
| 6 | bounded 를 부른 쪽이 취소됨 | CancelledError 전파, 안쪽도 취소 |

### 8.2 회차 — `tests/application/market_analysis/test_round_runner.py` (기존 fakes 확장)

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | 브리프가 취소를 무시하고 안 끝남(작은 budget) | 회차가 후보 수집으로 진행, 브리프 빈값 |
| 2 | 스캔 묶음 2개 중 1개 멈춤 | 회차 done, 나머지 묶음 신호 반영 |
| 3 | 종목 2개 중 1개 분석 멈춤 | 회차 done, 멈춘 종목 item failed(`STOCK_TIMEOUT`), 다른 종목 저장 |
| 4 | 보유 관리 멈춤 | 회차 계속, error 로그 |
| 5 | 단계 안에서 CancelledError 가 새어 나옴 | 회차 failed `ROUND_INNER_CANCELLED(<단계>)` |
| 6 | 단계 로그: started/finished + 소요 | 로그 호출 확인 |

### 8.3 스케줄러 — `tests/application/market_analysis/test_scheduler.py`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | 러너가 상한을 넘김(작은 budget) | 감시 태스크가 cancel → `fail_if_running("ROUND_TIMEOUT(<stage>)")`, `running` False |
| 2 | 러너가 취소도 무시 | 유예 뒤 `running` False, 다음 run_now 가능 |
| 3 | 태스크가 예외로 끝남 | done 콜백 error 로그 |
| 4 | 정상 종료 | 감시 태스크 조용히 종료 |

### 8.4 저장소 — `fail_if_running`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | running → failed + error | True |
| 2 | 이미 done/abandoned | False, 변경 없음 |

### 8.5 루프 멈춤 — `tests/infrastructure/runtime/test_loop_lag_monitor.py`

| # | 시나리오 | 기대 |
|---|---|---|
| 1 | 루프에서 `time.sleep(lag+0.5)` | warning 1회, 스택에 sleep 호출 위치 |
| 2 | 회복 | "recovered" 로그 |
| 3 | 정상 | 로그 없음 |

### 8.6 재현·실측

- 재현: 응답 없는 SSE 서버(`hang_server.py`)를 KIS 서버로 등록한 로컬 설정 대신, 8.2·8.3 의 가짜 도구로 대체(실서버 등록 오염 방지).
- 실회차 1회(가능하면 장중): 단계 로그로 단계별 소요 기록, 소요 회귀 ±10%(회차 450 = 5분). 같은 회차로 dart-latest-financials SC-3·4 확인.
- 기존 테스트 회귀: `tests/application/market_analysis`·`tests/domain/market_analysis`·`tests/infrastructure/mcp`·`tests/contracts`.

---

## 9. Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `bounded`, `Bounded`, `BoundedStatus`, `StallBudget` | Application | `src/application/market_analysis/bounded.py` |
| `_stage`, 안전망, 단계 상한 | Application | `round_runner.py` |
| 브리프 상한 | Application | `macro_brief.py` |
| 스캔 묶음 상한 | Application | `candidates.py` |
| 감시 태스크·끝 콜백 | Application | `scheduler.py` |
| `fail_if_running` 포트 | Application(port) / Infrastructure(repo) | `ports.py` / market_analysis repository |
| `LoopLagMonitor` | Infrastructure | `src/infrastructure/runtime/loop_lag_monitor.py` |
| budget config·조립 | Infrastructure / DI | `market_analysis_di.py`, config 클래스 |

---

## 10. Conventions

| Item | Applied |
|---|---|
| 함수 길이·중첩 | 40줄·2단계 — `bounded` 분류, `_watch_round` 단계 분리 |
| 로깅 | request_id·round_id·stage·elapsed_s, 예외는 `exception=` (스택 포함), print 금지 |
| config | 상한·유예는 환경변수 config, 하드코딩 금지 |
| 테스트 시간 | 무한 대기 실패를 확인할 때 테스트 안에서 `asyncio.timeout(5)` 로 감싼다(pytest-timeout 미사용) |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/application/market_analysis/bounded.py            (신규)
idt/src/infrastructure/runtime/loop_lag_monitor.py        (신규)
idt/src/application/market_analysis/round_runner.py       (수정)
idt/src/application/market_analysis/macro_brief.py        (수정)
idt/src/application/market_analysis/candidates.py         (수정)
idt/src/application/market_analysis/scheduler.py          (수정)
idt/src/application/market_analysis/ports.py              (수정: fail_if_running)
idt/src/infrastructure/market_analysis/... repository     (수정: fail_if_running)
idt/src/api/market_analysis_di.py, src/api/main.py        (수정: budget 주입, 모니터 lifespan)
tests: test_bounded.py(신규), test_loop_lag_monitor.py(신규), test_round_runner.py·test_scheduler.py·repo 테스트(수정)
```

### 11.2 Implementation Order

1. [ ] `bounded()` + 테스트
2. [ ] `fail_if_running` 포트·저장소 + 테스트
3. [ ] round_runner 안전망·`_stage`·단계 상한, macro_brief·candidates 적용 + 테스트
4. [ ] scheduler 감시 태스크·끝 콜백 + 테스트
5. [ ] LoopLagMonitor + lifespan + 테스트
6. [ ] DI budget config, 회귀, 실회차

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|---|---|---|:-:|
| 유예 헬퍼 | `module-1` | `bounded.py` + 6 테스트 | 10 |
| 회차 닫기 포트 | `module-2` | `fail_if_running` 포트·저장소·테스트 | 8 |
| 회차 안전망·단계 상한 | `module-3` | round_runner·macro_brief·candidates + 회차 테스트 6 | 25 |
| 감시 태스크 | `module-4` | scheduler 감시·콜백 + 테스트 4 | 15 |
| 루프 멈춤 감지 | `module-5` | LoopLagMonitor·lifespan + 테스트 3 | 12 |
| 조립·실측 | `module-6` | DI config·회귀·실회차·SC-3·4 | 15 |

#### Recommended Session Plan

| Session | Scope | Turns |
|---|---|:-:|
| 1 | `--scope module-1,module-2` | 20 |
| 2 | `--scope module-3` | 25 |
| 3 | `--scope module-4,module-5` | 25 |
| 4 | `--scope module-6` + analyze | 25 |

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | 재현 실험(§1.1)으로 Plan 가설 정정, 설계안 C | 배상규 |
