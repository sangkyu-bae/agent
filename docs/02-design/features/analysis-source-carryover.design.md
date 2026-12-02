# analysis-source-carryover Design Document

> **Summary**: 턴 종료 스냅샷에 원천 표(analysis_source)를 구조 그대로 `sources` 키로 저장하고(셀 상한 이내), 다음 턴 시작 시 가장 최근 스냅샷의 `sources`를 초기 state의 analysis_source로 복원한다. supervisor 인벤토리에 복원된 원천 표와 상한 초과로 복원 못 한 경우를 표시한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-02
> **Status**: Draft
> **Planning Doc**: [analysis-source-carryover.plan.md](../../01-plan/features/analysis-source-carryover.plan.md)
> **기준 코드**: master `35442c7`, worktree `wt/analysis-source-carryover` (branch `fix/analysis-source-carryover`)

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

### 1.1 Design Goals

1. 후속 턴의 엑셀 생성은 이전 턴과 **같은 원천 표**(행 전부)로 계산한다.
2. 첫 턴·단일 턴·스냅샷 정책 미주입 경로는 지금과 같다.
3. 저장·복원 실패나 상한 초과는 답변 흐름을 막지 않는다.

### 1.2 코드로 확인한 사실

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | 그래프 초기 state 는 `"analysis_source": []` | `supervisor_nodes.py:413` `build_initial_state` | 인자 `analysis_source` 추가(기본 None → []) |
| F-2 | 스냅샷은 `{"version","question","items"}` dict, `conversation_message.analysis_data` JSON 컬럼 | `analysis_snapshot_policy.py:45-87`, `models/conversation.py:32` | `sources`·`sources_omitted` 키 추가(DB 스키마 무변경) |
| F-3 | 엔티티는 `analysis_data`에 items 가 없으면 거부 | `entities.py:70-71` | 원천이 있으면 raw_source 텍스트 item 이 항상 생기므로 스냅샷이 None 이 되는 일은 없음. `sources` 만 있는 스냅샷은 만들지 않음 |
| F-4 | `_build_messages`가 `existing`(세션 메시지)을 읽고 재주입한다. 호출처는 `_prepare_graph` 하나 | `run_agent_use_case.py:1085, 1891-1921` | 같은 `existing`에서 원천을 꺼내도록 반환값 확장 |
| F-5 | 엑셀 노드는 `state.analysis_source`만 원천으로 씀 | `workflow_compiler.py:2726-2732` | 엑셀 코드 변경 없음 |
| F-6 | `merge_analysis_sources`는 같은 origin 을 새 것으로 교체 | `supervisor_state.py:8-20` | 이번 턴 재수집 시 이전 턴 원천이 자동 교체됨(FR-05) |
| F-7 | 인벤토리 블록은 검색결과 메시지만 본다 | `supervisor_nodes.py:315-335` `_render_data_context_block` | analysis_source 의 이전 턴 원천을 함께 표시 |

---

## 2. Architecture Options

| Criteria | A: 최소 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| Approach | 유스케이스 안에서 직접 저장·복원 | 원천 전용 테이블·리포지토리 포트 | domain 정책 함수 + 유스케이스 배선 |
| New Files | 0 | 4+ (마이그레이션 포함) | 0 |
| Modified Files | 3 | 8+ | 5 |
| Risk | 규칙이 application에 섞임 | 배포 부담 | 낮음 |

**Selected**: **C** — 사용자 선택(2026-12-02).

### 2.1 Flow

```
턴 N 종료
  _collect_snapshot(request, final_messages, analysis_source)
    items (기존: 검색결과·raw_source 텍스트)
    policy.attach_sources(snapshot, analysis_source)
      셀 합 ≤ 상한 → snapshot["sources"] = [entry(정규화)...]
      셀 합 > 상한 → snapshot["sources_omitted"] = {"cells": N}
  → conversation_message.analysis_data 저장

턴 N+1 시작
  _build_messages → (messages, existing)   ※ 반환 확장
  policy.latest_sources(existing) → [entry...] (+ 표시: carried_from)
  build_initial_state(..., analysis_source=prior)
  supervisor 인벤토리: [이전 턴 원천 표] origin·시트·행 수 — "엑셀로 바로 계산 가능"
                      (sources_omitted 이면 "원천 표 미보관 — 엑셀 전 재수집 필요")
  엑셀 노드: state.analysis_source 그대로 사용
```

---

## 3. Data Model

### 3.1 스냅샷 확장

```json
{
  "version": 1,
  "question": "...",
  "items": [ ... 기존 ... ],
  "sources": [
    {"origin": "wiki_read_worker", "kind": "raw_source", "source_type": "tool_table",
     "excel": {"filename": "...", "sheets": {"표1": {"columns": [...], "data": [{...}], "row_count": 144, "truncated": false}}}}
  ],
  "sources_omitted": {"cells": 250000}
}
```

- `sources` 는 analysis_source 항목을 **그대로** 담되, 복원 표시 키(`carried_from`)는 저장 전에 제거한다.
- `sources` 와 `sources_omitted` 는 둘 중 하나만 존재. 원천이 없으면 둘 다 없음.

### 3.2 domain 정책 (AnalysisSnapshotPolicy 추가)

```python
def __init__(..., source_max_cells: int = 200_000)  # 기존 인자 뒤에 추가

@staticmethod
def count_cells(sources: list[dict]) -> int
    """시트별 len(data) × len(columns) 합."""

def attach_sources(self, snapshot: dict | None, sources: list[dict]) -> dict | None
    """snapshot 에 sources 또는 sources_omitted 를 붙인 새 dict. snapshot None 이면 None."""

def latest_sources(self, messages: list[ConversationMessage]) -> tuple[list[dict], dict | None]
    """가장 최근 assistant 스냅샷 1건 기준 (sources, omitted 정보).
    sources 각 항목에 carried_from = snapshot.question 을 붙여 돌려준다."""
```

- 복원은 **가장 최근 스냅샷 1건**만 본다(2턴 누적 병합 없음). 그 스냅샷의 sources 는 이미 그 턴의 작업 원천 전체(이전 턴에서 이어받은 것 포함, F-6로 origin 중복 없음)라 FR-07 중복 누적이 생기지 않는다.
- 최근 스냅샷에 sources·omitted 둘 다 없으면 ([], None).

---

## 4. 변경 명세

| # | 위치 | 변경 |
|---|------|------|
| C-1 | `domain/conversation/analysis_snapshot_policy.py` | §3.2 함수 3개 + 생성자 인자 |
| C-2 | `src/config.py` | `analysis_snapshot_source_max_cells: int = 200_000` |
| C-3 | `src/api/main.py` `_make_analysis_snapshot_policy` | 새 설정 주입 |
| C-4 | `run_agent_use_case._collect_snapshot` | `build_snapshot` 결과에 `attach_sources(snapshot, analysis_source)` |
| C-5 | `run_agent_use_case._build_messages` | 반환을 `(messages, prior_sources, omitted)`로 확장(내부 헬퍼로 분리해 40줄 유지). 정책 미주입·세션 없음이면 ([], None) |
| C-6 | `run_agent_use_case._prepare_graph` | `build_initial_state(..., analysis_source=prior_sources)`, omitted 정보는 state 키 `carried_sources_omitted`(dict|None)로 |
| C-7 | `supervisor_nodes.build_initial_state` | 인자 `analysis_source: list | None = None`, `carried_sources_omitted: dict | None = None` |
| C-8 | `supervisor_state.SupervisorState` | `carried_sources_omitted: dict | None` 키 추가 |
| C-9 | `supervisor_nodes._render_data_context_block` | analysis_source 의 `carried_from` 항목을 "[이전 턴 원천 표]" 줄로, omitted 면 재수집 안내 줄. 둘 다 없으면 기존과 동일 문자열 |
| C-10 | 저장 시 `carried_from` 제거 | `attach_sources` 안에서 |

인벤토리 문구(C-9):

```
[이전 턴 원천 표]
- wiki_read_worker: 표1 144행×5열 (원 질문: "...") — 엑셀 생성 워커가 이 표로 바로 계산할 수 있습니다. 새로 조회하지 않아도 됩니다.
(omitted 일 때) - 이전 턴 원천 표는 크기 상한으로 보관되지 않았습니다. 엑셀이 필요하면 먼저 원천을 다시 수집하세요.
```

사용자가 "최신으로 다시" 등 갱신을 요청하면 supervisor가 재수집한다(현행 판단, 문구에 "최신 값이 필요하면 다시 수집" 한 줄 포함).

---

## 5. UI/UX

변경 없음. 같은 대화 후속 요청의 엑셀이 바로 만들어진다.

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 셀 상한 초과 | sources 미저장, sources_omitted 기록, info 로그 |
| E-2 | 복원 중 형식 오류(옛 스냅샷·손상) | 해당 항목 버림, 경고 로그, 빈 원천으로 계속 |
| E-3 | 정책 미주입 | 지금처럼 아무것도 안 함 |
| E-4 | 세션 없음(첫 대화) | 복원 없음 |

## 7. Security

원천 표는 이미 같은 사용자의 같은 세션 메시지에 텍스트로 저장되던 데이터다. 세션 소유자 조회(`find_by_session(user_id, session_id)`)를 그대로 쓰므로 다른 사용자 원천이 섞이지 않는다.

---

## 8. Test Plan

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | `count_cells` | 시트 2개(144×5, 10×3) | 750 |
| T-2 | `attach_sources` | 상한 이내 | `sources` 원본 동일(carried_from 제거), omitted 없음 |
| T-3 | `attach_sources` | 상한 초과 / 원천 없음 / snapshot None | omitted 기록 / 키 없음 / None |
| T-4 | `latest_sources` | 최근 스냅샷에 sources, 이전 스냅샷에도 sources | 최근 것만, carried_from=질문 |
| T-5 | `latest_sources` | 최근이 omitted / 키 없음 / 손상 항목 | ([], omitted) / ([], None) / 손상 제외 |
| T-6 | `build_initial_state` | analysis_source 인자 | state 에 반영, 기본 [] |
| T-7 | 유스케이스 | 세션 메시지에 sources 가 있는 스냅샷 → `_prepare_graph` 초기 state | analysis_source 복원 |
| T-8 | 유스케이스 | 턴 종료 저장 | analysis_data.sources 저장, carried_from 없음 |
| T-9 | reducer | 이전 턴 원천 + 같은 origin 새 수집 | 새 것만 |
| T-10 | 인벤토리 | carried 원천 있음 / omitted / 둘 다 없음 | 원천 표 줄 / 재수집 안내 / 기존 문자열 동일 |
| T-11 | 무회귀 | 정책 미주입·세션 없음 | 지금과 같음 |

화면(SC-5): 위키 시연 에이전트, **새 대화** 첫 요청 → 같은 대화 후속("달성률 시트 소수 둘째 자리로 다시") → 엑셀 1회 성공·"데이터 없음" 0회·verify.py 불일치 0·입력 토큰 기록.

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| 셀 계산·저장 판정·최근 원천 선택 | Domain | `domain/conversation/analysis_snapshot_policy.py` |
| 저장·복원 배선 | Application | `run_agent_use_case.py` |
| 초기 state·인벤토리 | Application | `supervisor_nodes.py`, `supervisor_state.py` |
| 설정·주입 | Config / API | `config.py`, `main.py` |

## 10. Coding Convention

함수 40줄·중첩 2단계, domain 순수, 로그에 원천 값 금지(셀 수·origin 만). ruff 신규 위반 0.

---

## 11. Implementation Guide

### 11.1 Order

1. [ ] domain 정책 함수 3개 + 설정 (T-1~T-5)
2. [ ] build_initial_state·state 키 (T-6, T-9)
3. [ ] 유스케이스 저장·복원 배선 (T-7, T-8, T-11)
4. [ ] 인벤토리 문구 (T-10)
5. [ ] 전체 회귀 → 화면

### 11.3 Session Guide

| Module | Scope Key | Description | Turns |
|--------|-----------|-------------|:-----:|
| 정책·state | `module-1` | domain 정책 + 설정·주입 + build_initial_state·state 키 (T-1~T-6, T-9) | 20 |
| 배선·인벤토리 | `module-2` | 유스케이스 저장·복원 + 인벤토리 (T-7, T-8, T-10, T-11) | 25 |
| 검증 | `module-3` | 전체 회귀 + 화면(새 대화 → 후속) | 15 |

| Session | Scope |
|---------|-------|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3` → analyze |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-02 | 초안 — C안, 최근 스냅샷 1건 복원, sources/sources_omitted 키 | 배상규 |
