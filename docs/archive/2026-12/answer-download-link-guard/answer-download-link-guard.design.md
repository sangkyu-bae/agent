# answer-download-link-guard Design Document

> **Summary**: 최종 답변 확정 시, 마지막 사용자 메시지 이후 워커 출력에 있는 파일 다운로드 링크 중 답변에 없는 것을 `다운로드: [이름](링크)` 줄로 끝에 붙인다. 순수 함수 모듈 + 유스케이스 헬퍼 1개를 답변 확정 3경로에서 호출한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-03
> **Status**: Draft
> **Planning Doc**: [answer-download-link-guard.plan.md](../../01-plan/features/answer-download-link-guard.plan.md)
> **기준 코드**: master `f3237e9`, worktree `wt/answer-download-link-guard` (branch `fix/answer-download-link-guard`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 최종 답변 LLM 이 새 파일 링크를 빼면 사용자가 결과물을 받을 방법이 없다. 같은 파일명으로 다시 만들 때 특히 잘 빠진다 |
| **WHO** | 보고·문서 생성 에이전트 사용자, P2 에이전트 소유자(결과물 전달 신뢰성) |
| **RISK** | ① 이전 턴 링크를 다시 붙여 엉뚱한 파일 안내 ② 이미 답변에 있는 링크 중복 ③ 이미지 보정과 이중 처리 ④ 승인 대기 안내문 등 다른 답변 경로에 잘못 붙음 |
| **SUCCESS** | 이번 턴 생성 파일 링크가 최종 답변·저장 본문에 항상 있음, 중복·이전 턴 링크 0, 화면 후속 요청에서 새 링크 확인 |
| **SCOPE** | idt 백엔드 `RunAgentUseCase` 의 답변 확정 지점(스트림·동기·재개·재귀 강등). 워커 노드·프론트·DB 변경 없음 |

---

## 1. Overview

### 1.1 Design Goals

1. 이번 턴에 만든 파일 링크는 최종 답변에 반드시 남는다.
2. 이전 턴 링크·이미 있는 링크·이미지 마크다운은 건드리지 않는다.
3. 링크 생성 워커가 없는 턴은 답변이 바이트 단위로 같다.

### 1.2 코드로 확인한 사실

| # | 사실 | 근거 | 설계 영향 |
|---|------|------|-----------|
| F-1 | 파일 워커 출력 형식: `다운로드: [{filename}](/api/v1/document-extractor/files/{id})` | `workflow_compiler.py:2548`(문서 생성), `2779`(엑셀), `2994`(양식 합성), `3449`(발표) | 경로 접두로 추출 |
| F-2 | 발표 PDF 는 `PDF: [{name}.pdf](/api/v1/document-extractor/files/{pdf_id})` | `workflow_compiler.py:3455-3458` | 라벨 무관하게 `[이름](경로)` 형식으로 추출 |
| F-3 | 이미지 워커 출력에도 `![…](경로)` + `다운로드: [..](경로)` 가 있고, `append_generated_images` 가 인라인 이미지를 보정 | `image_generation/answer_links.py` | 이미지 보정 **뒤**에 적용 → 이미지 file_id 는 이미 답변에 있어 중복 안 됨. `![` 마크다운 자체는 추출 제외 |
| F-4 | 답변 확정 지점 3곳 | `_resolve_answer`(2153, 승인 대기면 안내문으로 교체), 승인 재개(1541-1543), 재귀 강등(834) | 3곳 모두 헬퍼 호출. 승인 안내문 분기에는 미적용 |
| F-5 | `final_messages` 에 이전 턴 대화·재주입 AIMessage 가 섞여 있음. 이번 턴 사용자 질문은 그 뒤 HumanMessage | `_build_turn_context`, `_inject_snapshot_messages`(새 user 직전 삽입) | "마지막 user 메시지 이후"로 이번 턴 판정 |
| F-6 | 워커 지시 HumanMessage(`[현재 작업]`)는 워커 LLM 입력용 로컬 리스트에만 추가되고 state 에는 들어가지 않음 | `workflow_compiler.py:452-461` | 판정 기준이 흐트러지지 않음(T-4 로 고정) |

---

## 2. Architecture Options

| Criteria | A: 최소 | B: 클린 | C: 실용 균형 |
|----------|:-:|:-:|:-:|
| Approach | 이미지 모듈에 함수 추가 | 워커 4곳이 state 채널로 파일 메타 방출 | 신규 순수 함수 모듈 + 유스케이스 헬퍼 |
| New Files | 0 | 0~1 | 1 |
| Modified Files | 2 | 6+ | 1 |
| Risk | 이미지 모듈에 문서 규칙 혼재 | 노드 변경 범위 큼 | 낮음 |

**Selected**: **C** — 사용자 선택(2026-12-03).

### 2.1 Flow

```
답변 확정 (_resolve_answer / 재개 / 재귀 강등)
  answer = _parse_result(...)
  answer = append_generated_images(answer, images)        # 기존
  answer = self._append_turn_file_links(answer, messages) # 신규
    links = turn_file_links(messages)       # 마지막 user 이후 메시지에서 [이름](/files/{id})
    append_missing_file_links(answer, links) # id 가 답변에 없으면 "다운로드: [이름](경로)" 줄 추가
  (_resolve_answer: 승인 대기면 이후 안내문으로 교체 — 기존 그대로)
```

---

## 3. Module Spec

### 3.1 `src/application/agent_builder/answer_file_links.py` (신규, 순수)

```python
FILES_PATH_PREFIX = "/api/v1/document-extractor/files/"   # image 모듈 상수 재사용(import)

@dataclass(frozen=True)
class FileLink:
    name: str
    file_id: str

def extract_file_links(text: str) -> list[FileLink]:
    """`[이름](/api/v1/document-extractor/files/{id})` 추출. `![…](…)` 이미지 마크다운 제외.
    같은 id 는 첫 번째만, 출현 순서 유지."""

def turn_file_links(messages: list) -> list[FileLink]:
    """마지막 user/human 메시지 이후 메시지들의 본문에서 추출(F-5). user 메시지가 없으면 전체.
    dict·LangChain 메시지 모두 지원(message_text 사용)."""

def append_missing_file_links(answer: str, links: list[FileLink]) -> str:
    """답변에 `{PREFIX}{id}` 가 없는 링크만 `다운로드: [이름](경로)` 줄로 끝에 붙인다.
    없으면 answer 그대로(동일 객체). 답변이 비면 링크 줄만."""
```

- 정규식: `(?<!!)\[([^\]\n]+)\]\(` + `re.escape(PREFIX)` + `([^)\s]+)\)`.
- 판정은 `PREFIX + id` 문자열 포함 여부 — LLM 이 라벨을 바꿔 써도 같은 파일이면 중복 안 함.
- 붙이는 형식: 본문 `rstrip()` + `\n\n` + 줄들(줄 사이 `\n`). 이미지 보정과 같은 모양.

### 3.2 `run_agent_use_case.py`

| # | 위치 | 변경 |
|---|------|------|
| C-1 | 신규 staticmethod `_append_turn_file_links(answer, messages)` | `append_missing_file_links(answer, turn_file_links(messages))`, 덧붙인 개수가 있으면 info 로그(`count`, id 만) — 로그는 인스턴스 메서드로 |
| C-2 | `_resolve_answer` | 이미지 보정 직후 호출(승인 분기 전). 승인 대기면 기존대로 안내문 반환 → 미적용 |
| C-3 | 승인 재개 경로(1541-1543) | 이미지 보정 결과에 호출(`result["messages"]`) |
| C-4 | 재귀 강등 경로(834) | `_parse_result` 직후, `if not answer` 판정 **이후**에 호출(답이 없으면 기존 RUN_FAILED 유지). 이미지 보정도 이 경로엔 없음 → 이번에 함께 적용하지 않고 파일 링크만(범위 유지) |

---

## 4. Data / API

변경 없음. 보정된 답변이 기존대로 저장 본문·ANSWER_COMPLETED payload 에 실린다(FR-06).

## 5. UI/UX

프론트 변경 없음. 답변 끝에 `다운로드: [파일명](링크)` 줄이 생기며 기존 마크다운 링크 렌더를 그대로 쓴다.

## 6. Error Handling

| # | 상황 | 처리 |
|---|------|------|
| E-1 | 메시지 본문이 문자열이 아님(리스트 블록) | `message_text` 로 평탄화 |
| E-2 | 보정 중 예외 | 헬퍼에서 잡아 원 답변 반환 + warning 로그(답변 흐름을 막지 않음) |
| E-3 | 링크 없음 | 원 답변 그대로 |

## 7. Security

경로는 워커가 만든 내부 파일 경로만 추출(고정 접두). 다운로드 권한 검사는 기존 파일 API 가 담당. 외부 URL 은 붙이지 않는다.

---

## 8. Test Plan

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| T-1 | `extract_file_links` | 다운로드·PDF 라벨 2개, 이미지 `![..]` 1개, 같은 id 2회 | 2개(이미지 제외, 중복 제거, 순서 유지) |
| T-2 | `append_missing_file_links` | 답변에 id 없음 / 있음(라벨 다름) / 빈 답변 / 링크 없음 | 줄 추가 / 그대로 / 링크 줄만 / 그대로 |
| T-3 | `turn_file_links` | 이전 턴 AI 답변·재주입 메시지에 옛 링크, 마지막 user 뒤 워커 출력에 새 링크 | 새 링크만 |
| T-4 | `turn_file_links` | user 메시지 없음 / dict 메시지 / 리스트 블록 본문 | 전체 스캔 / 지원 / 평탄화 |
| T-5 | `_resolve_answer` (stream) | 최종 AIMessage 에 링크 없음, 워커 AIMessage 에 엑셀 링크 | ANSWER_COMPLETED·저장 본문에 링크 줄 |
| T-6 | `_resolve_answer` | 승인 대기 | 안내문 그대로(링크 줄 없음) |
| T-7 | 이미지 보정과 함께 | 이미지 워커 출력(인라인+다운로드) | 인라인 이미지 1줄만, 다운로드 줄 중복 없음 |
| T-8 | 재귀 강등 | 축적 메시지에 링크 | 강등 답변에 링크 줄 |
| T-9 | 재개 경로 | result.messages 에 워커 링크 | 반환 답변에 링크 줄 |
| T-10 | 무회귀 | 파일 워커 없는 턴 | 답변 동일 |

화면(SC-5): 위키 시연 에이전트, 새 대화 첫 엑셀 → 같은 대화 "달성률 소수 둘째 자리로 다시" → 후속 답변·저장 본문에 새 file_id 링크.

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| 링크 추출·덧붙임 규칙 | Application(순수 함수) | `application/agent_builder/answer_file_links.py` |
| 답변 확정 배선 | Application | `run_agent_use_case.py` |

image 모듈의 `FILES_PATH_PREFIX` 를 import 해 경로 상수를 하나로 유지한다.

## 10. Coding Convention

함수 40줄·중첩 2단계, 로그에 파일 id·개수만, ruff 신규 위반 0, 헬퍼 이름 충돌 사전 grep(`def _append_turn_file_links`).

---

## 11. Implementation Guide

### 11.1 Order

1. [ ] 순수 함수 모듈 + T-1~T-4 (테스트 먼저)
2. [ ] 유스케이스 3경로 배선 + T-5~T-10 (테스트 먼저)
3. [ ] 관련 회귀 → 전체 회귀 → 화면

### 11.3 Session Guide

| Module | Scope Key | Description | Turns |
|--------|-----------|-------------|:-----:|
| 순수 함수 | `module-1` | `answer_file_links.py` + T-1~T-4 | 10 |
| 배선 | `module-2` | 3경로 + T-5~T-10 | 15 |
| 검증 | `module-3` | 전체 회귀 + 화면(같은 대화 후속) | 15 |

| Session | Scope |
|---------|-------|
| 1 | `--scope module-1,module-2` |
| 2 | `--scope module-3` → analyze |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — C안, 마지막 user 이후 판정, 이미지 보정 뒤 적용, 3경로 | 배상규 |
