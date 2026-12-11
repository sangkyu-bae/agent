# run-stream-subagent-noise 완료 보고서

> **Status**: Complete
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규 (with Claude)
> **Completion Date**: 2026-12-10
> **PDCA Cycle**: Plan → Design(C안) → Do → Check → Act-1 → 화면 확인 → Report

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| Feature | run-stream-subagent-noise |
| 시작 | 2026-12-10 (Plan) |
| 종료 | 2026-12-10 (화면 확인 SC-5·6 통과) |
| 작업 공간 | worktree `wt/run-stream-subagent-noise`, branch `fix/run-stream-subagent-noise`, base `075d3e46` (미커밋) |
| 변경 | 백엔드 신규 1·수정 1, 프론트 수정 1, 테스트 신규 1·수정 3 (마이그레이션 0, API 스키마 변경 0) |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 98% (Check 정적 98.8% → Act-1)  │
├─────────────────────────────────────────────┤
│  ✅ Success Criteria:  7 / 7                 │
│  ✅ FR:                5 / 5                 │
│  ⏳ 이월:               3건 (범위 밖)         │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| 관점 | 내용 |
|------|------|
| **Problem** | 하위 에이전트가 있는 에이전트를 실행하면, 하위 워커가 만든 원시 JSON(공시 목록 `rcept_no`·`corp_code` 등)이 채팅 본문에 흘러나왔다가 완료 시 사라졌다(D-1). 스튜디오 테스트 탭은 답변을 일반 텍스트로 보여 다운로드 링크가 `[…](/api/…)` 마크다운 원문으로 보였다(D-2). |
| **Solution** | 스트림 매핑에서 최상위 답변 노드(`final_answer`·`direct_answer`) 토큰만 `agent_token` 으로 내보낸다. 하위 그래프 여부는 `metadata.langgraph_checkpoint_ns` 에 `\|` 가 있는지로 판정한다(`chat_stream_scope.py`). 테스트 탭 답변은 채팅과 같은 `MarkdownRenderer` 로 그리고, 미리보기 모달을 테스트 탭에도 마운트했다. |
| **Function/UX Effect** | 실런 집계에서 하위 워커 청크 5,638개(13,451자, `"rcept_no"` 57회)가 차단됐다. 채팅 약 5분·테스트 탭 약 6분 실행 동안 화면 JSON 노출 0회. 테스트 탭에서 제목·목록·표가 렌더되고 docx 링크와 "미리보기"가 동작한다. |
| **Core Value** | 실행 중 화면에는 사용자에게 보여 줄 답변만 나온다. 에이전트 소유자(P2)가 스튜디오에서 실제 사용자와 같은 화면으로 결과물(파일 링크 포함)을 확인할 수 있다. |

---

## 1.4 Success Criteria Final Status

| # | 기준 | 상태 | 근거 |
|---|------|:----:|------|
| SC-1 | 단위: 답변 노드 외 스트림은 이벤트 0, 답변 노드 토큰은 그대로 | ✅ | `test_chat_stream_scope.py` T-1~7(실제 중첩 LangGraph 포함)·G-5, `test_run_agent_use_case_stream.py` T-8 |
| SC-2 | 단위: PII 원복 켜짐에서 걸러진 호출 꼬리 flush 없음 | ✅ | `test_pii_masking_run_agent.py::test_worker_stream_is_not_buffered_or_flushed` (T-9) |
| SC-3 | 실런: `agent_token` 이 답변 노드뿐(또는 0건), JSON 0회 | ✅ | run d197b9d0 토큰 0·JSON 0, 2차 집계(scratchpad `rsn_run2.py`)로 하위 청크 5,638개 차단 확인 |
| SC-4 | 실런: 답변·다운로드 링크가 `ANSWER_COMPLETED` 로 도착 | ✅ | d197b9d0 이벤트 로그 + 화면(채팅·테스트 탭)에서 답변과 docx 링크 확인 |
| SC-5 | 화면: 채팅 실행 중 JSON 0회 | ✅ | MutationObserver 약 5분 감시, 감지 0회 |
| SC-6 | 화면: 테스트 탭 링크 렌더·내려받기 | ✅ | 에이전트 cb91fc48 실행, 링크 렌더·미리보기 모달에서 docx 본문 표시(인증 조회 성공). 디스크 저장 클릭은 F-1 단위 테스트(`downloadGeneratedFile` 호출)로 갈음 |
| SC-7 | 답변 노드를 거치지 않는 경로와 완료 시 표시 기록 | ✅ | Analysis §5 (9개 경로, 코드 근거) |

**Success Rate**: 7/7 (100%)

## 1.5 Decision Record Summary

| 출처 | 결정 | 따름 | 결과 |
|------|------|:----:|------|
| [Plan] | 실행 중 본문에는 최종 답변 토큰만 | ✅ (조정) | Design §1.3 에서 `direct_answer` 도 사용자용 답변 노드로 추가. Plan FR-01 의 "final_answer 만"을 대체함(G-6) |
| [Plan] | 답변 노드를 거치지 않는 실행은 완료 시 한 번에 표시 허용 | ✅ | 근거 루프가 켜진 환경에서는 대부분의 실행이 실행 중 본문 0토큰(G-7). 화면에서 수 분간 커서만 보임 → 후속 후보 |
| [Plan] | D-2(테스트 탭 마크다운) 포함 | ✅ | `TestChatView` MarkdownRenderer + 미리보기 모달 마운트 |
| [Plan] | 검증 = 단위 테스트 + 실런 재현 | ✅ | 단위 T-1~10·F-1~6, 실런 2회, 화면 2곳 |
| [Design] | C안: 순수 판정 모듈 `chat_stream_scope.py` + `_map_chat_stream` 한 줄 배선 | ✅ | 판정 로직이 유스케이스 밖에 있어 단독 테스트 가능. 계약 테스트 T-10 이 답변 노드 이름 변경을 잡음 |
| [Design] | 중첩 판정은 `langgraph_checkpoint_ns` 의 `\|` (T-5 실측) | ✅ | `checkpoint_ns` 는 부모 값만 담아 구분 불가 — 실측으로 확정 |
| [Design] | 필터는 INTERNAL 태그 검사 뒤, PII 원복 앞 | ✅ | 걸러진 호출은 PII 보류 버퍼를 만들지 않음(T-9) |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [run-stream-subagent-noise.plan.md](../01-plan/features/run-stream-subagent-noise.plan.md) | ✅ v0.1 |
| Design | [run-stream-subagent-noise.design.md](../02-design/features/run-stream-subagent-noise.design.md) | ✅ v0.3 |
| Check | [run-stream-subagent-noise.analysis.md](../03-analysis/run-stream-subagent-noise.analysis.md) | ✅ Act-1·화면 확인 반영 |
| Act | 이 문서 | ✅ |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 요구사항 | 상태 | 비고 |
|----|----------|------|------|
| FR-01 | 최상위 답변 노드 토큰만 `agent_token` | ✅ | `final_answer` + `direct_answer` (Design 조정) |
| FR-02 | 걸러진 호출은 PII 원복·flush 경로를 타지 않음 | ✅ | 필터를 `pii_restorer` 앞에 둠 |
| FR-03 | `token_acc` 소비처 확인 | ✅ | 쓰기만 있고 읽는 곳이 없어 제거 |
| FR-04 | 테스트 탭 답변·스트리밍을 `MarkdownRenderer` 로 | ✅ | 사용자 메시지는 pre-wrap 유지 |
| FR-05 | `INTERNAL_LLM_TAG` 필터 유지 | ✅ | 새 필터보다 먼저 검사 |
| (추가) | 테스트 탭에 `DocumentPreviewModal`·`ExcelPreviewModal` 마운트 | ✅ | Check 중 발견: 모달이 ChatPage 에만 있어 미리보기 버튼이 무반응이던 기존 결함(G-3) |

### 3.2 Non-Functional Requirements

| 항목 | 목표 | 결과 | 상태 |
|------|------|------|------|
| 백엔드 회귀 | 신규 실패 0 | application+api 6,897 통과, 실패 30건 모두 상시 실패 목록 / agent_builder 1,679/1,679 | ✅ |
| 프론트 회귀 | 신규 실패 0 | agent-builder·AgentBuilderPage 356/356 (넓은 묶음 779/780, SchedulePanel flaky 단독 통과) | ✅ |
| 린트 | 증가 0 | master 에도 있는 1건뿐 | ✅ |
| 스키마·API 계약 | 변경 없음 | 마이그레이션 0, 이벤트 형식 동일 | ✅ |

### 3.3 Deliverables

| 산출물 | 위치 | 상태 |
|--------|------|------|
| 스트림 범위 판정 | `idt/src/application/agent_builder/chat_stream_scope.py` | ✅ 신규 |
| 배선 | `idt/src/application/agent_builder/run_agent_use_case.py` (`_map_chat_stream`, `_token_event`, `_StreamState`) | ✅ |
| 테스트 탭 렌더 | `idt_front/src/components/agent-builder/TestChatView.tsx` | ✅ |
| 테스트 | `test_chat_stream_scope.py`(신규), `test_run_agent_use_case_stream.py`, `test_pii_masking_run_agent.py`, `TestChatView.test.tsx` | ✅ |
| 문서 | Plan v0.1, Design v0.3, Analysis, 이 보고서 | ✅ |

---

## 4. Incomplete Items

### 4.1 다음 사이클 후보

| 항목 | 이유 | 우선순위 |
|------|------|----------|
| 실행 중 진행 표시(접힌 진행 영역 등) | 근거 루프가 켜진 환경에서 하위 에이전트 실행은 수 분간 본문이 비고 커서만 보임(G-7). 단계 표시는 남아 있으나 체감이 약함 | Medium |
| `**…)**한글` 굵게 미적용 | CommonMark 강조 규칙(닫는 `**` 앞 문장부호·뒤 글자). 채팅에서 별표가 그대로 보임. 이번 변경 전부터 있던 결함 | Low |
| 실제 파일 저장 다운로드 화면 확인 | 이번엔 미리보기로 인증 조회만 확인, 저장 클릭은 단위 테스트로 갈음 | Low |

### 4.2 취소/보류

없음.

---

## 5. Quality Metrics

| 지표 | 목표 | 최종 |
|------|------|------|
| Design Match Rate | 90% | 98% (정적 98.8% → 실행 포함 Act-1 95% → 화면 확인 후 98%) |
| Success Criteria | 7/7 | 7/7 |
| 반복 | ≤5 | Act-1 1회 |
| 신규 회귀 실패 | 0 | 0 |

### 5.1 Act-1 에서 해소한 갭

| Gap | 내용 | 해소 |
|-----|------|------|
| G-1 | SC-3 실런 변별력 부족 | 필터를 감싸 차단 청크 집계 → 5,638개 차단 확인 |
| G-2 | 화면 SC-5·6 미확인 | 2026-12-10 브라우저 확인 통과 |
| G-3 | 테스트 탭 미리보기 무반응, F-1 이 실제 다운로드 경로 미검증 | 모달 마운트, F-1 실제 경로·F-6 추가 |
| G-4 | `_token_event` 의 쓰지 않는 `state` 인자 | 제거 |
| G-5 | `metadata` 가 dict 가 아닐 때 | False 반환 + 테스트 |
| G-6 | Plan FR-01 과 Design 조정 불일치 | 이 보고서 §1.5 에 기록 |

---

## 6. Lessons Learned

### 6.1 잘된 점

- 중첩 판정 신호를 추측하지 않고 실제 LangGraph 실행으로 재서(T-5) `checkpoint_ns` 가 쓸모없다는 것을 설계 전에 확인했다.
- 실런 결과가 "토큰 0"이라 효과를 판단할 수 없을 때, 코드 변경 없이 필터를 감싸 차단량을 세는 방식으로 변별력을 확보했다.
- 화면 확인에서 MutationObserver 로 JSON 패턴을 계속 감시해, 눈으로 보는 것보다 확실한 0회 근거를 남겼다.

### 6.2 개선할 점

- Plan 에서 답변 노드를 `final_answer` 하나로 적었다가 Design 에서 `direct_answer` 를 추가했다. 사용자용 노드 목록은 Plan 단계에서 코드로 먼저 확인하는 것이 낫다.
- 미리보기 모달이 ChatPage 에만 마운트돼 있던 것은 단위 테스트가 모달을 목으로 대체해 놓쳤다. 전역 스토어로 여는 UI 는 "어디에 마운트됐는가"를 테스트 대상에 넣어야 한다.

### 6.3 다음에 적용할 것

- 새 사용자용 답변 노드를 추가하면 `CHAT_ANSWER_NODES` 에 넣어야 실행 중 스트리밍된다(계약 테스트 T-10 이 `final_answer` 이름 변경을 잡음).

---

## 7. Next Steps

- [ ] 커밋·PR (worktree `wt/run-stream-subagent-noise`, 사용자 요청 시)
- [ ] 머지 후 `/pdca archive run-stream-subagent-noise`
- [ ] 서버를 메인 체크아웃 코드로 재기동
- [ ] 배포: 백엔드·프론트 동시 배포 가능(계약 변경 없음), 마이그레이션 없음

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-10 | 완료 보고서 작성 (SC 7/7, 98%) | 배상규 (with Claude) |
