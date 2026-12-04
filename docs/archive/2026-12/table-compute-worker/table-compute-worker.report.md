# table-compute-worker Completion Report

> **Summary**: 엑셀 생성 도구를 가진 에이전트에 '표 계산' 워커를 자동으로 붙였다. 표의 합계·순위·특정 값을 묻는 질문은 엑셀 생성기와 같은 계획·연산 경로로 코드가 계산하고, xlsx 저장과 다운로드 링크는 만들지 않는다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Completed
> **PR**: #225 (module-1~3), #229 (Check·Design 동기화)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | table-compute-worker |
| 발견 경위 | followup-reinjection-trim 이월 — 값 질문을 정확히 계산하는 경로가 엑셀 생성뿐이라 요청하지 않은 파일이 생김(run `3311c2c6`) |
| 기간 | 2026-12-04 |
| 변경 규모 | 13파일(신규 정책 모듈 1·테스트 3, 수정 생성기·컴파일러·스키마·설정·주입). API·DB·프론트 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 99.5% → Design 동기화 → **100%** |
| Success Criteria | **6/6 충족** |
| 반복 | Act 없음(문서 동기화만) |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | 값 질문("강남 예금 상반기 합계")에 답하려고 엑셀 생성 워커가 불려 사용자가 요청하지 않은 xlsx·링크가 생겼다. 분석 워커는 첨부가 없으면 숫자를 LLM 이 문맥으로 계산했다. |
| **Solution** | `excel_export` 워커가 있으면 실행용 워크플로에 `table_compute_worker`(같은 tool_id, `mode=compute`)를 덧붙인다. 생성기 `compute` 는 `generate` 와 계획·연산(`_prepare`)을 공유하고, 메모리 xlsx 를 미리보기 리더로 읽어 합계 수식의 계산값까지 돌려준다. 저장하지 않는다. |
| **Function/UX Effect** | 화면 실측: 엑셀 요청은 엑셀 생성 워커가 파일 1개, 값 질문 2개는 표 계산 워커가 **7,367**·**분당 7,399** 로 정답, 새 파일·링크 0개. 결과는 시트당 50행·10열까지, 넘으면 파일 생성을 안내한다. |
| **Core Value** | 에이전트 소유자가 설정을 바꾸지 않아도, 표의 값은 코드가 계산한 숫자로 답하고 파일은 요청할 때만 만든다. 도구 권한은 엑셀과 같이 움직인다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 엑셀 도구 있으면 추가, 없으면 미추가 | ✅ | `attach_table_compute`, T-1·T-2 |
| SC-2 | 저장 없이 합계 계산값 포함 결과 | ✅ | `ExcelGenerator.compute`, T-4(`store.save` 미호출) |
| SC-3 | 50행 초과 절단·안내, 원천 없음 안내 | ✅ | T-5·T-6·T-9 |
| SC-4 | 권한으로 엑셀 제외 시 함께 제외 | ✅ | tool_id 공유, T-3 |
| SC-5 | 화면: 엑셀 파일 1, 값 질문 2개 정답·파일 0 | ✅ | run `045f49e4`(파일 1), `bfc585af`(7,367), `78d23b34`(분당 7,399) |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,699 통과 / 55 실패(기준 목록과 동일) |

**Success Rate: 6/6.**

## 1.5 Decision Record Summary

| 결정 | 출처 | 준수 | 결과 |
|------|------|:----:|------|
| 엑셀 도구가 있으면 표 계산 워커 자동 추가(빌더·프론트 무변경) | Plan | ✅ | 저장된 에이전트 정의는 그대로, `to_workflow_definition` 에서만 추가 → 일반 실행·승인 재개·서브에이전트 모두 적용 |
| 엑셀 생성기 계획·연산 재사용, 저장·링크만 뺌 | Plan | ✅ | `_prepare` 공유, LLM 호출은 계획 1회(엑셀과 동일) |
| 시트당 50행·10열 | Plan | ✅ | 설정 `table_compute_max_rows/cols` |
| 같은 tool_id + `tool_config.mode` 로 구분 | Design C안 | ✅ | 권한·제외 안내가 별도 처리 없이 엑셀과 같이 동작 |
| supervisor 선택은 워커 설명으로 | Design | ✅ | 설명에 "파일을 만들지 않는다 / 파일이면 엑셀 생성 워커" — 실측에서 두 경우 모두 맞게 골랐다 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | `docs/01-plan/features/table-compute-worker.plan.md` |
| Design | `docs/02-design/features/table-compute-worker.design.md` (v0.2) |
| Check | `docs/03-analysis/table-compute-worker.analysis.md` (v0.2) |
| Report | 이 문서 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01 | 엑셀 도구 있으면 표 계산 워커 자동 추가 | ✅ |
| FR-02 | 같은 카탈로그·계획·ops·합계, 저장·링크 없음 | ✅ |
| FR-03 | 시트당 50행·10열, 초과 시 안내 | ✅ |
| FR-04 | supervisor 선택 기준(워커 설명) | ✅ |
| FR-05 | 권한으로 엑셀 제외 시 함께 제외 | ✅ |
| FR-06 | 원천 없음 안내(비중단) | ✅ |
| FR-07 | 상한 설정값 | ✅ |

### 3.2 Non-Functional

| 항목 | 결과 |
|------|------|
| 엑셀 생성기 코드 중복 | 없음(`_prepare`·`_export_bytes` 공유) |
| LLM 호출 | 계획 1회(엑셀과 동일) |
| domain 순수 | 유지 |
| ruff 신규 위반 | 0 |

### 3.3 Deliverables

| 구분 | 위치 |
|------|------|
| domain | `agent_builder/table_compute_policy.py`(신규), `agent_builder/schemas.py`(`to_workflow_definition`), `excel_generator/schemas.py`(`TableComputeResult`)·`policies.py`(상한) |
| infrastructure | `excel_generator/generator.py`(`compute`·`_prepare`·`_export_bytes`·`_read_compute_result`) |
| application | `agent_builder/workflow_compiler.py`(`_create_table_compute_node`·`_render_table_compute`) |
| config/API | `table_compute_max_rows`(50)·`table_compute_max_cols`(10), `main.py` 주입 |
| tests | `test_table_compute_policy.py`(7)·`test_table_compute.py`(4)·`test_table_compute_node.py`(5) |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 | 다음 |
|------|------|------|
| 프론트 '새 대화' 재사용 | 빈 새 대화에서 보냈는데 `conversation_id` 가 직전 대화(`d37ab557`)와 같았다. 직전 사이클 재실측에서도 같은 현상 | 프론트 별도 조사 |
| 배포 | idt 만 배포. 새 설정 2개는 기본값이 있어 `.env` 변경 불필요. 마이그레이션 없음 | 배포 시 |

## 5. Quality Metrics

| 축 | Check | 동기화 후 |
|----|:-----:|:---------:|
| Structural | 100% | 100% |
| Functional | 98% | 100% |
| Contract | 100% | 100% |
| Runtime | 100% | 100% |
| **Overall** | **99.5%** | **100%** |

| ID | 내용 | 해결 |
|----|------|------|
| G-1 (Minor) | 설계 문서 헬퍼 이름(`_compute_sheets`)·`compute` 인자가 구현과 다름 | Design §3.2 갱신(#229), 코드 변경 없음 |

## 6. Lessons Learned

### 6.1 Keep
- 새 도구를 만들지 않고 기존 도구의 `tool_id` 를 공유해, 권한·제외 안내·노드 이름 수집을 별도 코드 없이 엑셀과 같이 움직이게 했다.
- 워커 추가를 저장된 정의가 아닌 `to_workflow_definition` 한 곳에 둬서 실행 경로(일반·승인 재개·서브에이전트)를 하나씩 고치지 않았다.
- 화면 실측에 "파일 요청은 여전히 파일"을 넣어 반대 방향 후퇴를 함께 확인했다.

### 6.2 Problem
- 화면에서 새 대화를 열어도 이전 대화에 이어 써서 입력이 49~66k 로 컸다. 실측 조건(새 대화)을 `conversation_id` 로 확인하지 않고 시작했다.

### 6.3 Try
- 화면 실측 전 첫 run 의 `conversation_id` 가 새 값인지 DB 로 먼저 확인한다.

## 7. Next Steps

- [ ] `/pdca archive table-compute-worker`
- [ ] worktree `wt/table-compute-worker`(idt/.env 사본 먼저 제거)·브랜치 정리

## 8. Changelog

### v1.0.0 (2026-12-04)
- **Added**: 표 계산 워커(`table_compute_worker`) 자동 추가, `ExcelGenerator.compute`, 설정 `table_compute_max_rows`·`table_compute_max_cols`
- **Changed**: 엑셀 생성기 앞부분을 `_prepare` 로 분리(동작 무변경)

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-04 | 완료 보고서 — 100%, SC 6/6 | 배상규 |
