# analysis-source-carryover Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 화면 실측
>
> **Project**: sangplusbot (idt 백엔드)
> **Analyst**: 배상규
> **Date**: 2026-12-02
> **Design Doc**: [analysis-source-carryover.design.md](../02-design/features/analysis-source-carryover.design.md)
> **대상 코드**: master `b9b99ba` (PR #201, 커밋 `d1b8d09`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 같은 대화 후속 요청에서 엑셀 생성이 "데이터 없음"으로 한 번 실패하고 재수집해 토큰이 2.5배 든다 |
| **WHO** | 보고 에이전트 사용자(후속 수정 요청), P2 에이전트 소유자(토큰 비용) |
| **RISK** | ① 이어받은 표가 원천 최신값과 달라짐 ② 대화 메시지 JSON 크기 증가 ③ 같은 origin 의 새 수집과 이전 턴 표가 섞임 ④ 상한 초과 시 기존 실패가 그대로 남음 |
| **SUCCESS** | 같은 대화 후속 요청에서 엑셀 1회 성공(데이터 없음 0회), 숫자 불일치 0, 입력 토큰이 첫 턴 수준 |
| **SCOPE** | idt 백엔드 에이전트 실행 경로(RunAgentUseCase). 스냅샷 저장·복원·인벤토리 표시. 일반 채팅 제외 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural (C-1~C-10 위치·시그니처) | 100% | 10/10 |
| Functional (E-1~E-4, T-1~T-11 동작) | 96% | 25항목 중 로그 2건 부분 구현(각 0.5) |
| Contract (API·DB 스키마) | 100% | 변경 없음(설계와 같음). `analysis_data` JSON 키만 추가 |
| Runtime (단위·화면·전체 회귀) | 100% | 단위 23건 통과, SC-5 화면 통과, 전체 회귀 신규 실패 0 |
| **Overall** | **99.0%** | 15 + 24 + 25 + 35 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 구조 원천 저장, 상한 초과 시 미저장 | ✅ | `analysis_snapshot_policy.py:226-237` `attach_sources`, T-2·T-3·T-8 |
| SC-2 | 다음 턴 복원, 같은 origin 재수집 시 대체 | ✅ | `run_agent_use_case._carried_sources` → `build_initial_state(analysis_source=…)`, T-7·T-9 |
| SC-3 | 인벤토리에 복원/재수집 필요 표시 | ✅ | `supervisor_nodes._render_carried_sources`, T-10 |
| SC-4 | 다음 스냅샷에 중복 누적 없음 | ✅ | 최근 스냅샷 1건만 복원 + reducer origin 교체 + 저장 시 `carried_from` 제거(T-4·T-8·T-9) |
| SC-5 | 화면: 후속 요청 엑셀 1회 성공·불일치 0·토큰 감소 | ✅ | 세션 `5527b04e…` 턴 3: supervisor 가 재수집 없이 excel_export 직행, 1회 성공, verify.py 불일치 0, 달성률 `#,##0.00`, 입력 85.3k → 43.6k |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,457 통과 / 55 실패 = master 상시 54 + 메인 `.env` ES 계정 1 |

Context Anchor 의 "입력 토큰이 첫 턴 수준"은 **부분 달성**: 후속 43.6k, 첫 턴 27.1k. 차이 16.5k 는 이전 대화 본문과 "[이전 턴 보유]" 재주입 텍스트(기존 기능)다. Plan SC-5 기준(85.3k 대비 감소)은 충족.

---

## 3. 설계 대조 (Design §4, §6, §8)

| # | 설계 | 구현 | 상태 |
|---|------|------|:----:|
| C-1 | 정책 함수 3개 + 생성자 인자 | `count_cells`·`attach_sources`·`latest_sources`, `source_max_cells=200_000` | ✅ |
| C-2 | 설정 `analysis_snapshot_source_max_cells` | `config.py:215` | ✅ |
| C-3 | main 주입 | `_make_analysis_snapshot_policy` | ✅ |
| C-4 | `_collect_snapshot` 에서 attach | `run_agent_use_case.py:1840-1844` | ✅ |
| C-5 | `_build_messages` 반환 확장(헬퍼 분리) | `_build_turn_context` 신설, `_build_messages` 는 래퍼로 유지 | ✅ (기존 호출처 무변경 — 설계보다 안전) |
| C-6 | `_prepare_graph` 배선 | `analysis_source=carried, carried_sources_omitted=…` | ✅ |
| C-7 | `build_initial_state` 인자 2개 | 기본 None → `[]`/None | ✅ |
| C-8 | state 키 `carried_sources_omitted` | `supervisor_state.py:122` | ✅ |
| C-9 | 인벤토리 문구 | `[이전 턴 원천 표]` + "바로 계산 / 최신 값이면 다시 수집" / 상한 초과 안내 | ✅ |
| C-10 | 저장 시 `carried_from` 제거 | `attach_sources` 안 | ✅ |
| E-1 | 상한 초과 시 info 로그 | `sources_omitted` 기록은 함, **로그 없음** | ⚠️ |
| E-2 | 손상 항목 버림 + 경고 로그 | 버림은 함(`_is_source_entry`), **항목 단위 경고 로그 없음**(예외 경로만 warning) | ⚠️ |
| E-3 | 정책 미주입 시 무동작 | `_carried_sources` 첫 분기, T-11 | ✅ |
| E-4 | 세션 없음 시 복원 없음 | `_build_turn_context` 첫 분기, T-11 | ✅ |
| T-1~T-11 | 테스트 계획 | 두 파일 23건 모두 존재·통과 | ✅ |

### 3.1 결정 기록 대조

| 결정 | 출처 | 준수 |
|------|------|:----:|
| 원천 표 구조 그대로 이어받기 | Plan Q&A | ✅ |
| 모든 원천(tool_table·첨부 엑셀) | Plan FR-02 | ✅ `analysis_source` 전체를 저장 |
| 셀 20만·설정값 | Plan FR-03 | ✅ |
| C안(domain 정책 + 유스케이스 배선) | Design §2 | ✅ 신규 파일 0, 수정 5 |
| 최근 스냅샷 1건만 복원 | Design §3.2 (Plan FR-04 "최근 2턴"에서 좁힘) | ✅ 설계대로. FR-07 중복 방지를 구조로 보장 |

---

## 4. Gap 목록

| ID | 심각도 | 내용 | 제안 |
|----|:------:|------|------|
| G-1 | Minor | E-1 상한 초과 info 로그 없음 — 운영에서 "왜 이어받지 못했나"를 로그로 못 찾음 | `_collect_snapshot` 에서 `sources_omitted` 가 붙으면 `info("analysis sources omitted", cells=N)` |
| G-2 | Minor | E-2 손상 항목을 조용히 버림 | `_carried_sources` 에서 원본 개수 대비 복원 개수가 줄면 `warning(dropped=k)` (domain 은 순수 유지) |

Critical·Important: **없음**.

---

## 5. 함께 확인한 결함 (이번 기능 범위 밖)

### F-1 후속 턴 최종 답변에서 새 엑셀 다운로드 링크 누락 — Important

- **사실**: 세션 `5527b04e…` 턴 4 저장 답변(id 879)에 다운로드 링크가 없다. 같은 런의 `excel_export_worker` 단계 출력에는 `다운로드: [2026년_상반기_영업_실적_분석.xlsx](/api/v1/document-extractor/files/606201f2…)`가 있다. 사용자는 새 파일을 내려받을 수 없다.
- **원인**: final_answer 노드는 워커 출력을 `[워커 작업 결과]` 블록으로 LLM 에 넘길 뿐, 링크를 답변에 남기는 결정적 보장이 없다(`workflow_compiler.py:1920-2043`). 이미지만 `append_generated_images` 로 사후 보정한다(`run_agent_use_case.py:1543, 2138`). 엑셀·문서·발표자료 링크(`workflow_compiler.py:2548, 2779, 2994, 3449`)는 보정 대상이 아니다. 이번 사례는 파일명이 첫 턴과 같아 LLM 이 "이미 안내한 링크"로 보고 생략한 것으로 보인다.
- **이번 기능과의 관계**: 이어받기 자체가 만든 결함은 아니다. 다만 같은 대화 후속 요청(같은 파일명 재생성)이 쉬워지면서 드러나기 쉬워졌다.
- **제안**: 이미지 보정과 같은 방식으로, 이번 턴 워커 출력의 `/api/v1/document-extractor/files/{id}` 링크 중 답변에 없는 것을 답변 끝에 덧붙인다(LLM 호출 추가 없음). 별도 fix 사이클(`answer-download-link-guard` 가칭) 권장.

### 관찰

- 이어받은 원천은 매 턴 스냅샷에 다시 저장된다(사용하지 않은 턴도). 설계 의도(§3.2)이며 상한 20만 셀로 크기가 묶인다. RISK ② 는 상한으로 관리됨.

---

## 6. Act-1 (2026-12-03)

| ID | 수정 | 근거 |
|----|------|------|
| G-1 | 상한 초과 시 `info("analysis sources omitted", cells=N)` | `run_agent_use_case._attach_carried_sources`, `TestOperationalLogs` 2건 |
| G-2 | 복원 중 버린 항목이 있으면 `warning("carried sources dropped", dropped, restored)` — 값은 남기지 않음 | `run_agent_use_case._carried_sources`, domain `latest_snapshot` 공개(순수 유지), `TestOperationalLogs` 1건 |

- 테스트: 기능 3파일 30건 통과, 관련 회귀(agent_builder·conversation) 1,646 통과 / 1 실패 — `test_create_agent_degraded_gate::test_gate_rejection_maps_to_422` 는 master 에서도 실패(무관).
- ruff: 수정 파일 위반 수 HEAD 와 같음(신규 0).
- 재계산: Functional 100% → **Overall 100%**.

## 7. 결론

Match Rate **99.0%** (≥ 90%). 설계 항목은 로그 2건(G-1·G-2, Minor) 외 모두 구현됐고, SC-1~SC-6 충족. 범위 밖 결함 F-1(다운로드 링크 누락)은 사용자 영향이 커 별도 사이클을 권장한다.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-02 | 초안 — 99.0%, G-1·G-2 Minor, F-1 별도 결함 | 배상규 |
| 0.2 | 2026-12-03 | Act-1 — G-1·G-2 로그 추가, 100% | 배상규 |
