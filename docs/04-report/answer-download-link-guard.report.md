# answer-download-link-guard Completion Report

> **Summary**: 이번 턴 워커가 만든 파일(엑셀·문서·양식 합성·발표)의 다운로드 링크가 최종 답변에서 빠지면, 답변 끝에 링크 줄을 결정적으로 덧붙이도록 했다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Completed
> **PR**: #208 (module-1·2, `d76127d`), #211 (Act-1, `f24dd3a`)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | answer-download-link-guard |
| 발견 경위 | analysis-source-carryover 화면 확인(2026-12-02) — 후속 턴 답변(메시지 879)에 새 엑셀 링크 없음 |
| 기간 | 2026-12-03 (하루) |
| 변경 규모 | 신규 소스 1(`answer_file_links.py`), 수정 1(`run_agent_use_case.py`), 테스트 2파일 20건. API·DB·프론트 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 97.8% → Act-1 **98.25%** |
| Success Criteria | **5/6 충족, 1 부분**(SC-5) |
| 반복 | Act 1회 (Minor 1건) |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | 같은 대화에서 "방금 만든 엑셀을 다시 만들어줘"라고 하면 엑셀은 새로 만들어졌지만 최종 답변에 새 링크가 빠졌다(메시지 879). 결정적 보정은 이미지에만 있었다. |
| **Solution** | 답변 확정 3경로(스트림·동기 공통, 승인 재개, 재귀 강등)에서 마지막 사용자 메시지 이후 워커 출력의 파일 링크를 뽑아, 답변에 없는 것만 `다운로드: [이름](링크)` 줄로 끝에 붙인다. LLM 호출 추가 없음. |
| **Function/UX Effect** | 링크가 빠졌던 실사례 879 를 실데이터로 재생하면 새 링크 `606201f2…` 가 답변 끝에 붙고, 첫 턴 링크는 붙지 않는다. 화면 실런(메시지 883)은 LLM 이 링크를 직접 써서 보정 없이도 새 링크가 있었다. |
| **Core Value** | 결과물 전달을 LLM 의 문장 선택에 맡기지 않는다. 엑셀·문서·발표자료를 만든 턴에는 새 파일 링크가 저장 본문까지 남는다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 누락 링크 덧붙임 / 있으면 그대로 | ✅ | `append_missing_file_links`, T-2·T-5 |
| SC-2 | 이전 턴·재주입 링크 미부착 | ✅ | `turn_file_links`, T-3, 실데이터 재생에서 첫 턴 링크 미부착 |
| SC-3 | 이미지 제외·중복 없음·순서 유지 | ✅ | T-1·T-7 |
| SC-4 | 3경로 적용·승인 안내문 미적용 | ✅ | T-5·T-6·T-8·T-9 |
| SC-5 | 화면: 후속 답변·저장 본문에 새 링크 | ⚠️ 부분 | 화면 실런에서 새 링크는 있었으나 LLM 이 직접 작성(보정 no-op). 보정 발동은 실사례 879 재생으로 확인 |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,567 통과 / 55 실패(직전과 동일 목록), `test_local_disk_store` 8 통과 |

**Success Rate: 5/6 충족 + 1 부분.** LLM 의 링크 생략이 간헐적이라 실런에서 보정 발동을 강제로 재현하지 못했다.

## 1.5 Decision Record Summary

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 이번 턴 모든 파일 링크(이미지는 기존 보정에 맡김) | Plan | ✅ | 엑셀·문서·양식 합성·발표(PPTX·PDF) 모두 대상, 이미지 다운로드 줄 중복 없음 |
| 이번 턴 = 마지막 사용자 메시지 이후 | Plan | ✅ | 실데이터 재생에서 첫 턴 링크 제외 확인 |
| C안(순수 함수 모듈 + 유스케이스 헬퍼) | Design §2 | ✅ | 신규 1·수정 1 |
| 결정적 보정(프롬프트 지시 강화 안 함) | Plan §2.2 | ✅ | LLM 호출 0회 추가 |
| 판정 함수 하나를 덧붙임·로그가 공유 | Act-1 | ✅ | 로그 개수가 실제 덧붙인 줄 수와 같아짐 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | `docs/01-plan/features/answer-download-link-guard.plan.md` |
| Design | `docs/02-design/features/answer-download-link-guard.design.md` |
| Check | `docs/03-analysis/answer-download-link-guard.analysis.md` |
| Report | 이 문서 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01·02 | 이번 턴 파일 링크 추출·누락분 덧붙임 | ✅ |
| FR-03 | 파일 링크 전 종류, 이미지 마크다운 제외 | ✅ |
| FR-04 | 답변 확정 3경로, 승인 안내문 제외 | ✅ |
| FR-05 | 중복 제거·순서 유지 | ✅ |
| FR-06 | 저장 본문·ANSWER_COMPLETED 일치 | ✅ (기존 흐름 그대로) |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|------|------|
| LLM 호출 추가 | 0 |
| 실패 처리 | 예외 시 원 답변 그대로 + warning 로그 |
| 로그 | 덧붙인 개수와 파일 id 만 |
| 함수 40줄·ruff 신규 위반 | 준수 / 0 |

### 3.3 Deliverables

| 구분 | 위치 |
|------|------|
| 순수 함수 | `src/application/agent_builder/answer_file_links.py` (`FileLink`·`extract_file_links`·`turn_file_links`·`missing_file_links`·`append_missing_file_links`) |
| 배선 | `run_agent_use_case._append_turn_file_links` (3경로 호출) |
| tests | `tests/application/agent_builder/test_answer_file_links.py`, `test_run_agent_file_links.py` |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 내용 | 다음 |
|------|------|------|
| SC-5 실런 발동 | 실제 실행 중에 보정이 링크를 붙인 사례 미관측 | 운영 로그 `turn file links appended` 로 발생 빈도 확인 |
| 서브에이전트 링크 | 위임 에이전트 안에서 만든 파일은, 그 에이전트 최종 답변에 링크가 남아 있을 때만 상위로 전달됨 | 위임 경로에서 링크 누락이 관측되면 별도 검토 |

### 4.2 Cancelled/On Hold Items

- final_answer 프롬프트 지시 강화, 워커 파일 state 채널(B안) — 결정적 보정으로 충분해 보류.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|----|:-----:|:-----:|
| Structural | 100% | 100% |
| Functional | 98% | 100% |
| Contract | 100% | 100% |
| Runtime | 95% | 95% |
| **Overall** | **97.8%** | **98.25%** |

### 5.2 Resolved Issues

| ID | 내용 | 해결 |
|----|------|------|
| G-1 | 로그 개수를 덧붙임과 다른 기준(id 맨글자 포함)으로 셈 | `missing_file_links` 를 덧붙임·로그가 공유 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 이미지 보정과 같은 자리·같은 방식으로 붙여, 새 개념 없이 경로 3곳에 일관되게 적용했다.
- 간헐적인 LLM 생략을 실런으로 재현하기 어려울 때, DB 에 남은 실패 실사례를 그대로 재생해 같은 코드 경로를 확인했다.
- 테스트를 먼저 쓰고(module-1·2, Act-1 모두) 실패를 확인한 뒤 구현했다.

### 6.2 What Needs Improvement (Problem)

- 처음 구현에서 로그 개수를 덧붙임과 다른 기준으로 세어 Check 에서 G-1 로 잡혔다. 판정이 두 곳에 있으면 처음부터 함수 하나로 묶는다.

### 6.3 What to Try Next (Try)

- 간헐적 LLM 동작을 고치는 기능은 성공 기준에 "실패 실사례 재생"을 처음부터 넣는다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 화면 확인 시나리오에 "최종 답변에 새 산출물 링크" 항목을 기본으로 둔다(analysis-source-carryover 보고서 제안과 같음).

### 7.2 Tools/Environment

- 실사례 재생 스크립트(scratchpad `replay_879.py`) 패턴: `conversation_message` + `ai_run_step` 으로 `final_messages` 를 재구성해 `_resolve_answer` 에 넣는다.

## 8. Next Steps

### 8.1 Immediate

- [ ] `/pdca archive answer-download-link-guard`
- [ ] worktree `wt/answer-download-link-guard`·브랜치 정리(머지 확인 후)

### 8.2 Next PDCA Cycle

| 후보 | 근거 |
|------|------|
| 후속 턴 입력 토큰 축소 | analysis-source-carryover 이월 — 구조 원천이 복원되면 같은 origin 텍스트 재주입 축소 |

## 9. Changelog

### v1.0.0 (2026-12-03)

- **Added**: `answer_file_links` 순수 함수 모듈, `_append_turn_file_links` 헬퍼
- **Changed**: `_resolve_answer`·`_resume_graph`·재귀 강등 경로가 이번 턴 파일 링크를 보정
- **Fixed**: 후속 턴 최종 답변에서 새 파일 다운로드 링크가 빠지던 문제

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-03 | 완료 보고서 — 98.25%, SC 5/6 + 부분 1 | 배상규 |
