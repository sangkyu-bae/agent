# grounding-computed-values Design Document

> **Summary**: 근거 판정 결과에서, 의미 있는 숫자가 모두 코드 계산 블록에 있는 주장을 결정적으로 뺀다. domain 모듈 1개 + 판정 결과 VO 메서드 1개 + 판정 루프 1줄, 계산 블록 머리말은 생산·소비가 같은 상수를 쓴다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft
> **Planning Doc**: [grounding-computed-values.plan.md](../../01-plan/features/grounding-computed-values.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 판정기 오판으로 코드 계산 정답이 지워짐 |
| **WHO** | 보고·분석 에이전트 사용자(값 질문), P2 에이전트 소유자 |
| **RISK** | ① 지어낸 숫자가 우연히 계산 블록 숫자와 같아 통과 ② 숫자 없는 주장까지 빠짐 ③ 계산 블록 식별 문자열이 바뀌면 보정이 조용히 꺼짐 |
| **SUCCESS** | 재현 질문 최종 답 7,367·재작성 0, 계산 블록에 없는 숫자 주장은 여전히 high, 화면 새 대화 첫 턴 정답 |
| **SCOPE** | idt `domain/hallucination` 보정 정책 + 판정 루프 한 곳. 판정기 프롬프트·워커·프론트 변경 없음 |

---

## 1. Overview

### 1.1 Design Goals
- 기존 "글자 그대로 있으면 제외"(`excluding_found_in`)와 같은 성격: **판정 결과를 줄이기만** 한다.
- LLM 호출 0회 추가, domain 순수.
- 계산 블록 머리말 문자열은 한 곳에서 정의.

### 1.2 Design Principles
- 보수적: 의미 있는 숫자가 하나도 없거나, 하나라도 계산 블록 밖이면 손대지 않는다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 안 | 내용 | 선택 |
|----|------|:----:|
| A | `excluding_found_in` 안에 숫자 비교 추가, 머리말 별도 정의 | |
| B | 보정 정책 포트·목록·설정 | |
| **C** | **domain 모듈 `computed_values.py` + `GroundingVerdict.excluding_computed` + 머리말 상수 공유** | ✅ |

### 2.1 흐름

```
GroundedGenerator._judge_safely
  verdict = judge(...)
  filtered = verdict.excluding_found_in(sources)        # 기존
  filtered = filtered.excluding_computed(sources)       # 신규
  log "grounding judged" (+ computed_dropped)
```

`_judge_safely` 는 final_answer·초안·직답·인용 검증이 모두 지나는 한 곳이라 모든 경로에 같이 적용된다.

---

## 3. Data Model / 규칙 (domain)

### 3.1 `src/domain/hallucination/computed_values.py` (신규)

```python
# 코드가 계산한 값을 싣는 워커 출력 머리말 — 생산(컴파일러)·소비(판정 보정)가 공유한다.
TABLE_COMPUTE_MARKER = "[표 계산 결과]"
RESULT_SHEET_MARKER = "[결과 시트 값]"
COMPUTED_MARKERS = (TABLE_COMPUTE_MARKER, RESULT_SHEET_MARKER)

def computed_numbers(sources: str) -> frozenset[str]:
    """근거에서 계산 블록(머리말 다음 줄부터 빈 줄 또는 끝까지)의 정규화 숫자 집합."""

def significant_numbers(text: str) -> tuple[str, ...]:
    """판단에 쓰는 숫자 — 숫자 자릿수 3 이상, 또는 바로 뒤에 % 가 붙은 수. 정규화된 값."""

def source_numbers(sources: str) -> frozenset[str]:
    """근거 전체의 정규화 숫자 집합 — 질문·위키·날짜 등 (Act-1)."""

def backed_by_computed(span: str, computed: frozenset[str], known: frozenset[str] | None = None) -> bool:
    """계산 블록 숫자가 1개 이상 있고, 나머지 의미 있는 숫자도 모두 computed ∪ known 에 있으면 True (Act-1)."""
```

> **Act-1 (Check G-1)**: v0.1 은 "모든 의미 있는 숫자가 계산 블록에" 였다. 화면 run `016578a8` 에서 계산 블록이 1행(7,367)뿐이고 주장이 질문의 기간 "2026-01~06" 을 되풀이해, 연도 2026 때문에 보정이 꺼졌다. 기준을 "계산 블록 숫자 1개 이상 + 나머지는 근거 어딘가에 글자로 있음" 으로 넓혔다. 근거 어디에도 없는 숫자가 하나라도 있으면 여전히 유지한다.

- 숫자 토큰: `(?<![\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])|(?<![\d.,])\d+(?:\.\d+)?(?![\d,])` — 쉼표 그룹 우선.
- 정규화: 쉼표 제거, 소수부 끝 0 제거(`12.50`→`12.5`, `7.0`→`7`).
- 자릿수: 정수부+소수부 숫자 개수(쉼표·점 제외). `2026-01` 은 `2026`·`01` 두 토큰 → `2026` 만 의미 있음.
- `%` 판정: 토큰 바로 뒤(공백 1개 허용) `%`.
- 계산 블록 범위: 머리말이 나온 위치부터 다음 `\n\n`(빈 줄) 또는 문자열 끝까지. 머리말이 여러 번 나오면 모두 합친다. 근거 조립(`_answer_grounding_sources`)은 워커 산출을 `\n\n` 으로 잇고 계산 블록은 내부에 빈 줄이 없다(§3.3 렌더 확인).

### 3.2 `GroundingVerdict.excluding_computed(sources)` (grounding.py)

```python
def excluding_computed(self, sources: str) -> "GroundingVerdict":
    """의미 있는 숫자가 모두 코드 계산 블록에 있는 주장을 뺀다 — 판정기 오판 보정.
    계산 블록이 없으면 self 그대로. 인용 검증 결과는 보존."""
```

- severity 무관(high·low 모두) 제외 — 근거가 있으면 low 도 근거 없음이 아니다.

### 3.3 생산 쪽 상수 사용 (workflow_compiler.py)

- `_render_table_compute`: `lines = [TABLE_COMPUTE_MARKER]`
- `_render_small_sheets`: `lines = [RESULT_SHEET_MARKER]`
- `[결과 시트 값]` 줄들이 엑셀 워커 출력에 붙을 때 앞뒤 빈 줄 여부 확인 — 블록 안에 빈 줄이 없어야 한다(렌더는 `\n` 결합).

## 4. API Specification

변경 없음.

## 5. UI/UX Design

없음. 답변 변화: 값 질문 첫 답(계산 값)이 재작성·문장 제거 없이 그대로 나감.

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 근거에 계산 블록 없음 | `excluding_computed` 가 self 반환 |
| 숫자 정규화 실패(이상 토큰) | 그 토큰은 의미 있는 숫자로 세되 집합에 없으므로 주장 유지(보수적) |

로그: 기존 `grounding judged` 에 `computed_dropped`(빠진 수) 필드 추가. 주장 원문은 싣지 않는다.

## 7. Security Considerations

- 위험: 지어낸 숫자가 근거 속 숫자와 우연히 같은 경우 통과 → 계산 블록 숫자가 1개 이상이어야 하고, 근거 어디에도 없는 수가 하나라도 섞이면 유지(Act-1). 근거에 글자로 있는 수를 근거 있음으로 보는 것은 기존 `excluding_found_in` 과 같은 판단이다.
- 두 자리 이하 정수는 판단에서 뺀다(월·일·개수). 이 때문에 "7,367 이고 12개 지점 중 1위" 같은 문장의 12 는 검사되지 않는다 — 허용 범위로 기록.

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위 | `computed_values`·`excluding_computed` | pytest |
| 단위 | `GroundedGenerator` 루프(가짜 판정기) — 계산 값 주장이면 재작성 0 | pytest |
| 계약 | 컴파일러 렌더 머리말 == domain 상수 | pytest |
| 재현 | scratchpad `repro_tc_answer.py` | 인프로세스 |
| 화면 | 새 대화 첫 턴 | Chrome |

### 8.2 Test Cases

| ID | 시나리오 | 기대 | SC |
|----|---------|------|----|
| T-1 | 재현 근거(표 계산 블록 포함) + 주장 "실적 합계는 **7,367백만원** … 목표 합계는 6,840백만원" | 제외 | SC-1 |
| T-2 | 같은 근거 + 주장 "합계는 7,400백만원" | 유지(high) | SC-2 |
| T-3 | 주장 "7,367 이고 전년 대비 15% 증가"(15% 는 블록에 없음) | 유지 | SC-2 |
| T-4 | 숫자 없는 주장("합계는 확인되지 않습니다") | 유지 | SC-3 |
| T-5 | 계산 블록 없는 근거 + 7,367 주장 | 유지(self 동일) | SC-3 |
| T-6 | 숫자 정규화: `7367`·`7,367`·`12.50`/`12.5` | 같은 값 | FR-02 |
| T-7 | `[결과 시트 값]` 블록, 블록 뒤 빈 줄 다음의 숫자는 집합에 없음 | 경계 | FR-01 |
| T-8 | `GroundedGenerator.run`: 가짜 판정기가 계산 값 주장을 high 로 돌려도 재작성 0·원문 유지 | | SC-4 |
| T-9 | 계약: `_render_table_compute`·`_render_small_sheets` 첫 줄이 domain 상수 | | FR-05 |
| T-10 | 인용 검증 결과 보존(`citation_checks` 그대로) | | — |
| T-11 | (Act-1) 1행 계산 블록 + 주장에 근거의 연도 2026 | 제외 | SC-5 |
| T-12 | (Act-1) 근거 어디에도 없는 6,900 섞임 | 유지 | SC-2 |
| T-13 | (Act-1) 계산 블록 숫자 없이 위키 숫자만 | 유지 | SC-3 |
| T-14 | (Act-1) `known` 인자 유무 | | — |

---

## 9. Clean Architecture

| 레이어 | 변경 |
|--------|------|
| domain | `hallucination/computed_values.py`(신규), `grounding.py` 메서드 1 |
| application | `hallucination/grounded_generation.py` 1줄 + 로그 필드, `agent_builder/workflow_compiler.py` 상수 참조 |

domain → 외부 의존 없음(re 만).

## 10. Coding Convention Reference

- 함수 40줄, if 중첩 2단계, ruff 신규 위반 0(변경 파일 목록으로만), 로그 원문 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/hallucination/computed_values.py        (신규)
idt/src/domain/hallucination/grounding.py              (excluding_computed)
idt/src/application/hallucination/grounded_generation.py
idt/src/application/agent_builder/workflow_compiler.py (상수 참조)
idt/tests/domain/hallucination/test_computed_values.py (신규)
idt/tests/application/hallucination/test_grounded_generation*.py (T-8 추가)
idt/tests/application/agent_builder/test_computed_marker_contract.py (T-9)
```

### 11.2 Implementation Order

1. [ ] T-1~T-7·T-10 작성 → 실패 확인 → `computed_values.py`·`excluding_computed`
2. [ ] T-8 작성 → 실패 → `_judge_safely` 적용·로그
3. [ ] T-9 작성 → 실패 → 컴파일러 상수 참조
4. [ ] 관련 회귀(hallucination·agent_builder) + ruff 변경 파일

### 11.3 Session Guide

| Module | Scope key | 내용 |
|--------|-----------|------|
| 보정 정책 + 루프 적용 + 상수 공유 | `module-1` | 11.2 의 1~4 |
| 실측 | `module-2` | 재현 스크립트(SC-4) + 전체 회귀(SC-6) + 화면 새 대화 첫 턴(SC-5) — 머지·백엔드 재시작 후 |

권장: `/pdca do grounding-computed-values --scope module-1` → 머지·재시작 → module-2.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — C안, 의미 있는 숫자 기준(3자리 이상·%), T-1~T-10 | 배상규 |
| 0.2 | 2026-12-05 | Act-1 — 계산 블록 숫자 1개 이상 + 나머지는 근거 전체, T-11~T-14 | 배상규 |
