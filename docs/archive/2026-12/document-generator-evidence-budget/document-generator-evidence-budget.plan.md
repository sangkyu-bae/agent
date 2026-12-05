# document-generator-evidence-budget Planning Document

> **Summary**: 보고서·발표자료·엑셀 생성기에 넘기는 근거를 "앞에서부터 20,000자"로 자르는 방식을 워커별 균등 할당으로 바꿔, 뒤에 수집된 워커 결과가 통째로 사라지지 않게 한다. JSON 근거는 한 줄로 압축하고, 잘린 곳은 표시·기록한다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 생성기 3종(문서·발표자료·엑셀)은 앞 워커 출력을 순서대로 이어 붙인 뒤 앞에서 20,000자만 쓴다. 삼성전자 투자 보고서 재현에서 공시 목록 하나가 23,470자라 재무·현재가·주가 이력이 한 글자도 전달되지 않았고, 도구는 모두 성공했는데 보고서에는 "근거 부족"이 적혔다. |
| **Solution** | domain 정책이 워커별 근거를 받아 ① JSON이면 공백 없이 다시 직렬화하고 ② 상한을 워커 수로 나눠 작은 워커는 전부, 큰 워커는 남는 몫까지 받아 앞·뒤를 남기며 자르고 ③ 잘린 워커에 "…(N자 생략)"을 붙인다. 3개 생성기가 같은 정책을 쓴다. |
| **Function/UX Effect** | 여러 도구로 모은 자료가 모두 보고서에 반영된다. 상한(20,000자)과 LLM 호출 수는 그대로라 비용이 늘지 않는다. 근거가 상한 안이면 JSON 압축 외에 달라지는 것이 없다. |
| **Core Value** | "도구를 추가하면 에이전트가 그 도구로 실제 업무를 한다"는 약속이 결과물 단계에서 깨지지 않는다. 수집한 사실이 문서까지 전달된다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 앞자르기 때문에 뒤에 수집된 워커 근거가 보고서에서 통째로 사라짐 |
| **WHO** | 보고서·발표자료·엑셀을 만드는 에이전트 사용자, P2 에이전트 소유자(MCP 여러 개를 붙이는 경우) |
| **RISK** | ① 균등 할당으로 원래 상한 안에 들던 큰 근거 하나가 덜 들어가 품질 저하 ② 시계열을 앞만 남겨 최신 값이 잘림 ③ JSON 압축이 비JSON 텍스트를 망가뜨림 ④ 세 생성기 중 하나가 정책을 안 거쳐 조용히 옛 동작 유지 |
| **SUCCESS** | 삼성전자 재현 보고서에 재무·현재가·주가 수치 포함("근거 부족" 0), 근거 ≤ 20,000자에 5개 워커 모두 포함, 상한 이하 입력은 압축 외 동일, 3개 생성기 계약 테스트, 신규 회귀 0 |
| **SCOPE** | idt domain 근거 할당 정책 + application 근거 조립(`_split_fill_context`) + 생성기 3종 연결. 문서추출기·이미지 생성(4,000자)·대화 블록·MCP 서버·프론트 변경 없음 |

---

## 1. Overview

### 1.1 Purpose

생성기 단계에서 근거가 잘리는 방식을 "워커 순서 앞에서부터"에서 "워커별 공정 할당"으로 바꾼다. 같은 상한 안에서 모든 워커의 결과가 일부라도 생성기 LLM에 도달하게 한다.

### 1.2 Background (재현으로 확인한 사실, master `cae77ccd`)

- 2026-12-05 자연어 에이전트 생성 화면 검증(`docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` P1-1)에서 발견.
- 에이전트 `a0c8efc8`([검증] 투자 검토 보고서): find_corp → list_disclosures(90일) → get_financials → get_quote → get_price_history → document_generator. 도구 5회 모두 SUCCESS.
- 인프로세스 재현(코드 무수정, `DocumentGenerator.generate` 감싸 근거 덤프):

  | 워커 | 길이 | 누적 | 20,000자 안 |
  |---|---|---|---|
  | find_corp | 319 | 326 | ✅ |
  | list_disclosures | 23,470 | 23,803 | 앞 19,674자만 |
  | get_financials | 7,457 | 31,267 | ❌ |
  | get_quote | 257 | 31,531 | ❌ |
  | get_price_history | 13,440 | 44,978 | ❌ |

  합계 44,971자. 워커 출력은 MCP 응답 JSON(들여쓰기 2칸)이 거의 그대로다.
- 생성된 docx: 2장 "제공된 근거 자료에는 재무 수치가 포함되어 있지 않다", 3장 "시세 데이터가 제공되지 않았다". 1장에는 공시 원문을 따라 임원 이름 70여 개가 나열됐다.
- 코드 경로: `workflow_compiler.py:3058 _split_fill_context`(워커 출력을 `\n\n---\n\n`로 연결) → 각 생성기의 `_truncate`(`text.strip()[:input_max_chars]`).
  - 문서생성기 `infrastructure/document_generator/generator.py:226`
  - 엑셀 생성 `infrastructure/excel_generator/generator.py:484`
  - 발표자료(blueprint) `application/blueprint/generation_use_case.py:317`
  - 세 곳 모두 설정 `document_generator_llm_input_max_chars=20000`(`config.py:288`, `main.py`에서 주입).
- JSON 압축 효과(같은 덤프): 44,971 → 32,291자(−28%). 압축만으로는 상한을 넘으므로 할당 변경이 필요하다.
- 가상 할당(상한 20,000, 균등+재분배): find_corp·get_quote 전부, get_financials(압축 5,633) 전부, list_disclosures·get_price_history 각 약 7,000자.

### 1.3 Related Documents

- 발견 보고: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md`
- 비슷한 선례: `domain/agent_builder/sub_agent_context_policy.py`(서브에이전트 참고 자료 4,000자 상한·절단 표기), `analysis_snapshot_*_max_chars`(항목별·전체 상한)
- 위키: `docs/wiki/backend/patterns/supervisor-graph-contracts.md`(워커 산출물 = AIMessage(name) 1건)

---

## 2. Scope

### 2.1 In Scope

- [ ] FR-01 근거 할당 정책(domain, 순수 함수): 워커별 (이름, 본문) 목록과 상한을 받아 렌더된 근거 블록과 워커별 통계를 돌려준다
- [ ] FR-02 JSON 압축: 본문 전체가 JSON으로 파싱되면 공백 없는 형태(`separators=(",", ":")`, `ensure_ascii=False`)로 다시 직렬화한다. 파싱 실패 시 원문 그대로
- [ ] FR-03 균등 할당 + 재분배: 상한(구분자·머리말 포함)을 남은 워커 수로 나눈 몫보다 작은 워커는 전부 싣고, 남은 몫을 큰 워커들에 다시 나눈다. 모든 워커가 최소 일부는 실린다
- [ ] FR-04 잘라야 하는 워커는 앞과 뒤를 함께 남긴다(시계열이 오래된 순·최신 순 어느 쪽이어도 최신 값이 남도록). 비율은 Design에서 정한다
- [ ] FR-05 잘린 워커 본문에 `…(N자 생략)` 표시를 넣어 생성 LLM이 "자료 없음"으로 오해하지 않게 한다
- [ ] FR-06 근거가 상한 이하이면 할당·절단을 하지 않는다(JSON 압축만 적용). 워커 순서와 `[worker_id]` 머리말 형식은 그대로
- [ ] FR-07 문서생성기·발표자료생성기·엑셀 생성 3곳이 같은 정책을 거친다. 기존 `_truncate`는 안전망으로 남긴다
- [ ] FR-08 로그: 워커별 원본 글자 수·반영 글자 수·잘림 여부, 전체 합계(본문 원문은 남기지 않음)
- [ ] FR-09 상한 값은 기존 설정(`document_generator_llm_input_max_chars`)을 그대로 쓴다(하드코딩 금지)

### 2.2 Out of Scope

- 문서추출기(`document_extractor/composer.py`, 상한 없음) — 동작이 크게 바뀌어 별도 사이클
- 이미지 생성 근거(`evidence_block[:4000]`), 서브에이전트 참고 자료(4,000자)
- 대화 블록(`conversation_block`) 자르기
- 큰 워커 결과의 LLM 요약, MCP 서버 쪽 응답 축소(공시 목록 건수 줄이기 등)
- 상한 값 상향(20,000 유지)
- 자연어 생성기의 다른 결함(서브에이전트 미생성·문서 유형 미등록·도구 누락) — 보고서 P1-2~P1-4

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | domain 근거 할당 정책(입력: 워커별 본문·상한 / 출력: 블록·통계) | High | Pending |
| FR-02 | 본문 전체가 JSON이면 공백 없이 재직렬화, 아니면 원문 | High | Pending |
| FR-03 | 균등 할당 + 남는 몫 재분배, 모든 워커 최소 일부 포함 | High | Pending |
| FR-04 | 잘리는 워커는 앞·뒤 보존 | High | Pending |
| FR-05 | 잘린 워커에 `…(N자 생략)` 표시 | High | Pending |
| FR-06 | 상한 이하면 압축 외 변화 없음, 순서·머리말 유지 | High | Pending |
| FR-07 | 생성기 3종이 같은 정책 사용, 기존 `_truncate` 유지 | High | Pending |
| FR-08 | 워커별 원본/반영 글자 수 로그(본문 제외) | Medium | Pending |
| FR-09 | 상한은 기존 설정값 사용 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 생성기 LLM 호출 수 불변, 근거 입력 ≤ 기존 상한 | 재현 런 `ai_llm_call` 수·토큰 비교 |
| 결정성 | 같은 입력 → 같은 출력(LLM·난수 없음) | 단위 테스트 |
| 레이어 | 정책은 domain 순수 모듈(LangChain·json 외 의존 없음) | 경계 테스트 / import 검사 |
| 코딩 규칙 | 함수 40줄·중첩 2단계 이하, print 금지 | ruff·리뷰 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1 재현(에이전트 `a0c8efc8`, "삼성전자 투자 검토 보고서 써줘."): 보고서 재무 섹션에 매출·영업이익·부채 수치, 시세 섹션에 현재가와 최근 주가 수치가 들어가고 해당 섹션의 "근거 부족/제공되지 않았다" 문구가 없다
- [ ] SC-2 같은 재현에서 생성기 입력 근거 ≤ 20,000자이고 워커 5개가 모두 포함되며, 잘린 워커에 생략 표시가 있다(덤프로 확인)
- [ ] SC-3 상한 이하 입력: 비JSON 근거는 기존 출력과 바이트 동일, JSON 근거는 압축본과 동일
- [ ] SC-4 생성기 3종이 정책을 거친다는 계약 테스트 통과
- [ ] SC-5 로그에 워커별 원본/반영 글자 수가 남는다
- [ ] SC-6 백엔드 전체 회귀 신규 실패 0(기존 상시 실패 목록과 대조)
- [ ] SC-7 재현 런 생성기 호출의 입력 토큰이 수정 전 이하, LLM 호출 수 동일(토큰+달러 함께 기록)

### 4.2 Quality Criteria

- [ ] 정책 단위 테스트: 상한 이하·단일 거대 워커·작은 워커 여럿+큰 워커 하나·모든 워커 거대·빈 본문·비JSON·JSON 배열·상한보다 머리말이 큰 극단값
- [ ] ruff 신규 오류 0(수정 파일 기준)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 큰 워커 하나가 핵심인 경우(예: 분석 워커 1개 + 작은 워커들) 기존보다 덜 실림 | Medium | Low | 재분배로 작은 워커가 안 쓴 몫은 큰 워커에 돌아감. 워커 1개면 기존과 같은 길이. 단위 테스트로 고정 |
| 앞만 남겨 시계열 최신 값이 잘림 | High | Medium | FR-04 앞·뒤 보존. 재현에서 최근 봉(2026-12 날짜) 포함 확인 |
| JSON 압축이 텍스트를 변형 | Medium | Low | 본문 전체가 JSON일 때만 적용, 파싱 실패면 원문. 값 동일성 테스트 |
| 생성기 하나가 정책을 우회해 옛 동작 유지 | Medium | Medium | SC-4 계약 테스트(3곳 모두 정책 경유) |
| 엑셀 생성이 근거 텍스트 순서·완결성에 의존 | Medium | Low | 엑셀 원표는 별도 경로(시트 저장소·additional_kwargs)로 전달됨을 Design에서 확인, 기존 엑셀 테스트 회귀로 확인 |
| 잘린 JSON이 생성 LLM을 헷갈리게 함 | Low | Medium | 생략 표시를 명확히, 재현 보고서 수치로 확인 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| 근거 할당 정책(신규) | domain 모듈 | 압축·할당·절단·표시 규칙 |
| `WorkflowCompiler._split_fill_context` | application | 워커별 본문을 정책에 넘겨 블록 생성(상한 전달 경로는 Design) |
| 생성기 3종 근거 입력 | infrastructure / application | 정책 결과를 받는다. 기존 `_truncate`는 유지 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `_split_fill_context` | READ | `workflow_compiler.py` 문서추출기 노드(≈2408) | 범위 밖 — 기존 동작 유지가 필요(Design에서 분리 방법 결정) |
| `_split_fill_context` | READ | 문서생성기 노드(≈2498) | 변경 대상 |
| `_split_fill_context` | READ | 이미지 생성(≈2681, `[:4000]`) | 범위 밖 — 기존 유지 |
| `_split_fill_context` | READ | 엑셀 생성 노드(≈2741) | 변경 대상 |
| `_split_fill_context` | READ | 표 계산 노드(≈2804) | 변경 대상 — 같은 엑셀 생성기 사용(Design v0.1 결정) |
| `_split_fill_context` | READ | 발표자료 노드(≈2934) | 변경 대상 |
| `document_generator_llm_input_max_chars` | CONFIG | `main.py` 생성기 3종 주입 | 값 변경 없음, 정책에도 전달 |

### 6.3 Verification

- [ ] 범위 밖 소비자(문서추출기·이미지)의 근거 블록이 바뀌지 않음을 테스트로 고정
- [ ] 표 계산 노드 동작 확인

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Selected |
|-------|:--------:|
| Enterprise (Thin DDD: domain → application → infrastructure) | ☑ |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 분배 방식 | 앞자르기 유지 / 최신 우선 / 워커별 균등+재분배 / LLM 요약 | 워커별 균등+재분배 | 결정적·추가 비용 0, 모든 워커 포함 보장(사용자 선택) |
| 적용 범위 | 문서생성기만 / 3곳 / 4곳 | 생성기 3종 | 같은 결함·같은 설정값, 문서추출기는 동작 변화가 커서 제외(사용자 선택) |
| 보조 장치 | JSON 압축 / 잘림 표시·로그 / 상한 상향 | 압축 + 표시·로그 | 상한·비용 유지(사용자 선택) |
| 규칙 위치 | 생성기마다 / application / domain 정책 | domain 정책 | 3곳 공유, 순수 규칙이라 domain(선례 `SubAgentContextPolicy`) |
| 검증 | 단위만 / 단위+실런 | 단위+삼성전자 실런(약 $0.5) | 보고서 수치 반영은 실런으로만 증명됨(사용자 선택) |

### 7.3 Layer Placement (Design에서 확정)

```
domain/agent_builder/            ← 근거 할당 정책(순수)
application/agent_builder/
  workflow_compiler.py           ← _split_fill_context 가 워커별 본문을 정책에 전달
infrastructure/document_generator, excel_generator / application/blueprint
                                 ← 정책 결과 사용, 기존 _truncate 안전망
```

---

## 8. Convention Prerequisites

- TDD: 정책 단위 테스트 → 계약 테스트 → 구현 순(`idt/docs/rules/testing.md`)
- 로깅: `docs/rules/logging.md` — 본문 원문 로그 금지, 글자 수만
- 테스트 실행: `uv run python -m pytest`(worktree 는 메인 venv python), 회귀 판정은 상시 실패 목록과 대조
- 작업 공간: worktree `wt/document-generator-evidence-budget`(base `cae77ccd`)

---

## 9. Next Steps

1. [ ] `/pdca design document-generator-evidence-budget` — 할당 알고리즘(몫 계산·앞뒤 비율·머리말/구분자 계산), 정책 위치, `_split_fill_context` 분리 방법(범위 밖 소비자 보호), 표 계산 노드 처리
2. [ ] 구현(TDD) 후 삼성전자 재현 실런
3. [ ] Check(gap 분석)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 초안 — 재현 수치·사용자 결정(3곳·균등 재분배·압축·표시/로그·실런) 반영 | 배상규 |
| 0.2 | 2026-12-05 | Design 결정 반영 — 표 계산 노드(같은 엑셀 생성기) 포함, 적용 노드 4개(문서·엑셀·표 계산·발표). §6.2 표 계산 행 "확인 필요" → 변경 대상 | 배상규 |
