# dart-corp-name-search Planning Document

> **Summary**: DART MCP 서버에 회사명으로 상장사를 찾는 `search_corp` 도구를 추가해, 사용자가 "삼성전자"처럼 이름만 말해도 에이전트가 6자리 종목코드를 얻고 다른 도구를 호출할 수 있게 한다.
>
> **Project**: sangplusbot (agent_mcp `mcp-dart-server` + idt 실측)
> **Author**: 배상규
> **Date**: 2026-12-09
> **Status**: Draft (v0.1)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 등록된 시세·공시 도구(KIS 15종, DART 3종)는 모두 6자리 종목코드만 받는다. 사용자가 "삼성전자 보고서"처럼 이름으로 요청하면 `find_corp` 가 CORP_NOT_FOUND 를 내고 에이전트는 코드를 되묻는다(wizard-tool-dependencies SC-2 부분 충족 원인). |
| **Solution** | DART 서버가 이미 하루 캐시로 들고 있는 `corpCode.xml`(상장사 회사명·종목코드·고유번호)을 이름으로 검색하는 `search_corp(name, limit)` 도구를 추가한다. 정확 일치를 맨 앞에, 포함 일치를 그 뒤에 후보 목록으로 돌려준다. |
| **Function/UX Effect** | 이름만 준 요청에서 에이전트가 `search_corp` → 코드 → 재무·시세 도구 순으로 진행한다. 이름이 여러 회사에 걸리면 후보를 보여 주고 고르게 한다. |
| **Core Value** | 사용자가 코드를 외우지 않아도 된다. 추가 외부 API·키·저장소 없이 기존 캐시 재사용으로 해결한다. |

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

## 1. Overview

### 1.1 Purpose

이름만 있는 요청에서 에이전트가 종목코드를 스스로 얻게 한다.

### 1.2 Background

- wizard-tool-dependencies(PR #275) 실측 SC-2: "삼성전자" 입력 → `find_corp` CORP_NOT_FOUND → 코드 되묻기. "삼성전자(005930)" 로는 통과. 이월 항목으로 기록(`docs/archive/2026-12/_INDEX.md`).
- `mcp-dart-server/infrastructure/dart_gateway.py` `corp_index()` 는 `corpCode.xml` ZIP 을 받아 **종목코드 → CorpEntry(corp_code·corp_name·stock_code·modify_date)** 로 상장사만 색인하고 `dart_corp_cache_ttl_sec`(기본 86400초) 동안 재사용한다. 회사명은 이미 메모리에 있으나 이름으로 찾는 길이 없다.
- KIS 서버(`domain/symbols.py`)도 국내는 6자리 코드만 받는다. idt 에도 이름→코드 변환이 없다.

### 1.3 Related Documents

- 이전 사이클: `docs/archive/2026-12/wizard-tool-dependencies/` (report §4.1 이월)
- 서버 규칙: `agent_mcp/.claude/rules/mcp-server.md`, `ddd-layers.md`, `tdd.md`
- 위키: `docs/wiki/backend/patterns/mcp-runtime-tool-shape.md`, `docs/wiki/backend/db/erd-tool-catalog.md`(sync 동작)

---

## 2. Scope

### 2.1 In Scope

- [ ] `search_corp(name, limit=10)` 도구 — 기존 `corp_index()` 캐시 재사용(추가 HTTP 0회, 캐시 미적재 시 `corpCode.xml` 1회)
- [ ] 이름 정규화(domain 순수 함수): 공백 제거·대소문자 무시, `(주)`·`㈜`·`주식회사` 표기 제거
- [ ] 결과 순서: 정확 일치 → 앞부분 일치 → 포함 일치, 같은 등급은 이름 짧은 순·종목코드 순. 각 후보에 `exact` 표시
- [ ] 후보 0건은 오류가 아닌 빈 목록 + 안내 문구(`matched: 0`). 빈 이름·정규화 후 빈 문자열은 INVALID_ARGUMENT
- [ ] 도구 설명(docstring): "회사명만 있을 때 먼저 호출해 종목코드를 얻는다", 여러 후보면 사용자에게 확인. `find_corp`·`get_financials`·`list_disclosures` 설명에도 "이름만 있으면 search_corp 먼저" 한 줄
- [ ] `registration.json`·서버 CLAUDE.md 도구 목록 갱신
- [ ] 로컬 DART MCP(8011) 재빌드 → idt MCP 동기화 → 위저드 추천·이름 입력 실런 실측

### 2.2 Out of Scope

- 영문명 검색(`corp_eng_name`), 오타 허용(유사도) — 사용자 결정으로 제외
- 기존 3개 도구가 이름을 직접 받기(입력 계약 변경)
- KIS 도구의 이름 입력, 해외 종목 티커 검색
- 우선주(`삼성전자우`)·종류주 코드 매핑 — `corpCode.xml` 은 회사 단위라 보통주 코드만 있음(위험 §5에 기록)
- 비상장사 검색(색인이 상장사만 담음)
- idt 쪽 코드 변경(도구 카탈로그는 기존 동기화 경로로 들어옴). 실측에서 필요가 드러나면 Design 에서 다시 판단

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | `search_corp(name: str, limit: int = 10)` 도구 추가. 반환: `query`, `normalized`, `matched`(전체 일치 수), `truncated`, `candidates[]`(corp_name·stock_code·corp_code·modify_date·exact) | High | Pending |
| FR-02 | 정규화: NFC, 공백 전부 제거, 영문 대문자화, `(주)`·`㈜`·`주식회사`·`(株)` 제거. 색인 쪽 회사명에도 같은 정규화 적용 | High | Pending |
| FR-03 | 순위: 정확 일치 > 앞부분 일치 > 포함 일치, 동급은 원래 이름 길이 → 종목코드 오름차순 | High | Pending |
| FR-04 | `limit` 1~30(기본 10), 범위 밖 INVALID_ARGUMENT. `truncated` 로 잘림 표시 | Medium | Pending |
| FR-05 | 후보 0건은 빈 목록과 `matched: 0`. 빈 입력은 INVALID_ARGUMENT. 키·한도·장애 오류는 기존 코드(DART_AUTH_FAILED 등) 그대로 | High | Pending |
| FR-06 | 도구 설명에 사용 시점·여러 후보 처리·반환 코드를 기존 도구에 넘기는 방법을 적고, 기존 3개 도구 설명에 "이름만 있으면 search_corp 먼저" 추가(`Args:` 형식 유지 — idt 인자 요약이 이를 읽음) | High | Pending |
| FR-07 | `registration.json` 설명·input_schema(`name`, `limit`) 와 서버 CLAUDE.md 갱신 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| Performance | 캐시 적재 후 검색 1회 50ms 이하(상장사 약 3,900건 선형 탐색) | 단위 테스트 + 로컬 호출 시간 |
| 외부 호출 | 캐시 적재 후 `search_corp` 는 OpenDART HTTP 0회 | fake gateway 호출 수 검사 |
| 계층 | 정규화·순위는 domain 순수 함수, usecase 가 `corp_index()` 값을 넘김(gateway 변경 없음) | `tests/test_layers.py` |
| 보안 | 키가 응답·로그·예외에 나오지 않음(기존 규칙 유지) | 기존 gateway 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | `search_corp("삼성전자")` 1순위 `005930`, `exact=true` | 단위(fake 색인) + 로컬 실 DART 1회 |
| SC-2 | 정규화: `"삼성 전자"`·`"(주)카카오"`·`"sk하이닉스"` 가 각각 삼성전자·카카오·SK하이닉스를 1순위로 | 단위 |
| SC-3 | `"삼성"` → 후보 2건 이상, 정확 일치 없으면 앞부분 일치가 먼저, `limit` 준수·`truncated` 정확 | 단위 |
| SC-4 | 없는 이름 → `matched: 0` 빈 목록(오류 아님), 빈 입력 → INVALID_ARGUMENT | 단위 |
| SC-5 | 기존 3개 도구 동작 불변(기존 테스트 전부 green), 캐시 적재 후 `search_corp` HTTP 0회 | 회귀 + 호출 수 검사 |
| SC-6 | idt 동기화 후 위저드에 "종목명을 받으면 재무와 주가로 투자 검토 보고서" 요청 5회 → `search_corp` 추천 5/5 | 인프로세스 실측 |
| SC-7 | 코드 없이 "삼성전자 투자 검토 보고서 만들어줘" 실런 → 코드를 되묻지 않고 보고서 재무 표 채움(매출·영업이익) | 실런 1회 이상 |

### 4.2 Quality Criteria

- [ ] agent_mcp: `uv run pytest mcp-dart-server` green, ruff·mypy 깨끗(서버 규칙 기준)
- [ ] idt: 코드 변경이 생기면 해당 테스트 green, 없으면 회귀 생략

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 짧은 이름("삼성", "현대")에 후보가 많아 에이전트가 임의로 하나를 고름 | High | Medium | 도구 설명에 "exact 가 없고 후보가 여럿이면 사용자에게 확인" 명시, 후보에 exact 표시. SC-7 실런에서 되묻기·선택 행동 확인 |
| 우선주·스팩 이름(`삼성전자우`, `○○스팩1호`) | Medium | Medium | 우선주는 범위 밖(보통주로 안내 문구), 스팩은 이름 그대로 검색됨. 실사례 나오면 후속 |
| 위저드가 `search_corp` 를 추천하지 않음 | High | Low | 도구 설명 첫 줄에 "회사명→종목코드". tool-recommendation-coverage 의 서버 묶음 추천으로 DART 도구가 함께 오름. SC-6 로 확인 |
| 같은 회사명 두 상장 코드(재상장·합병 이력) | Low | Low | 후보에 modify_date 포함, 동급은 코드 순 결정적 정렬 |
| 운영 배포 순서(MCP 먼저 → idt 동기화) 누락 시 카탈로그에 도구 없음 | Medium | Medium | 배포 순서와 동기화 1회를 report·archive _INDEX 이월에 기록 |
| 기존 로컬 에이전트는 새 도구를 자동으로 갖지 않음 | Low | High | 새 도구는 에이전트 편집에서 추가해야 함 — 실측은 새로 만든 에이전트로 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `mcp-dart-server` 도구 목록 | MCP API | `search_corp` 추가(기존 3종 입력 계약 불변, 설명 문구만 추가) |
| `domain/rules.py` | Domain | 이름 정규화·순위 함수 추가 |
| `application/usecases.py`·`views.py`·`tools/__init__.py`·`server.py` | App/Interface | 유스케이스·응답 모델·등록 |
| `registration.json`, 서버 `CLAUDE.md` | 문서·등록 | 도구 목록·스키마 |
| idt `tool_catalog` | DB 행 | 동기화로 행 1개 추가(+args_summary), 스키마 변경 없음 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `corp_index()` | READ | `usecases._resolve` (기존 3개 도구) | None — 읽기만 공유 |
| DART 도구 설명 | READ | idt MCP 동기화 → `tool_catalog.description`·`args_summary`(V120) → 위저드 추천·프롬프트 생성기 | 설명 변경이 추천·프롬프트 문구에 반영됨(의도) |
| DART 도구 | CALL | 시장 분석 에이전트(종목 코드로 호출), 로컬 주식 분석 에이전트들 | None — 입력 계약 불변 |

### 6.3 Verification

- [ ] 기존 DART 테스트 전부 green
- [ ] 시장 분석 경로는 코드 입력만 쓰므로 영향 없음(설명 문구 변경만)

---

## 7. Architecture Considerations

- 기존 서버 계층(domain → application → infrastructure, `tests/test_layers.py`)을 그대로 따른다.
- gateway 는 바꾸지 않는다: usecase 가 `corp_index().values()` 를 받아 domain 함수로 검색한다(상장사 수천 건 선형 탐색이면 충분, 별도 이름 색인 캐시 불필요 — Design 에서 측정 후 확정).
- 정규화는 순수 함수라 TDD 로 먼저 고정한다.

## 8. Convention Prerequisites

- agent_mcp 작업은 별도 worktree(`../wt/` 아래), idt 는 코드 변경이 없으면 worktree 없이 메인으로 실측.
- `uv run pytest`(agent_mcp 루트), FastMCP docstring `Args:` 형식 유지.
- 로컬 DART MCP 재빌드·재기동은 사용자 확인 후.

---

## 9. Next Steps

1. `/pdca design dart-corp-name-search` — 응답 모델·순위 규칙·도구 설명 문구 확정, 모듈 분할
2. Do: agent_mcp worktree → TDD(정규화·순위 → usecase → 도구) → 로컬 재빌드·동기화 → 실측(SC-6·7)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-09 | 초안 — DART 서버 새 도구·후보 목록·공백/(주) 정규화·MCP 단위+위저드 실측 (사용자 결정 4건) | 배상규 |
