# dart-corp-name-search Analysis (Check)

> **Feature**: 종목명→코드 도구 (`search_corp`, agent_mcp `mcp-dart-server`)
> **Date**: 2026-12-10
> **Status**: Act-1 반영 v0.2 (99.3%)
> **Plan**: [dart-corp-name-search.plan.md](../01-plan/features/dart-corp-name-search.plan.md) · **Design**: [dart-corp-name-search.design.md](../02-design/features/dart-corp-name-search.design.md)
> **Code**: agent_mcp worktree `wt/dart-corp-name-search` (branch `feat/dart-corp-name-search`, base 4797386, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 이름으로 요청하면 코드만 받는 도구들이 실패해 에이전트가 사용자에게 코드를 되묻는다 |
| **WHO** | P2 에이전트 소유자(주식·공시 분석 에이전트 생성), 그 에이전트를 쓰는 최종 사용자 |
| **RISK** | 짧은 이름("삼성")의 다수 후보·동명이인, 우선주·스팩 등 이름 변형, 위저드가 새 도구를 추천하지 않을 가능성 |
| **SUCCESS** | "삼성전자"→005930 정확 일치 1순위, 정규화 3종 통과, 위저드 추천 5/5, 코드 없이 이름만 준 실런에서 보고서 재무 표 채움 |
| **SCOPE** | agent_mcp DART 서버 도구 1종 + 설명·등록 정보 갱신 → 로컬 재빌드·idt 동기화 → 위저드·실런 실측. idt 코드 변경은 원칙상 없음 |

---

## 1. 결론

- 일치율 **96.8%**. 성공 기준 **7/7** 충족. Critical 결함은 없다.
- 코드 수정이 필요한 항목은 G-3(Minor) 하나다. Important 2건(G-1·G-2)은 코드가 아니라 Design 문서가 실제 결정을 반영하지 못한 것이다.

## 2. 전략 정합성

| 질문 | 판단 |
|------|------|
| wizard-tool-dependencies SC-2 이월(이름만 주면 코드 되묻기)을 해결했는가 | 해결. SC-7 실런에서 `search_corp → get_financials → get_quote` 순으로 호출했고, 코드를 되묻지 않고 3개년 매출·영업이익 표와 docx를 만들었다(130초) |
| 위험 "짧은 이름에서 임의 선택" | 실런으로 확인. "삼성"은 후보 5곳을 보여 주고 어느 회사인지 되물었다(13초) |
| 위험 "위저드가 새 도구를 추천하지 않음" | 실제로 발생. Design 문구로 0/5. 설명 요약을 재구성해 5/5(§5 편차 1) |
| 스코프 | 지켰다. idt 코드 변경 0, gateway·port 변경 0 |

## 3. Plan 성공 기준

| SC | 상태 | 근거 |
|----|:----:|------|
| SC-1 "삼성전자"→005930 exact 1순위 | ✅ | `tests/domain/test_corp_search.py`, 통합 `tests/integration/test_dart_live.py`, 재빌드한 8011 컨테이너에서 실 DART 005930 exact 1순위 |
| SC-2 정규화 3종 1순위 | ✅ | 단위 + 실 DART: 삼성 전자→005930, (주)카카오→035720, sk하이닉스→000660 |
| SC-3 "삼성" 다수 후보·prefix 먼저·limit·truncated | ✅ | `test_corp_search.py`(prefix 다음 contains, 동급은 이름 길이→코드), `tests/application/test_views.py`(truncated) |
| SC-4 없는 이름 빈 목록, 빈 입력 INVALID_ARGUMENT | ✅ | `test_corp_search.py`, `tests/test_server.py`(세션 경유 INVALID_ARGUMENT) |
| SC-5 기존 3개 도구 불변, 캐시 적재 후 HTTP 0회 | ✅ | 단위 120 passed·통합 5 passed. `test_usecases.py`에서 `corp_index`만 1회 호출, 잘못된 입력은 색인을 읽지 않음 |
| SC-6 위저드 추천 5/5 | ✅ | idt 동기화 후 `stop_after=tools` 5회 → `search_corp` 5/5(목록 1순위) |
| SC-7 이름만 준 실런, 되묻기 없이 재무 표 | ✅ | 에이전트 `[E2E] 투자 검토 보고서 (dcns)`(32d71cc0), run 090fb307 |

비기능: 검색 8~12ms(4,024건, 목표 50ms 이하), 계층 검사 통과(domain 허용 목록에 `unicodedata`·`collections`만 추가), ruff·format·mypy 깨끗.

## 4. 점수

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | Design §11.1 파일 전부 존재. 루트 CLAUDE.md·통합 테스트·test_layers도 갱신 |
| Functional | 97% | 정규화 순서·정렬 키·입력 검증 시점·hint 4종이 Design과 같다. 감점: hint 의 exact 수를 잘린 목록에서 셈(G-3) |
| Contract | 93% | 입력·응답 필드·오류 코드·registration 스키마 일치. 감점: 도구 설명(§4.2)과 HINT_PARTIAL(§3.2)이 Design 확정 문구와 다름(G-1·G-2) |
| Runtime | 98% | 단위 120·통합 5·SC-1/6/7 실측 통과. 감점: 줄임말 미검색(G-5, 범위 밖) |

**Overall = 100×0.15 + 97×0.25 + 93×0.25 + 98×0.35 = 96.8%**

## 5. 의도된 편차

| # | 편차 | 평가 |
|---|------|------|
| 1 | `search_corp` 설명의 `Args:` 앞 요약을 2문장("이름→코드 변환, 꼭 먼저 필요, corp_code도 줌")으로 줄이고, 매칭 규칙·확인 지시·오류 코드는 `Args:` 뒤 `Returns:` 절로 옮김 | 타당. 위저드 선별기(gpt-4o-mini)는 설명의 `Args:` 앞 첫 200자만 읽는다(idt `tool_selection/prompts.py`). 실행 에이전트는 설명 전체를 보므로 정보 손실이 없다("삼성"에서 정상적으로 되물음). idt 인자 요약 파서는 `Returns:` 에서 멈춘다(`tool_catalog/args_summary.py`) |
| 2 | 기존 3개 도구 첫 문단에 "입력은 6자리 종목코드입니다 — 회사명만 있으면 search_corp 로 먼저 코드를 찾으세요" 추가 | 타당. Design 이 요구한 `Args:` symbol 줄은 선별기가 잘라내 보지 못한다. 입력 계약은 불변 |
| 3 | 상장폐지 회사를 거르지 않고 안내만(HINT_PARTIAL·도구 설명·registration·서버 CLAUDE.md) | 타당(사용자 결정, 2026-12-09). 서버 "판단 없음" 원칙과 gateway 불변 제약에 맞다 |

### 5.1 위저드 추천 실측 경과 (편차 1의 근거)

| 회차 | 조건 | search_corp 추천 |
|------|------|:---:|
| 1 | Design §4.2 문구(요약에 규칙·확인 지시 포함) | 파이프라인 0/5 |
| 2 | 기존 3개 도구 첫 문단에 search_corp 안내 추가 | 파이프라인 0/5 |
| 3 | 메모리 실험: 짧은 요약(V1)만 | 10/10, 8/8 |
| 4 | 첫 문장만 교체, 규칙 문단은 Args 앞에 유지(재빌드) | 파이프라인 0/5, 선별기 단독 0/8 |
| 5 | 메모리 실험: 요약 2문장(HEAD+corp_code)만 | 8/8, 10/10 (합 18/18) |
| 6 | 최종: 요약 2문장 + 상세는 Returns 절(재빌드) | **파이프라인 5/5** |

교훈: 경량 선별기는 요약 첫 문장의 단어(사용자 요청의 "종목명"과 같은 말)와 요약 길이에 민감하다. "사용자에게 확인하라" 같은 실행 지시가 요약에 섞이면 덜 고른다.

## 6. Gap 목록

| ID | 심각도 | 확신 | 위치 | 내용 | 권장 조치 |
|----|:------:|:----:|------|------|-----------|
| G-1 | Important | 95% | `server.py` search_corp docstring vs Design §4.2 | 설명이 Design "확정 문구"와 다름(편차 1·2). Design 이 옛 문구를 확정으로 둔 채다 | Design §4.2 를 코드에 맞춰 갱신, 규칙 "Args 앞 요약 160자 이하, 동작 설명은 Returns 절" 기록(`test_server.py` 가 강제) |
| G-2 | Important | 90% | `views.py` HINT_PARTIAL vs Design §3.2 | 상장폐지 안내 문장이 Design hint 표·결정 기록에 없다 | Design §3.2 hint 표와 §1.2 원칙에 "상장폐지 코드는 거르지 않고 안내만" 추가 |
| G-3 | Minor | 85% | `views.py:48` | exact 수를 잘린 후보(`matches`)에서 센다. 같은 이름 exact 2곳 이상 + limit=1 이면 HINT_EXACT_ONE("그 코드를 쓰세요")이 나간다. 폐지 코드가 색인에 남아 실제로 생길 수 있다. 기본 limit=10 에서는 영향 없음 | domain `CorpSearch` 에 잘리기 전 exact 수를 두고 views 가 사용. 테스트 1건(exact 2곳 + limit=1 → HINT_EXACT_MANY) |
| G-4 | Minor | 90% | `corp_search.py` `validate_query` | Design §3.1 함수 목록에 없다(색인 읽기 전 검증에 필요). 검증이 usecase·search 에서 두 번 돌지만 비용은 무시할 만하다 | Design §3.1 에 추가 |
| G-5 | Minor | 90% | Plan §2.2 범위 밖 | 줄임말("현대차"→현대자동차) 미검색. "현대차"는 현대차증권만 나오고 HINT_PARTIAL | 이월: 약칭→정식명 별칭 표, 후속 사이클 후보 |
| G-6 | Minor | 70% | `server.py` 주석 vs `test_server.py` 테스트 설명 | 실측 수치 표기가 다르다(0/8·18/18 vs 0/5→10/10) | 이 문서 §5.1 표로 정리. 주석은 그대로 둬도 된다 |
| G-7 | Minor | 75% | `server.py` search_corp Returns 절 | "상장사만 찾습니다"와 "상장폐지된 회사가 섞일 수 있습니다"가 연달아 나와 모순처럼 읽힌다 | 한 문장으로 합칠지 검토(요약 밖이라 추천률 영향 없음) |

## 7. Design C안 결정 확인

| 결정 | 지켜짐 |
|------|:------:|
| 정규화·순위는 domain 순수 함수(`corp_search.py`) | ✅ |
| usecase 는 `corp_index().values()` 만 넘김, gateway·port 불변 | ✅ |
| NFKC 로 `㈜`·전각 처리 | ✅ |
| 입력 검증은 `corp_index` 호출 전(HTTP 0회) | ✅ |
| 일치 3등급, 정렬 (등급, 원래 이름 길이, 종목코드) | ✅ |
| 서버는 후보를 고르지 않음(순위·hint 만) | ✅ |
| tools 는 domain 을 직접 import 하지 않음 | ✅ |

## 8. Act-1 (2026-12-10)

사용자 결정: "문서 + G-3 수정".

| ID | 조치 | 결과 |
|----|------|------|
| G-1 | Design §1.2 에 "도구 설명은 두 독자" 원칙, §4.2 를 실제 문구·규칙(요약 ≤160자, 상세는 Returns 절)으로 갱신 | 해소 |
| G-2 | Design §1.2 결정 기록(상장폐지는 안내만), §3.2 hint 표 HINT_PARTIAL 문구 갱신 | 해소 |
| G-3 | TDD. domain `CorpSearch.exact_total`(잘리기 전 exact 수) 추가, views 가 이 값으로 hint 결정. 테스트 2건(domain·views: 동명 exact 2곳 + limit=1 → HINT_EXACT_MANY) 먼저 실패 확인 후 구현 | 해소 |
| G-4 | Design §3.1 에 `validate_query` 추가 | 해소 |
| G-6 | 이 문서 §5.1 표로 회차별 수치 정리 | 해소 |
| G-7 | Returns 절 문구를 "종목코드가 있는 회사만 찾되(비상장사·우선주 이름 제외) 이미 상장폐지된 회사도 후보에 섞일 수 있습니다"로 합침 | 해소 |
| G-5 | 범위 밖 — 이월 | 이월 |

검증: 단위 122 passed(+2), 실 DART 연동 5 passed, ruff·format·mypy 깨끗. 요약(Args 앞)은 바뀌지 않아 위저드 추천 재실측은 하지 않았다. 로컬 8011 컨테이너는 Act-1 이전 코드 — PR 머지 후 main 으로 재빌드할 때 함께 반영된다.

재채점: Structural 100 · Functional 100 · Contract 100 · Runtime 98 → **Overall = 15.0 + 25.0 + 25.0 + 34.3 = 99.3%**

## 9. 남은 일

- 로컬 8011 은 worktree 코드 상태 — PR 머지 후 main 으로 재빌드
- 이월: G-5 줄임말, 배포 시 MCP 먼저 → idt MCP 동기화

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-10 | 최초 분석(96.8%, SC 7/7) |
| 0.2 | 2026-12-10 | Act-1 — G-1~4·6·7 해소, 99.3% |
