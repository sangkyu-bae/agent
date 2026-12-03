# answer-download-link-guard Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 실데이터 재생
>
> **Project**: sangplusbot (idt 백엔드)
> **Analyst**: 배상규
> **Date**: 2026-12-03
> **Design Doc**: [answer-download-link-guard.design.md](../02-design/features/answer-download-link-guard.design.md)
> **대상 코드**: master `d76127d` (PR #208)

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

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 신규 모듈 1·배선 3경로·헬퍼 1 모두 설계 위치 |
| Functional | 98% | G-1 로그 개수 판정이 덧붙임 판정과 다른 기준(Minor) |
| Contract | 100% | API·DB·프론트 변경 없음(설계와 같음) |
| Runtime | 95% | 단위 18건·전체 회귀·실데이터 재생 통과. 실런에서 보정이 실제로 붙은 사례는 아직 없음(SC-5 부분) |
| **Overall** | **97.8%** | 15 + 24.5 + 25 + 33.25 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 누락 링크 덧붙임 / 있으면 그대로 | ✅ | `answer_file_links.append_missing_file_links`, T-2·T-5 |
| SC-2 | 이전 턴·재주입 링크 미부착 | ✅ | `turn_file_links`(마지막 user 이후), T-3. 실데이터 재생에서 첫 턴 `d8d6841d…` 미부착 |
| SC-3 | 이미지 제외·중복 없음·순서 유지 | ✅ | `(?<!!)` 정규식·id 집합, T-1·T-7 |
| SC-4 | 3경로 적용·승인 안내문 미적용 | ✅ | `_resolve_answer`·`_resume_graph`·`_degraded_completion_events`, T-5·T-6·T-8·T-9 |
| SC-5 | 화면: 후속 답변·저장 본문에 새 링크 | ⚠️ 부분 | 새 대화 `07fca3c8…` 메시지 883 에 새 링크 `f6930c32…` 있음 — 단 LLM 이 직접 써서 보정 no-op. 링크가 빠졌던 실사례 879 를 실데이터로 `_resolve_answer` 재생 → 새 링크 `606201f2…` 끝에 추가, 로그 `count=1` |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,567 통과 / 55 실패(직전 회귀와 동일 목록), `test_local_disk_store` 8 통과 |

SC-5 는 LLM 생략이 간헐적이라 실런에서 보정 발동을 강제로 재현하기 어렵다. 실데이터 재생이 같은 코드 경로(`_resolve_answer`)를 그대로 탄다.

---

## 3. 설계 대조

| # | 설계 | 구현 | 상태 |
|---|------|------|:----:|
| §3.1 | `FileLink`·`extract_file_links`·`turn_file_links`·`append_missing_file_links` | 같음 + `FileLink.markdown()` 보조 | ✅ |
| §3.1 | `FILES_PATH_PREFIX` image 모듈에서 import | 같음 | ✅ |
| C-1 | 헬퍼 + 개수·id 로그 | `_append_turn_file_links`, `count`·`file_ids` | ✅ (G-1) |
| C-2 | `_resolve_answer` 이미지 보정 뒤, 승인 분기 전 | 같음 | ✅ |
| C-3 | 재개 경로 | `_resume_graph` | ✅ |
| C-4 | 재귀 강등(`if not answer` 뒤) | 같음 | ✅ |
| E-1 | 리스트 블록 평탄화 | `message_text` | ✅ |
| E-2 | 예외 시 원 답변 + warning | 같음, 테스트 있음 | ✅ |
| E-3 | 링크 없음 무변경 | T-10 | ✅ |
| T-1~T-10 | 테스트 계획 | 18건 존재·통과 | ✅ |

### 3.1 결정 기록 대조

| 결정 | 출처 | 준수 |
|------|------|:----:|
| 이번 턴 모든 파일 링크(이미지 제외) | Plan Q&A | ✅ |
| 이번 턴 = 마지막 user 메시지 이후 | Plan Q&A | ✅ |
| C안(순수 모듈 + 헬퍼) | Design §2 | ✅ 신규 1·수정 1 |
| LLM 호출·노드·프론트·DB 무변경 | Plan §2.2 | ✅ |

---

## 4. Gap 목록

| ID | 심각도 | 내용 | 제안 |
|----|:------:|------|------|
| G-1 | Minor | 로그의 `appended` 는 `file_id not in answer`(접두 없음)로 세고, 실제 덧붙임은 `접두+id` 로 판정 — 답변에 id 만 맨글자로 있으면 로그 개수가 실제와 다를 수 있음 | 덧붙임 함수가 덧붙인 링크 목록을 돌려주게 하거나, 같은 판정 함수를 공유 |

Critical·Important: **없음**.

### 관찰
- id 포함 판정은 부분 문자열이다. 파일 id 가 32자 고정 hex 라 접두 충돌은 실제로 생기지 않는다.
- 서브에이전트(위임 에이전트) 안에서 만든 파일 링크는 상위 답변으로 올라오는 서브에이전트 최종 답변에 링크가 있을 때만 잡힌다 — 범위 밖.

---

## 5. Act-1 (2026-12-03)

| ID | 수정 | 근거 |
|----|------|------|
| G-1 | 판정 함수 `missing_file_links` 를 분리해 덧붙임과 로그가 같은 기준(`접두+id`)을 쓰게 함. 헬퍼는 그 결과로 덧붙이고 `count`·`file_ids` 를 남김 | `answer_file_links.missing_file_links`, `run_agent_use_case._append_turn_file_links`, 테스트 2건(답변에 id 만 맨글자로 있을 때 1건 덧붙임·로그 count=1) |

- 테스트: agent_builder·image_generation 1,597 통과. ruff 신규 위반 0.
- 재계산: Functional 100% → Overall 98.25%(Runtime 95% 는 SC-5 부분 충족 그대로).

## 6. 결론

Match Rate **97.8%** (≥ 90%). 설계 항목은 모두 구현됐고 Minor 1건(G-1 로그 개수 기준). SC-5 는 실런에서 보정이 발동한 사례를 아직 못 봤지만, 실패 실사례 재생으로 경로를 확인했다.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-03 | 초안 — 97.8%, G-1 Minor, SC-5 부분 | 배상규 |
| 0.2 | 2026-12-03 | Act-1 — G-1 판정 함수 공유, 98.25% | 배상규 |
