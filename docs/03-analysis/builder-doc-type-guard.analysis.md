# builder-doc-type-guard Analysis (Check)

> **Feature**: builder-doc-type-guard
> **Date**: 2026-12-06
> **Plan**: [builder-doc-type-guard.plan.md](../01-plan/features/builder-doc-type-guard.plan.md) (v0.3)
> **Design**: [builder-doc-type-guard.design.md](../02-design/features/builder-doc-type-guard.design.md) (v0.2 C안)
> **방식**: 정적 분석(gap-detector) + 실행한 테스트 결과. §7 에서 실제 LLM(Claude)·화면·API 실측으로 재검증

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 문서생성기는 문서 유형 없이는 실행되지 않는데 위저드·스튜디오·서버 어디에서도 이를 만들거나 막지 않는다. E2E ③에서 확인된 "저장하면 반드시 실패" 경로 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 보고서 에이전트를 만드는 사람) |
| **RISK** | 서버 차단이 기존에 문서 유형 없이 저장된 에이전트의 다른 수정까지 막음 / 초안 LLM 실패 시 위저드 진행이 막힘 / 같은 위저드를 고치는 wizard-role-subagents 와 충돌 |
| **SUCCESS** | E2E ③ 요청으로 위저드→저장 시 문서 유형이 함께 저장되고 실행 첫 회에 docx 생성 / 문서 유형 없는 신규 저장은 화면·서버 모두 거부 / 기존 미등록 에이전트의 이름 수정은 통과 / Fix 탭 재요청 후 문서생성기 유지 |
| **SCOPE** | 백엔드: 초안 생성(LLM 1회)·저장 검증(create/update/파이프라인)·composer 도구 id 정규화 / 프론트: 위저드 문서 유형 카드·스튜디오 저장 차단 |

## 실행 검증 요약

- 구현: 다른 세션이 남긴 worktree 미커밋 변경을 WIP 커밋(07196a6) 후 origin/master 병합(4c5933f, 충돌 없음 — kb-scope-publish-sync 의 `UpdateAgentUseCase`·라우터 변경과 공존)
- 백엔드 관련 2,284 passed(실패 1 = 기준 `test_anthropic`), 전체 16,026 passed · 65 failed = 기준 63 + 시간 의존 2(단독 통과)
- 프론트 관련 79파일 793 passed, 린트 오류 2 는 `AgentBuilderPage` set-state-in-effect 로 master 와 같음

## 1. 일치율

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 97% | §11.1 파일·DI(`main.py:6896`, `:7533`) 모두 있음. §6.2 `validate_pipeline` 대신 `PipelinePolicy.validate_generator_tools` 가 `validate_create` 호출 |
| Functional | 95% | 자리 표시 코드 없음. Minor 3 감점 |
| Contract | 96% | 요청·응답 필드·422 접두어가 서버·화면·설계 일치, 요청 길이 제한만 서버에만 |
| **정적 종합** | **95.8%** | 0.2×97 + 0.4×95 + 0.4×96 |

확인 항목:
- 수정 예외: `tool_ids` None 이면 검사 생략(`update_agent_use_case.py:267`), 원래 문서생성기 보유면 문서 유형 무관 통과(`policies.py:174`)
- 다른 생성 경로: fork(`fork_agent_use_case.py:131`)·auto_fork(`auto_fork_service.py:97`)는 `repo.save` 직접, auto_agent_builder 는 별도 요청 경로, 시장 분석 `agent_creator.py:79` 는 문서생성기 없음 → 의도하지 않은 차단 없음
- 초안 LLM: `INTERNAL_LLM_TAG`(`outline_draft_use_case.py:91`), 20초 `wait_for`, 실패·시간 초과·0섹션 모두 200 `degraded=true`, `MAX_DRAFT_SECTIONS=10`, 출력 형식은 키워드 추론(둘 다·없음 → docx)
- Fix 탭: 표기 정규화 후 판정(`compose_agent_use_case.py:330`) — 문서생성기 유지, 진짜 환각 id 는 계속 제외. 초안 유지(`agentFormPrefill.ts:67`, FR-10)
- 위저드: 카드는 확정 도구에 문서생성기 있을 때만(`AgentCreateEntryPage/index.tsx:583`), [계속]은 문서 유형 확정만으로 활성(`DocumentsStep.tsx:61`)
- 스튜디오: 저장 전 화면 차단·수정 예외(`AgentBuilderPage/index.tsx:349`)

## 2. 결함 목록

| # | 심각도 | 내용 | 위치 | 확신 |
|---|---|---|---|:-:|
| G-1 | Important | 논스톱 생성에서 문서생성기가 골라지면 앞 단계 LLM 비용을 다 쓴 뒤 CREATE 전 422 로 끝나고, 사용자가 빠져나갈 길이 없다(논스톱 화면에서 422 문구 표시도 미확인) | `agent_create_pipeline/use_case.py:344` | 70% |
| G-2 | Minor | 서버는 요청 1000·목적 300·이름 200자 제한인데 카드는 자르지 않고 보냄 → 1000자 초과 요청은 항상 빈 카드 | `GenerationTypeRequestCard.tsx:49-53` ↔ `schemas.py:6-8` | 75% |
| G-3 | Minor | 수정 화면에서 기존 에이전트 정보가 아직 안 불러와졌을 때 저장하면 원래 문서생성기 보유 에이전트도 막힐 수 있음 | `AgentBuilderPage/index.tsx:352` | 60% |
| G-4 | Minor | 도구 단계에서 문서생성기를 뺐다가 다시 넣으면 이전 초안·확정 상태가 남음(스튜디오 전달 때는 걸러짐, Design F-5 "초안 버림"과 다름) | `AgentCreateEntryPage/index.tsx:376-421` | 70% |

## 3. Plan Success Criteria

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 | ⚠️ Partial | 코드 경로·T-2·3 통과, 실제 LLM 섹션 ≥3 미확인 |
| SC-2 | ⚠️ Partial | 저장 경로 연결, 채팅 실행 docx 미확인 |
| SC-3 | ✅ Met | T-4·F-3 |
| SC-4 | ✅ Met | 화면 차단 + 서버 422 (Plan 의 400 은 422 로 정정) |
| SC-5 | ✅ Met(테스트) | T-8·F-7, 로컬 `a0c8efc8` 화면 미확인 |
| SC-6 | ⚠️ Partial | T-11·12 통과, 실제 LLM Fix 탭 미확인 |
| SC-7 | ✅ Met | 카드 표시 조건, 프론트 793 passed |

## 4. 코드와 달라진 문서 항목

- Design §2.1·§2.3 "ChatOpenAI(설정 모델)" → 실제는 관리자 설정·PII 마스킹을 따르는 `UtilityLLMProviderPort`(코드가 맞음)
- Design §6.2 `validate_pipeline` → `PipelinePolicy.validate_generator_tools` 가 `validate_create` 호출
- Plan FR-02 섹션 상한 20 → Design·코드 10
- Plan FR-07·08·SC-4 "400" → 422
- Plan FR 상태 Pending → 구현 반영 필요

## 5. 남은 실측

- L1: outline-draft 401(무토큰)·200(E2E ③ 문장 → 섹션 ≥3·docx), 저장 422(문서생성기만·유형 없음)·200(기존 보유 이름 수정)
- 화면: 위저드 → 스튜디오 저장 → 채팅 실행 docx(SC-2), Fix 탭 "프롬프트만 간결하게" 후 문서생성기 유지(SC-6)

---

## 6. Act-1 (2026-12-06)

사용자 결정: 논스톱 생성은 초안 자동 채움, Minor 3건도 함께 수정.

| # | 결과 | 내용 | 근거 |
|---|---|---|---|
| G-1 | 수정 | 파이프라인 CREATE 에서 문서생성기가 골라지면 주입받은 `DraftGenerationOutlineUseCase` 로 초안 1회 → `document_generation_type` 에 넣어 저장. degraded·0섹션·미주입이면 기존처럼 저장 전 422. 정지 지점(TOOLS·PROMPT)에서는 초안을 만들지 않음. 요청 1000·목적 300·이름 200자로 잘라 보냄 | `agent_create_pipeline/use_case.py` `_draft_generation_type`, DI `main.py`(`_pipeline_outline`), 테스트 6건 `test_use_case_generator.py` |
| G-2 | 수정 | 카드가 초안 요청을 서버 제한 길이로 잘라 보냄. 상한은 `OUTLINE_REQUEST_LIMITS`(`types/documentGenerator.ts`) | `GenerationTypeRequestCard.tsx` sendRequest, 카드 테스트 1건 |
| G-3 | 변경 없음 | 수정 화면은 상세가 `can_edit` 로 불러와지기 전에는 폼 대신 로딩 화면이라(`isEditEntryPending`, `AgentBuilderPage/index.tsx:735`) 상세 없이 저장할 수 없다. 서버도 원래 도구 기준으로 다시 판정 | 코드 확인 |
| G-4 | 수정 | 도구 단계에서 문서생성기를 빼면 초안·확정 상태를 버림 → 다시 넣으면 새로 요청하고 미확정으로 시작 | `AgentCreateEntryPage/index.tsx` handleToggleTool, 위저드 테스트 1건(수정 전 실패 확인) |
| 문서 | 수정 | Plan v0.3(섹션 상한 10, 400→422, FR 상태, FR-11 추가), Design v0.2(UtilityLLMProviderPort, `validate_generator_tools`, 논스톱 초안) | — |

검증:
- 백엔드: 파이프라인 65 passed, `-k "pipeline or outline or generator"` 130 passed, 앱 임포트 정상(라우트 85), ruff 신규 오류 0(E501 1건은 기존)
- 프론트: AgentCreateEntryPage·AgentBuilderPage·agent-builder 컴포넌트 486 중 485 passed — 실패 1건 `DocumentThemeSelect` 은 단독 재실행 2회 통과(부하 간헐), eslint 0, tsc 오류 3건은 손대지 않은 테스트 파일의 기존 오류

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 97% | 99% |
| Functional | 95% | 99% |
| Contract | 96% | 99% |
| **정적 종합** | **95.8%** | **99.0%** |

남은 것: §5 실측(L1·화면) — 서버 기동 후. 논스톱 경로 실측은 실제 LLM 초안으로 섹션 ≥1 이 채워져 저장되는지 확인.

---

## 7. 재검증 — 실측 (2026-12-06, Claude)

OpenAI 크레딧 소진(429 `insufficient_quota`)으로, worktree `.env` 의 보조 모델·도구 추천 모델만 `claude-sonnet-5-5` 로 바꿔 실측했다(`UTILITY_LLM_MODEL_NAME`, `TOOL_SELECTOR_PROVIDER/MODEL_NAME`, 원본은 `.env.bak-claude-test`). 초안 UseCase 가 `UtilityLLMProviderPort` 경유라 설정만으로 전환됐다. 서버: worktree 백엔드 8000·프론트 5173.

### 7.1 실측 결과

| 확인 | 결과 | 근거 |
|---|---|---|
| L1 outline-draft 무토큰 | ✅ 401 | `curl` 401 |
| L1 outline-draft E2E ③ 문장 | ✅ 200, 8.8초, 섹션 6·DOCX·degraded=false | 검토 개요 → 최근 공시 → 최신 재무 → 3개월 주가 → 종합 의견 → 리스크 |
| L1 생성 — 문서생성기만·유형 없음 | ✅ 422 `GENERATION_TYPE_REQUIRED:` | `POST /api/v1/agents` |
| L1 수정 — 원래 문서생성기 보유 에이전트 이름만 | ✅ 200 | `[검증] 투자 검토 보고서(역할 분담)` 이름 수정·원복 |
| 화면 SC-3 초안 실패 | ✅ "초안을 만들지 못했습니다. 섹션을 직접 입력하세요." + 빈 패널 | OpenAI 429 상태에서 확인 |
| 화면 SC-1 위저드 카드 | ✅ 도구 추천에 문서생성기 포함 → 문서 단계 카드에 이름·설명·섹션 6 채워짐 → 확정 요약 "섹션 6 · DOCX" | Chrome |
| 위저드 → 스튜디오 | ✅ 도구함 배지 "✓ 투자 검토 보고서 · 섹션 6 · DOCX" | Chrome |
| SC-2 저장 | ✅ `[검증] 문서 유형 가드 투자 검토 보고서`(1aa1d88a) 저장, `document_generation_type` 섹션 6·docx, 워커 `tool_config.type_id` 연결 | GET detail |
| SC-2 첫 실행 | ✅ 222초, `투자 검토 보고서.docx` 생성(42,649바이트, 제목 1~6장), "등록된 문서 유형이 없습니다" 없음 | `POST /agents/{id}/run`(persist_conversation=false), run `fcf3d124` |
| SC-6 Fix 탭 실 LLM | ❌ 미실행 | composer·planner 가 `ChatOpenAI` 하드코딩(`main.py` compose DI)이라 Claude 전환 불가 — 기존 구조, 후속 후보로 기록 |

### 7.2 실측 중 발견·처리

| # | 심각도 | 내용 | 처리 |
|---|---|---|---|
| R-1 | Important | 카드 자동 초안을 `mutate()` 콜백으로 받으면 개발 모드 StrictMode 이중 마운트에서 콜백이 버려져 "목차 초안을 만드는 중…"에서 멈춤(서버는 2초 만에 응답) | 수정 — `mutateAsync` Promise + 로컬 loading, StrictMode 렌더 회귀 테스트 추가. 실패 시 "초안을 만들었습니다" 문구 숨김 |
| R-2 | Minor(기존) | 위저드 프롬프트가 4,785자로 상한 4,000자 초과 → 스튜디오 저장 422. 화면은 글자 수만 보이고 저장 전 막지 않음 | 범위 밖. 실측은 3,900자로 잘라 저장 |
| R-3 | Minor(기존 후보) | 같은 도구를 두 표기(`document_generator`+`internal:document_generator`)로 보낸 PATCH 가 200 으로 통과한 뒤, 그 서버에서 이름만 바꾸는 PATCH 도 `agent_tool` 중복 키 500(재시작하면 해소, DB 무손상) | 범위 밖. 수정 요청의 tool_ids 중복 표기 정규화 부재로 추정 |
| R-4 | 참고 | PATCH 직후 GET detail 이 이전 이름을 돌려줌(DB 는 갱신됨) — 상세 캐시 | 동작 확인만 |

### 7.3 재검증 일치율

| 축 | Act-1 | 재검증 |
|---|:-:|:-:|
| Structural | 99% | 99% |
| Functional | 99% | 99% |
| Contract | 99% | 99% |
| Runtime | — | 87.5% (계획 8건 중 7건 통과, SC-6 미실행) |
| **종합** | **99.0%**(정적) | **95.0%** = 0.15×99 + 0.25×99 + 0.25×99 + 0.35×87.5 |

Plan SC 재판정: SC-1 ✅ · SC-2 ✅ · SC-3 ✅ · SC-4 ✅ · SC-5 ✅(실측) · SC-6 ⚠️ Partial(단위 테스트만) · SC-7 ✅ → **6/7**.

검증(현재 작업 트리 = WIP 커밋 + master 병합 + Act-1 + 공급자 경유 변경): 백엔드 기능 묶음 414 passed(contracts 포함), 프론트 기능 묶음 213 중 211 — 실패 2건(AgentBuilderPage 오프너, 5초 타임아웃)은 단독 재실행 46/46 통과(부하 간헐).
