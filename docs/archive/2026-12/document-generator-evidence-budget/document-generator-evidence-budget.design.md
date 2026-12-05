# document-generator-evidence-budget Design Document

> **Summary**: domain `EvidenceBudgetPolicy`가 워커별 근거를 압축·균등 할당·앞뒤 보존 절단하고, 컴파일러의 새 조립 메서드 `_split_budgeted_context`를 문서생성기·엑셀 생성·표 계산·발표자료 4개 노드가 쓴다. 생성기 인터페이스는 바꾸지 않는다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **Planning Doc**: [document-generator-evidence-budget.plan.md](document-generator-evidence-budget.plan.md)
> **Base**: master `cae77ccd`

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 앞자르기 때문에 뒤에 수집된 워커 근거가 보고서에서 통째로 사라짐 |
| **WHO** | 보고서·발표자료·엑셀을 만드는 에이전트 사용자, P2 에이전트 소유자(MCP 여러 개를 붙이는 경우) |
| **RISK** | ① 균등 할당으로 원래 상한 안에 들던 큰 근거 하나가 덜 들어가 품질 저하 ② 시계열을 앞만 남겨 최신 값이 잘림 ③ JSON 압축이 비JSON 텍스트를 망가뜨림 ④ 세 생성기 중 하나가 정책을 안 거쳐 조용히 옛 동작 유지 |
| **SUCCESS** | 삼성전자 재현 보고서에 재무·현재가·주가 수치 포함("근거 부족" 0), 근거 ≤ 20,000자에 5개 워커 모두 포함, 상한 이하 입력은 압축 외 동일, 생성기 노드 계약 테스트, 신규 회귀 0 |
| **SCOPE** | idt domain 근거 할당 정책 + application 근거 조립(`_split_budgeted_context`) + 4개 노드(문서·엑셀·표 계산·발표) 연결 + DI. 문서추출기·이미지 생성·대화 블록·MCP 서버·프론트 변경 없음 |

---

## 1. Overview

### 1.1 Design Goals

- 같은 상한(20,000자) 안에서 모든 워커의 근거가 일부라도 생성기 LLM에 도달한다.
- 상한 이하 입력은 결과가 바뀌지 않는다(JSON 압축 제외).
- 생성기 3종(문서·엑셀·발표)의 시그니처와 기존 테스트는 그대로 둔다.
- 범위 밖 소비자(문서추출기·이미지 생성)의 근거 블록은 바이트 단위로 그대로다.

### 1.2 Design Principles

- 규칙은 domain 순수 모듈 한 곳(LLM·LangChain 의존 없음, `json` 표준 라이브러리만).
- application은 메시지 해석·로그만, 할당 규칙을 갖지 않는다(선례: `SubAgentContextPolicy`).
- 결정적: 같은 입력 → 같은 출력.
- 기존 `_truncate`(생성기 내부)는 안전망으로 남긴다(정책이 상한을 넘기는 극단값 대비).

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 생성기 `_truncate`에서 재분할 | B: 생성기 인터페이스를 워커 목록으로 | **C: 컴파일러 새 조립 메서드** |
|----------|:-:|:-:|:-:|
| 변경 파일 | 3 + 정책 | 3 생성기 + 포트 + 테스트 다수 | **컴파일러 1 + main 1 + 정책 1(신규)** |
| 워커 경계 정확성 | 구분자 문자열로 추정(워커 본문에 `---`가 있으면 오분할) | 정확 | **정확(메시지 단위)** |
| 범위 밖 소비자 보호 | 자동(생성기만 바뀜) | 추출기와 두 방식 공존 | **기존 메서드 유지로 보호** |
| 기존 테스트 영향 | 작음 | 큼 | **작음** |
| 위험 | 오분할 | 시그니처 변경 범위 | 노드가 잘못된 메서드를 부를 위험 → 계약 테스트 |

**Selected**: C — **Rationale**: 워커 경계를 메시지 단위로 정확히 알고 있는 곳이 컴파일러이고, 생성기 인터페이스를 건드리지 않아 변경 범위가 가장 좁다(사용자 선택, 2026-12-05).

### 2.1 Component Diagram

```
WorkflowCompiler (application)
 ├─ _split_fill_context(messages)          ← 그대로: 문서추출기·이미지 생성
 └─ _split_budgeted_context(messages)      ← 신규: 문서생성기·엑셀 생성·표 계산·발표자료
      │  worker AIMessage(name) → EvidenceItem(name, message_text)
      ▼
   EvidenceBudgetPolicy.render(items)  (domain, 순수)
      ① JSON 압축  ② 균등 할당+재분배  ③ 앞·뒤 보존 절단 + 생략 표시
      ▼
   EvidenceBudgetResult(text, stats, truncated)
      │  → logger.info("evidence_budget_applied", 글자 수 통계만)
      ▼
   generator.generate(evidence_block=result.text, ...)   ← 생성기 내부 _truncate = 안전망
```

### 2.2 Data Flow

```
state.messages
  → worker 출력 필터(is_worker_output, 기존과 동일)
  → [EvidenceItem(name, body)] (원래 순서 유지)
  → policy.render
  → evidence_block (≤ max_chars, 형식은 기존 "[name]\nbody" + "\n\n---\n\n")
  → 생성기
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `EvidenceBudgetPolicy` | `json`(표준) | 압축 판정·재직렬화 |
| `WorkflowCompiler._split_budgeted_context` | 정책, `is_worker_output`, `message_text`, logger | 조립·로그 |
| `main.py` | `settings.document_generator_llm_input_max_chars` | 상한 주입 |

---

## 3. Data Model (domain)

### 3.1 Entity Definition

```python
# src/domain/agent_builder/evidence_budget_policy.py

@dataclass(frozen=True)
class EvidenceItem:
    name: str          # 워커 id (머리말 [name])
    body: str          # 워커 출력 본문(message_text)

@dataclass(frozen=True)
class EvidenceItemStat:
    name: str
    original_chars: int    # 압축 전 본문 길이
    compacted_chars: int   # 압축 후 본문 길이 (비JSON이면 = original)
    kept_chars: int        # 최종 블록에 실린 본문 길이(생략 표시 포함)
    truncated: bool

@dataclass(frozen=True)
class EvidenceBudgetResult:
    text: str                          # 렌더된 근거 블록
    stats: tuple[EvidenceItemStat, ...]
    truncated: bool                    # 한 워커라도 잘렸는가

@dataclass(frozen=True)
class EvidenceBudgetPolicy:
    max_chars: int = 20000             # 기본값은 설정 기본값과 같음, 운영은 main.py 주입
    head_ratio: float = 0.6            # 절단 시 앞쪽 비율(나머지는 뒤쪽)

    HEADER_FORMAT = "[{name}]\n"       # 기존 _split_fill_context 형식과 동일
    SEPARATOR = "\n\n---\n\n"
    OMISSION_FORMAT = "\n…(중간 {n:,}자 생략)…\n"

    def render(self, items: Sequence[EvidenceItem]) -> EvidenceBudgetResult: ...
```

검증: `max_chars < 1` 또는 `head_ratio`가 (0, 1) 밖이면 `ValueError`(`__post_init__`).

### 3.2 규칙 상세

**R1 JSON 압축** — `body.strip()`가 `{` 또는 `[`로 시작하고 `json.loads` 성공 시 `json.dumps(obj, ensure_ascii=False, separators=(",", ":"))`. 실패하면 원문 그대로. 상한 이하 여부와 관계없이 항상 적용(토큰 절약, 결정적).
- 값은 보존된다. 숫자 리터럴의 표기만 정규화될 수 있다(`1.50`→`1.5`, `1e5`→`100000.0`). 재현 MCP 응답은 금액을 문자열로 주므로 영향 없음. 테스트로 표기 변화를 명시적으로 고정한다.

**R2 상한 판정** — 블록 = `SEPARATOR.join(HEADER + body)`. 길이 ≤ `max_chars`면 그대로 반환(`truncated=False`). 비JSON 입력이면 기존 `_split_fill_context` 결과와 바이트 동일(SC-3).

**R3 균등 할당 + 재분배(water-filling)**
```
avail = max_chars − len(SEPARATOR) × (n − 1)
blocks를 길이 오름차순으로 순회, remaining = avail, k = n
  share = remaining // k
  block 길이 ≤ share → 전부 할당, remaining −= 길이, k −= 1
  아니면 → 남은 블록 모두 remaining // k 씩 할당, 종료
```
- 워커 순서는 원래 순서로 렌더한다(정렬은 할당 계산에만).
- 워커 1개면 그 워커가 avail 전부 → 기존(앞 20,000자)과 같은 길이.

**R4 앞·뒤 보존 절단** — 본문 몫 `keep = alloc − len(HEADER)`. `omitted = len(body) − keep`, 표시 `m = OMISSION_FORMAT(omitted)`, `room = max(keep − len(m), 0)`, 앞 `int(room × head_ratio)`, 뒤 `room − 앞`. 결과 `body[:앞] + m + body[-뒤:]`(뒤가 0이면 표시까지만).
- 근거: 공시 목록은 최신순(앞이 최신), 주가 이력은 오래된 순(뒤가 최신) — 어느 정렬이든 최신 값이 남는다.

**R5 극단값** — 워커 수가 많아 `keep < len(m)`이면 본문 없이 머리말만 남긴다(v0.2, Act-1 G-2 — 표시만 남기면 상한의 2배 가까이 넘을 수 있었다). 빈 본문은 몫이 음수여도 그대로 둔다(G-3). 머리말·구분자 합계 자체가 상한을 넘는 극단값만 생성기 `_truncate`(안전망)가 마지막으로 자른다. 예외는 던지지 않는다.

**R6 빈 입력** — items가 비면 `text=""`, stats 빈 튜플.

### 3.3 재현 덤프 기준 기대값(scratchpad 프로토타입 실행 결과)

| 워커 | 압축 후 | 실림 |
|---|---|---|
| find_corp | 218 | 전부 |
| list_disclosures | 17,567 | 6,886(앞·뒤) |
| get_financials | 5,633 | 전부 |
| get_quote | 164 | 전부 |
| get_price_history | 8,709 | 6,886(앞·뒤, 2026-12-04 봉 포함) |
| **합계** | 32,291 | **20,000** |

---

## 4. Application Changes (API 변경 없음)

### 4.1 `WorkflowCompiler`

```python
def __init__(..., evidence_budget_policy: EvidenceBudgetPolicy | None = None):
    # 미주입 시에도 기본 정책으로 동작(버그 수정이라 킬스위치 없음)
    self._evidence_budget = evidence_budget_policy or EvidenceBudgetPolicy()

def _split_budgeted_context(self, messages: list, request_id: str = "") -> tuple[str, str]:
    """생성기용 근거·대화 블록. Design Ref: §2.1."""
    items = [EvidenceItem(getattr(m, "name", ""), message_text(m))
             for m in messages if _is_worker_output(m)]
    result = self._evidence_budget.render(items)
    self._log_evidence_budget(result, request_id)
    conversation = "\n".join(message_text(m) for m in messages if not _is_worker_output(m))
    return result.text, conversation
```
- 대화 블록 생성은 `_split_fill_context`와 같은 식(공용 private 함수로 추출해 중복 제거).
- `_split_fill_context`는 staticmethod 그대로 유지(문서추출기·이미지).

### 4.2 노드 교체 지점

| 노드 | 현재 | 변경 |
|---|---|---|
| 문서생성기 `_create_document_generator_node` | `_split_fill_context` | `_split_budgeted_context` |
| 엑셀 생성 `_create_excel_generator_node` | 〃 | 〃 |
| 표 계산 `_create_table_compute_node` | 〃 | 〃 |
| 발표자료 `_create_presentation_generator_node` | 〃 | 〃 |
| 문서추출기 / 이미지 생성 | 〃 | **변경 없음** |

### 4.3 로그 (FR-08)

`logger.info("evidence_budget_applied", request_id=..., worker_count=n, original_chars=Σ본문(압축 전), compacted_chars=Σ본문(압축 후), kept_body_chars=Σ본문(반영), kept_chars=len(text)(블록 전체), truncated=bool, items=[{"name", "original", "compacted", "kept", "truncated"}])` — v0.2(Act-1 G-6)에서 본문 단위 필드 추가 — 본문 원문은 남기지 않는다. 근거가 없으면(n=0) 로그 생략.

### 4.4 DI (`main.py`)

```python
WorkflowCompiler(..., evidence_budget_policy=EvidenceBudgetPolicy(
    max_chars=settings.document_generator_llm_input_max_chars))
```
설정 키 신설 없음(FR-09). 생성기 3종 주입값과 같은 키.

---

## 5. UI/UX Design

해당 없음(백엔드 내부 변경). 결과물(docx·pptx·xlsx)의 내용 개선만 사용자에게 보인다.

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| JSON 파싱 실패 | 원문 사용(예외 삼킴은 `json.JSONDecodeError`/`ValueError`만) |
| 정책 생성 인자 오류 | `ValueError` — 앱 기동 시 드러남 |
| 극단값(R5) | 예외 없이 표시만 남김, 안전망이 최종 절단 |
| 로그 실패 | 일반 logger 동작(정책 결과에 영향 없음) |

---

## 7. Security Considerations

- 로그에 근거 본문(고객·재무 데이터)을 남기지 않는다(글자 수·워커 이름만).
- PII 마스킹 경로와 무관(워커 출력은 이미 마스킹 미들웨어를 지난 값).

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| Unit | `EvidenceBudgetPolicy` | pytest |
| Unit(application) | `_split_budgeted_context`, 노드 4종 근거 전달 | pytest + fake 생성기 |
| Contract | 4노드는 budgeted, 추출기·이미지는 fill 사용 | pytest(AST/소스 검사) |
| 실런 | 에이전트 `a0c8efc8` 삼성전자 보고서 | 인프로세스 TestClient + 근거 덤프 |

### 8.2 Unit 시나리오 (domain, `tests/domain/agent_builder/test_evidence_budget_policy.py`)

| # | 시나리오 | 기대 |
|---|---|---|
| T-1 | 상한 이하·비JSON 2개 | 기존 형식과 바이트 동일, truncated=False |
| T-2 | 들여쓴 JSON 1개(상한 이하) | 공백 없는 JSON, 값 동일(`json.loads` 비교) |
| T-3 | JSON처럼 시작하지만 깨진 본문 | 원문 그대로 |
| T-4 | 작은 2개 + 큰 1개(합계 초과) | 작은 것 전부, 큰 것 잘림, 총길이 ≤ max |
| T-5 | 큰 것 3개 | 각 몫 차이 ≤ 1, 모두 포함, 총길이 ≤ max |
| T-6 | 워커 1개 거대 | 길이 = max(기존과 동일 길이), 앞·뒤 + 표시 |
| T-7 | 절단 본문에 앞 60%·뒤 40%, 마지막 문자 = 원문 마지막 문자 | 성립 |
| T-8 | 생략 표시의 N = 실제 생략 글자 수 | 일치 |
| T-9 | 순서 보존(할당은 길이 기준이어도 렌더는 입력 순서) | 머리말 순서 동일 |
| T-10 | 빈 items / 빈 본문 | `""` / 머리말만 |
| T-11 | 극단값(워커 50개 × 큰 본문, max 1,000) | 예외 없음, 모든 머리말 포함 |
| T-12 | 잘못된 생성 인자(max 0, ratio 1.0) | ValueError |
| T-13 | 숫자 표기 정규화(`1.50`) | `1.5`로 바뀜을 명시적으로 고정 |
| T-14 | stats: original/compacted/kept/truncated | 값 정확 |
| T-15 | 결정성(같은 입력 2회) | 동일 |

### 8.3 Application 시나리오

| # | 시나리오 | 기대 |
|---|---|---|
| A-1 | `_split_budgeted_context`: 워커 5개(재현 크기 모사) | 길이 ≤ max, 5개 머리말 |
| A-2 | 비JSON·상한 이하 | `_split_fill_context`와 동일 결과 |
| A-3 | 로그: `evidence_budget_applied` 1회, 본문 문자열 미포함 | 성립 |
| A-4 | 문서생성기 노드: fake 생성기가 받은 `evidence_block`에 뒤쪽 워커 이름 포함(합계 초과 상황) | 성립 |
| A-5 | 엑셀·표 계산·발표 노드 동일 | 성립 |
| A-6 | 문서추출기 노드: 합계 초과여도 기존처럼 전체 블록 전달(바뀌지 않음) | 성립 |
| C-1 | 계약: 4개 노드 생성 메서드 소스가 `_split_budgeted_context` 호출, `_split_fill_context` 미호출 / 추출기·이미지는 반대 | 성립 |

### 8.4 실런 (SC-1/2/7)

- 스크립트: scratchpad `repro_evidence.py`(worktree 코드로 실행) — 근거 덤프 + 응답 저장.
- 확인: 근거 ≤ 20,000, 워커 5개, 생략 표시 존재 / docx 재무·시세 섹션에 수치, "근거 부족/제공되지 않" 문구 없음 / `ai_llm_call` 문서생성 호출 입력 토큰 ≤ 수정 전, 호출 수 동일, 비용($) 기록.
- 기존 상시 실패 목록과 전체 회귀 대조(SC-6).

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `EvidenceBudgetPolicy` 외 데이터 클래스 | Domain | `src/domain/agent_builder/evidence_budget_policy.py` |
| `_split_budgeted_context`, 로그 | Application | `src/application/agent_builder/workflow_compiler.py` |
| DI | Interfaces(API 조립) | `src/api/main.py` |

domain → infrastructure 참조 없음. 정책은 LangChain 메시지를 모른다(문자열만).

---

## 10. Coding Convention Reference

- 함수 40줄·if 중첩 2단계 이하 — `render`는 `_compact`/`_allocate`/`_cut` 로 분리.
- print 금지, 로그는 `LoggerInterface`.
- 코드 주석: `# Design Ref: document-generator-evidence-budget §3.2 R3` 형식.
- ruff는 수정 파일 목록으로만 실행(전체 `--fix` 금지).

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/agent_builder/evidence_budget_policy.py           (신규)
idt/src/application/agent_builder/workflow_compiler.py           (수정)
idt/src/api/main.py                                              (수정, DI 1줄)
idt/tests/domain/agent_builder/test_evidence_budget_policy.py    (신규)
idt/tests/application/agent_builder/test_workflow_compiler_evidence_budget.py (신규)
```

### 11.2 Implementation Order

1. [ ] T-1~T-15 실패 확인 → 정책 구현
2. [ ] A-1~A-6·C-1 실패 확인 → `_split_budgeted_context` + 노드 4곳 교체 + 대화 블록 공용화
3. [ ] main.py DI
4. [ ] 기존 노드 테스트(docgen·excelgen·presentation·table_compute·document_extractor) 통과 확인
5. [ ] 실런 + 전체 회귀

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 정책 | `module-1` | domain 정책 + T-1~T-15 | 10-15 |
| 연결 | `module-2` | 컴파일러 조립·노드 4곳·로그·DI + A/C 테스트 + 관련 기존 테스트 | 15-20 |
| 실측 | `module-3` | 삼성전자 실런(SC-1/2/7) + 전체 회귀(SC-6) | 10-15 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| 1 | Do | `--scope module-1,module-2` | 30 |
| 2 | Do + Check | `--scope module-3` 후 analyze | 25 |

작업 공간: worktree `../wt/document-generator-evidence-budget`(branch `feat/document-generator-evidence-budget`, base `cae77ccd`). worktree venv DLL 차단 시 메인 venv python + `PYTHONPATH=.`.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 초안 — C안(사용자 선택), 표 계산 노드 포함, 앞 60%/뒤 40%, 프로토타입 실측 수치 | 배상규 |
| 0.2 | 2026-12-05 | Act-1 — R5 극단값은 머리말만, 빈 본문 보호, 로그 본문 단위 필드 추가 | 배상규 |
