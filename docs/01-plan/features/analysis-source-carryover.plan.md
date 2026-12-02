# analysis-source-carryover Planning Document

> **Summary**: 같은 대화에서 후속 요청을 하면 이전 턴의 원천 표(analysis_source)를 줄이지 않은 상태로 이어받아, 엑셀 생성이 "데이터 없음"으로 실패하지 않고 바로 원천 표로 계산하게 한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-02
> **Status**: Draft
> **발견 경위**: excel-number-format 화면 재시연(2026-12-01, 같은 대화에 후속 요청)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 같은 대화에서 후속 요청을 하면 supervisor가 "이전 턴에 위키 표가 있다"고 보고 바로 엑셀을 부르지만, 엑셀 생성기가 읽는 원천(analysis_source)은 매 턴 빈 채로 시작해 "데이터 없음"으로 실패한다. 위키를 다시 열고 엑셀을 다시 만들어 입력 토큰이 85.3k(첫 턴 34.6k)까지 늘었다. |
| **Solution** | 턴이 끝날 때 원천 표를 줄이지 않은 구조(컬럼·행)로 스냅샷에 따로 저장하고, 다음 턴 시작 시 analysis_source로 복원한다. 셀 합이 상한(기본 20만)을 넘으면 저장하지 않고, supervisor 인벤토리에 "엑셀 전 재수집 필요"를 표시한다. |
| **Function/UX Effect** | "달성률 시트만 소수 둘째 자리로 바꿔줘" 같은 후속 요청이 재수집 없이 한 번에 엑셀로 이어진다. |
| **Core Value** | 후속 수정 요청의 실패·재수집이 사라져 응답이 빨라지고 토큰이 줄어든다. 숫자는 이전 턴과 같은 원천 표에서 계산된다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 같은 대화 후속 요청에서 엑셀 생성이 "데이터 없음"으로 한 번 실패하고 재수집해 토큰이 2.5배 든다 |
| **WHO** | 보고 에이전트 사용자(후속 수정 요청), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 이어받은 표가 원천 최신값과 달라짐(사용자가 갱신을 원할 때) ② 대화 메시지 JSON 크기 증가 ③ 같은 origin 의 새 수집과 이전 턴 표가 섞임 ④ 상한 초과 시 기존 실패가 그대로 남음 |
| **SUCCESS** | 같은 대화 후속 요청에서 엑셀 1회 성공(데이터 없음 0회), 숫자 불일치 0, 입력 토큰이 첫 턴 수준 |
| **SCOPE** | idt 백엔드 에이전트 실행 경로(RunAgentUseCase). 스냅샷 저장·복원·인벤토리 표시. 일반 채팅(general_chat)은 제외 |

---

## 1. Overview

### 1.1 Background (코드로 확인한 사실, master `35442c7`)

- 그래프 초기 상태는 매 턴 `"analysis_source": []`다 (`application/agent_builder/supervisor_nodes.py:413`).
- 턴 종료 시 `_collect_snapshot`이 원천을 `render_raw_source`로 **글자로 바꾸고 줄여**(최대 200행, 항목당 6,000자, 합계 8,000자) `conversation_message.analysis_data`(JSON)에 저장한다 (`run_agent_use_case.py:1813`, `domain/conversation/analysis_snapshot_policy.py:89`, `config.py:211-213`).
- 다음 턴에는 `_inject_snapshot_messages`가 최근 2턴 스냅샷을 "[이전 턴 보유]" 검색결과 메시지로 넣는다. supervisor 인벤토리(`supervisor_nodes.py:297-330`)가 이것을 "보유 데이터"로 보여 준다.
- 엑셀 생성 노드는 `state.analysis_source`만 원천으로 쓴다 (`workflow_compiler.py:2726-2732`) → 이전 턴 표가 글로만 있어 "데이터 없음".

### 1.2 Related
- 선행: analysis-data-continuity(스냅샷 재주입), analysis-source-preservation(raw_source 스냅샷), excel-report-pivot-sources(도구 표 원천)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 턴 종료 시 analysis_source 원천 표를 구조(컬럼·행·메타) 그대로 스냅샷에 별도 키로 저장 — 기존 텍스트 스냅샷은 그대로(재주입·인벤토리용)
- [ ] FR-02 대상: analysis_source 전부(도구 표 tool_table·첨부 엑셀 분석 원천)
- [ ] FR-03 용량 상한: 턴당 원천 셀 합 20만(설정값). 넘으면 구조 저장 생략 + 로그
- [ ] FR-04 다음 턴 시작 시 최근 스냅샷의 구조 원천을 initial_state.analysis_source 로 복원(이전 턴 표시 포함). 보관 턴 수는 기존 규칙(최근 2턴)
- [ ] FR-05 같은 origin 이 이번 턴에 다시 수집되면 이번 턴 것이 이전 턴 것을 대체(기존 reducer 규칙)
- [ ] FR-06 supervisor 인벤토리: 이전 턴 원천이 구조로 복원됐는지 여부를 표시 — 복원됐으면 "엑셀로 바로 계산 가능", 상한 초과로 복원 안 됐으면 "엑셀 전 재수집 필요"
- [ ] FR-07 복원 원천은 다음 턴 스냅샷에 다시 저장할 때 중복 누적되지 않음(이번 턴에 쓴 것만 저장 또는 origin 기준 최신 1벌)

### 2.2 Out of Scope
- 일반 채팅(general_chat) 경로
- 원천 최신성 자동 판정(사용자가 "최신으로 다시"라고 하면 supervisor가 재수집 — 현행 판단에 맡김)
- DB 스키마 변경(기존 JSON 컬럼 사용)
- 프론트 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01·02 | 구조 원천 저장(전 원천) | High |
| FR-03 | 셀 상한 설정값 | High |
| FR-04·05 | 다음 턴 복원·origin 대체 | High |
| FR-06 | 인벤토리 표시 | Medium |
| FR-07 | 중복 누적 방지 | Medium |

### 3.2 Non-Functional

| 항목 | 기준 |
|------|------|
| 정확도 | 후속 엑셀 숫자 불일치 0(첫 턴과 같은 원천) |
| 무회귀 | 첫 턴·단일 턴 동작 동일, 기존 텍스트 스냅샷·재주입 동일 |
| 비용 | 같은 대화 후속 요청 입력 토큰이 재수집 경로(85.3k)보다 감소 |
| 안전 | 저장·복원 실패는 답변 흐름을 막지 않음(graceful) |

---

## 4. Success Criteria

- [ ] SC-1 단위: 턴 종료 스냅샷에 구조 원천 저장(컬럼·행 원본 그대로), 상한 초과 시 미저장
- [ ] SC-2 단위: 다음 턴 initial_state.analysis_source 에 이전 턴 원천 복원, 같은 origin 재수집 시 대체
- [ ] SC-3 단위: 인벤토리에 복원 여부 표시(복원/재수집 필요)
- [ ] SC-4 단위: 복원 원천이 다음 스냅샷에 중복 누적되지 않음
- [ ] SC-5 화면: 위키 시연 에이전트 — 새 대화 첫 요청 후 같은 대화 후속 요청 1회 → 엑셀 1회 성공("데이터 없음" 0회), 숫자 불일치 0, 입력 토큰 85.3k 대비 감소
- [ ] SC-6 idt 전체 회귀 신규 실패 0

---

## 5. Risks

| Risk | Mitigation |
|------|------------|
| 이전 턴 표가 원천 최신값과 다름 | 인벤토리에 "이전 턴(질문: …) 원천"으로 출처 표시, 사용자가 최신을 원하면 supervisor가 재수집(기존 판단) |
| JSON 크기 증가 | 셀 상한 20만, 보관 2턴, 상한 초과 시 미저장 |
| origin 충돌 | 기존 merge_analysis_sources 규칙(같은 origin 은 새것으로 교체) |
| 상한 초과 시 기존 실패 | 인벤토리에 "재수집 필요" 표시로 supervisor가 먼저 재수집 |

---

## 6. Impact Analysis

| Resource | Consumers | Impact |
|----------|-----------|--------|
| `conversation_message.analysis_data` JSON | 스냅샷 선별·재주입 | 구조 원천 키 추가(기존 items 그대로) |
| `build_initial_state` | 그래프 | analysis_source 초기값이 비지 않을 수 있음 |
| supervisor 인벤토리 | supervisor LLM | 복원 여부 문구 추가 |
| 엑셀 생성 노드 | 엑셀 | 이전 턴 원천을 그대로 받음(코드 변경 없음 예상) |

---

## 7. Next Steps

1. `/pdca design analysis-source-carryover` — 저장 키·형식, 복원 지점, 인벤토리 문구, 중복 방지 규칙
2. 구현 → 회귀 → 화면(같은 대화 후속 요청)

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-02 | 초안 — 사용자 결정: 원천 표 그대로 이어받기, 모든 원천, 셀 20만·설정값, 검증 단위+화면 같은 대화 후속 |
