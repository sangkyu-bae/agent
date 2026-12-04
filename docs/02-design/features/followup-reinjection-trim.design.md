# followup-reinjection-trim Design Document

> **Summary**: 후속 턴 재주입에서, 이번 턴에 구조로 복원된 origin 의 raw_source 항목은 구조 원천으로 만든 짧은 미리보기(머리글·열·앞 5행·안내)로 바꾸고, 같은 origin 은 최신 1개만 남긴다. domain 정책 함수 + 유스케이스 배선(C안).
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **Planning Doc**: [followup-reinjection-trim.plan.md](../../01-plan/features/followup-reinjection-trim.plan.md)
> **기준 코드**: master `10b2c3e`, worktree `wt/followup-reinjection-trim` (branch `fix/followup-reinjection-trim`)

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

### 1.1 Design Goals

1. 구조 원천이 복원된 origin 의 원천 글자 사본만 짧게 바꾼다. 나머지 재주입은 바이트 단위로 같다.
2. 미리보기는 저장된 글자가 아니라 **복원된 구조 원천**에서 렌더한다(문자열 형식에 의존하지 않음).
3. 다음 턴 스냅샷은 지금처럼 이번 턴 `analysis_source` 에서 전체를 렌더해 저장한다.

### 1.2 코드로 확인한 사실

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | 재주입은 `_conversation_messages` 끝의 `_inject_snapshot_messages(existing, messages)` 한 곳 | `run_agent_use_case.py:1969-1986, 1877-1901` | 복원 origin 집합을 인자로 추가 |
| F-2 | `_build_turn_context` 는 메시지를 먼저 만들고 그 뒤 `_carried_sources(existing)` 를 부른다 | `run_agent_use_case.py:1917-1943` | 순서를 바꿔 원천을 먼저 꺼낸 뒤 메시지 빌드에 넘김 |
| F-3 | raw_source 본문은 `render_raw_source(excel)` — 시트마다 머리글·열·최대 200행, 6,000자 절단 | `analysis_snapshot_policy.py:94-129` | `max_rows` 인자를 추가해 미리보기에 재사용 |
| F-4 | 재주입 본문 = `REINJECTED_MARKER (질문: …)\n` + item content | `render_reinjection_body` | 마커·질문 줄은 유지(재캡처 제외·질문 추출이 그대로 동작) |
| F-5 | 스냅샷 수집은 재주입 메시지를 제외하고, raw_source 는 `analysis_source` 에서 새로 렌더 | `_collect_snapshot`, `is_reinjected` | 줄인 사본은 저장되지 않음(FR-05) |
| F-6 | `select_recent` 는 최근 2개 스냅샷을 오래된 것→최신 순으로 반환 | `analysis_snapshot_policy.py:131-157` | 같은 origin raw 는 최신 스냅샷 것만 미리보기로 남기고 이전 것은 뺀다 |
| F-7 | 인벤토리 안내는 `_render_carried_sources` 의 guide 문자열 | `supervisor_nodes.py` | 값 질문 안내 한 문장 추가 |

---

## 2. Architecture Options

| Criteria | A: 최소 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| Approach | 저장 글자 줄 자르기(application) | 재주입 계획 값 객체·정책 클래스 신설 | domain 미리보기 함수 + 재주입에 복원 origin 전달 |
| New Files | 0 | 2+ | 0 |
| Modified Files | 1 | 4+ | 5 |
| Risk | 문자열 형식 의존 | 범위 큼 | 낮음 |

**Selected**: **C** — 사용자 선택(2026-12-03).

### 2.1 Flow

```
_build_turn_context
  existing = find_by_session(...)  (차단 턴 제외)
  sources, omitted = _carried_sources(existing)          ← 먼저
  messages = _conversation_messages(existing, query, ..., carried=sources)
    ... 히스토리 메시지 + user
    _inject_snapshot_messages(existing, messages, carried=sources)
      carried_by_origin = {src.origin: src}
      for snap in select_recent(existing):     (오래된 → 최신)
        for item in snap.items:
          raw 이고 origin ∈ carried:
             최신 스냅샷이 아니면 → 건너뜀
             최신이면 → 본문 = policy.render_carried_preview(carried_by_origin[origin])
          그 외 → 지금과 같음
```

---

## 3. Module Spec

### 3.1 domain `AnalysisSnapshotPolicy`

```python
def __init__(..., carried_preview_rows: int = 5)

def render_raw_source(self, excel: dict, max_rows: int | None = None) -> str | None:
    """기존 동작 + max_rows 지정 시 그 행 수로 샘플(None 이면 raw_source_max_rows)."""

CARRIED_PREVIEW_NOTE = (
    "(전체 {rows}행은 엑셀 생성 단계에 구조로 전달됩니다. "
    "표의 개별 값이 필요하면 원천을 다시 읽거나 계산 워커를 쓰세요.)"
)

def render_carried_preview(self, source: dict) -> str | None:
    """복원 원천 → 앞 carried_preview_rows 행 미리보기 + 안내 1줄. 형식 오류면 None."""
```

- 행 수는 시트 `row_count`(없으면 `len(data)`) 합.
- `render_carried_preview` 가 None 이면 유스케이스는 기존 본문을 그대로 쓴다(안전 폴백).

### 3.2 application `run_agent_use_case.py`

| # | 위치 | 변경 |
|---|------|------|
| C-1 | `_build_turn_context` | `_carried_sources` 를 먼저 호출하고 `_conversation_messages(..., carried=sources)` |
| C-2 | `_conversation_messages` | `carried: list[dict] \| None = None` 인자, `_inject_snapshot_messages` 로 전달(요약 경로·일반 경로 둘 다) |
| C-3 | `_inject_snapshot_messages` | `carried` 인자. 항목 본문 결정을 헬퍼 `_reinjection_item_body(snap, item, carried_map, latest)` 로 분리. 규칙은 §2.1 |
| C-4 | 로그 | 미리보기로 바꾼 항목이 있으면 info `reinjection trimmed` (origin 목록, 원래·줄인 글자 수) |

### 3.3 supervisor 안내 (`supervisor_nodes._render_carried_sources`)

기존 guide 뒤에 한 문장: "표의 개별 값(합계·특정 행)이 필요하면 원천을 다시 읽거나 계산 워커를 쓰세요."

### 3.4 설정

`config.py`: `analysis_snapshot_carried_preview_rows: int = 5`, `main._make_analysis_snapshot_policy` 에서 주입.

---

### 3.5 Act-1 — 작은 결과 시트 값 반환 (Check G-1)

값 질문("강남 예금 상반기 합계")을 엑셀로 계산해도 엑셀 워커 출력이 `생성 완료+다운로드` 뿐이라 답변 단계가 값을 몰랐다.

| # | 위치 | 변경 |
|---|------|------|
| A-1 | `domain/excel_generator/policies.py` | `SMALL_SHEET_MAX_ROWS = 20`, `SMALL_SHEET_MAX_COLS = 10` |
| A-2 | `domain/excel_generator/schemas.py` | `SmallSheet(name, columns, rows)`, `ExcelGenerateResult.small_sheets: tuple = ()` |
| A-3 | `infrastructure/excel_generator/generator.py` | `preview_reader` 주입(선택). 저장한 xlsx 바이트를 `ExcelPreviewReader` 로 읽어(합계 SUM 수식 계산값·셀 서식 반영) 잘리지 않은 시트만 `small_sheets` 로. 읽기 실패는 warning 후 빈 값 |
| A-4 | `workflow_compiler._render_excel_summary` | `[결과 시트 값]` + 시트마다 `시트 「이름」`·`열 | 열`·행 줄 |
| A-5 | `api/main.py` | 생성기에 `ExcelPreviewReader()` 주입 |

테스트: 수식 합계 값 포함 / 21행 시트 제외 / 리더 미주입 / 리더 실패 시 결과 유지 / 노드 요약 렌더.

### 3.6 Act-2 — 작은 원천은 사본 유지 (Act-1 재실측 후)

Act-1 재실측: 첫 턴 답변에 작은 시트 값은 나왔지만, 값 질문에서 supervisor 가 엑셀을 부르지 않고 위키만 다시 읽어(5행) 또 실패. 계산 도구가 없는 에이전트에서는 사본을 줄이면 LLM 이 전체 값을 볼 길이 없다.

| # | 위치 | 변경 |
|---|------|------|
| B-1 | `AnalysisSnapshotPolicy.carried_preview_needed(source)` | 글자 사본이 이미 잘리는 원천(행 상한 초과 `... (총` 줄 또는 글자 상한 도달)만 True |
| B-2 | `_reinjection_item_body` | `carried_preview_needed` 가 False 면 기존 본문 그대로(같은 origin 중복 처리도 기존대로) |

결과: 사본이 원래 다 들어가던 표(이번 시연 144행·3,405자)는 수정 전과 같고, 원래 잘리던 큰 표(>200행 또는 ≥6,000자)만 미리보기로 바뀐다 — 잘린 사본으로는 어차피 정확한 값을 답할 수 없던 경우다.

## 4. Data / API

변경 없음. 스냅샷 저장 형식·DB·API·프론트 그대로.

## 5. UI/UX

변경 없음.

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 미리보기 렌더 실패(None) | 기존 본문 그대로 |
| E-2 | 복원 원천 없음(omitted·옛 대화·정책 미주입) | 기존과 같음 |
| E-3 | 재주입 중 예외 | 기존처럼 상위에서 처리(새 예외 경로 추가 없음) |

## 7. Security

같은 사용자·세션 데이터만 다룬다. 변경 없음.

---

## 8. Test Plan

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | `render_raw_source(max_rows=5)` | 144행 표 | 앞 5행 + "(총 144행 중 5행)" |
| T-2 | `render_carried_preview` | 144행 원천 / 형식 오류 | 머리글·열·5행·안내("전체 144행") / None |
| T-3 | `carried_preview_rows` 설정 | 2 | 2행 |
| T-4 | `_inject_snapshot_messages` | 최신 스냅샷 raw origin ∈ carried | 본문이 미리보기, 마커·질문 줄 유지 |
| T-5 | 같은 | carried 없음 / origin 다름 / 비 raw 항목 | 본문 동일 |
| T-6 | 같은 | 최근 2개 스냅샷에 같은 origin raw | 최신 1개만 미리보기, 이전 것 제외 |
| T-7 | 유스케이스 | 세션 스냅샷(sources 포함) → 그래프 초기 messages | 재주입 본문 길이 감소 + analysis_source 복원 유지 |
| T-8 | 저장 | 후속 턴 종료 스냅샷 | raw_source item 이 전체 렌더(미리보기 아님) |
| T-9 | 인벤토리 | carried 있음 | 값 질문 안내 문구 포함 |
| T-10 | 무회귀 | 세션 없음·정책 미주입·sources_omitted | 기존과 동일 |

화면(SC-5·6): 위키 시연 에이전트 새 대화 첫 요청 → 같은 대화 엑셀 재생성(호출별 입력 토큰·합계, 불일치 0) → 같은 대화 값 질문("강남 지점 예금 실적 합계는?", 정답 대조·경로 기록).

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| 미리보기 렌더 | Domain | `analysis_snapshot_policy.py` |
| 재주입 배선 | Application | `run_agent_use_case.py` |
| 안내 문구 | Application | `supervisor_nodes.py` |
| 설정 | Config / API | `config.py`, `main.py` |

## 10. Coding Convention

함수 40줄·중첩 2단계, domain 순수, 로그에 원천 값 금지(origin·글자 수만), ruff 신규 위반 0, 헬퍼 이름 충돌 사전 grep.

---

## 11. Implementation Guide

### 11.1 Order

1. [ ] domain 미리보기 함수·설정 (T-1~T-3)
2. [ ] 재주입 배선·인벤토리 문구 (T-4~T-10)
3. [ ] 관련 회귀 → 전체 회귀 → 화면 2가지

### 11.3 Session Guide

| Module | Scope Key | Description | Turns |
|--------|-----------|-------------|:-----:|
| 정책 | `module-1` | domain 미리보기 + 설정·주입 (T-1~T-3) | 10 |
| 배선 | `module-2` | 재주입·인벤토리 (T-4~T-10) | 20 |
| 검증 | `module-3` | 전체 회귀 + 화면(엑셀 재생성·값 질문) | 20 |

| Session | Scope |
|---------|-------|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3` → analyze |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — C안, 구조 원천에서 미리보기 렌더, 같은 origin 최신 1개 | 배상규 |
| 0.2 | 2026-12-03 | §3.5 Act-1 — 작은 결과 시트 값 반환(Check G-1) | 배상규 |
| 0.3 | 2026-12-04 | §3.6 Act-2 — 사본이 잘리지 않는 작은 원천은 유지 | 배상규 |
