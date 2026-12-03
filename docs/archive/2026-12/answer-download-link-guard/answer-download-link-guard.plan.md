# answer-download-link-guard Planning Document

> **Summary**: 이번 턴 워커가 만든 파일(엑셀·문서·양식 합성·발표자료)의 다운로드 링크가 최종 답변에 없으면, 답변 끝에 링크 줄을 결정적으로 덧붙인다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **발견 경위**: analysis-source-carryover module-3 화면 확인(2026-12-02) — 분석 문서 §5 F-1

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 같은 대화에서 "방금 만든 엑셀을 이렇게 다시 만들어줘"라고 하면, 엑셀은 새로 만들어졌는데 최종 답변에 새 다운로드 링크가 빠졌다(세션 `5527b04e…`, 메시지 879). 사용자는 새 파일을 내려받을 수 없다. |
| **Solution** | 최종 답변을 확정하는 지점에서, 마지막 사용자 메시지 이후 워커 출력에 있는 `/api/v1/document-extractor/files/{id}` 링크 중 답변에 없는 것을 `다운로드: [파일명](링크)` 줄로 끝에 붙인다. 이미지 링크 보정(`append_generated_images`)과 같은 위치·방식이다. |
| **Function/UX Effect** | 엑셀·문서·발표자료를 만든 턴의 답변에는 항상 새 파일 링크가 남는다. 대화 기록을 다시 열어도 같다(저장 본문에 들어감). |
| **Core Value** | 생성 결과물 전달을 LLM 문장 선택에 맡기지 않는다. LLM 호출 추가 없음. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 최종 답변 LLM 이 새 파일 링크를 빼면 사용자가 결과물을 받을 방법이 없다. 같은 파일명으로 다시 만들 때 특히 잘 빠진다 |
| **WHO** | 보고·문서 생성 에이전트 사용자, P2 에이전트 소유자(결과물 전달 신뢰성) |
| **RISK** | ① 이전 턴 링크를 다시 붙여 엉뚱한 파일 안내 ② 이미 답변에 있는 링크 중복 ③ 이미지 보정과 이중 처리 ④ 승인 대기 안내문 등 다른 답변 경로에 잘못 붙음 |
| **SUCCESS** | 이번 턴 생성 파일 링크가 최종 답변·저장 본문에 항상 있음, 중복·이전 턴 링크 0, 화면 후속 요청에서 새 링크 확인 |
| **SCOPE** | idt 백엔드 `RunAgentUseCase` 의 답변 확정 지점(스트림·동기·재개·재귀 강등). 워커 노드·프론트·DB 변경 없음 |

---

## 1. Overview

### 1.1 Background (코드로 확인한 사실, master `f3237e9`)

- 파일 생성 워커는 결과를 AIMessage **본문 글자**로만 낸다: `다운로드: [{filename}](/api/v1/document-extractor/files/{file_id})` — 엑셀 `workflow_compiler.py:2779`, 문서 생성 2548, 양식 합성 2994, 발표자료 3449(+PDF 링크). 별도 state 채널은 없다.
- final_answer 노드는 워커 출력을 `[워커 작업 결과]` 블록으로 LLM 에 넘길 뿐, 링크 보존을 보장하지 않는다(`workflow_compiler.py:1920-2043`).
- 이미지만 사후 보정한다: `append_generated_images` — `_resolve_answer`(`run_agent_use_case.py:2155`, 스트림·동기·웹훅·백그라운드 공통), 승인 재개(1543).
- 재귀 한도 강등 경로(834)도 `_parse_result` 로 답을 만든다.
- `final_messages` 에는 이전 턴 대화·재주입 메시지도 들어 있어, 이전 턴 링크와 구분이 필요하다.

### 1.2 Related
- 선행: image-generation-tool(D-03 이미지 링크 보정), analysis-source-carryover(F-1 발견)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 이번 턴(마지막 사용자 메시지 이후) 워커 출력에서 파일 다운로드 링크(`[이름](/api/v1/document-extractor/files/{id})`)를 추출
- [ ] FR-02 최종 답변에 해당 `file_id` 경로가 없으면 `다운로드: [이름](링크)` 줄을 답변 끝에 덧붙임. 있으면 그대로
- [ ] FR-03 대상: 엑셀·문서 생성·양식 합성·발표자료(PPTX·PDF) — 즉 이 경로 형식의 링크 전부. 이미지 마크다운(`![…](…)`)은 기존 이미지 보정이 맡으므로 제외
- [ ] FR-04 적용 지점: `_resolve_answer`(승인 대기 안내문 반환 시는 적용 안 함), 승인 재개, 재귀 한도 강등
- [ ] FR-05 같은 file_id 가 여러 번 나오면 한 번만, 출현 순서 유지
- [ ] FR-06 저장 본문·ANSWER_COMPLETED payload 모두 보정된 답변 사용(기존 흐름 그대로)

### 2.2 Out of Scope
- final_answer 프롬프트 수정(LLM 지시 강화) — 결정적 보정으로 충분
- 워커 노드에 파일 state 채널 신설
- 프론트엔드 변경
- 일반 채팅 경로

---

## 3. Requirements

| ID | 요구 | Priority |
|----|------|:--------:|
| FR-01·02 | 이번 턴 파일 링크 추출·누락분 덧붙임 | High |
| FR-03 | 파일 링크 전 종류, 이미지 제외 | High |
| FR-04 | 답변 확정 3경로 적용, 승인 안내문 제외 | High |
| FR-05 | 중복 제거·순서 유지 | Medium |
| FR-06 | 저장·payload 일치 | Medium |

### 3.1 Non-Functional
- LLM 호출 0회 추가, 순수 함수(정규식) 처리
- 함수 40줄, ruff 신규 위반 0

---

## 4. Success Criteria

- [ ] SC-1 단위: 이번 턴 워커 출력 링크가 답변에 없으면 끝에 덧붙음, 있으면 변화 없음
- [ ] SC-2 단위: 마지막 사용자 메시지 이전(이전 턴·재주입) 링크는 붙지 않음
- [ ] SC-3 단위: 이미지 마크다운 제외, 같은 file_id 중복 없음, 여러 파일 순서 유지
- [ ] SC-4 단위: `_resolve_answer`·재개·재귀 강등 3경로 적용, 승인 대기 안내문에는 미적용
- [ ] SC-5 화면: 위키 시연 에이전트, 새 대화 첫 엑셀 요청 → 같은 대화 후속 재생성 요청 → 후속 답변에 새 file_id 링크 존재(저장 본문도)
- [ ] SC-6 idt 전체 회귀 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | 대응 |
|------|------|
| 이전 턴 링크 재부착 | 마지막 사용자 메시지 이후 메시지만 스캔(SC-2) |
| 답변 속 링크 중복 | file_id 경로 포함 여부로 판정(FR-02) |
| 이미지 이중 처리 | `![` 로 시작하는 마크다운 제외(FR-03) |
| 승인 대기 안내문 오염 | 승인 대기 분기 이전 답변에만 적용(FR-04) |
| 최종 답변이 링크 경로를 다르게 적음(상대/절대 URL) | file_id 문자열 포함 여부로 판정해 형식 차이를 흡수 |

## 6. Impact Analysis

| 파일 | 변경 |
|------|------|
| `application/image_generation/answer_links.py` 또는 신규 공용 모듈 | 파일 링크 추출·덧붙임 순수 함수 |
| `application/agent_builder/run_agent_use_case.py` | 3경로에서 호출 |
| tests | 순수 함수 단위 + 유스케이스 경로 |

## 7. Architecture Considerations
- 순수 함수(정규식) + 유스케이스 배선. 상세안은 Design 에서 비교.

## 8. Convention Prerequisites
- TDD(테스트 먼저), domain/application 레이어 규칙, 함수 40줄.

## 9. Next Steps
- `/pdca design answer-download-link-guard`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 이번 턴 모든 파일 링크, 마지막 사용자 메시지 이후 판정, 단위+화면 | 배상규 |
