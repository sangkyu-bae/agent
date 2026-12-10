# dart-corp-name-search Design Document

> **Summary**: DART MCP 서버에 `search_corp(name, limit)` 를 추가한다. 정규화·순위는 domain 순수 함수, usecase 는 기존 `corp_index()` 캐시 값을 넘겨 검색만 한다(C안).
>
> **Project**: sangplusbot — agent_mcp `mcp-dart-server` (+ idt 실측)
> **Author**: 배상규
> **Date**: 2026-12-09
> **Status**: v0.2 (Check 반영)
> **Planning Doc**: [dart-corp-name-search.plan.md](../../01-plan/features/dart-corp-name-search.plan.md)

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

### 1.1 Design Goals

- 추가 외부 호출 없이(캐시 적재 후 HTTP 0회) 회사명으로 상장사 후보를 찾는다.
- 결과만 보고 에이전트가 다음 행동(바로 코드 사용 / 사용자 확인 / 다른 표기로 재시도)을 고를 수 있게 한다.
- 기존 3개 도구의 입력 계약과 동작은 바꾸지 않는다.

### 1.2 Design Principles

- 규칙(정규화·순위)은 domain 순수 함수 — I/O 없음, TDD 로 먼저 고정.
- gateway·port 는 바꾸지 않는다 — `corp_index()` 가 이미 `CorpEntry(corp_name 포함)` 를 준다.
- 판단 없음(서버 원칙): 후보를 "고르지" 않는다. 순위와 일치 종류만 알려 주고 선택은 에이전트 몫.
- 상장폐지 종목코드는 거르지 않고 안내만 한다(사용자 결정, 2026-12-09). corpCode.xml 에 폐지 회사의 종목코드가 남아 있어(예: "LG" → LG파워콤) 후보에 섞일 수 있다. 상장 여부 확인은 다른 서버(KIS) 의존이 생기므로 이번 범위에서 제외. 안내 위치: HINT_PARTIAL, 도구 설명 Returns 절, registration.json, 서버 CLAUDE.md.
- 도구 설명은 두 독자를 따로 본다(v0.2). 위저드 도구 선별기는 `Args:` 앞 요약 첫 200자만 읽고, 실행 에이전트는 설명 전체를 읽는다. 그래서 요약에는 "무엇으로 무엇을 만드는가·언제 먼저 필요한가"만 두고, 동작 규칙·확인 지시·오류 코드는 `Args:` 뒤 `Returns:` 절에 둔다(§4.2).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 | B: 분리 극대화 | **C: 균형** |
|----------|:-:|:-:|:-:|
| 접근 | usecases.py 안에 정규화·순위 | gateway 가 이름 색인 별도 캐시 + port `corp_names()` | domain `corp_search.py` + usecase 는 `corp_index().values()` 전달 |
| 파일 | 4 | 7~8 | 6 (신규 1) |
| 성능 | 선형 ~3.9k | 사전 조회 | 선형 ~3.9k |
| 유지보수 | 규칙이 usecase 에 섞임 | 캐시 두 벌 일관성 부담 | 규칙·흐름 분리 |
| 위험 | 낮음 | 중간 | 낮음 |

**Selected**: C — **Rationale**: 상장사 수천 건 선형 탐색은 수 ms 라 별도 색인이 필요 없고(B 과설계), 규칙을 domain 단위 테스트로 고정할 수 있다(A 보다 나음). 사용자 선택(2026-12-09).

### 2.1 Component Diagram

```
server.py  @app.tool search_corp(name, limit)
   │
tools/__init__.py  search_corp() ─▶ usecases.search_corp(services, name, limit)
                                        │  index = await gateway.corp_index()   (기존, TTL 캐시)
                                        │  domain.corp_search.search(index.values(), name, limit)
                                        ▼
                                   CorpSearchOutcome ─▶ views.search_result ─▶ schemas.CorpSearchResult
```

### 2.2 Data Flow

`name` → `normalize_corp_name`(빈 결과면 INVALID_ARGUMENT, HTTP 0회) → `corp_index()`(캐시 없으면 corpCode.xml 1회) → 전 항목의 `corp_name` 정규화·비교 → 등급별 정렬 → 상위 `limit` 개 + `matched`·`truncated`·`hint`.

입력 검증(빈 이름·길이·limit)은 **`corp_index()` 호출 전**에 한다 — 잘못된 입력은 네트워크를 타지 않는다(기존 `test_bad_symbol_never_calls_dart` 와 같은 원칙).

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `domain/corp_search.py` | `domain/models.CorpEntry`, `exceptions.InvalidArgument`, `unicodedata`, `re` | 정규화·매칭·정렬 |
| `application/usecases.search_corp` | `Services.gateway.corp_index`, `domain.corp_search` | 흐름 |
| `application/views.search_result` | `schemas.CorpSearchResult` | 응답 변환 |

---

## 3. Data Model

### 3.1 Domain

```python
# domain/corp_search.py
class MatchKind(StrEnum):
    EXACT = "exact"      # 정규화 이름 == 정규화 질의
    PREFIX = "prefix"    # 정규화 이름이 질의로 시작
    CONTAINS = "contains"  # 그 밖에 질의를 포함

@dataclass(frozen=True)
class CorpMatch:
    entry: CorpEntry
    kind: MatchKind

@dataclass(frozen=True)
class CorpSearch:
    normalized: str
    matches: list[CorpMatch]   # 상위 limit 개, 정렬 완료
    matched: int               # 잘리기 전 전체 일치 수
    exact_total: int = 0       # 잘리기 전 exact 수 — hint 가 limit 에 가려진 동명 회사를 놓치지 않게(v0.2, Check G-3)

NAME_MAX_CHARS = 50
LIMIT_MIN, LIMIT_MAX, LIMIT_DEFAULT = 1, 30, 10

def normalize_corp_name(raw: str) -> str
def validate_query(name: str, limit: int) -> str   # 입력 검증 + 정규화 질의. usecase 가 corp_index() 전에 부른다(§2.2)
def search(entries: Iterable[CorpEntry], name: str, limit: int) -> CorpSearch
```

**정규화 규칙** (`normalize_corp_name`) — 순서대로:

1. `unicodedata.normalize("NFKC", raw)` — `㈜`→`(주)`, 전각 영문·괄호→반각. (Plan FR-02 의 NFC 를 NFKC 로 구체화: `㈜` 처리를 별도 규칙 없이 해결)
2. 법인 표기 제거: `(주)`, `주식회사`, `(株)` — 위치 무관, 전부.
3. 공백 전부 제거(`\s+`).
4. 영문 대문자화(`.upper()` — 한글 영향 없음).

색인 쪽 `corp_name` 에도 같은 함수를 적용한다(예: corpCode 에 `(주)` 가 붙은 이름이 있어도 일치).

**매칭·정렬** (`search`):

- 질의 정규화 결과가 빈 문자열이거나 원문이 `NAME_MAX_CHARS` 초과 → `InvalidArgument`.
- `limit` 이 1~30 밖 → `InvalidArgument`.
- 각 entry: 정규화 이름 `n`, 질의 `q` → `n == q` EXACT / `n.startswith(q)` PREFIX / `q in n` CONTAINS / 그 밖 제외.
- 정렬 키: `(kind 등급 0/1/2, len(entry.corp_name), entry.stock_code)` — 결정적.
- `matched` = 전체 일치 수, `matches` = 앞 `limit` 개, `exact_total` = 잘리기 전 exact 수.

### 3.2 Response Schema

```python
class CorpCandidateOut(BaseModel):
    corp_name: str
    stock_code: str
    corp_code: str
    modify_date: str
    match: str          # "exact" | "prefix" | "contains"
    exact: bool         # match == "exact" (LLM 이 읽기 쉽게)

class CorpSearchResult(BaseModel):
    query: str
    normalized: str
    matched: int
    truncated: bool     # matched > len(candidates)
    hint: str
    candidates: list[CorpCandidateOut]
```

**hint 문구** (views 에서 결정적 생성, exact 수는 잘리기 전 `exact_total` 기준):

| 상황 | hint |
|------|------|
| exact 1건 | `정확히 일치하는 상장사 1곳 — stock_code 를 다른 도구의 symbol 로 쓰세요.` |
| exact 2건 이상 | `같은 이름의 상장사가 여러 곳입니다 — 사용자에게 어느 회사인지 확인하세요.` |
| exact 0, 후보 있음 | `정확히 일치하는 회사가 없습니다 — 후보 중 어느 회사인지 사용자에게 확인하세요. 후보에 상장폐지된 회사가 섞일 수 있습니다.` |
| 후보 0 | `일치하는 상장사가 없습니다 — 정식 회사명이나 6자리 종목코드를 사용자에게 확인하세요. 비상장사·우선주 이름은 찾지 못합니다.` |

### 3.3 Database Schema

없음 (MCP 서버는 저장소 없음). idt `tool_catalog` 에는 동기화로 행 1개가 추가될 뿐 스키마 변경 없음.

---

## 4. API Specification (MCP tool)

### 4.1 Tool List

| Tool | 변경 | 입력 |
|------|------|------|
| `search_corp` | **신규** | `name: str`, `limit: int = 10` |
| `find_corp` | 설명 첫 문단 1문장 + `Args: symbol` 줄 | 불변 |
| `get_financials` | 설명 첫 문단 1문장 + `Args: symbol` 줄 | 불변 |
| `list_disclosures` | 설명 첫 문단 1문장 + `Args: symbol` 줄 | 불변 |

### 4.2 search_corp docstring (확정 문구, v0.2)

**규칙**: `Args:` 앞 요약은 160자 이하로 "이름→코드 변환·먼저 필요" 만 담는다. 동작 규칙·확인 지시·오류 코드는 `Args:` 뒤 `Returns:` 절에 둔다. 위저드 선별기(idt `tool_selection/prompts.py`, gpt-4o-mini)는 `Args:` 앞 첫 200자만 읽기 때문이다. idt 인자 요약 파서(`tool_catalog/args_summary.py`)는 `Returns:` 머리에서 멈춘다. 이 규칙은 `tests/test_server.py` 가 고정한다.

```
종목명·회사명을 6자리 종목코드로 바꿉니다(이름→코드 변환). 종목코드를 입력으로 받는 다른 주식·공시
도구를 회사 이름으로 쓰려면 이 도구가 꼭 먼저 필요합니다. OpenDART 고유번호(corp_code)도 함께 줍니다.

Args:
    name: 회사명 (예: "삼성전자", "(주)카카오", "sk하이닉스")
    limit: 최대 후보 수. 1~30, 기본 10

Returns:
    공백·대소문자·(주)·주식회사 표기는 무시합니다. 정확히 일치(exact) → 이름으로 시작(prefix)
    → 이름에 포함(contains) 순으로 최대 limit 개 후보를 줍니다. exact 가 1곳이면 그 stock_code 를
    쓰고, exact 가 없거나 여러 곳이면 고르지 말고 사용자에게 확인하세요. hint 에 다음 행동이
    적혀 있습니다. 종목코드가 있는 회사만 찾되(비상장사·우선주 이름 제외) 이미 상장폐지된
    회사도 후보에 섞일 수 있습니다. 일치가 없으면 candidates 가 빈 목록입니다(오류 아님).
    부작용이 없습니다.
    거부 코드: INVALID_ARGUMENT(빈 이름, 50자 초과, limit 1~30 밖).
    실패 코드: DART_AUTH_FAILED / DART_RATE_LIMITED / DART_UNAVAILABLE / DART_REQUEST_ERROR.
```

v0.1 문구(요약에 규칙·확인 지시 포함)로는 위저드 추천 0/5였다. 회차별 수치는 analysis §5.1.

기존 3개 도구는 두 곳을 바꾼다.

- 설명 첫 문단(선별기가 읽는 요약 안): `입력은 6자리 종목코드입니다 — 회사명만 있으면 search_corp 로 먼저 코드를 찾으세요.`
- `Args: symbol:` 줄(인자 요약 V120 이 읽음): `symbol: 국내 6자리 종목코드 (예: "005930"). 회사명만 있으면 search_corp 로 먼저 찾으세요`

### 4.3 registration.json

- `description` 도구 목록 맨 앞에 `search_corp(name, limit?) 회사명→종목코드 후보(exact/prefix/contains, hint)` 추가.
- `input_schema.properties` 에 `name`(string, "search_corp 필수. 회사명"), `limit`(integer 1~30, default 10, "search_corp 선택") 추가. `symbol` 설명에 "회사명만 있으면 search_corp 먼저".

---

## 5. UI/UX Design

해당 없음 (idt 화면 변경 없음). 위저드·에이전트 대화에서 도구 설명이 그대로 쓰인다.

---

## 6. Error Handling

| Code | 원인 | 시점 |
|------|------|------|
| INVALID_ARGUMENT | 빈 이름·정규화 후 빈 문자열(`"(주)"`), 50자 초과, limit 범위 밖 | `corp_index()` 전 (HTTP 0) |
| DART_AUTH_FAILED 등 | 캐시 미적재 상태에서 corpCode.xml 받기 실패 | 기존 gateway 그대로 |

후보 0건은 오류가 아니다 — `matched: 0`, `candidates: []`, hint 로 안내.

---

## 7. Security Considerations

- 입력은 메모리 비교에만 쓰이고 외부 요청 URL 에 들어가지 않는다(인젝션 경로 없음).
- 길이 상한 50자로 과도한 입력 차단. 키·URL 이 응답·로그에 나오지 않는 기존 규칙 유지(`@logged_tool` 은 인자만 기록 — 회사명은 민감정보 아님).

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool | Phase |
|------|--------|------|-------|
| 단위 (domain) | `normalize_corp_name`, `search` | pytest | Do module-1 |
| 단위 (application) | `usecases.search_corp` (FakeDart) | pytest | Do module-2 |
| 서버 배선 | `tests/test_server.py` (등록·docstring·세션 호출·payload) | pytest + MCP in-memory | Do module-2 |
| 로컬 실 DART | `search_corp` 1회 (SC-1) | 재빌드한 8011 컨테이너 | Do module-3 |
| idt 실측 | 위저드 추천 5회(SC-6), 이름만 준 실런(SC-7) | TestClient 인프로세스 | Do module-3 |

### 8.2 테스트 케이스

| ID | 대상 | 케이스 | 기대 |
|----|------|--------|------|
| T-1 | normalize | `" 삼성 전자 "`, `"(주)카카오"`, `"㈜카카오"`, `"카카오 주식회사"`, `"sk하이닉스"`, `"ＳＫ하이닉스"` | `삼성전자`, `카카오`×3, `SK하이닉스`×2 |
| T-2 | search | 색인 {삼성전자, 삼성SDI, 삼성물산, 삼성전기, 제일삼성(가상)} + `"삼성전자"` | 1순위 삼성전자 EXACT, matched=1 |
| T-3 | search | 같은 색인 + `"삼성"` | EXACT 0, PREFIX 4개가 CONTAINS(제일삼성)보다 앞, 동급은 이름 길이·코드 순 |
| T-4 | search | `limit=2` + `"삼성"` | matches 2, matched 5, (views) truncated true |
| T-5 | search | `"없는회사"` | matched 0, 빈 목록 |
| T-6 | search | `""`, `"   "`, `"(주)"`, 51자 | InvalidArgument |
| T-7 | search | limit 0, 31 | InvalidArgument |
| T-8 | search | 색인 이름이 `"(주)한빛"` + 질의 `"한빛"` | EXACT |
| T-9 | usecase | 잘못된 입력 | `dart.calls == []` (corp_index 미호출) |
| T-10 | usecase | 정상 입력 | corp_index 1회만, company/financials 호출 0 |
| T-11 | views | exact 1 / exact 2 / exact 0 후보 有 / 후보 0 | hint 4종 문구 |
| T-12 | server | `EXPECTED_TOOLS` 에 search_corp, docstring ≥120자, 세션 호출 카운트, payload `candidates[0].stock_code` | 통과 |
| T-13 | server | 기존 3개 도구 docstring 에 `search_corp` 언급 | 통과 |
| T-14 | 회귀 | 기존 DART 테스트 전부 | green |
| T-15 | server | search_corp 요약(Args 앞) ≤160자·`exact` 없음·"종목코드로 바꿉니다"·"먼저 필요" 포함, 상장폐지 안내는 Args 뒤, 기존 3개 도구 요약 200자 안에 search_corp (v0.2) | 통과 |
| T-16 | search·views | 동명 exact 2곳 + limit=1 → `exact_total` 2, hint 는 exact 2건 이상 문구 (v0.2, Check G-3) | 통과 |

### 8.3 실측 (module-3)

- SC-1: 로컬 실 DART `search_corp("삼성전자")` → `005930` exact, `"삼성 전자"`·`"(주)카카오"`·`"sk하이닉스"` 1순위 확인(SC-2 실데이터 보강).
- SC-6: idt MCP 동기화 → 위저드 tools 단계에 "종목명을 받으면 DART 재무와 최근 주가로 투자 검토 보고서를 워드로 만드는 에이전트" 5회 → `search_corp` 포함 5/5. 스크립트는 wizard-tool-dependencies 의 `wtd_m5.py` 패턴(인프로세스 TestClient).
- SC-7: `search_corp` 를 포함해 새로 만든 에이전트에 "삼성전자 투자 검토 보고서 만들어줘" 1회 이상 → 코드 되묻기 없이 보고서 재무 표(매출·영업이익) 채움. "삼성" 만 준 경우 되묻는지 1회 관찰(위험 확인용, 성공 기준 아님).

---

## 9. Clean Architecture

### 9.1 Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `normalize_corp_name`, `search`, `MatchKind`, `CorpMatch`, `CorpSearch` | Domain | `src/mcp_dart_server/domain/corp_search.py` (신규) |
| `search_corp`, `CorpSearchOutcome` | Application | `application/usecases.py` |
| `search_result` | Application | `application/views.py` |
| `CorpCandidateOut`, `CorpSearchResult` | Schema | `schemas/__init__.py` |
| `search_corp` 래퍼 | Tools | `tools/__init__.py` |
| `@app.tool search_corp` + 기존 docstring | Interface | `server.py` |

### 9.2 Dependency Rules

`domain` 은 `application`·`infrastructure` 를 import 하지 않는다(`tests/test_layers.py`). `tools` 는 domain 을 직접 import 하지 않고 views 를 거친다(기존 규칙).

---

## 10. Coding Convention Reference

- agent_mcp `.claude/rules/code-style.md`·`ddd-layers.md`·`tdd.md`·`mcp-server.md` 따름.
- 모듈 머리에 `Design Ref: dart-corp-name-search.design.md §3.1` 주석.
- ruff·mypy(서버 pyproject 설정) 깨끗.

---

## 11. Implementation Guide

### 11.1 File Structure

```
agent_mcp/mcp-dart-server/
├── src/mcp_dart_server/
│   ├── domain/corp_search.py          (신규)
│   ├── application/usecases.py        (search_corp 추가)
│   ├── application/views.py           (search_result 추가)
│   ├── schemas/__init__.py            (모델 2개 추가)
│   ├── tools/__init__.py              (래퍼 추가)
│   └── server.py                      (도구 등록 + 기존 docstring 3곳)
├── tests/domain/test_corp_search.py   (신규)
├── tests/application/test_usecases.py (추가)
├── tests/application/test_views.py    (신규 또는 기존 위치 — hint)
├── tests/test_server.py               (EXPECTED_TOOLS·CALLS 갱신, payload 테스트)
├── registration.json
└── CLAUDE.md
```

### 11.2 Implementation Order

1. [ ] T-1~T-8 작성(Red) → `domain/corp_search.py` (Green)
2. [ ] T-9~T-11 → usecase·schema·views
3. [ ] T-12~T-13 → tools·server 등록·docstring, T-14 전체 회귀
4. [ ] registration.json·CLAUDE.md
5. [ ] (사용자 확인 후) 로컬 DART MCP 재빌드·재기동 → idt MCP 동기화 → SC-1·6·7 실측

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| domain 검색 규칙 | `module-1` | `corp_search.py` + T-1~T-8 | 10~15 |
| 도구 배선 | `module-2` | usecase·views·schemas·tools·server·docstring·registration·CLAUDE.md + T-9~T-14 | 15~20 |
| 실측 | `module-3` | 재빌드·동기화·SC-1/6/7 | 15~25 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` (worktree `../wt/dart-corp-name-search`, agent_mcp) | 25~35 |
| Session 2 | Do | `--scope module-3` | 15~25 |
| Session 3 | Check·Report | 전체 | 20~30 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-09 | 초안 — C안(domain corp_search + usecase 가 corp_index 값 전달), NFKC 정규화, MatchKind 3등급, hint 4종, 기존 docstring symbol 줄 갱신 | 배상규 |
| 0.2 | 2026-12-10 | Check 반영 — §4.2 도구 설명을 요약(Args 앞)·Returns 절로 나눔(위저드 추천 0/5→5/5), 기존 3개 도구 첫 문단 안내, 상장폐지 안내만(§1.2·§3.2), `validate_query`·`exact_total` 추가(§3.1), T-15·T-16 | 배상규 |
