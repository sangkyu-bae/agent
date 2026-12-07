# agent-run-memory-extraction Completion Report

> **Feature**: agent-run-memory-extraction
> **Date**: 2026-12-07
> **Plan**: [agent-run-memory-extraction.plan.md](../01-plan/features/agent-run-memory-extraction.plan.md) (v0.2)
> **Design**: [agent-run-memory-extraction.design.md](../02-design/features/agent-run-memory-extraction.design.md) (v0.3, C안)
> **Analysis**: [agent-run-memory-extraction.analysis.md](../03-analysis/agent-run-memory-extraction.analysis.md) (Check 95.6% → Act-1 99.2%)
> **Branch**: `feature/agent-run-memory-extraction` (worktree `../wt/agent-run-memory-extraction`, base 42c55b9a)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 출발점 | 기능 후보 정찰 `docs/proposals/2026-12-05.md` §2-5 — 메모리 자동 추출이 일반 채팅에만 연결돼 있어 성장 로드맵 Phase 3 검증 목표를 주 경로에서 잴 수 없음 |
| 범위 | 백엔드만: 추출 대상 판정(도메인)·에이전트 런 호출 1곳·DI·정밀도 집계 스크립트. 마이그레이션·화면 0 |
| 기간 | 2026-12-07 Plan → Act-1 (하루) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| 일치율 | Check 95.6% → Act-1 99.2% (정적) |
| Success Criteria | 4/5 충족, SC-4(플래그 on 실대화)만 남음 |
| 결함 | Important 2(1건 수정·1건 실측 이월) · Minor 5(4건 수정·1건 이월) |
| 회귀 | 관련 테스트 1,924 passed · 실패 0, 앱 import 정상 |
| 부수 발견 | 일반 채팅의 `source_run_id` 저장 형식 결함(기존), 집계 조인 정렬 규칙·콘솔 인코딩 결함 — 모두 수정 |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| Problem | 부서에 배포한 에이전트와 대화해도 메모리 후보가 쌓이지 않았다. 일반 채팅에서 쌓인 후보도 출처 실행 id 가 잘못된 형식으로 저장돼 실행 기록과 연결되지 않았다 |
| Solution | 에이전트 대화 라우트의 정상 답변 뒤에 일반 채팅과 같은 추출 서비스를 1회 호출한다. 대상 판정은 도메인 순수 함수 하나(대화 라우트·에이전트 사용자 맥락 설정·대화 저장·승인 대기·반복 한도·빈 답변)로 모았다. 경로별 승인률 집계 스크립트를 추가했다 |
| Function UX Effect | 화면 변화 없음. 전역 플래그를 켜면 에이전트 대화 뒤 메모리 화면의 승인 대기 목록에 후보가 생긴다. 에이전트의 "사용자 맥락 사용"을 끄면 주입과 추출이 함께 꺼진다 |
| Core Value | 웹훅·스케줄·시장 분석 같은 외부 발송 경로는 계약 테스트로 추출에서 빠진다. 켤지 판단할 근거(일반 채팅·에이전트 경로별 승인률)를 조회 한 번으로 얻는다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 대화 라우트 정상 턴 kickoff 1회·인자 | ✅ | T-11(인자·이벤트 순서), T-14(execute 중복 없음), W2 |
| SC-2 백그라운드·비정상 턴 6종 0회 | ✅ | T-12, 사용자 맥락 off·대화 미저장·승인 대기·한도 도달(강등·정상 경로 둘 다)·실패·가드 차단 테스트, 계약 W3·W5 |
| SC-3 플래그 off 기본 회귀 0 | ✅ | 관련 1,924 passed |
| SC-4 플래그 on 실대화 → pending 후보 | ❌ | 미실행 — 서버 기동 필요 |
| SC-5 집계 스크립트 경로별 출력·읽기 전용 | ✅ | 로컬 DB 실행, SELECT 전용 테스트, 일반 채팅 경로 집계 정상화(Act-1) |

**충족률: 4/5**

## 1.5 Decision Record Summary

| 결정 | 단계 | 따랐는가 | 결과 |
|---|---|---|---|
| 호출 범위는 `inject_memory` 재사용(대화 라우트만) | Plan | ✅ | 플래그 추가 없이 외부 발송 경로 제외. 계약 W5 로 src 전체 3곳 고정 |
| 비정상 턴 모두 제외 | Plan | ✅ | 승인 대기·한도 도달·가드 차단·실패·취소·대화 미저장·빈 답변 |
| 에이전트별 끄기는 별도 설정 없이 | Plan | ✅ | Design 에서 기존 `include_user_context` 를 따르기로 결정 → 마이그레이션 없이 에이전트별 끄기 가능 |
| 정밀도는 조회 전용 스크립트 | Plan | ✅ | 화면 0 |
| C안: 도메인 순수 판정 + use case 헬퍼 1개 | Design | ✅ | stream() 변경은 호출 1줄, 조건별 표 테스트 |
| 호출 위치는 ANSWER_COMPLETED 이전 | Design | ✅ | 클라이언트가 답변 직후 끊어도 추출이 빠지지 않음 |
| 재개·강등 답변은 추출 안 함(fail-closed) | Act-1 | ✅ | Design v0.3 에 명시 |
| 일반 채팅 저장 형식 결함은 원인·집계 둘 다 수정 | Act-1 (사용자 결정) | ✅ | 새 행은 UUID, 옛 행은 조인에서 UUID 추출 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| 제안 | `docs/proposals/2026-12-05.md` §2-5 |
| Plan | `docs/01-plan/features/agent-run-memory-extraction.plan.md` |
| Design | `docs/02-design/features/agent-run-memory-extraction.design.md` |
| Analysis | `docs/03-analysis/agent-run-memory-extraction.analysis.md` |
| 비전 | `idt/docs/architecture/growing-agent-vision.md` §5 Phase 3 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|---|---|---|
| FR-01 | 정상 답변 저장 뒤 kickoff 1회 | ✅ |
| FR-02 | `inject_memory=False` 호출은 추출 안 함 | ✅ |
| FR-03 | 비정상 턴 제외 | ✅ |
| FR-04 | 추출 서비스 미주입이면 기존 동작 | ✅ |
| FR-05 | 답변 지연·예외 전파 없음 | ✅ |
| FR-06 | 플래그 off 면 no-op | ✅ (기존 서비스) |
| FR-07 | 경로별 상태 건수·승인률 집계(읽기 전용) | ✅ |

### 3.2 Non-Functional Requirements

- 지연: kickoff 는 `create_task` 만 하고 즉시 반환(일반 채팅과 같은 방식, 소비자 태스크 취소와 분리)
- 격리: 판정·인자 구성 예외까지 헬퍼가 잡아 warning 만 남김(T-10)
- 보안: 메모리는 질문자 소유, 후보는 pending(사람 승인 전 주입 안 됨), 추출 LLM 은 보조 LLM 공급자 경유(PII 마스킹)

### 3.3 Deliverables

- `idt/src/domain/memory/run_extraction_policy.py` — `AgentRunMemoryExtractionPolicy.should_extract`
- `idt/src/application/agent_builder/run_agent_use_case.py` — `memory_extractor` 주입, `_maybe_extract_memory`, stream 호출 1줄
- `idt/src/api/main.py` — `memory_extractor=get_memory_extraction_service()`
- `idt/src/application/general_chat/use_case.py` — kickoff 출처 id 를 `run_id.value` 로(기존 결함 수정)
- `idt/scripts/memory_extraction_precision.py` — `python -m scripts.memory_extraction_precision [--days N] [--json]`
- 테스트: 도메인 판정 8, 실행 경로 13, 스크립트 7, 배선 계약 W4·W5, 일반 채팅 출처 id 1

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 | 조건 |
|---|---|---|
| SC-4: `MEMORY_EXTRACTION_ENABLED=true` 로 재기동 → 에이전트 WS 대화 1회 → `source_run_id = ai_run.id` 인 pending 행·스크립트 agent 행 1 이상, 웹훅·스케줄 1회 → 후보 0 | 서버 미기동 | 서버 기동 시 |
| G-7: 답변 끝의 다운로드·이미지 링크가 후보에 섞이는지 | 실측 필요 | SC-4 와 함께 |
| 정밀도 판단(플래그를 운영에서 켤지) | 표본 필요 | 플래그 on 운영 데이터 쌓인 뒤 스크립트로 |
| `workflow_compiler.py:816` 로그 필드도 `str(run_id)` — 표시만 `RunId(value=…)` | 범위 밖(저장·조인 영향 없음) | 로그 정리 작업 때 |

### 4.2 Cancelled/On Hold Items

- 에이전트별 추출 on/off 전용 설정(마이그레이션) — 기존 `include_user_context` 로 대체
- 관리자 대시보드 카드 — 스크립트로 대체

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 100% | 100% |
| Functional | 92% | 99% |
| Contract | 97% | 99% |
| **정적 종합** | **95.6%** | **99.2%** |

### 5.2 Resolved Issues

| # | 심각도 | 내용 | 처리 |
|---|---|---|---|
| G-1 | Important | 일반 채팅이 출처 id 를 `RunId(value='…')` 로 저장 → 집계에서 전부 `unknown` (기존 결함) | `run_id.value` 로 수정 + 옛 형식은 조인에서 UUID 추출(로컬 DB 확인) |
| Do 중 | — | `agent_memory`(0900_ai_ci)·`ai_run`(unicode_ci) 정렬 규칙이 달라 조인 오류 1267 | 조인에 `COLLATE` 명시 + 테스트 |
| Do 중 | — | 출력 문구의 이모지가 Windows 콘솔(cp949)에서 오류 | 이모지 제거 + cp949 인코딩 테스트 |
| G-3 | Minor | 정상 경로 한도 도달 턴 테스트 없음 | 테스트 추가(판정 무력화 시 실패 확인) |
| G-4 | Minor | 계약이 일부 호출자만 검사 | W5: src 전체 `inject_memory=True` 는 대화 라우트 2파일만 |
| G-5·G-6 | Minor | 문서 어긋남 | Plan v0.2·Design v0.3 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 집계 스크립트를 테스트만 하지 않고 로컬 DB 에 직접 실행해, 단위 테스트로는 안 보이는 정렬 규칙·인코딩 결함 2건을 잡았다
- 에이전트별 설정이 필요한지 따질 때 기존 `include_user_context` 를 찾아내 마이그레이션 없이 해결했다
- 새 계약 테스트(W5)는 판정 함수가 실제 호출 3곳을 모두 잡는지 확인한 뒤 추가했다

### 6.2 What Needs Improvement (Problem)

- 일반 채팅의 `str(run_id)` 결함은 기존 테스트가 run_id 를 None 으로만 검사해서 숨어 있었다
- gap-detector 가 턴 한도에 걸려 본문이 잘렸다 — transcript 에서 꺼냈다

### 6.3 What to Try Next (Try)

- 값 객체를 문자열로 넘기는 곳은 `str(...)` 대신 `.value` 를 쓰고, 테스트에서 실제 값 객체를 넣어 형식을 확인한다
- 두 테이블을 조인하는 조회 스크립트는 정렬 규칙을 먼저 확인한다

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 집계·보고 스크립트는 Do 에서 실DB 실행까지를 완료 조건으로 둔다(이번에 결함 2건이 여기서 나왔다)

### 7.2 Tools/Environment

- worktree 에서 `uv sync --frozen` 만으로는 pytest 가 설치되지 않는다 — `--extra dev` 가 필요하다(uv.lock 은 메인에서 복사)

## 8. Next Steps

### 8.1 Immediate

- SC-4 실측(서버 기동 후)
- 커밋·PR(요청 시). 배포는 백엔드만, 마이그레이션 없음. 기본 플래그 off 라 배포만으로는 동작 변화 없음

### 8.2 Next PDCA Cycle

- 플래그 on 운영 표본이 쌓이면 경로별 승인률로 Phase 3 검증 판단 → 낮으면 추출 프롬프트·에이전트별 정책 사이클
- Phase 4 `read_memory`·reflection 은 이 경로의 누적분이 생긴 뒤

## 9. Changelog

### v1.0.0 (2026-12-07)

- 추가: 에이전트 대화 라우트 정상 답변 뒤 메모리 후보 추출(기본 off 플래그 공유), 경로별 정밀도 집계 스크립트
- 수정: 일반 채팅 메모리 후보의 출처 실행 id 저장 형식(`RunId(value='…')` → UUID)

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-07 | 완료 보고서 | 배상규 |
