---
title: LLM에게 후보 중에서 id를 고르게 할 때 — 짧은 번호·한 가지 표기·출력 형식에 키 명시
status: approved
reviewer: 배상규
source_type: conversation
source_refs:
  - idt/src/domain/tool_selection/aliasing.py (AliasBook·build_alias_book·resolve — 번호 t1… ↔ 실제 tool_id)
  - idt/src/infrastructure/tool_selection/prompts.py (MAX_DESCRIPTION_CHARS 200·MAX_SERVER_DESCRIPTION_CHARS 120, 서버 묶음 렌더)
  - 커밋 f14368fc (도구 추천 번호 id·서버 묶음, 위저드 상한 12 — PR #272 머지 45569d06)
  - docs/archive/2026-12/tool-recommendation-coverage/tool-recommendation-coverage.design.md (§1.3 시제품 V0~V3 표, §6 오류 처리)
  - docs/archive/2026-12/tool-recommendation-coverage/tool-recommendation-coverage.report.md (기준선 ③ 0/6 → 10/10)
  - idt/src/infrastructure/wiki/feedback_distiller.py (출력 형식 match_id, _parse_match_id)
  - idt/docs/archive/2026-12/feedback-wiki-reinforce-match/feedback-wiki-reinforce-match.report.md (match_id 0/6 → 6/6)
  - idt/src/application/agent_composer/composer.py (_build_current_config_block — ComposePolicy.to_candidate_tool_id)
  - docs/archive/2026-12/builder-doc-type-guard/builder-doc-type-guard.design.md (H1 재현: 내부 표기 3/3 제외·접두사 없음 3/3 유지, T-11·T-12)
confidence: 0.85
version: 1
created: 2026-12-08
updated: 2026-12-08
verified_at: 45569d06
---

# LLM에게 후보 중에서 id를 고르게 할 때

> 읽는 시점: **LLM이 목록(도구·문서·초안·에이전트 등)에서 골라 id를 돌려주는 기능을 만들거나 고칠 때**,
> 그리고 "LLM 추천이 전부 버려진다 / 늘 새로 만든다 / 있던 항목이 사라진다"를 만났을 때.

## 문제

2026-12 한 달 동안 같은 모양의 결함이 서로 다른 세 곳에서 나왔다. 셋 다 LLM은 "제대로 골랐는데"
id를 돌려주는 방식이 틀려, 서버의 화이트리스트 검증이 결과를 조용히 버렸다.

| 사례 | 증상 | 원인 |
|---|---|---|
| 위저드 도구 추천(③ 종목 보고서) | 6회 모두 핵심 도구 0개 추천(`empty_selection`) | 긴 MCP id(`mcp:{uuid}:{tool}`)를 베끼다 `internal:get_financials`처럼 **지어냄** → 전부 버림 |
| 👎→위키 초안 강화 | 같은 취지 👎 3건이 draft 3건으로 갈라짐 | 시스템 프롬프트 **출력 JSON 형식에 `match_id` 키가 없음** → 원응답 6/6 키 없음(사용자 프롬프트에서만 언급) |
| Fix 탭 재요청 | 문서생성기 도구가 사라짐 | 현재 설정 블록은 `internal:document_generator`, 후보 블록은 `document_generator` — **두 표기가 섞여** LLM이 앞 표기를 돌려주고 검증이 버림(3/3 재현) |

공통점: 화이트리스트 검증(환각 차단)은 옳게 동작했고, 가짜 LLM 단위 테스트는 모두 통과했다.
결함은 "LLM에게 보여준 id 형식"과 "LLM에게 요구한 출력 형식"에 있었다.

## 검증된 사실

### 1. 긴 id는 짧은 번호로 바꿔 보여주고 서버가 되돌린다

시제품 비교(gpt-4o-mini, 후보 69개, 4종 요청 × 6회 — design §1.3):

| 변형 | ③ 재현율 | 형식 오류(버려진 id) | 입력 토큰 |
|---|:-:|:-:|:-:|
| V0 현행(실제 id, top_k 8) | 0.17 | 18 | 7.9k |
| V1 번호 id(t1…, top_k 12) | 0.67 | **0** | 6.4k |
| V2 번호 + 서버 묶음 | 0.83 | 0 | 7.1k |
| V3 V2 + 설명 400자 | 0.81 | 0 | 9.7k |

- 번호만 바꿔도 형식 오류가 0이 되고 토큰도 줄었다(UUID가 사라지므로).
- 실제 조립 경로 실측은 4종 × 10회 모두 기대 도구 전부(40/40), 버려진 추천 0.
- 설명을 200자 → 400자로 늘린 V3는 재현율 향상 없이 +2.5k 토큰 → **기각**. 설명 상한은 200자, 서버 설명 120자.

구현 계약(`domain/tool_selection/aliasing.py`, 순수 함수):
- 번호는 **한 요청 안에서만** 만들고 버린다. 저장·캐시는 해석된 실제 id로만.
- 같은 후보 집합이면 같은 번호(묶음 순서: 내부 → MCP 서버 제목순, 중복 id는 첫 번째만).
- `resolve()`는 번호(`" T3 "`처럼 공백·대소문자 무시)만 바꾸고 **그 밖의 값은 그대로 넘긴다** —
  모델이 실제 id를 직접 써도 통과(하위호환), 목록 밖 번호·지어낸 id는 이후 기존 화이트리스트가 버리고 dropped에 원문이 남는다.
  즉 번호 체계가 화이트리스트를 대체하지 않는다(보안 경계는 그대로).

### 2. 같은 출처의 후보는 묶어서 머리말을 붙인다

후보를 MCP 서버별로 묶고 `[서버 이름] 서버 설명` 머리말을 붙이자 "식별자 조회 도구 → 그 값을 쓰는 도구"
조합(예: 고유번호 조회 + 재무 조회)을 함께 고르기 시작했다(③ 0.67 → 0.83, 실경로 1.0).
시스템 규칙은 **일반 규칙**("다른 도구의 입력값을 먼저 얻어야 하면 그 조회 도구도 고른다")만 두고
특정 서버 이름은 하드코딩하지 않았다(USER-SCENARIOS의 "일반화가 이긴다").

### 3. 돌려받을 키는 **시스템 프롬프트의 출력 형식 예시에** 넣는다

`feedback_distiller`는 사용자 프롬프트에 "같은 주제면 match_id에 그 id를"이라고 썼지만, 시스템 프롬프트의
JSON 출력 형식에는 `match_id`가 없었다 → 원응답 6/6 키 없음. 형식에 `"match_id": "… 또는 null"`과
null 조건만 넣자 6/6. 지시문보다 **출력 형식 예시가 이긴다**.
- 후보 밖 id는 버리되 warning을 남기고, `null`/`"null"` 같은 정상 응답은 로그 없이 처리(로그 소음 방지).
- 확실하지 않으면 null — "잘못 합치는 것보다 새로 만드는 게 낫다"를 프롬프트에 명시.

### 4. 한 프롬프트 안에서 같은 대상을 두 표기로 보여주지 않는다

Fix 탭 composer는 현재 설정 블록에 폼 표기(`internal:x`), 후보 블록에 후보 표기(`x`)를 썼다. LLM은
현재 설정의 표기를 그대로 돌려줬고 후보 화이트리스트가 이를 "후보에 없는 도구"로 제외했다.
해법은 두 가지를 함께: (a) 프롬프트에 넣기 전에 **후보와 같은 표기로 변환**(`ComposePolicy.to_candidate_tool_id`),
(b) 검증 전에 **표기 정규화 후 비교**(진짜 환각 id는 여전히 제외 — T-12).

## 다음에 적용하는 법

1. LLM이 고를 대상의 id가 길거나(UUID·합성명) 접두사 표기가 여러 개면 **번호 alias를 기본값**으로 한다.
   새로 만들지 말고 `aliasing.py`의 방식(요청 단위 번호 → `resolve` → 기존 검증)을 따른다.
2. 응답으로 받을 키는 **시스템 프롬프트 출력 형식 예시**에 null 조건과 함께 쓴다. 사용자 프롬프트 언급만으로는 안 온다.
3. **프롬프트 계약 테스트**를 둔다 — 가짜 LLM은 원하는 JSON을 돌려주므로 이 결함을 절대 못 잡는다
   (`TestMatchIdContract`처럼 "출력 형식 문자열에 키가 있다"를 단언, [[false-green-quality-gates]]).
4. 버린 id는 개수만 세지 말고 **원문을 로그에** 남긴다(dropped). 기준선 측정에서 "id를 지어냈다"를 알아낸 근거가 이것이었다.
5. 품질 판단은 실제 조립 경로로 재는 반복 프로브(같은 요청 N회)로 한다. 서버 이름을 직접 주입한 스모크는
   저장소 cipher 누락 ERROR를 못 봤다([[mcp-runtime-tool-shape]] §6).
6. 프롬프트 변형은 설계 전에 같은 시나리오로 시제품 비교한다 — 이번에 "설명 길이 늘리기"는 비용만 늘린다는 걸 숫자로 기각했다.

## 관련 문서

- LLM 출력 필드 자체의 신뢰 경계: [[llm-output-trust-boundary]]
- 도구 id 표기 3종(`mcp_{srv}` / `mcp:{srv}:{tool}` / `mcp_tool_name`): [[mcp-runtime-tool-shape]], [[router-map]]
- 위저드 파이프라인에서 셀렉터가 도는 위치: [[create-pipeline]]
