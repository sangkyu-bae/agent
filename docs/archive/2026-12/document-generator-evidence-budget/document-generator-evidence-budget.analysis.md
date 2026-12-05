# document-generator-evidence-budget Analysis (Check)

> **Feature**: document-generator-evidence-budget
> **Date**: 2026-12-05
> **Plan**: v0.2 / **Design**: v0.1 / **구현**: PR #242 (base `cae77ccd`)
> **Match Rate**: **95.25%** (Structural 98 · Functional 95 · Contract 97 · Runtime 93) — Critical·Important 0

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 앞자르기 때문에 뒤에 수집된 워커 근거가 보고서에서 통째로 사라짐 |
| **WHO** | 보고서·발표자료·엑셀을 만드는 에이전트 사용자, P2 에이전트 소유자(MCP 여러 개를 붙이는 경우) |
| **RISK** | ① 균등 할당으로 원래 상한 안에 들던 큰 근거 하나가 덜 들어가 품질 저하 ② 시계열을 앞만 남겨 최신 값이 잘림 ③ JSON 압축이 비JSON 텍스트를 망가뜨림 ④ 세 생성기 중 하나가 정책을 안 거쳐 조용히 옛 동작 유지 |
| **SUCCESS** | 삼성전자 재현 보고서에 재무·현재가·주가 수치 포함("근거 부족" 0), 근거 ≤ 20,000자에 5개 워커 모두 포함, 상한 이하 입력은 압축 외 동일, 생성기 노드 계약 테스트, 신규 회귀 0 |
| **SCOPE** | domain 근거 할당 정책 + `_split_budgeted_context` + 4개 노드 + DI |

## 전략 정합성

- 핵심 문제(뒤쪽 워커 근거 유실)를 해결했다: 실런 `0db1cc59` 에서 근거 20,000자에 워커 5개, 보고서 재무 표·현재가·기술지표 포함, "근거 부족" 0.
- 보고서 수치 5개(매출 333,605,938,000,000 / 영업이익 43,601,051,000,000 / 부채총계 130,621,773,000,000 / 현재가 190900 / RSI 45.651571)를 근거 덤프와 대조 — 모두 근거에 존재(메인 세션 확인).
- 설계 결정(C안, 4노드, 앞 60%/뒤 40%, 킬스위치 없음) 모두 준수, 범위 밖 소비자(문서추출기·이미지) 무변경.

## 상세 분석 (gap-detector, 정적 + 메인 세션 런타임 증거)

## 1. 점수

| 축 | 점수 | 근거 요약 |
|---|:-:|---|
| Structural | 98 | 신규 2·수정 2·테스트 2 파일 모두 존재, 생성자 인자·조립 메서드·로그 메서드·공용 대화 블록·노드 4곳·DI 1곳 모두 설계 위치에 있음. A-1 이 워커 5개가 아닌 3개로 작성(-2) |
| Functional | 95 | R1~R6 충실. 감점: R5 초과 폭이 "조금"보다 클 수 있음, JSON 깊은 중첩 RecursionError 미처리, 테스트 공백(JSON 배열·앞뒤 공백 JSON·T-6 표시 확인·FR-09 DI 테스트) |
| Contract | 97 | 생성기 3종 시그니처 불변, 근거 블록 형식 `[name]\n` + `\n\n---\n\n` 동일, 로그 키 §4.3 그대로. 감점: 로그 `kept_chars`(머리말·구분자 포함)와 `original_chars`(본문만) 단위 불일치(설계 그대로지만 비교 불가) |
| Runtime | 93 | 신규 34 passed, 관련 2,194 passed, 전체 15,830 passed / 55 failed(모두 기준선 동일, git stash 대조), 실런 0db1cc59 근거 20,000자·워커 5개·보고서 수치 포함. 감점: SC-7 비용 증가($0.505→$0.581, final_answer+근거 판정 1→2회) |

**Overall = 98×0.15 + 95×0.25 + 97×0.25 + 93×0.35 = 14.70 + 23.75 + 24.25 + 32.55 = 95.25%**

## 2. FR 상태

| FR | 상태 | 증거 |
|---|:-:|---|
| FR-01 domain 정책(입력 워커별 본문·상한 / 출력 블록·통계) | ✅ | `src/domain/agent_builder/evidence_budget_policy.py:25-96` EvidenceItem·EvidenceItemStat·EvidenceBudgetResult·render |
| FR-02 JSON 전체면 압축, 아니면 원문 | ✅ | `evidence_budget_policy.py:120-129` `_compact` — strip 후 `{`/`[` 시작 + `json.loads` 성공 시 `separators=(",", ":")`, `ensure_ascii=False`; ValueError(JSONDecodeError 포함) 시 원문 |
| FR-03 균등 할당 + 재분배 | ✅ | `evidence_budget_policy.py:132-146` `_allocate` 오름차순 water-filling, 나머지(`remaining % left`)는 버림(설계 R3 `//` 와 동일) |
| FR-04 앞·뒤 보존 | ✅ | `evidence_budget_policy.py:98-105` head=int(room×0.6), tail=room-head, tail 0이면 표시까지만 |
| FR-05 `…(N자 생략)` 표시 | ✅ | `evidence_budget_policy.py:60` `"\n…(중간 {n:,}자 생략)…\n"`, `:107-117` 자릿수 고정점 |
| FR-06 상한 이하면 압축 외 변화 없음 | ✅ | `evidence_budget_policy.py:75-76` 합계+구분자 ≤ max 면 `kept = bodies`; 테스트 T-1·A-2 |
| FR-07 생성기 경로가 같은 정책 사용, `_truncate` 유지 | ✅ | `workflow_compiler.py:2518`(문서), `:2761`(엑셀), `:2824`(표 계산), `:2954`(발표). 생성기 3종 `_truncate` 무변경(`infrastructure/document_generator/generator.py:225`, `infrastructure/excel_generator/generator.py:484`, `application/blueprint/generation_use_case.py:317`). `evidence_block=` 호출은 src 전체에 5곳뿐(추출기 1 + 4노드) → 우회 경로 없음 |
| FR-08 워커별 원본/반영 글자 수 로그(본문 제외) | ✅ | `workflow_compiler.py:3107-3129` `evidence_budget_applied`, stats 없으면 생략 |
| FR-09 상한은 기존 설정값 | ✅ | `src/api/main.py:3518-3521` `max_chars=settings.document_generator_llm_input_max_chars`; WorkflowCompiler 생성 지점은 `main.py:3450` 1곳뿐 |

## 3. Design 규칙 R1~R6

| 규칙 | 상태 | 비고 |
|---|:-:|---|
| R1 JSON 압축(항상 적용) | ✅ | 앞뒤 공백 있는 JSON도 strip 후 압축되어 공백이 사라짐 — 설계(`body.strip()`)와 일치. 단 이 경우를 고정하는 테스트는 없음. `except ValueError` 만 잡아 깊은 중첩 입력의 RecursionError 는 노드까지 전파(설계 §6 도 ValueError만 명시) |
| R2 상한 판정·바이트 동일 | ✅ | 비JSON 이면 `_split_fill_context`(`workflow_compiler.py:3077-3088`)와 같은 식. name None 은 `is_worker_output`(`search_pipeline.py:110-117`, truthy name 요구)에서 걸러지므로 `getattr(...) or ""`(`:3100`)는 도달 불가 — 레거시 "[None]" 과의 차이 발생 안 함 |
| R3 water-filling | ✅ | 블록 길이(머리말 포함) 기준 정렬, 렌더는 입력 순서(`:83`). 워커 1개면 share=avail → 길이 = max(T-6) |
| R4 앞·뒤 절단 + 표시 | ✅ | 고정점 검증: n 수열이 단조 감소라 반환 표시의 n = body_len - room 이 항상 성립(3회 내 미수렴이어도 숫자는 정확, 길이는 keep 이하). T-8 정확 |
| R5 극단값 | ⚠️ | 예외 없이 표시만 남김(`:112` room=max(...,0)) — 설계대로. 그러나 초과 폭이 "조금"이 아님: T-11 조건(50개·max 1,000)에서 출력은 약 2,000자 이상 → 생성기 `_truncate` 가 앞에서 자르므로 뒤 워커가 다시 사라짐. 또 alloc < 머리말 길이(keep 음수)일 때 빈 본문도 `…(중간 0자 생략)…` 로 바뀌고 truncated=True. 상한 20,000 에서는 워커 수백 개 이상이어야 발생 |
| R6 빈 입력 | ✅ | `:69-70` text="", stats=() |

## 4. Application §4.1~4.4

| 항목 | 상태 | 증거 |
|---|:-:|---|
| §4.1 생성자 인자 + 기본 정책(킬스위치 없음) | ✅ | `workflow_compiler.py:676-680` |
| §4.1 `_split_budgeted_context(messages, request_id="")` | ✅ | `:3090-3105` |
| §4.1 대화 블록 공용 함수 추출 | ✅ | `:348-356` `_conversation_block`; 레거시 `_split_fill_context` 동작은 master(`agent/idt/.../workflow_compiler.py:3058-3073`)와 동일 |
| §4.1 `_split_fill_context` staticmethod 유지 | ✅ | `:3077-3078` |
| §4.2 4노드 교체 | ✅ | `:2518`, `:2761`, `:2824`, `:2954`(모두 request_id 전달) |
| §4.2 추출기·이미지 무변경 | ✅ | `:2428`(추출기), `:2701`(`_draft_image_request`) 여전히 `_split_fill_context`. master 대비 호출 지점 6→2(fill)+4(budgeted), 라인 오프셋 +20 일정 |
| §4.3 로그 | ✅ | 키 request_id·worker_count·original_chars·kept_chars·truncated·items[name, original, kept, truncated]. n=0 생략. original_chars 는 압축 전 본문 합(`evidence_budget_policy.py:48-50`), kept_chars 는 len(text)(머리말·구분자 포함) — 단위 불일치(설계 그대로) |
| §4.4 DI | ✅ | `main.py:522` import, `:3518-3521` |

## 5. 테스트 시나리오 (§8.2 / §8.3)

| ID | 상태 | 위치 / 비고 |
|---|:-:|---|
| T-1 | ✅ | `tests/domain/agent_builder/test_evidence_budget_policy.py:37-44` |
| T-2 | ✅ | `:46-53` |
| T-3 | ✅ | `:55-58` |
| T-4 | ✅ | `:68-79` |
| T-5 | ✅ | `:81-88` (실제 몫은 완전히 같음) |
| T-6 | ⚠️ | `:90-94` 길이 = max 만 확인, 설계의 "앞·뒤 + 표시" 미확인 |
| T-7 | ✅ | `:125-135` |
| T-8 | ✅ | `:137-143` |
| T-9 | ✅ | `:96-104` |
| T-10 | ✅ | `:60-64` (빈 본문은 상한 이하 경우만) |
| T-11 | ⚠️ | `:145-149` 머리말 포함만 확인. 출력 길이가 상한의 약 2배라는 점(R5 "조금" 초과 가정과 어긋남)을 고정하지 않음 |
| T-12 | ✅ | `:153-158` (0.0 추가) |
| T-13 | ✅ | `:160-164` |
| T-14 | ✅ | `:166-183` |
| T-15 | ✅ | `:185-188` |
| (추가) 재현 모양 | ✅ | `:106-121` 5워커·최신 봉 P149 보존 |
| A-1 | ⚠️ | `tests/application/agent_builder/test_workflow_compiler_evidence_budget.py:68-73` — 설계는 "워커 5개(재현 크기 모사)", 실제는 3개(`_big_messages` :31-42) |
| A-2 | ✅ | `:75-83` |
| A-3 | ✅ | `:85-115` (n=0 로그 생략 포함) |
| A-4 | ✅ | `:128-144` |
| A-5 | ✅ | `:146-192` 엑셀·표 계산·발표 |
| A-6 | ✅ | `:194-212` 추출기만. 이미지 경로는 C-1 소스 검사로만 보호 |
| C-1 | ✅ | `:215-234` |
| (추가) 주입 정책 사용 | ✅ | `:117-124` |
| Plan §4.2 품질 기준 "JSON 배열", "앞뒤 공백 JSON" | ❌ | 해당 테스트 없음(코드 경로는 `_JSON_OPENERS` 로 커버) |
| FR-09 DI 테스트 | ❌ | main.py 주입값을 확인하는 테스트 없음(정적 확인만) |

## 6. SC 상태

| SC | 상태 | 증거 |
|---|:-:|---|
| SC-1 보고서에 재무·현재가·주가 수치, "근거 부족" 없음 | ✅ | 실런 0db1cc59: 재무 표·가격/지표 값 포함, "근거 부족" 문구 없음(메인 세션 실측). 매출·영업이익·부채 항목별 확인 여부는 보고되지 않음 |
| SC-2 근거 ≤ 20,000, 워커 5개, 생략 표시 | ✅ | 실런 근거 정확히 20,000자·워커 5개(실측). 생략 표시는 직접 보고 없으나 압축 후 32,291자 > 20,000 이므로 `_cut` 이 반드시 표시를 넣음(코드 `:105`) |
| SC-3 상한 이하 바이트 동일 / JSON 압축본 동일 | ✅ | T-1, T-2, A-2 |
| SC-4 계약 테스트 | ✅ | C-1, A-4, A-5 |
| SC-5 로그 | ✅ | `workflow_compiler.py:3107-3129`, A-3 |
| SC-6 신규 회귀 0 | ✅ | 15,830 passed / 55 failed, 55건 기준선과 동일(git stash 대조) |
| SC-7 생성기 입력 토큰 ≤ 수정 전, 호출 수 동일, 토큰+달러 기록 | ⚠️ | supervisor 목적 호출 17→17, 프롬프트 토큰 191,461→181,932(감소). 그러나 런 전체 비용 $0.505→$0.581 — final_answer+근거 판정이 1→2회(LLM 비결정성으로 보이며 이 변경의 경로가 아님). 문서생성 호출 단독 입력 토큰은 분리 보고되지 않음 |

## 7. 레이어·코딩 규칙

| 항목 | 상태 | 증거 |
|---|:-:|---|
| domain 이 infrastructure/LangChain 미참조 | ✅ | `evidence_budget_policy.py:18-20` json·collections.abc·dataclasses 만 |
| 함수 ≤ 40줄 | ✅ | render 29줄(`:68-96`), `_log_evidence_budget` 23줄, `_split_budgeted_context` 16줄, `_allocate` 15줄 |
| if 중첩 ≤ 2 | ✅ | `_allocate` for→if→for 1단, `_fit_marker` for→if 1단 |
| print 없음 | ✅ | 신규·수정 부분 없음 |
| Design Ref 주석 | ✅ | 정책 모듈 docstring, `_split_budgeted_context` docstring, 생성자·DI 주석 |
| 범위 밖 소비자 무변경 | ✅ | `_create_document_extractor_node`(`:2428`), `_draft_image_request`(`:2701`) |

## 8. Gap 목록

| # | 심각도 | 신뢰도 | 내용 |
|---|---|:-:|---|
| G-1 | Minor | 90% | SC-7 부분 충족 — 토큰·supervisor 호출 수는 기준 충족이나 런 전체 비용 +15%(final_answer+근거 판정 1→2회). 문서생성 호출 단독 토큰 미분리. 재실런 1회로 비결정성 확인 또는 보고서에 원인 명시 필요 |
| G-2 | Minor | 85% | R5 초과 폭 — 설계는 "조금 넘을 수 있음"이나 몫 < 머리말+표시 상황에선 상한의 2배 가까이 넘을 수 있고, 그러면 생성기 `_truncate` 가 앞자르기로 뒤 워커를 다시 잃음(상한 20,000 에서는 워커 수백 개 이상이라 현실성 낮음). 설계 문구 정정 또는 표시 생략 등 보강 |
| G-3 | Minor | 80% | 극단값에서 keep 음수일 때 빈 본문이 `…(중간 0자 생략)…` 로 바뀌고 truncated=True(`evidence_budget_policy.py:100-105`). 통계·표시 모두 사실과 다름 |
| G-4 | Minor | 90% | A-1 이 워커 5개가 아닌 3개 — 설계 §8.3 과 다름(도메인 재현 모양 테스트 `:106-121` 이 5워커를 보완) |
| G-5 | Minor | 85% | 테스트 공백: JSON 배열·앞뒤 공백 JSON 압축(Plan §4.2), T-6 앞·뒤+표시 확인, FR-09 DI 주입값 테스트 없음 |
| G-6 | Minor | 75% | 로그 단위 불일치 — `original_chars`(압축 전 본문 합) vs `kept_chars`(len(text), 머리말·구분자 포함). 설계 §4.3 그대로라 구현 결함은 아니나 운영 로그로 감소율 비교 시 오해 소지. items 에 compacted 없음 |
| G-7 | Minor | 60% | `_compact` 가 ValueError 만 잡아 깊게 중첩된 JSON 본문의 RecursionError 는 노드 예외로 전파(설계 §6 범위와 일치, 발생 가능성 낮음) |
| G-8 | Minor | 70% | R1 값 보존 예외 — `1e400` 은 Infinity 로, 중복 키는 마지막 값만 남음(json 표준 동작). 설계가 "숫자 표기만 정규화"라고 한 범위를 넘는 드문 경우 |

Critical·Important 없음.

## 9. 결론

Match Rate 95.25% (≥ 90%). 설계 결정(C안, 4노드, 앞 60%/뒤 40%, 킬스위치 없음)은 모두 지켜졌고 범위 밖 소비자는 그대로다. 남은 항목은 모두 Minor 이며 G-1(SC-7 비용 해석)은 보고서에서 원인을 기록하면 충분하다.

## 10. Act-1 (2026-12-05) — 코드·테스트 Minor 수정

사용자 결정: "코드·테스트 Minor만 수정". G-1·G-7·G-8 은 기록만 한다.

| Gap | 조치 | 증거 |
|---|---|---|
| G-2 R5 초과 폭 | 몫이 생략 표시보다 작으면 본문 없이 머리말만 남김 → 머리말·구분자 합계가 상한 안이면 상한을 지킨다 | `evidence_budget_policy.py` `_cut`, T-11 에 `len ≤ max`·표시 없음·kept 0 단언 추가 |
| G-3 빈 본문 오표시 | `len(body) <= max(keep, 0)` 이면 원문 — 빈 본문은 잘린 것으로 치지 않음 | `test_empty_body_with_tiny_share_is_not_marked` |
| G-4 A-1 워커 수 | `_big_messages` 를 재현과 같은 5워커로(오래된 순 주가 이력 `BAR_LAST` 최신 값 보존 단언 포함) | `test_workflow_compiler_evidence_budget.py` `WORKERS` |
| G-5 테스트 공백 | JSON 배열·앞뒤 공백 JSON 압축, T-6 앞·뒤+표시, FR-09 DI 소스 검사 추가 | 각 테스트 |
| G-6 로그 단위 | 로그에 `compacted_chars`·`kept_body_chars`(본문 단위) 추가, 항목별 `compacted` 추가. 기존 `kept_chars`(블록 전체 길이) 유지 | `EvidenceBudgetResult.compacted_chars/kept_body_chars`, A-3·`test_result_totals` |

검증: 새 테스트 39 passed(Red 4 → Green), 관련 스위트 2,199 passed, ruff 새 파일 0·수정 파일 기준선 대비 E402 1건(주변 import 관례와 동일), 재현 덤프 재적용 결과 동일(20,000자, 본문 218/6,819/5,633/164/6,819).

**Act-1 후 재추정 Match Rate ≈ 96.8%** (Structural 100 · Functional 98 · Contract 99 · Runtime 93 — G-1·G-7·G-8 잔존, 메인 세션 추정)

남은 기록 항목(보고서 이월):
- G-1 실행 전체 비용 +15% — final_answer+근거 판정 1→2회, 이번 변경 경로 밖. 재실런으로 편차 확인은 후속.
- G-7 깊은 중첩 JSON 의 RecursionError 미처리, G-8 `1e400`·중복 키 등 json 표준 동작.
