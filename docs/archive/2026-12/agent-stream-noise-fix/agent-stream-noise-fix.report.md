# agent-stream-noise-fix Completion Report

> **Summary**: 에이전트 실행 중 채팅에 흐르던 내부 계획 JSON과 워커가 다시 옮겨 쓴 큰 표를 없앴다. 엑셀 숫자는 그대로 맞고, 같은 시연 실행의 입력 토큰은 64% 줄었다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **PR**: #190 (머지 `1035f0f`, 커밋 `f47c5ec`·`ab78eb1`·`cd51b55`)
> **Match Rate**: 99% (SC 7/7)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| 발견 | excel-report-pivot-sources 화면 시연(2026-12-01, DB 경로) |
| 기간 | 2026-12-01 하루 (Plan → Design → Do 6모듈 → Check → Act-1 → 화면 확인) |
| 범위 | idt 백엔드만. 생성기 4곳 태그 + 계약 테스트, 큰 표 요약(domain 정책·워커 미들웨어·collect 분기·원문 우선 추출) |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 94% → Act-1 후 95% → SC-6 확인 후 99% |
| 성공 기준 | 7/7 |
| 신규 파일 | 3 (domain 1, application 2) + 테스트 3 |
| 회귀 | idt 전체 신규 실패 0 |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 엑셀 보고서를 만드는 동안 채팅에 엑셀 생성기의 계획 JSON과 원장 조회 워커가 358행을 다시 쓴 표가 흘렀다. 시연 한 번에 입력 95.3k·출력 16.2k 토큰을 썼다. |
| **Solution** | 사람용 문장이 아닌 생성기 LLM 호출 4곳에 `INTERNAL_LLM_TAG`를 달고 계약 테스트로 고정했다. 50행이 넘는 도구 결과 표는 워커 LLM에 앞 5행과 안내만 보여 주고, 원문은 메시지에 따로 보관해 엑셀 원천 추출에 쓴다. |
| **Function/UX Effect** | 실행 중 화면에 계획 JSON이 0회 나왔다(감시 기록). 원장 워커 답변의 출력은 11,043 → 695 토큰. 최종 답변·엑셀 결과는 이전과 같다. |
| **Core Value** | 같은 시연 실행의 토큰이 입력 95.3k → 34.5k(-64%), 출력 16.2k → 5.3k(-67%). E2E 3경로 숫자 불일치 0으로 정확도는 유지됐다. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 근거 |
|----|------|:--:|------|
| SC-1 | 생성기 4곳 태그, 누락 시 테스트 실패 | ✅ | `test_internal_llm_tags.py`(실제 ainvoke config 검사), 계약 규칙 3 + 4곳 메타 테스트 |
| SC-2 | 큰 표 요약·원문 보관, 작은 표·표 없음 무변경, 앞뒤 글 유지 | ✅ | T-1~T-9 |
| SC-3 | 원천 추출이 원문 358행 사용 | ✅ | T-10, E2E DB 경로 엑셀 일치 |
| SC-4 | E2E 3경로 불일치 0, 경로 간 동일 | ✅ | `attach=True, wiki=True, db=True / 경로 간 동일: True` |
| SC-5 | DB·위키 입력 토큰 감소 | ✅ | DB 74.3k → 28.7k, 위키 52.3k → 29.7k |
| SC-6 | 화면 시연에서 계획 JSON·358행 반복 없음 | ✅ | 머지 후 라이브 화면 07:44 UTC, 감시 0회 |
| SC-7 | 전체 회귀 신규 실패 0 | ✅ | 60 실패 = master 54 + worktree 샘플 PDF 부재 6 |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 결정 | 단계 | 따랐나 | 결과 |
|------|------|:--:|------|
| 태그는 실행 경로 생성기 전부 + 계약 테스트 확대 | Plan | ✅ | 4곳. 엑셀 분석 `_invoke_llm`은 사람용 문장이라 제외 판정(Design F-7) |
| 큰 표는 LLM에 요약만, 기준 50행·앞 5행(설정값) | Plan | ✅ | `tool_table_summary_min_rows`·`sample_rows` |
| C안: domain 정책 + 워커 미들웨어 + collect 분기 | Design | ✅ | 워커와 collect가 같은 순수 함수를 씀 |
| 원문 보관 위치 `artifact` → `additional_kwargs` | Design F-1 | ✅ | MCP 어댑터가 artifact를 이미 써서 변경. 원문이 LLM 입력으로 다시 나가지 않는 것을 테스트로 고정 |
| 미들웨어는 체인 맨 끝(승인 게이트 뒤) | Design F-3 | ✅ | PII 마스킹은 요약본에 적용 |
| 검증은 단위 + E2E 3경로 + 화면 | Plan | ✅ | 셋 다 수행 |
| module-3~5는 같은 브랜치에 쌓기 | Do | ✅ | PR 하나(#190)로 머지 |

---

## 2. Related Documents

| 문서 | 경로 |
|------|------|
| Plan | `docs/01-plan/features/agent-stream-noise-fix.plan.md` (v0.2) |
| Design | `docs/02-design/features/agent-stream-noise-fix.design.md` |
| Analysis | `docs/03-analysis/agent-stream-noise-fix.analysis.md` |
| 선행 | internal-llm-token-leak-fix(PR #154), excel-report-pivot-sources(#183·#185·#186) |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 위치 |
|----|------|------|
| FR-01·02 | 엑셀 생성기·합성기·슬롯 추출기 태그 | `excel_generator/generator.py`, `document_extractor/{composer,slot_extractor}.py` |
| FR-03 | 엑셀 분석 판정: `_invoke_llm` 제외, 검색 판정 `decide()` 태그 | `search_decision/adapter.py` |
| FR-04 | 계약 테스트 확대(infra 3폴더, 규칙 3, 사람용 호출 금지) | `test_internal_llm_stream_contract.py` |
| FR-05 | 표 요약 정책(JSON 표준 표·1단계 중첩·코드펜스·마크다운) | `domain/tabular_source/table_summary_policy.py` |
| FR-06 | 워커 미들웨어(요약 + 원문 보관) | `large_table_summary_middleware.py`, `tool_result_raw.py` |
| FR-07 | 원천 추출 원문 우선 | `tool_table_sources.py` |
| FR-08 | collect 노드 요약 분기(+ 로그) | `collect_pipeline.py` |
| FR-09 | 설정값 + 컴파일러 주입(미주입 시 비활성) | `config.py`, `main.py`, `workflow_compiler.py` |

### 3.2 Non-Functional Requirements

| 항목 | 기준 | 결과 |
|------|------|------|
| 정확도 | E2E 불일치 0 | 0 (3경로) |
| 무회귀 | 표 없거나 작으면 입력 동일 | 같은 객체 반환을 테스트로 고정 |
| 비용 | DB·위키 입력 토큰 감소 | -61%·-43% |

### 3.3 Deliverables

- 코드: 신규 3파일, 수정 9파일
- 테스트: 신규 3파일(`test_table_summary_policy`, `test_large_table_summary`, `test_internal_llm_tags`) + 계약 테스트 확대
- 문서: Plan·Design·Analysis·Report

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 내용 | 시점 |
|------|------|------|
| G-2 | 엑셀 분석 무태그 확인이 AST 방식(실행 config 검사 아님) | 해당 파일 작업 시 |
| G-6 | domain 요약 정책이 같은 패키지 추출 정책의 비공개 함수 3개를 공유 | 추출 정책 수정 시 공개 이름으로 |
| G-7 | 변환 테스트가 OpenAI·Anthropic 라이브러리 비공개 함수 사용 | 라이브러리 업그레이드 시 확인 |
| 배포 | idt만 바뀜, 마이그레이션 없음. 설정 기본값(50/5)으로 켜짐 | 다음 배포 |

### 4.2 Out of Scope (Plan)

워커 토큰 스트리밍 자체 끄기, 미리보기 숫자 천 단위 표시, 다른 노드의 일반 문장 토큰.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | 점수 |
|---|:-:|
| Structural | 100% |
| Functional | 98% |
| Contract | 98% |
| Runtime | 100% |
| **Overall** | **99%** |

### 5.2 Resolved Issues (Act-1)

G-1(실제 ainvoke config 검사), G-3(메타 테스트 4곳), G-4(collect 요약 로그), G-5(collect 요약 실패 폴백 테스트), G-8(Plan v0.2).

## 6. Lessons Learned

### 6.1 Keep

- 화면 시연에서 결함을 찾고, 같은 에이전트·같은 질문으로 전후를 비교했다. 토큰은 `ai_llm_call` 호출 단위로 보면 원인(워커 출력 11k)이 바로 드러난다.
- 계약 테스트에 "사람용 호출은 태그 금지"를 같이 넣어 반대 방향 실수(답변이 화면에서 사라짐)도 막았다.

### 6.2 Problem

- Plan에서 `artifact`를 보관 위치로 정했지만 MCP 어댑터가 이미 쓰고 있었다. Plan 단계에서 대상 필드의 현재 사용처를 확인하지 않았다.
- 첨부 경로 토큰 증가를 처음엔 원인 미확인으로 남겼다. 호출별 `purpose` 목록을 보면 할루시네이션 검사 재시도(반려 1회)로 바로 설명된다.

### 6.3 Try

- 메시지 필드를 새 용도로 쓰기 전에 어댑터·직렬화·프로바이더 변환이 그 필드를 어떻게 다루는지 먼저 실측한다(이번 T-12처럼).
- E2E 토큰 비교는 호출 목적별 목록과 함께 기록한다.

## 7. Process Improvement

- gap-detector는 Write·Bash 도구가 없어 결과 파일을 쓰지 못한다. 결과는 subagents transcript에서 꺼내야 한다.
- worktree에서 idt 회귀를 돌릴 때는 `OPENAI_API_KEY=sk-dummy`가 필요하고, untracked 샘플(`samples/golden_sample_report.pdf`) 때문에 blueprint 6건이 실패한다.

## 8. Next Steps

1. `/pdca archive agent-stream-noise-fix` → 문서 PR
2. worktree·`fix/agent-stream-noise` 브랜치 정리(#190 MERGED 확인됨)
3. 배포 시 별도 작업 없음(마이그레이션 없음)

## 9. Changelog

### 2026-12-01

- **Fixed**: 엑셀 생성기 계획 JSON·문서 추출기 슬롯/합성 JSON·검색 판정 JSON이 채팅 스트림에 보이던 문제
- **Changed**: 50행이 넘는 도구 결과 표는 워커 LLM과 collect 근거 본문에 앞 5행 요약만 들어간다. 엑셀 원천은 원문 전체
- **Added**: 설정 `tool_table_summary_min_rows`(50), `tool_table_summary_sample_rows`(5)

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-12-01 | 완료 보고 |
