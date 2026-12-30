# grounding-computed-values Planning Document

> **Summary**: 근거 판정기가 코드가 계산한 값(표 계산 결과)을 "근거 없음"으로 오판해 정답을 지우는 문제를 고친다. 판정 결과에서, 숫자가 모두 코드 계산 블록에 있는 주장은 결정적으로 뺀다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 새 대화 첫 턴 값 질문에서 표 계산 워커가 7,367 을 맞게 계산했고 첫 답변도 맞았는데, 근거 판정기가 "확인되지 않음(high)"으로 오판해 재작성시켰다. 재작성된 "미확인" 답은 다시 high 라 문장 제거까지 가서, 정답이 사라지고 어색한 답이 나갔다. |
| **Solution** | 판정 결과를 쓰기 전에, 주장 안의 숫자가 모두 코드가 계산한 블록(`[표 계산 결과]`·`[결과 시트 값]`)에 있으면 그 주장을 뺀다. 기존 "근거에 글자 그대로 있으면 제외" 보정과 같은 자리·같은 방향(줄이기만)이다. |
| **Function/UX Effect** | 값 질문은 첫 답변(코드 계산 값) 그대로 나가고 재작성·문장 제거가 일어나지 않는다. 근거에 없는 숫자를 지어낸 주장은 지금처럼 걸린다. LLM 호출 추가 없음. |
| **Core Value** | 코드로 계산한 숫자가 LLM 판정기 오판에 지워지지 않는다. 할루시네이션 방지 장치와 표 계산이 서로 충돌하지 않는다. |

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

### 1.1 Background (재현으로 확인한 사실, master `35c60c4`)

- run `297145c4`(새 대화 첫 턴 "강남 지점 예금 실적의 상반기 합계는 얼마야?"): 호출 순서 final_answer → hallucination_check → final_answer → hallucination_check.
- 인프로세스 재현(코드 무수정, 판정 입력·결과 덤프):
  - 1차 답 "실적 합계는 **7,367백만원** … 목표 합계 6,840" — 판정기 근거(1,919자, 상한 24,000 안)에 `[table_compute_worker] [표 계산 결과] … 합계 | | | 6,840 | 7,367` 이 있는데도 **high: "7,367 과 6,840 은 sources 에서 확인되지 않습니다"**.
  - 2차 답 "합계는 확인되지 않습니다" — 판정기가 이번엔 **high: "합계는 7,367 로 확인됩니다"**. `answer_grounding_max_retries=1` 이라 문장 제거 → 표와 "확인할 점"만 남은 답.
  - 판정기를 끈 요인 후보: 같은 근거 안의 위키 워커 문구("상반기 합계는 확인되지 않습니다. 계산도 하지 않았습니다")와 에이전트 지침("합계·차이·비율 계산을 직접 하지 않는다").
- 기존 보정 `GroundingVerdict.excluding_found_in(sources)`(domain/hallucination/grounding.py)는 주장 문장 전체가 글자 그대로 있어야 빼므로 이 경우를 못 잡는다.
- 코드 계산 블록 표시: 표 계산 워커 `[표 계산 결과]`(table-compute-worker), 엑셀 워커 `[결과 시트 값]`(followup-reinjection-trim Act-1). 둘 다 컴파일러가 만드는 고정 머리말.

### 1.2 Related
- draft-grounding-check(판정 루프), table-compute-worker, followup-reinjection-trim

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 판정 결과에서, 주장 구간의 숫자가 모두 코드 계산 블록의 숫자 집합에 있으면 그 주장을 뺀다(줄이기만, 늘리지 않음)
- [ ] FR-02 숫자 비교는 쉼표·공백 정규화(7,367 = 7367), 단위 글자는 무시
- [ ] FR-03 숫자가 없는 주장, 숫자 중 하나라도 계산 블록에 없는 주장은 그대로 둔다
- [ ] FR-04 계산 블록이 근거에 없으면 아무것도 바꾸지 않는다(기존 동작)
- [ ] FR-05 계산 블록 머리말은 생산하는 쪽과 같은 상수를 쓴다(문자열 이중 정의 금지)
- [ ] FR-06 로그에 계산 블록 근거로 뺀 주장 수(원문 없이)

### 2.2 Out of Scope
- 판정기 프롬프트·모델 변경
- 위키 워커 문구, 에이전트 지침 변경(사용자 데이터)
- 재작성 상한·문장 제거 정책 변경

---

## 3. Requirements

| ID | 요구 | Priority |
|----|------|:--------:|
| FR-01·03 | 계산 블록 숫자 기준 제외, 나머지 유지 | High |
| FR-02 | 숫자 정규화 | High |
| FR-04 | 계산 블록 없으면 무변경 | High |
| FR-05·06 | 상수 공유·로그 | Medium |

### 3.1 Non-Functional
- domain 순수(정규식·문자열만), LLM 호출 0회 추가, 함수 40줄, ruff 신규 위반 0

---

## 4. Success Criteria

- [ ] SC-1 단위: 재현 판정 결과(7,367·6,840 주장)가 계산 블록 있는 근거에서 빠진다
- [ ] SC-2 단위: 계산 블록에 없는 숫자(예: 7,400)가 섞인 주장은 high 로 남는다
- [ ] SC-3 단위: 숫자 없는 주장·계산 블록 없는 근거는 결과가 바뀌지 않는다
- [ ] SC-4 재현 스크립트: 같은 질문 인프로세스 실행 → 최종 답에 7,367, 판정 재작성 0회
- [ ] SC-5 화면: 새 대화 첫 턴 같은 질문 → 답에 7,367
- [ ] SC-6 idt 관련 테스트·전체 회귀 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | 대응 |
|------|------|
| 지어낸 숫자가 우연히 계산 블록 숫자와 같음 | 주장 안 **모든** 숫자가 계산 블록에 있어야 함. 짧은 수(연·월·한 자리)는 판단에서 빼되 최소 1개 이상의 의미 있는 수가 있어야 제외 (Design 에서 기준 확정) |
| 숫자 없는 주장 제외 | FR-03: 숫자가 없으면 제외하지 않음 |
| 머리말 바뀌어 보정 꺼짐 | FR-05 상수 공유 + 계약 테스트 |
| 판정 정책이 application 블록 형식을 앎 | 머리말 상수를 domain 으로 두고 생산 쪽이 그것을 쓴다(Design) |

## 6. Impact Analysis

| 영역 | 변경 |
|------|------|
| `domain/hallucination/grounding.py` 또는 새 정책 모듈 | 계산 블록 숫자 기준 제외 |
| `application/hallucination/grounded_generation.py` | `_judge_safely` 에서 보정 적용·로그 |
| 계산 블록 머리말 생산 지점(`workflow_compiler.py`) | 상수 참조로 교체 |

## 7. Architecture Considerations
- 기존 `excluding_found_in` 옆에 같은 형태의 보정을 둘지, 별도 정책으로 둘지 Design 에서 결정.

## 8. Convention Prerequisites
- TDD, 함수 40줄, domain 순수, 로그에 주장 원문 금지(기존 규약).

## 9. Next Steps
- `/pdca design grounding-computed-values`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 재현으로 판정기 오판 확인, 결정적 제외 방향 | 배상규 |
