# dart-corp-name-search Completion Report

> **Feature**: 종목명→코드 도구 (`search_corp`, agent_mcp `mcp-dart-server`)
> **Period**: 2026-12-09 ~ 2026-12-10
> **Author**: 배상규
> **Status**: Completed (Match Rate 99.3%, SC 7/7)
> **Code**: agent_mcp PR #9 (branch `feat/dart-corp-name-search`, base 4797386)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| 배경 | wizard-tool-dependencies(PR #275) SC-2 부분 충족. "삼성전자"만 주면 `find_corp` 가 CORP_NOT_FOUND 를 내고 에이전트가 종목코드를 되물었다 |
| 범위 | DART MCP 서버에 `search_corp(name, limit)` 1종 추가, 기존 3개 도구 설명 보강, 등록 정보·문서 갱신, 로컬 재빌드·idt 동기화 후 위저드·실런 실측 |
| 범위 밖 | 영문명·오타 허용·줄임말·우선주·비상장사, 기존 도구 입력 계약 변경, idt 코드 변경 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 96.8% → Act-1 **99.3%** |
| 성공 기준 | **7/7** |
| 테스트 | 단위 122 passed, 실 DART 연동 5 passed, ruff·format·mypy 깨끗 |
| 변경 | agent_mcp 15파일(수정 12, 신규 3), idt 코드 0 |
| 검색 시간 | 8~12ms (상장사 4,024건, 목표 50ms 이하) |

### 1.3 Value Delivered

| 관점 | 전 | 후 |
|------|----|----|
| Problem | 이름만 주면 코드만 받는 도구가 실패하고 에이전트가 코드를 되물었다 | "삼성전자 투자 검토 보고서"가 되묻기 없이 `search_corp → get_financials → get_quote` 로 진행돼 3개년 매출·영업이익 표와 Word 파일까지 나왔다(130초) |
| Solution | — | DART 서버가 이미 하루 단위로 캐시하던 회사 목록(corpCode.xml)을 이름으로 검색한다. 추가 API 호출·키 없음 |
| Function UX Effect | 위저드가 이름→코드 도구를 추천하지 못했다 | 위저드 도구 추천 5/5(목록 1순위). "삼성"처럼 짧은 이름은 후보 5곳을 보여 주고 되묻는다(13초) |
| Core Value | 주식·공시 에이전트를 쓰려면 사용자가 종목코드를 알아야 했다 | 사용자는 회사 이름으로 말하면 된다. 도구를 추가하면 위저드가 고르고 에이전트가 순서대로 쓰는 흐름이 이름 입력까지 이어졌다 |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | "삼성전자" 1순위 005930 exact | ✅ | 단위·통합 테스트, 재빌드한 8011 컨테이너 실 DART |
| SC-2 | 정규화 3종("삼성 전자"·"(주)카카오"·"sk하이닉스") 1순위 | ✅ | 단위 + 실 DART(005930·035720·000660) |
| SC-3 | "삼성" 다수 후보, prefix 먼저, limit·truncated | ✅ | `test_corp_search.py`, `test_views.py` |
| SC-4 | 없는 이름 빈 목록, 빈 입력 INVALID_ARGUMENT | ✅ | 단위 + MCP 세션 경유 |
| SC-5 | 기존 3개 도구 불변, 캐시 적재 후 HTTP 0회 | ✅ | 기존 테스트 green, `corp_index` 만 1회 호출, 잘못된 입력은 색인 미조회 |
| SC-6 | 위저드 추천 5/5 | ✅ | idt 동기화 후 `stop_after=tools` 5회 → 5/5 (설명 재구성 후) |
| SC-7 | 이름만 준 실런, 되묻기 없이 재무 표 | ✅ | 에이전트 32d71cc0, run 090fb307 |

**Overall Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐는가 | 결과 |
|------|------|:--------:|------|
| Plan | DART 서버에 새 도구(기존 도구 입력 계약 불변) | ✅ | 기존 테스트 전부 green |
| Plan | 여러 후보는 목록 반환, 서버는 고르지 않음 | ✅ | "삼성"에서 에이전트가 후보를 보여 주고 되물음 |
| Plan | 정규화는 공백·대소문자·법인 표기만 | ✅ | 줄임말("현대차")은 못 찾음 → 이월 |
| Design | C안: domain 순수 함수 + usecase 가 `corp_index().values()` 전달, gateway·port 불변 | ✅ | 계층 검사 통과, 검색 8~12ms |
| Design | NFKC 정규화(Plan NFC 구체화) | ✅ | `㈜`·전각 영문을 별도 규칙 없이 처리 |
| Design | 입력 검증은 색인 조회 전 | ✅ | 잘못된 입력 HTTP 0회 |
| Do | 상장폐지 회사는 거르지 않고 안내만(사용자 결정) | ✅ | hint·설명·registration·CLAUDE.md 4곳 |
| Do | 도구 설명 요약(Args 앞)과 상세(Returns 절) 분리 | Design v0.1 에서 이탈 → v0.2 반영 | 위저드 추천 0/5 → 5/5 |
| Check | 문서 갱신 + G-3 수정(사용자 결정) | ✅ | 99.3% |

## 2. Related Documents

| 문서 | 경로 |
|------|------|
| Plan | `docs/01-plan/features/dart-corp-name-search.plan.md` |
| Design (v0.2) | `docs/02-design/features/dart-corp-name-search.design.md` |
| Analysis (v0.2) | `docs/03-analysis/dart-corp-name-search.analysis.md` |
| 선행 사이클 | `docs/archive/2026-12/wizard-tool-dependencies/` (SC-2 이월) |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01 | `search_corp(name, limit=10)`, 응답 query·normalized·matched·truncated·hint·candidates | ✅ |
| FR-02 | 정규화(NFKC, 공백, 대문자, 법인 표기), 색인 쪽에도 적용 | ✅ |
| FR-03 | 순위 exact > prefix > contains, 동급은 이름 길이 → 종목코드 | ✅ |
| FR-04 | limit 1~30, truncated | ✅ |
| FR-05 | 0건 빈 목록, 빈 입력 INVALID_ARGUMENT, 기존 오류 코드 유지 | ✅ |
| FR-06 | 도구 설명·기존 3개 도구 안내(Args 형식 유지) | ✅ (요약·Returns 분리로 구체화) |
| FR-07 | registration.json·서버 CLAUDE.md 갱신 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 목표 | 결과 |
|------|------|------|
| 검색 시간 | 50ms 이하 | 8~12ms |
| 외부 호출 | 캐시 적재 후 0회 | 0회 |
| 계층 규칙 | domain I/O 없음 | 통과(허용 목록에 `unicodedata`·`collections` 추가) |

### 3.3 Deliverables

- 신규: `domain/corp_search.py`, `tests/domain/test_corp_search.py`, `tests/application/test_views.py`
- 수정: `application/usecases.py`·`views.py`, `schemas/__init__.py`, `tools/__init__.py`, `server.py`, `registration.json`, 서버·루트 `CLAUDE.md`, 테스트 5개(usecases·server·layers·integration 등)
- 문서: Plan v0.1, Design v0.2, Analysis v0.2, 이 보고서

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 | 제안 |
|------|------|------|
| 줄임말·통칭("현대차"→현대자동차) | Plan 범위 밖. 지금은 현대차증권만 나오고 HINT_PARTIAL | 약칭→정식명 별칭 표(데이터) 후속 사이클 |
| 상장 여부 확인 | 사용자 결정으로 안내만. 폐지 회사가 후보에 섞임 | KIS 시세 조회로 상장 여부 표시(서버 간 의존 검토 필요) |
| 배포 | 운영 미반영 | MCP 먼저 배포 → idt MCP 동기화(V120 배포·MCP 전체 재동기화와 함께) |

### 4.2 Cancelled/On Hold Items

없음.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|----|:-----:|:-----:|
| Structural | 100 | 100 |
| Functional | 97 | 100 |
| Contract | 93 | 100 |
| Runtime | 98 | 98 |
| **Overall** | **96.8** | **99.3** |

### 5.2 Resolved Issues

| ID | 내용 | 조치 |
|----|------|------|
| SC-6 1차 실패 | 위저드 추천 0/5 | 도구 설명 요약을 2문장으로 줄이고 상세를 Returns 절로(아래 §6) |
| G-1·G-2·G-4 | Design 이 실제 결정을 반영하지 못함 | Design v0.2 |
| G-3 | limit 에 가려진 동명 exact 를 hint 가 놓침 | `CorpSearch.exact_total`(TDD) |
| G-6·G-7 | 실측 수치 표기, 설명 문구 모순 | 분석 §5.1 표, 문구 합침 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 서버가 이미 캐시하던 데이터를 다시 쓰는 C안이라 추가 API·키·캐시 없이 끝났다.
- 위저드 추천 실패를 추측으로 고치지 않고, 후보 설명만 메모리에서 바꿔 선별기를 N회 부르는 탐침(DB·MCP 불변)으로 원인을 좁혔다. 재빌드 없이 문구 변형을 여러 개 비교할 수 있었다.

### 6.2 What Needs Improvement (Problem)

- Design 이 도구 설명을 "확정 문구"로 정했지만, 그 문구를 실제로 읽는 위저드 선별기의 동작(Args 앞 200자만 읽음, gpt-4o-mini)을 확인하지 않았다. 실측에서야 0/5 로 드러났다.
- 같은 내용이라도 요약에 "사용자에게 확인하라" 같은 실행 지시나 매칭 규칙이 섞이면 선별기가 덜 골랐다(실 설명 0/8, 요약 2문장 18/18).

### 6.3 What to Try Next (Try)

- 새 MCP 도구를 만들 때는 Design 단계에서 위의 탐침으로 설명 요약을 먼저 실측한다.
- 도구 설명 작성 규칙(요약 = 무엇을·언제 먼저, 상세 = Returns 절)을 MCP 개발 규칙 문서에 올릴지 검토한다(위키 갱신은 `/wiki update` 로만).

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- "위저드 추천" 같은 LLM 판단이 성공 기준이면 Design 에 실측 방법과 표본 수를 함께 적는다. 이번에는 5회 표본이 0/5 와 5/5 로 갈렸고, 원인 분리에는 8~10회 비교가 필요했다.

### 7.2 Tools/Environment

- 로컬 MCP 재빌드는 `docker compose -p agent_mcp --env-file agent_mcp/.env -f <worktree>/docker-compose.yml up -d --build --no-deps <서비스>` 로 worktree 코드를 같은 컨테이너 이름에 올릴 수 있다. 머지 후 main 으로 다시 빌드해야 한다.

## 8. Next Steps

### 8.1 Immediate

1. agent_mcp 코드 커밋·PR (`feat/dart-corp-name-search`)
2. 메인 저장소 문서(Plan·Design·Analysis·Report) 커밋·PR
3. 머지 후 로컬 8011 을 main 으로 재빌드(Act-1 G-3 수정 반영) → idt MCP 동기화
4. `/pdca archive dart-corp-name-search`

### 8.2 Next PDCA Cycle

| 후보 | 근거 |
|------|------|
| 줄임말·통칭 별칭 | §4.1, "현대차" 실측 |
| 상장 여부 표시 | §4.1, "LG" → LG파워콤 |

## 9. Changelog

### v1.0.0 (2026-12-10)

- Added: DART MCP `search_corp(name, limit)` — 회사명→상장사 후보(종목코드·고유번호, exact/prefix/contains, hint)
- Changed: `find_corp`·`get_financials`·`list_disclosures` 설명에 "회사명만 있으면 search_corp 먼저" 안내
- Changed: `registration.json` 설명·input_schema(`name`, `limit`)

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-10 | 완료 보고서 (99.3%, SC 7/7) | 배상규 |
