# excel-multi-source-join 완료 보고서

> **Status**: 실측 완료(2026-12-30) — SC 6/7, SC-5 부분(문서 끝 「실측 결과」). 아래 본문은 2026-12-13 작성 당시 그대로다
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Completion Date**: 2026-12-13
> **PDCA Cycle**: Plan → Design(v0.6) → Do(module-1~6) → Check(98.4%) → Act-1(98.8%)
> **Worktree**: `wt/excel-multi-source-join` (브랜치 `feat/excel-multi-source-join`, 미커밋)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 채팅 엑셀 최대 5개 첨부 + 시트 계획 `union`·`join` op |
| Start Date | 2026-12-11 (Plan) |
| End Date | 2026-12-13 |
| Duration | 3일 |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  기능 요구사항: 13 / 13 구현                  │
│    ✅ 계획대로        11                      │
│    ✅ 범위 조정 후 완료 2 (FR-03, FR-05)       │
│  성공 기준:  1 Met / 6 Partial / 0 Not Met    │
│  Match Rate: 98.8% (정적 공식, 실측 미반영)    │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 엑셀은 한 턴에 1개만 첨부됐고, 분석 엑셀의 결과 시트는 원천 시트 하나에서만 만들어졌다. 월별 파일을 합친 추이나 두 파일을 키로 묶은 집계는 LLM이 값을 직접 적는 시트(300행 상한)로 빠졌다. |
| **Solution** | 채팅 입력이 엑셀을 최대 5개 받고, 분석 워커가 첨부 전부를 "파일명 / 시트명" 키의 원천 1건으로 병합한다. 시트 계획 ops에 `union`(컬럼 합집합, 없는 값 빈칸)과 `join`(left·inner, 키 정규화, 결과 행 상한)을 추가했다. 계산은 코드가 하고 LLM은 연산 명세만 쓴다. |
| **Function/UX Effect** | 단위 테스트 기준으로 월별 5개 union 행 수 20 = 원천 합 20, union→join→groupby 등급별 합계가 pandas 기준값(S 250·A 750·B 900)과 일치한다. 6번째 엑셀은 실측에서 `ATTACHMENT_LIMIT_EXCEEDED`로 거부됐다. 키 중복으로 결과가 왼쪽 행 수의 2배를 넘으면 행을 만들기 전에 거부하고 사유를 돌려준다. |
| **Core Value** | 여러 파일을 VLOOKUP·복사 붙여넣기로 합치던 작업을 에이전트가 맡을 수 있게 됐다. "숫자는 코드가 계산한다"는 원칙은 다중 원천에서도 유지된다. 실제 LLM이 union·join을 고르는지는 실측으로 확인해야 한다. |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---------|:------:|----------|
| SC-1 | 엑셀 5개 한 번에 첨부·전송, 6번째 거부 안내 | ⚠️ Partial | 프론트 `excelAttachment.test.tsx`(상한·누적·부분 실패), 검증기 테스트. 백엔드 L1 실측: 6개 → `ATTACHMENT_LIMIT_EXCEEDED` "엑셀은 최대 5개까지 첨부할 수 있습니다". 화면 확인 안 함 |
| SC-2 | 월별 5개 union 행 수 = 원천 행 합 | ⚠️ Partial | `test_generator_multi_source.py::test_union_sheet`, `test_ops_executor_union.py`. 실측 E1 미실행 |
| SC-3 | join+groupby 합계 = pandas 기준값 | ⚠️ Partial | `test_union_then_join_then_groupby`, `test_ops_executor_join.py`. 실측 E2 미실행 |
| SC-4 | `"source": "llm"` 시트 0 | ⚠️ Partial | 계획 규칙 9·union/join 사용법이 프롬프트에 들어감(`test_prompt_has_union_join_rules`). 실측 미실행 |
| SC-5 | 상한 초과 join 미실행 + 사유 | ⚠️ Partial | `test_join_ratio_from_constructor`(재요청 사유에 "상한", 재실패 시 `ExcelGenerateError`). 실측 E3 미실행 |
| SC-6 | 단일 첨부 결과 불변 | ⚠️ Partial | 파일 1개면 병합하지 않고 같은 객체 반환, 카탈로그 `[첨부]` 표기 유지 테스트, 기존 생성기 테스트 전부 통과. 실측 E4는 크레딧 오류로 중단 |
| SC-7 | 신규 테스트 통과, 상시 실패 외 회귀 0 | ✅ Met | 백엔드 5,793 passed / 실패 11건 모두 상시 목록(stream 9·ws_router_auth_context 2, 변경 전에도 실패). 프론트 2,625 passed / 실패 10건 상시 목록과 동일 |

**Success Rate**: 1/7 Met (14%), 6/7 Partial, 0 Not Met.
Partial 6건은 코드와 단위 테스트가 갖춰져 있고 실측 근거만 없다. 분석 워크플로가 쓰는 유틸리티 LLM(OpenAI gpt-4o-mini)이 `429 credit_balance_exhausted`를 반환해 E1~E4를 돌리지 못했다.

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|--------|----------|:---------:|---------|
| [Plan] | 파일 5개 첨부 기준으로 다중 첨부·union·join 세 가지를 한 사이클에서 다룬다 | ✅ | module-1~6으로 나눠 모두 구현 |
| [Design] | C안: 첨부들을 원천 1건(시트 키 "파일 / 시트")으로 병합, reducer·이어받기 로직 무수정 | ✅ | `excel_merge.merge_excel_data`, 분석 워크플로 `_parse_files`. 기존 원천 이어받기 코드는 손대지 않음 |
| [Design] | union 컬럼은 합집합, 없는 값은 빈칸 (사용자 결정) | ✅ | `union_columns`, `_apply_union`. 픽스처 05월 `비고` 컬럼이 다른 달에는 빈칸 |
| [Design] | join 상한 초과는 잘라내지 않고 거부 + 사유 (사용자 결정) | ✅ | `_check_join_limit`가 행 생성 전에 예상 행 수 계산, 사유에 최다 중복 키 표시 |
| [Design] | 상한 = max(왼쪽×비율, 왼쪽+1), 비율 설정값 2 | ✅ | `excel_join_max_row_ratio=2`, 생성자 주입 |
| [Design] | 키 정규화: "001"=1="1.0", 날짜 ISO, 빈 키는 불일치 | ✅ | `join_key_policy.normalize_key` |
| [Design] | 파일 1개면 병합하지 않음 (FR-13) | ✅ | 같은 객체 반환, 분석 노드 초기 상태 동일 |
| [Design] | 프롬프트 입력 60,000자 초과 시 병합 원천만 요약 | ✅ | `select_prompt_view`, 분석·평가 노드 공통 |
| [Design] | 업로드 API 변경 없음, 프론트가 파일마다 N번 호출 | ✅ | `uploadExcels`가 순차 업로드, 파일별 실패 처리 |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [excel-multi-source-join.plan.md](../01-plan/features/excel-multi-source-join.plan.md) | ✅ |
| Design | [excel-multi-source-join.design.md](../02-design/features/excel-multi-source-join.design.md) (v0.6) | ✅ |
| Check | [excel-multi-source-join.analysis.md](../03-analysis/excel-multi-source-join.analysis.md) | ✅ (Act-1 포함) |
| Report | 현재 문서 | ✅ |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|----|-------------|--------|-------|
| FR-01 | 엑셀 여러 파일 선택·드롭·추가, 턴당 최대 5개, 이미지와 함께 | ✅ | `ChatInput` `multiple`, `handleAttachFiles` 엑셀 전부 처리 |
| FR-02 | 6개 이상 업로드 전 안내 + 백엔드 같은 상한 거부 | ✅ | `validateExcelFiles`, `ExcelAttachmentPolicy.validate_count`, WS 사전 검사 |
| FR-03 | 파일별 칩, 개별 삭제, 실패 파일 사유 표시 | ✅ 범위 조정 | 실패 사유는 칩이 아니라 입력창 안내 문구로 표시(Design §5). 나머지 칩은 유지 |
| FR-04 | 분석 워커가 첨부 전부 파싱, 실패 파일만 제외하고 사유 기록 | ✅ | `_parse_files`, 답변 끝 "⚠️ 「파일」은 읽지 못해 제외했습니다" |
| FR-05 | 카탈로그에 파일명·시트명 표시, 빠진 첨부 생성기 보충 파싱 | ✅ 범위 조정 | 파일명·시트명 표시는 그대로. 보충 파싱 대신 분석 단계에서 제외하고 생성 결과 notes로 안내(Design §3.2) |
| FR-06 | `union` op | ✅ | ops 맨 앞, sources 1~9, label_column·labels |
| FR-07 | `join` op (on / left_on·right_on, left·inner) | ✅ | 키 ≤3, columns 선택, 충돌 컬럼 `_2` 접미사 |
| FR-08 | join 키 정규화 | ✅ | Design §3.4 표대로 |
| FR-09 | 결과 행 상한 초과 시 미실행 + 사유 | ✅ | 행 생성 전 계산 |
| FR-10 | union/join 뒤 기존 ops·totals·column_types 적용, ops 상한 10 | ✅ | `run_ops` |
| FR-11 | 계획 규칙에 union/join 사용법 + llm 시트 금지 | ✅ | 규칙 9, 업무 용어 없음 |
| FR-12 | 짝 없는 행·제외 파일 안내 | ✅ (생성 경로) | 표 계산 경로는 미표시 → §4.1 |
| FR-13 | 단일 첨부·첨부 없음 흐름 불변 | ✅ | 병합 생략, 기존 테스트 통과 |

**Plan 대비 변경 (G-3)**: FR-03과 FR-05는 Design에서 범위를 좁혔고 Plan 본문은 고치지 않았다.
- FR-03: 칩마다 실패 상태를 들고 있으면 칩 모델이 바뀐다. 실패 파일은 칩을 만들지 않고 입력창 안내 문구로 사유를 보여 주는 쪽을 택했다.
- FR-05: 분석 원천이 있을 때 생성기가 첨부를 다시 파싱하면 같은 파일을 두 번 읽고 시트 번호가 어긋날 수 있다. 분석 워커가 첨부 전부를 올리게 바꿨으므로 보충 파싱은 필요 없어졌고, 읽지 못한 파일은 제외 안내로 대신한다.

### 3.2 Non-Functional Requirements

| Item | Target | Achieved | Status |
|------|--------|----------|--------|
| 메모리(행 폭증) | 결과 행 상한으로 차단 | 행 생성 전 예상 행 수 계산 후 거부 | ✅ |
| 프롬프트 크기 | 다중 첨부 시 입력 예산 유지 | 60,000자 초과 시 병합 원천 요약(`select_prompt_view`) | ✅ |
| 코드 규칙 | 함수 40줄·if 중첩 2단계·domain에 pandas 없음 | Act-1에서 `precheck_attachments` 46→40줄 이하 | ✅ |
| 로깅 | 파싱 실패 시 스택 포함 로그 | `logger.warning(..., exception=e)` | ✅ |

### 3.3 Deliverables

| Deliverable | Location | Status |
|-------------|----------|--------|
| Domain 정책 | `src/domain/excel/services/{join_key_policy, multi_source_policy, excel_merge}.py`, `spec_policies`·`policies` 분기, `ExcelAttachmentPolicy.count/validate_count` | ✅ |
| 연산 실행 | `src/infrastructure/excel_generator/ops_executor.py` (`run_ops`, union·join, 메모) | ✅ |
| 생성기 | `generator.py` (첨부 다중 카탈로그, notes, 상한 비율 주입) | ✅ |
| 분석 경로 | `excel_analysis_workflow.py`, `workflow_compiler.py`, `resolver.py`, `run_agent_use_case.py` | ✅ |
| API·설정 | `ws_router.py`, `config.py`(3개), `main.py`, `.env.example` | ✅ |
| 프론트 | `types/agentAttachment.ts`, `utils/excelAttachmentValidators.ts`, `ChatInput.tsx`, `ChatPage/index.tsx` | ✅ |
| 테스트 | 백엔드 신규 6파일 + 기존 4파일 보강, 프론트 신규 2파일 | ✅ |
| 실측 자산 | `tests/fixtures/excel_multi/` (월별 5·기준·거래·기준_중복, 기대값 함수), scratchpad `e2e_multi.py` | ✅ |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| Item | Reason | Priority | Estimated Effort |
|------|--------|----------|------------------|
| G-5: E1~E4 실측 (SC-2~6 확정) | 유틸리티 LLM 크레딧 소진. 크레딧 충전 또는 관리자 유틸리티 모델 변경 후 `e2e_multi.py <out> E1 E2 E3 E4` | High | 실행 30분 |
| SC-1 화면 확인 | 서버 기동 후 5개 첨부·6번째 안내를 브라우저에서 확인 | Medium | 15분 |
| G-2: 표 계산 경로 notes | 값 질문(파일 없이 계산) 답변에 제외 파일·연결 메모가 안 나옴. Design §3.7은 생성 경로만 명시 | Low | `TableComputeResult.notes` 추가, 반나절 |

### 4.2 Cancelled/On Hold Items

| Item | Reason | Alternative |
|------|--------|-------------|
| 생성기 보충 파싱 (FR-05 일부) | 분석 워커가 첨부 전부를 올리므로 불필요, 중복 파싱 위험 | 분석 단계 제외 + notes 안내 |
| 칩별 실패 상태 (FR-03 일부) | 칩 모델 변경 비용 대비 이득 작음 | 입력창 안내 문구 |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Metric | Target | Final | Change |
|--------|--------|-------|--------|
| Design Match Rate | 90% | 98.8% (정적) | Check 98.4% → Act-1 +0.4 |
| Structural / Functional / Contract | — | 100 / 97 / 100 | Functional 96→97 (G-4) |
| Critical Gap | 0 | 0 | ✅ |
| 백엔드 회귀 | 상시 실패 외 0 | 0 (5,793 passed) | ✅ |
| 프론트 회귀 | 상시 실패 외 0 | 0 (2,625 passed) | ✅ |

### 5.2 Resolved Issues

| Issue | Resolution | Result |
|-------|------------|--------|
| G-1 `precheck_attachments` 46줄 | 개수 검사를 `_validate_attachment_counts`로 분리 | ✅ 관련 테스트 42건 통과 |
| G-4 연결 0건 문구가 Design과 어순 다름 | Design §3.7 표를 구현 문구로 맞춤 (v0.6) | ✅ |
| 기존 테스트 2건이 `apply_ops` 패치 | 패치 대상을 `run_ops`로 변경 | ✅ |
| resolver 계약 변경(`file_name` 추가)으로 정확 비교 테스트 2건 실패 | 기대 dict에 `file_name` 추가 | ✅ |
| notes에 ⚠️가 두 번 붙음 | 생성기는 접두 제거, 렌더에서 한 번만 붙임 | ✅ |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well

- 첨부들을 원천 1건으로 병합하는 C안 덕분에 reducer·이어받기·프롬프트 조립 코드를 거의 건드리지 않았다. 바뀐 경계는 "원천을 만드는 곳"과 "ops를 실행하는 곳" 두 군데였다.
- join 상한을 행 생성 전에 계산해 폭증 입력에서도 메모리를 쓰지 않는다. 거부 사유에 최다 중복 키를 넣어 LLM 재요청과 사용자 안내 모두에 쓸 수 있었다.
- 실측 픽스처에 기대값 함수(`expected_values()`)를 같이 둬서 실측 스크립트가 숫자를 하드코딩하지 않는다.

### 6.2 What Needs Improvement

- 실측이 외부 LLM 크레딧에 막혔다. 에이전트 모델(anthropic)은 정상이었지만 분석 워크플로는 유틸리티 모델(OpenAI)을 쓴다. 실측 전에 모든 LLM 경로의 호출 가능 여부를 먼저 확인했어야 했다.
- Plan의 FR 문구를 Design에서 좁힌 뒤 Plan을 갱신하지 않아 Check에서 G-3으로 다시 드러났다.
- E2E 스크립트가 WS 이벤트 이름(`agent_` 접두)을 틀려 한 번 다시 돌렸다.

### 6.3 What to Try Next

- 실측 전 점검 단계에 "에이전트 모델·유틸리티 모델 각각 1회 호출" 사전 확인을 넣는다.
- Design에서 Plan 요구사항을 좁히면 Plan 표에 "Design에서 조정" 표시를 바로 남긴다.

---

## 7. Process Improvement Suggestions

| Phase | Current | Improvement Suggestion |
|-------|---------|------------------------|
| Plan→Design | 범위 조정이 Design에만 기록 | Plan FR 표 Status에 "Design 조정" 표기 |
| Check | 실측 실패 시 정적 공식만 사용 | 실측 의존 SC는 "Partial(실측 대기)"로 분리 표기 (이번에 적용) |

---

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR (사용자 요청 시)
- [ ] 크레딧 확보 후 E1~E4 실측 → SC-2~6 갱신
- [ ] SC-1 화면 확인

### 8.2 Next PDCA Cycle

| Item | Priority | Notes |
|------|----------|-------|
| 표 계산 경로 notes (G-2) | Low | 값 질문 답변에 제외 파일·연결 메모 표시 |
| `/pdca archive excel-multi-source-join` | — | 커밋 후 |

---

## 9. Changelog

### v1.0.0 (2026-12-13)

**Added:**
- 채팅 엑셀 최대 5개 첨부 (프론트 검증 + WS 사전 검사, 설정 `agent_attachment_excel_max_count`)
- 시트 계획 `union`·`join` op, join 키 정규화, 결과 행 상한(`excel_join_max_row_ratio`)
- 다중 첨부 병합 원천, 파일별 파싱 실패 제외·안내, 프롬프트 입력 예산(`excel_analysis_input_max_chars`)
- `ExcelGenerateResult.notes` (짝 없는 행·제외 파일 안내)

**Changed:**
- resolver 엑셀 출력에 `file_name` 추가
- 생성기 연산 실행 진입점 `apply_ops` → `run_ops`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-13 | 완료 보고서 작성 | 배상규 |
| 1.1 | 2026-12-30 | 실측 결과 추가 — E1~E4·E3b·SC-1 화면, E3b 결함 기록 | 배상규 |

## 실측 결과 (2026-12-30, master `e125965c`)

이월 G-5(E1~E4)와 SC-1 화면 확인을 수행했다. 로컬 유틸리티 모델을 claude-sonnet-5-5 로 바꾼 뒤라 실행할 수 있었다. 에이전트는 「엑셀 다중 분석 데모」, 픽스처는 `tests/fixtures/excel_multi/`.

- E1~E3 은 라이브 서버(업로드 API + WS)로 돌려 결과 xlsx 를 내려받아 대조했다.
- 계획(시트별 원천·연산)은 DB 에 남지 않아, 같은 시나리오를 인프로세스로 다시 돌리며 `ExcelGenerator._plan_sheets`·`_retry_messages` 를 감싸 덤프했다(코드 무수정). E3b·E4 는 인프로세스 실행이다.

| # | 요청 | 계획(원천 → 연산) | 결과 | 판정 |
|---|------|-------------------|------|:----:|
| E1 | 월별 5개 합쳐 구분별 월 추이 피벗 | raw → union / raw → union·pivot | 합친 원본 20행(= 4행 × 5파일), 5월 파일에만 있는 `비고` 는 나머지 빈칸, 피벗 4×5·합계 수식 | ✅ |
| E2 | 거래에 기준 파일 등급을 붙여 등급별 합계 | raw → join / raw → join·groupby·sort | S 250 · A 750 · B 900, 짝 없는 거래 1건. 키 `"001"`(글자) = `1`(숫자) 매칭 | ✅ |
| E3 | 키 중복 기준 파일로 같은 요청 | raw → groupby·join·… | LLM 이 먼저 groupby 로 코드당 1건으로 줄인 뒤 join. 숫자는 E2 와 같고 답변에 중복 정리 사실을 적음. 재시도 0 | ✅ (거부 경로는 타지 않음) |
| E3b | "중복 제거하지 말고 그대로 연결" | raw → join → **거부** → 재계획(원본 2시트) | 아래 결함 | ⚠️ |
| E4 | 단일 첨부, 코드별 금액 합계 | raw → groupby·sort | 250 / 450 / 300 / 400 / 500 / 999 | ✅ |
| SC-1 화면 | 5개 첨부 뒤 6번째 | — | 5개 칩 유지, "엑셀은 최대 5개까지 첨부할 수 있습니다" | ✅ |

전 시나리오에서 LLM 이 직접 쓴 행은 0 이다(`source` 가 모두 `raw:N`).

### 성공 기준 갱신

| SC | 이전 | 지금 | 근거 |
|----|:----:|:----:|------|
| SC-1 | ⚠️ | ✅ | 화면 확인 + L1 |
| SC-2 | ⚠️ | ✅ | E1 |
| SC-3 | ⚠️ | ✅ | E2 |
| SC-4 | ⚠️ | ✅ | E1·E2·E3·E4 계획 덤프 |
| SC-5 | ⚠️ | ⚠️ | E3b — 연결은 실행되지 않았다. 사유는 답변에 나오지 않았다 |
| SC-6 | ⚠️ | ✅ | E4 |
| SC-7 | ✅ | ✅ | — |

**6 / 7 충족, SC-5 부분.**

### E3b 에서 확인한 결함 (미수정)

- 거부 자체는 설계대로다. 위반 사유: "join 결과가 22행으로 상한 16행을 넘습니다 — 원천 raw:0의 키 ['코드']가 중복됩니다(최다 '1' 3건)".
- 이 사유는 생성기 안의 재계획에만 쓰인다. 재계획은 연결을 빼고 원본 두 시트만 담은 파일을 만들고, 워커 출력은 "생성 완료"뿐이다.
- supervisor 는 "연결 시트가 없다"고 보고 엑셀 워커를 다시 부른다. run `f520dc64` 에서 excel_export_worker 12회·data_analysis_worker 13회·supervisor 26회가 돌았고 같은 이름의 파일이 12개 생겼다. 실행 반복 한도에서 멈췄다.
- 입력 490,692 토큰(E4 는 25,101).
- 최종 답변은 "실행 반복 한도에 도달"이라고만 하고 상한 사유가 없다. 다운로드 링크가 중복으로 붙었고, 연결 결과 표를 LLM 이 글로 써 넣었다.

후속: 거부 사유를 워커 결과로 올리고, 같은 사유의 재호출을 막는 수정이 필요하다. 별도 사이클로 다룬다.
