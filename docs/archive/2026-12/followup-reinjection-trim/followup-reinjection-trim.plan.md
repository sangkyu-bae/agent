# followup-reinjection-trim Planning Document

> **Summary**: 같은 대화 후속 턴에서 이전 턴 원천 표가 구조로 복원됐으면, 같은 원천의 글자 사본(표 행 전부)을 매 LLM 호출에 다시 넣지 않고 머리글·열·앞 5행으로 줄인다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **발견 경위**: analysis-source-carryover 이월 — 후속 턴 입력이 첫 턴보다 큼(archive 2026-12 _INDEX)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 같은 대화 후속 턴은 LLM 호출 하나하나가 첫 턴보다 2~4k 토큰 크다(첫 supervisor 호출 3.4k → 7.6k). 이전 턴 원천 표를 글자로 다시 넣은 메시지(144행 CSV 3,405자)가 대화 메시지에 들어가 supervisor·final_answer·환각 검사의 모든 호출에 반복되기 때문이다. |
| **Solution** | 이전 턴 원천이 구조(`analysis_source`)로 복원된 origin 은 재주입 글자 사본을 `머리글 + 열 이름 + 앞 5행 + "전체 표는 엑셀 생성 단계에 구조로 전달됨"`으로 줄인다. 구조 원천이 없으면(상한 초과·옛 대화) 지금처럼 전부 넣는다. supervisor 안내에 "표의 값이 필요하면 원천을 다시 읽거나 계산 워커를 쓴다"를 둔다. |
| **Function/UX Effect** | 같은 대화의 엑셀 재생성 요청은 같은 결과를 더 적은 토큰으로 낸다. 이전 표의 값을 묻는 질문은 도구 호출이 1회 늘 수 있지만 LLM 이 긴 표를 암산하지 않는다. |
| **Core Value** | 후속 수정 요청의 비용을 첫 턴 수준으로 낮춘다. 숫자는 계속 구조 원천에서 계산된다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 후속 턴 LLM 호출마다 이전 표 전체 글자 사본이 반복돼 호출당 입력이 첫 턴의 약 2배 |
| **WHO** | 보고 에이전트 사용자(후속 수정 요청), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 이전 표의 값을 묻는 질문에 바로 답하지 못함(재수집·계산 필요) ② 구조 원천이 없는데 줄여서 데이터 유실 ③ 줄인 사본이 다음 턴 스냅샷으로 다시 저장돼 원본이 사라짐 ④ 다른 재주입 항목(검색 결과 등)까지 줄임 |
| **SUCCESS** | 후속 턴 첫 supervisor 호출 입력이 첫 턴 대비 +1.5k 이내, 엑셀 재생성 숫자 불일치 0, 값 질문 정답 |
| **SCOPE** | idt 백엔드 `RunAgentUseCase` 재주입·supervisor 안내. 스냅샷 저장 형식·엑셀 노드·프론트·DB 변경 없음 |

---

## 1. Overview

### 1.1 Background (코드·DB 로 확인한 사실, master `10b2c3e`)

- 측정(세션 `07fca3c8…`): 첫 턴 10회 33.1k, 후속 턴 7회 42.7k. 호출별로 supervisor 3.4k→7.6k, final_answer 2.3~3.3k→5.0~5.8k, 환각 검사 3.2k→5.4k.
- 재주입: `_inject_snapshot_messages`(`run_agent_use_case.py:1877`)가 최근 스냅샷(`select_recent`, 최근 2턴)의 모든 item 을 검색결과 규약 AIMessage 로 새 user 직전에 넣는다. raw_source item 은 `render_raw_source` 로 만든 CSV(최대 200행·6,000자).
- 스냅샷 881 의 raw_source item 은 3,405자(144행), `sources`(구조 원천)도 함께 저장됨.
- analysis-source-carryover 로 같은 원천이 `analysis_source` 로 복원되고, supervisor 인벤토리에 `[이전 턴 원천 표]` 줄이 있다. 엑셀 노드는 구조 원천만 쓴다.
- 재주입 메시지는 final_answer 에서 `[수집된 검색 결과]` 블록으로 들어가 환각 검사 근거가 된다.

### 1.2 Related
- 선행: analysis-data-continuity(재주입), analysis-source-preservation(raw_source), analysis-source-carryover(구조 원천 복원)

---

## 2. Scope

### 2.1 In Scope
- [ ] FR-01 재주입 시, 이번 턴에 구조로 복원된 원천(`carried` sources)과 origin 이 같은 raw_source item 은 줄인 본문으로 넣는다
- [ ] FR-02 줄인 본문: 원천 머리글(`[원천 데이터: …]`, `# 시트 … (N행 × M열)`), 열 이름 줄, 앞 5행, 안내 1줄("전체 N행은 엑셀 생성 단계에 구조로 전달됩니다. 값이 필요하면 원천을 다시 읽거나 계산 워커를 쓰세요")
- [ ] FR-03 구조 원천이 없는 경우(상한 초과 `sources_omitted`, 옛 대화, 정책 미주입)는 지금과 같음
- [ ] FR-04 raw_source 가 아닌 재주입 item(검색 결과 등)은 지금과 같음
- [ ] FR-05 스냅샷 저장은 지금과 같음 — 저장되는 raw_source 본문은 이번 턴 `analysis_source` 에서 새로 렌더하므로 줄인 사본이 저장되지 않음(확인 항목)
- [ ] FR-06 supervisor 인벤토리 `[이전 턴 원천 표]` 안내에 "표의 개별 값이 필요하면 원천을 다시 읽거나 계산 워커를 쓴다" 추가
- [ ] FR-07 앞 5행 수는 설정값(`analysis_snapshot_carried_preview_rows`, 기본 5)

### 2.2 Out of Scope
- 이전 질문·답변 본문 축소, 대화 요약 정책 변경
- 환각 검사 재시도 횟수 조정
- 노드별 메시지 분리 전달
- 일반 채팅 경로

---

## 3. Requirements

| ID | 요구 | Priority |
|----|------|:--------:|
| FR-01·02 | 구조 복원된 origin 의 raw_source 재주입 축소 | High |
| FR-03·04 | 구조 없음·비 raw 항목은 무변경 | High |
| FR-05 | 저장 무변경(줄인 사본 비저장) | High |
| FR-06 | 값 질문 안내 | Medium |
| FR-07 | 미리보기 행 수 설정값 | Low |

### 3.1 Non-Functional
- LLM 호출 추가 없음, 함수 40줄, ruff 신규 위반 0, domain 순수

---

## 4. Success Criteria

- [ ] SC-1 단위: 구조 복원된 origin 의 raw_source 재주입 본문이 머리글·열·앞 5행·안내로 줄어듦
- [ ] SC-2 단위: 구조 원천 없음(omitted·옛 대화·정책 미주입)·비 raw 항목은 재주입 본문 동일
- [ ] SC-3 단위: 다음 턴 스냅샷의 raw_source 본문은 전체(줄인 사본 아님)
- [ ] SC-4 단위: 인벤토리 안내 문구
- [ ] SC-5 화면①: 위키 시연 에이전트 새 대화 → 같은 대화 엑셀 재생성 → 엑셀 1회 성공·불일치 0, 후속 첫 supervisor 호출 입력이 첫 턴 첫 호출 대비 +1.5k 이내, 후속 턴 합계 입력 감소(42.7k 대비)
- [ ] SC-6 화면②: 같은 대화 값 질문("강남 지점 예금 실적 합계는?") → 정답, 경로(재수집/계산) 기록
- [ ] SC-7 idt 전체 회귀 신규 실패 0

---

## 5. Risks and Mitigation

| Risk | 대응 |
|------|------|
| 값 질문에 바로 답 못 함 | FR-06 안내 + SC-6 실측. 앞 5행으로 형식은 보임 |
| 구조 없는데 축소 | 이번 턴 복원 origin 집합에 있을 때만 축소(FR-01·03) |
| 줄인 사본 재저장 | 저장은 `analysis_source` 렌더 경로(FR-05·SC-3) |
| 다른 항목 축소 | kind == raw_source 만(FR-04) |
| 최근 2턴 재주입에서 같은 origin 2개 | 둘 다 축소(같은 원천은 구조 1벌로 충분) — Design 에서 확정 |

## 6. Impact Analysis

| 파일 | 변경 |
|------|------|
| `domain/conversation/analysis_snapshot_policy.py` | 축소 렌더 함수 |
| `application/agent_builder/run_agent_use_case.py` | 재주입 시 복원 origin 전달 |
| `application/agent_builder/supervisor_nodes.py` | 인벤토리 안내 1줄 |
| `config.py`, `api/main.py` | 미리보기 행 수 설정 |

## 7. Architecture Considerations
- domain 정책 함수 + 유스케이스 배선(이전 사이클과 같은 패턴). 상세는 Design.

## 8. Convention Prerequisites
- TDD, 함수 40줄, domain 순수.

## 9. Next Steps
- `/pdca design followup-reinjection-trim`

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 머리글+열+앞 5행, 값 질문은 재수집·계산, 단위+화면 2가지 | 배상규 |
