# agent-stream-noise-fix Analysis Report

> **Summary**: 설계 대비 구현 Match Rate 94%. Critical·Important 갭 없음, Minor 8건. E2E 3경로 숫자 불일치 0, DB·위키 경로 입력 토큰 61%·43% 감소. 화면 시연(SC-6)은 PR #190 머지 후 확인 예정.
>
> **Project**: sangplusbot (idt 백엔드)
> **Date**: 2026-12-01
> **Branch / Commits**: `fix/agent-stream-noise` — `f47c5ec`(module-1·2), `ab78eb1`(module-3~5), PR #190
> **Planning Doc**: [agent-stream-noise-fix.plan.md](../01-plan/features/agent-stream-noise-fix.plan.md)
> **Design Doc**: [agent-stream-noise-fix.design.md](../02-design/features/agent-stream-noise-fix.design.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 실행 중 채팅에 내부 계획 JSON·큰 표가 흘러 화면이 어지럽고 토큰이 낭비된다 |
| **WHO** | 에이전트 사용자(채팅 화면), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 요약 때문에 워커가 큰 표의 특정 값을 말로 답하지 못함 ② 원천 추출이 요약본을 읽으면 엑셀 숫자가 틀어짐 ③ 태그 누락이 다른 생성기에 다시 생김 |
| **SUCCESS** | 화면 시연 DB 경로에서 계획 JSON·표 반복 토큰 0, E2E 3경로 숫자 불일치 0 유지, DB·위키 경로 입력 토큰 감소 |
| **SCOPE** | idt 백엔드만. 태그(생성기 4곳 + 계약 테스트) + 큰 표 요약(react 워커 미들웨어 + collect 노드 + 원천 추출이 보관 원문 우선) |

---

## Strategic Alignment Check

### Success Criteria Status

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 생성기 4곳 태그, 계약 테스트가 누락을 잡음 | ✅ | `test_internal_llm_tags.py`, 계약 테스트 규칙 3·메타 테스트 (`test_internal_llm_stream_contract.py:126-168`) |
| SC-2 | 큰 표 → 요약 + 원문 보관, 작은 표·표 없음 → 원문 그대로, 앞뒤 글 유지 | ✅ | `test_table_summary_policy.py` T-1~7, `test_large_table_summary.py` T-8·9 |
| SC-3 | 원천 추출이 보관 원문(358행)을 씀 | ✅ | `test_large_table_summary.py` T-10, E2E DB 경로 엑셀 일치 |
| SC-4 | E2E 3경로 숫자 불일치 0, 경로 간 동일 | ✅ | `attach=True, wiki=True, db=True / 경로 간 동일: True` |
| SC-5 | DB·위키 입력 토큰 감소 | ✅ | DB 74.3k→28.7k(-61%), 위키 52.3k→29.7k(-43%) |
| SC-6 | 화면 시연 DB 경로에서 계획 JSON·358행 반복 없음 | ✅ | 머지 후 라이브 화면(2026-12-01 07:44 UTC, 시연 에이전트 e851340d…): MutationObserver 감시에서 `"sheets"`·`"pivot"`·`"derive"` 0회, 스트리밍 중 채팅 텍스트 최대 1,416자. 원장 워커 출력 11,043→695 토큰, 실행 전체 95.3k/16.2k → 34.5k/5.3k |
| SC-7 | idt 전체 회귀 신규 실패 0 | ✅ | 15,233 통과 / 60 실패 = master 기존 54 + worktree에 untracked 샘플 PDF가 없어 실패하는 blueprint 6 |

### Decision Record Verification

| 결정 | 출처 | 구현 | 결과 |
|------|------|------|------|
| C안(domain 정책 + 워커 미들웨어 + collect 분기) | Design §2 | 그대로 | 신규 3·수정 9 파일 |
| 원문 보관은 `artifact` 대신 `additional_kwargs["tool_raw_text"]` | Design F-1 (MCP가 artifact 사용) | `tool_result_raw.py:17-25` | OpenAI·Anthropic 변환에 원문 미포함(T-12) |
| 미들웨어는 체인 맨 끝(승인 게이트 뒤) | Design F-3 | `workflow_compiler.py:1193`(위키), `:1232`(react) | PII 바깥에서 요약본을 봄(T-13) |
| 엑셀 분석 `_invoke_llm` 태그 제외, `search_decision.decide` 포함 | Design F-7 | 그대로 | 계약 테스트가 양방향 고정 |
| tool trace는 원문 유지 | Design F-2 | 변경 없음 | 콜백이 미들웨어 안쪽에서 기록 |

---

## 1. Analysis Overview

- 정적 분석: gap-detector (설계 §3·§4·§6·§8.2 ↔ 코드·테스트, file:line 대조)
- 런타임: 단위 테스트, idt 전체 회귀, 실 E2E 3경로(claude-sonnet-5-5, worktree 코드 인프로세스)

## 2. Gap Analysis

### 2.1 구조·기능 대조

설계 §3.1~3.3, §4.1~4.6, §6 E-1~E-5, §8.2 T-1~T-17 모두 구현됐다. 위치는 Decision Record 표와 아래와 같다.

| 항목 | 위치 |
|------|------|
| 요약 정책 | `domain/tabular_source/table_summary_policy.py` (JSON `:120-153`, 마크다운 `:157-196`, 무변경 시 같은 객체 `:86-89`) |
| 태그 4곳 | `excel_generator/generator.py:304`, `composer.py:200`, `slot_extractor.py:161`, `search_decision/adapter.py:79` |
| 미들웨어 | `large_table_summary_middleware.py:29-75` |
| 원문 우선 추출 | `tool_table_sources.py:105` |
| collect 분기 | `collect_pipeline.py:328-351` |
| 설정·배선 | `config.py:229-230`, `main.py:3465-3468` |

설계보다 더한 것: 코드펜스 안 JSON 표 요약, `table_summary_note()` 헬퍼.

### 2.7 Runtime Verification Results

**E2E 3경로 (입력 / 출력 토큰)**

| 경로 | 이전 (2026-12-01 03:26 UTC) | 이번 (07:00 UTC) | 숫자 불일치 |
|------|------|------|:--:|
| DB | 74,341 / 11,970 | **28,719 / 5,289** | 0 |
| 위키 | 52,319 / 9,032 | **29,661 / 5,141** | 0 |
| 첨부 | 15,708 / 3,795 | 21,632 / 4,363 | 0 |

- DB 경로 호출별 입력: 워커 호출 16.0k·11.1k → 3.1k·4.5k, 할루시네이션 검사 11.3k → 4.8k.
- 첨부 경로 증가 원인(확인): 앞 5회 호출은 이전과 토큰 수까지 같고, 할루시네이션 검사가 첫 답변을 반려해 `final_answer`·`hallucination_check`가 1회씩 더 돌았다. 표 요약이 적용되지 않는 경로라 이번 변경과 무관한 판정 변동이다.
- 요약 미들웨어 로그 `tool result tables summarized`가 위키·DB 경로에서 1회씩 남았다.

### 2.8 Match Rate Summary

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 100% | 파일 구성이 설계 §9.4·§11.1과 일치 |
| Functional | 95% | §4 전부 구현, 감점은 Minor 갭(G-1·2·4·5) |
| Contract | 98% | 키 이름·요약 JSON 형태·설정 키·생성자 인자 일치 |
| Runtime | 88% | SC-1~5·7 통과, SC-6 미확인 |
| **Overall** | **94%** | 0.15×100 + 0.25×95 + 0.25×98 + 0.35×88 |

### 2.9 Gap List (전부 Minor)

| # | 내용 | 확신도 |
|---|------|:--:|
| G-1 | T-15: 합성기·슬롯 추출기는 `_build_trace_config` 반환값만 검사(실제 `ainvoke` 전달은 코드로 확인) | 95% |
| G-2 | T-16: 엑셀 분석 `_invoke_llm` 무태그를 실행 config가 아니라 AST로 확인 | 95% |
| G-3 | T-17 메타 테스트가 4곳 중 첫 지점만 검증 | 90% |
| G-4 | collect 경로 요약 시 info 로그 없음(설계 §10 요구, 미들웨어에만 있음) | 90% |
| G-5 | collect 경로 요약 실패(E-1) 폴백 테스트 없음 | 90% |
| G-6 | domain 요약 정책이 같은 패키지 추출 정책의 비공개 함수 3개를 import | 85% |
| G-7 | T-12가 라이브러리 비공개 함수(`_convert_message_to_dict`, `_format_messages`) 사용 — 버전 올릴 때 깨질 수 있음 | 85% |
| G-8 | Plan 문서가 설계 결정(F-1 보관 위치, F-7 태그 대상)을 반영하지 않음 | 95% |

### 2.10 Act-1 (사용자 선택: 보강 5건 수정)

| # | 조치 | 위치 |
|---|------|------|
| G-1 | 합성기·슬롯 추출기 테스트가 실제 `compose`·`extract` 흐름에서 가짜 LLM이 받은 config를 검사 | `test_internal_llm_tags.py` |
| G-3 | 메타 테스트를 태그 지점 4곳 전부로 매개변수화(원본엔 참조 있음 + 지우면 없음) | `test_internal_llm_stream_contract.py` |
| G-4 | collect 요약 시 info 로그 `collect_node tables summarized`(표 수·행 수·글자 수, 값 없음) | `collect_pipeline.py` `_table_summary` |
| G-5 | collect 요약 실패 → LLM 압축 폴백, 원천 358행 유지 테스트 | `test_large_table_summary.py` |
| G-8 | Plan v0.2: 보관 위치·FR-03 판정 반영, FR 체크 | `agent-stream-noise-fix.plan.md` |

이월(유지 결정): G-2(AST 방식), G-6(같은 패키지 비공개 함수 공유), G-7(변환 테스트의 라이브러리 비공개 함수).

재계산: Functional 95 → 98 (G-1·4·5 해소), Runtime 88(SC-6 대기) → **Overall 95%** (0.15×100 + 0.25×98 + 0.25×98 + 0.35×88 = 94.8).

SC-6 화면 확인 후(PR #190 머지 `1035f0f`): Runtime 100 → **Overall 99%** (0.15×100 + 0.25×98 + 0.25×98 + 0.35×100 = 99.0). SC 7/7 충족.

## 3. Code Quality

- 함수 40줄 규칙: `collect_node` 40줄(길이 계약 테스트 통과), 신규 함수 모두 25줄 이하.
- ruff: 신규 파일 위반 0. `main.py` E402 1건 증가(기존 import들과 같은 위치).
- 로그에 금액 값 없음(미들웨어 로그 테스트).

## 6. Clean Architecture

- domain `table_summary_policy`는 json·re·dataclasses만 사용(외부 의존 없음).
- infra 생성기는 domain의 `INTERNAL_LLM_TAG`만 import.
- 추출 모듈(`tool_table_sources`)은 미들웨어가 아니라 `tool_result_raw`만 import.

## 9. Next Steps

1. PR #190 머지 → SC-6 화면 확인
2. `/pdca report agent-stream-noise-fix`

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-01 | 첫 분석 — 94%, Minor 8건 |
