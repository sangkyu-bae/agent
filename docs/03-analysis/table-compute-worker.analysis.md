# table-compute-worker Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 화면 실측
>
> **Project**: sangplusbot (idt 백엔드)
> **Analyst**: 배상규
> **Date**: 2026-12-04
> **Design Doc**: [table-compute-worker.design.md](../02-design/features/table-compute-worker.design.md)
> **대상 코드**: master `af8e791` (PR #225)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 값 질문에 답하려고 요청하지 않은 엑셀 파일이 생긴다. 분석 워커는 숫자를 LLM 이 계산한다 |
| **WHO** | 보고·분석 에이전트 사용자(값 질문), P2 에이전트 소유자(설정 없이 적용) |
| **RISK** | ① supervisor 가 파일 요청에도 표 계산을 부름(파일 누락) ② 값 질문에 여전히 엑셀을 부름 ③ 도구 권한으로 엑셀을 뺀 사용자에게 표 계산이 남음 ④ 큰 결과가 문맥을 키움 ⑤ 엑셀 생성기 코드 중복 |
| **SUCCESS** | 값 질문 2개 정답·파일 0개, 엑셀 요청은 여전히 파일 1개, 단위 테스트·전체 회귀 신규 실패 0 |
| **SCOPE** | idt 백엔드 — 워커 자동 추가·표 계산 노드·supervisor 안내. 빌더·프론트·DB 변경 없음 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 신규 정책 모듈·VO·상한·`compute`·노드·설정 모두 설계 위치 |
| Functional | 98% | 동작은 설계대로. 헬퍼 이름·`compute` 인자 1개가 설계 문서와 다름(G-1, 문서 동기화) |
| Contract | 100% | API·DB·저장 정의 변경 없음 |
| Runtime | 100% | 신규 단위 16건, 관련 회귀 2,591, 전체 회귀 신규 실패 0, 화면 SC-5 충족 |
| **Overall** | **99.5%** | 15 + 24.5 + 25 + 35 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 엑셀 도구 있으면 추가, 없으면 미추가 | ✅ | `attach_table_compute`, T-1·T-2 |
| SC-2 | 저장 호출 없이 합계 계산값 포함 결과 | ✅ | `ExcelGenerator.compute`, T-4(`store.save` 미호출, 합계 행 계산값) |
| SC-3 | 50행 초과 절단·안내, 원천 없음 안내 | ✅ | T-5·T-6·T-9 |
| SC-4 | 권한으로 엑셀 제외 시 함께 제외 | ✅ | tool_id 공유, T-3. 제외 안내·목록은 tool_id 기준 1회 |
| SC-5 | 화면: 엑셀 요청 파일 1, 값 질문 2개 정답·파일 0 | ✅ | 아래 §2.1 |
| SC-6 | 전체 회귀 신규 실패 0 | ✅ | 15,699 통과 / 55 실패(기준 목록과 동일), `test_local_disk_store` 8 통과 |

### 2.1 화면 실측 (대화 `d37ab557…`)

| 요청 | run | 워커 | 결과 |
|------|-----|------|------|
| 5시트 엑셀 | `045f49e4` | `excel_export_worker` | 파일 1·링크 |
| 강남 예금 상반기 합계 | `bfc585af` | `table_compute_worker` | 7,367(월별 6개) · 링크·파일 없음 |
| 대출 실적 1위 지점 | `78d23b34` | `table_compute_worker` | 분당 7,399(월별 합 일치) · 링크·파일 없음 |

supervisor 가 파일 요청엔 엑셀 생성, 값 질문엔 표 계산을 골랐다(RISK ①② 해소 확인).

---

## 3. 설계 대조

| # | 설계 | 구현 | 상태 |
|---|------|------|:----:|
| §3.1 | `attach_table_compute`·`is_table_compute`·설명 문구 | 같음, `to_workflow_definition` 에서 사용(순환 import 회피용 지역 import) | ✅ |
| §3.1 | `TableComputeResult`·상한 기본값 | 같음 | ✅ |
| §3.2 | `compute` — 저장 없음, 리더 미주입 시 오류 | 같음 + `owner_user_id` 인자(첨부 소유 확인용, 기본 "") | ✅ (G-1) |
| §3.2 | 공유 헬퍼 `_compute_sheets` | 이름 `_prepare` 로 구현, `_export_bytes`·`_read_compute_result` 추가 | ✅ (G-1) |
| C-1~C-4 | 노드 분기·노드·렌더·로그 | 같음(`_function_node_reply` 공용 응답 헬퍼 추가) | ✅ |
| §3.5 | 설정·주입 | 같음 | ✅ |
| E-1~E-4 | 오류 처리 | 같음 | ✅ |
| T-1~T-10 | 테스트 계획 | 16건 존재·통과, T-7 은 기존 생성기 테스트로 | ✅ |

---

## 4. Gap 목록

| ID | 심각도 | 내용 | 제안 |
|----|:------:|------|------|
| G-1 | Minor | 설계 문서의 헬퍼 이름(`_compute_sheets`)과 `compute` 인자 목록이 구현(`_prepare`, `owner_user_id` 추가)과 다름 | Design §3.2 를 구현에 맞춰 갱신 |

Critical·Important: **없음**.

## 5. 범위 밖 관찰

- **프론트 '새 대화'가 이전 대화를 이어 씀**: 화면에서 빈 새 대화를 열고 보냈는데 `conversation_id` 가 직전 대화(`d37ab557`)와 같았다. 이전 사이클 Act-1 재실측에서도 같은 현상. 그래서 엑셀 턴이 위키를 다시 읽지 않았고 입력이 49~66k 로 컸다(이력 포함). 이번 기능의 워커 선택·계산 정확성 판단에는 영향 없음. 프론트 결함 후보로 별도 조사 필요.

## 6. 처리 (2026-12-04)

- G-1: Design §3.2 를 구현에 맞춤(v0.2) — 코드 변경 없음. Functional 100% → **Overall 100%**.
- 새 대화 재사용 관찰은 이월(다음 사이클에서 프론트 조사).

## 7. 결론

Match Rate **99.5%**. Critical·Important 없음, Minor 1건(설계 문서 동기화). SC 6/6 충족.

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-04 | 초안 — 99.5%, G-1 Minor, 새 대화 재사용 관찰 | 배상규 |
| 0.2 | 2026-12-04 | G-1 문서 동기화 → 100% | 배상규 |
| 0.3 | 2026-12-04 | 완료 보고서 작성(docs/04-report/table-compute-worker.report.md) | 배상규 |
