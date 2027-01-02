# excel-join-reject-surface Design Document

> **Summary**: 상한 초과로 거부된 연산을 전용 예외로 구분하고, 재계획이 통과하면 그 사유를 결과 메모에 넣는다. 엑셀 생성·표 계산 두 경로 모두.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-30
> **Status**: Draft
> **Planning Doc**: [excel-join-reject-surface.plan.md](../../01-plan/features/excel-join-reject-surface.plan.md)
> **Architecture**: Option C — 거부 전용 예외

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 연결 거부 사유가 생성기 안에서 사라져 엑셀 워커가 12회 재호출됐다 (입력 490,692 토큰, 정상 실행 25,101) |
| **WHO** | 엑셀을 첨부해 분석을 시키는 사용자, 토큰 비용을 보는 운영자(P2) |
| **RISK** | ① 사유를 봐도 상위 판단이 다시 부를 수 있음 ② 다시 계획해 고쳐진 단순 오류까지 경고로 나오면 답변이 지저분해짐 |
| **SUCCESS** | E3b 재실행에서 엑셀 워커 2회 이하·답변에 사유 문장, E1·E2·E4 결과 불변 |
| **SCOPE** | 생성기의 재계획 경로와 결과 메모. 상위 판단의 반복 호출 차단 장치는 범위 밖 |

---

## 1. Overview

### 1.1 Design Goals

- 거부(정책·데이터 때문에 실행하지 않음)와 계획 실수(재계획으로 고쳐짐)를 코드에서 구분한다.
- 거부 사유만 결과 메모로 올린다. 통로는 기존 `notes`.
- LLM 호출 수·재요청 문장·정상 경로 결과는 바꾸지 않는다.

### 1.2 설계안 비교와 선택

| | A 최소 | B 정교한 판정 | **C 거부 전용 예외** |
|---|---|---|---|
| 방식 | dry-run 위반 전부를 메모로 | 전용 예외 + 최종 계획과 비교해 빠진 연산만 | 전용 예외로 던진 것만 메모로 |
| 수정 파일 | 1 | 4+ | 4 |
| 계획 실수 노출 | 나옴 | 안 나옴 | 안 나옴 |
| 틀릴 여지 | 없음 | "같은 연산" 판정 규칙 | 없음 |
| 선택 | | | ✅ (사용자 결정 2026-12-30) |

**Plan FR-02 대비 변경.** Plan 은 "거부된 연산이 최종 계획에서 빠졌을 때만 표시"라고 했다. C안은 최종 계획과 비교하지 않는다. 대신 문구를 "처음 계획한 연산은 실행하지 않고 계획을 바꿨습니다"로 써서, 재계획이 키를 바꿔 연결에 성공한 경우에도 사실과 어긋나지 않게 한다.

### 1.3 사용자 결정 (2026-12-30)

| # | 질문 | 결정 |
|---|------|------|
| 1 | 설계안 | C 거부 전용 예외 |
| 2 | 표 계산 경로 | 함께 넣는다 (`TableComputeResult.notes`) — 기존 이월 G-2 도 해소 |
| 3 | 문구 | `raw:N` 을 원천 라벨(파일 이름 / 시트)로 바꾸고, LLM 용 지시문은 뺀다 |

---

## 2. Architecture

### 2.1 흐름

```
_plan_sheets
  ├─ 1차 계획 → _check_plan → _dry_run
  │                             ├─ OpRejectedError  → violations(재요청용 원문) + rejected(답변용)
  │                             └─ 그 밖의 예외     → violations 만
  ├─ 위반 없음 → 반환 (rejected 없음)
  └─ 위반 있음 → 재요청 → _check_plan
        ├─ 통과 → 반환 (1차의 rejected 를 함께)      ← 이번 변경
        └─ 실패 → ExcelGenerateError (기존과 같음)

_prepare
  notes = 제외 파일 메모 + rejected 메모 + 시트별 실행 메모

generate → ExcelGenerateResult.notes   → _render_excel_summary   (기존 ⚠️ 렌더링)
compute  → TableComputeResult.notes    → _render_table_compute   (⚠️ 줄 추가)
```

재계획의 dry-run 에서 다시 거부가 나오면 위반이 남으므로 예외 경로로 간다. 그 경우 사유는 이미 예외 문장에 들어 있다.

### 2.2 수정 대상

| 파일 | 변경 |
|------|------|
| `src/infrastructure/excel_generator/ops_executor.py` | `OpRejectedError(ValueError)` 추가. join 행 상한·pivot 열 상한 두 곳이 이것을 던진다 |
| `src/infrastructure/excel_generator/generator.py` | `_dry_run`·`_check_plan`·`_plan_sheets`·`_prepare`·`compute` |
| `src/domain/excel_generator/schemas.py` | `TableComputeResult.notes: tuple[str, ...] = ()` |
| `src/application/agent_builder/workflow_compiler.py` | `_render_table_compute` 가 메모를 ⚠️ 줄로 출력 |

---

## 3. 상세 설계

### 3.1 `OpRejectedError`

```python
class OpRejectedError(ValueError):
    """상한 초과처럼 계획이 아니라 데이터·정책 때문에 실행하지 않은 연산.

    str(e) 는 재요청용 원문(기존 문장 그대로). reason 은 답변용 — 지시문 없음.
    ref 는 reason 안의 원천 참조("raw:0"). 없으면 "".
    """

    def __init__(self, message: str, *, reason: str, ref: str = "") -> None:
        super().__init__(message)
        self.reason = reason
        self.ref = ref
```

- `ValueError` 하위라 기존 `except ValueError`·`except Exception` 은 그대로 동작한다.
- `str(e)` 는 지금 문장과 글자까지 같다. 재요청 프롬프트와 기존 테스트의 문자열 비교가 유지된다.

던지는 곳:

| 위치 | message (불변) | reason |
|------|----------------|--------|
| `_check_join_limit` | "join 결과가 22행으로 상한 16행을 넘습니다 — 원천 raw:0의 키 ['코드']가 중복됩니다(최다 '1' 3건). 키를 더 지정하거나 연결 없이 시트를 나누세요" | "연결 결과가 22행으로 상한 16행을 넘습니다 — raw:0의 키 코드가 중복됩니다(최다 '1' 3건)" · `ref="raw:0"` |
| pivot 열 상한 | "pivot 펼친 열이 상한(N개)을 넘습니다: M개" | "펼친 열이 M개로 상한 N개를 넘습니다" · `ref=""` |

다른 `ValueError`(알 수 없는 연산·열 이름 충돌·알 수 없는 원천 등)는 계획 실수이므로 그대로 둔다.

### 3.2 `_dry_run`

반환에 `rejected` 를 더한다.

```python
except OpRejectedError as e:
    violations.append(f"시트 '{item.sheet_name}': 연산 실패 — {e}")
    rejected.append(_rejection_note(item.sheet_name, e, sheet_store))
except Exception as e:  # 기존
    violations.append(...)
```

로그는 두 분기 모두 기존 `ExcelGenerator ops failed` 를 남긴다.

### 3.3 답변용 문구 `_rejection_note`

모듈 함수. 순수 함수라 따로 테스트한다.

```python
# 2026-12-30 실측 뒤 괄호 문구 추가 (§8.2.1)
_REJECT_PREFIX = (
    "처음 계획한 연산은 실행하지 않고 계획을 바꿨습니다"
    "(같은 요청으로 다시 만들어도 결과는 같습니다)"
)

def _rejection_note(sheet_name: str, err: OpRejectedError, store) -> str:
    reason = err.reason
    idx = parse_raw_index(err.ref)
    if idx is not None:
        reason = reason.replace(err.ref, f"「{_store_label(store, idx)}」")
    return f"{_REJECT_PREFIX} — 시트 '{sheet_name}': {reason}"
```

결과 예:

> ⚠️ 처음 계획한 연산은 실행하지 않고 계획을 바꿨습니다 — 시트 '거래_등급연결': 연결 결과가 22행으로 상한 16행을 넘습니다 — 「기준_중복.xlsx / Sheet1」의 키 코드가 중복됩니다(최다 '1' 3건)

- 라벨이 없으면(`_store_label` 이 빈 값) `raw:N` 을 그대로 둔다.
- ⚠️ 는 렌더링이 붙인다(기존 규칙).

### 3.4 `_check_plan`·`_plan_sheets`

반환값이 5개가 되므로 작은 묶음을 쓴다. 함수 40줄 규칙을 지키기 위해서다.

```python
@dataclass(frozen=True)
class _PlanCheck:
    filename: str
    items: list[SheetPlanItem]
    violations: list[str]
    computed: dict[int, tuple]
    rejected: tuple[str, ...] = ()
```

`_plan_sheets` 반환: `(filename, items, retried, computed, rejected)`.

- 1차 통과: `rejected=()`.
- 재계획 통과: 1차 `_PlanCheck.rejected`.
- 파싱 실패·정적 위반: `_dry_run` 까지 가지 않으므로 `rejected=()` (FR-03).

### 3.5 `_prepare`

```python
notes = tuple(sheet_store.notes) + rejected + notes
```

순서: 제외 파일 → 거부 사유 → 시트별 실행 메모.

### 3.6 표 계산 경로

- `TableComputeResult.notes` 추가(기본 `()`).
- `compute` 가 `_prepare` 의 메모를 `_read_compute_result` 결과에 싣는다(`dataclasses.replace`).
- `_render_table_compute` 끝에 `_render_excel_summary` 와 같은 규칙으로 ⚠️ 줄을 붙인다. 두 곳이 같은 한 줄 변환을 쓰도록 `_warn_lines(notes)` 로 뽑는다.

이 변경으로 표 계산 답변에도 제외 파일·연결 짝 없음 메모가 나온다(이월 G-2).

**주의 (Do 에서 확인, 2026-12-30).** `[표 계산 결과]` 글자는 근거 판정 보정(`computed_values._blocks`)이 읽는다. 블록은 "머리말부터 빈 줄 또는 끝까지"이고 그 안의 숫자를 코드 계산 값으로 본다. 메모를 표 바로 뒤에 붙이면 메모 안 숫자(예: "22행", "상한 16행")가 계산 값으로 세어진다. 그래서 메모는 **빈 줄 하나 뒤**에 붙인다. 메모가 없으면 출력은 지금과 글자까지 같다. 엑셀 생성 경로는 메모가 `[결과 시트 값]` 머리말 앞에 있어 원래 블록 밖이다.

---

## 4. API / 5. UI

변경 없음.

---

## 6. Error Handling

| 상황 | 동작 |
|------|------|
| 1차 거부 → 재계획 통과 | 파일 생성 + 거부 메모 (신규) |
| 1차 거부 → 재계획도 위반 | `ExcelGenerateError("시트 계획이 유효하지 않습니다: …")` (기존) |
| 1차 계획 실수 → 재계획 통과 | 메모 없음 (기존) |
| 실행 단계(`_materialize`)에서 거부 | dry-run 을 통과한 계획만 오므로 발생하지 않는다. 방어 코드는 넣지 않는다 |

---

## 7. Security

해당 없음. 메모에는 파일 이름·시트 이름·키 값 하나가 들어간다. 지금도 시트별 실행 메모와 결과 시트 값으로 같은 정보가 답변에 나간다.

---

## 8. Test Plan

### 8.1 단위 (L1)

`tests/infrastructure/excel_generator/`

| # | 파일 | 케이스 | SC |
|---|------|--------|----|
| T1 | `test_ops_executor_join.py` | 상한 초과 시 `OpRejectedError`, `str(e)` 는 기존 문장, `reason`·`ref` 값 | — |
| T2 | `test_ops_executor.py` | pivot 열 상한 초과 시 `OpRejectedError` | — |
| T3 | `test_generator_multi_source.py` | 1차 중복 키 join → 재계획 원본 2시트: `result.notes` 에 접두·파일 라벨 있음, `raw:` 없음, "키를 더 지정" 없음 | SC-1 |
| T4 | 〃 | 1차 통과: 메모가 기존과 같다 | SC-2 |
| T5 | 〃 | 1차 JSON 파싱 실패 → 재계획 통과: 거부 메모 없음 | SC-2 |
| T6 | 〃 | 1차 없는 열 참조(계획 실수) → 재계획 통과: 거부 메모 없음 | SC-2 |
| T7 | 〃 | 1차 거부 → 재계획도 거부: `ExcelGenerateError` | — |
| T8 | `test_table_compute.py` | 표 계산 경로에서 거부 메모·제외 파일 메모가 `notes` 에 있다 | — |
| T9 | `tests/application/agent_builder/` (기존 렌더링 테스트 파일) | `_render_table_compute` 가 메모를 ⚠️ 줄로 출력, 메모 없으면 출력 불변 | — |
| T10 | 〃 | `_render_excel_summary` 에 거부 메모가 ⚠️ 한 번만 붙는다 | FR-04 |

### 8.2 실측 (L3)

인프로세스 실행(2026-12-30 에 쓴 방식, 코드 무수정으로 계획·재시도 사유 덤프).

| # | 시나리오 | 기대 | SC |
|---|----------|------|----|
| R1 | E3b | excel_export_worker ≤ 2회, 입력 토큰 ≤ 122,673, 답변에 상한 사유·"실행 반복 한도" 없음 | SC-3·4·5 |
| R2 | E1·E2·E4 | 결과 값이 2026-12-30 실측과 같다 | SC-6 |

R1 이 실패하면 두 번 더 돌려 3회 중 2회 통과를 기준으로 한다. 반복이 남으면 §3.3 접두 문구를 "같은 요청으로 다시 만들어도 결과는 같습니다"가 드러나게 고쳐 다시 잰다. 그래도 남으면 반복 차단을 별도 사이클로 올린다(Plan §5).

### 8.2.1 실측 기록 (2026-12-30, module-4)

| 실행 | 접두 문구 | 엑셀 워커 | 입력 토큰 | 답변 |
|------|-----------|:---------:|----------:|------|
| 수정 전 `f520dc64` | — | 12 | 490,692 | "실행 반복 한도", 사유 없음 |
| 1차 `a0ae38bb` | "…계획을 바꿨습니다" | 3 | 90,796 | 사유 있음 |
| 2차 `ac5cb861` | + "(같은 요청으로 다시 만들어도 결과는 같습니다)" | 1 | 38,332 | 사유 있음, 링크 1개 |
| 3차 `e9e4c9c8` | 〃 | 1 | 38,083 | 사유 있음, 링크 1개 |
| 4차 `90d09888` | 〃 | 3 | 93,653 | 사유 있음, 링크 3개 |

- 1차에서 상위 판단은 사유를 읽고도 "사용자가 그대로 연결하라고 했다"며 두 번 더 불렀다. §8.2 의 대비책대로 접두 문구에 "다시 만들어도 결과는 같다"를 넣었다(§3.3 의 `_REJECT_PREFIX` 가 이 문구로 바뀌었다).
- 문구 변경 뒤 3회 중 2회가 1회 호출로 끝났다. 기준(3회 중 2회 통과)은 충족이다. 나머지 1회는 3회 호출이었다 — 문구만으로 반복을 없애지는 못한다.
- 분석 G-1 로 괄호 문구를 "같은 연산은 다시 요청해도 실행되지 않습니다"로 바꿔 3회 더 쟀으나 4·3·5회(118,613 / 99,434 / 150,905 토큰)로 나빠져 되돌렸다(사용자 결정). 과한 표현은 재호출 차단이 들어간 뒤 고친다 — 분석 §6.1.
- R2: E1(union → pivot, 20행)·E2(S 250·A 750·B 900)·E4(250/450/300/400/500/999) 모두 2026-12-30 실측과 같고 재시도·거부 메모 없음.

### 8.3 회귀

`pytest tests/infrastructure/excel_generator tests/domain/excel_generator` 와 `workflow_compiler` 관련 테스트 전부.

---

## 9. Clean Architecture

| 계층 | 변경 | 의존 |
|------|------|------|
| domain | `TableComputeResult.notes` | 없음 |
| infrastructure | 예외·생성기 | domain |
| application | 렌더링 | domain 결과 타입 |

예외 클래스는 인프라(`ops_executor`)에 둔다. 생성기만 잡고 밖으로 나가지 않는다.

---

## 10. Convention

- 함수 40줄·if 2단계. `_plan_sheets` 는 지금 38줄이라 `_PlanCheck` 로 줄 수를 줄인다.
- 주석: `# excel-join-reject-surface §3.x`.
- ruff 88.

---

## 11. Implementation Guide

### 11.1 순서

1. T1·T2 → `OpRejectedError` + 두 raise 교체
2. T3~T7 → `_PlanCheck`, `_dry_run`, `_rejection_note`, `_plan_sheets`, `_prepare`
3. T8~T10 → `TableComputeResult.notes`, `compute`, `_warn_lines`, `_render_table_compute`
4. 회귀 + ruff
5. R1·R2 실측

### 11.2 예상 규모

수정 4파일, 테스트 4파일. 구현 약 70줄, 테스트 약 150줄.

### 11.3 Session Guide

| Module | 내용 | 파일 |
|--------|------|------|
| module-1 | 거부 예외 (T1·T2) | `ops_executor.py` |
| module-2 | 생성기 메모 (T3~T7) | `generator.py` |
| module-3 | 표 계산 경로·렌더링 (T8~T10) | `schemas.py`, `generator.py`, `workflow_compiler.py` |
| module-4 | 실측 R1·R2 | 코드 변경 없음 |

권장: `module-1,module-2,module-3` 한 세션 → `module-4` 한 세션.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-30 | 초안 — C안, 표 계산 경로 포함, 라벨 치환 | 배상규 |
