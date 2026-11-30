---
title: 근거 판정 재작성 루프 — 주장 단위 판정·fail-open·판정 모델 벤치·펜스 보호·판정 purpose
status: draft
source_type: conversation
source_refs:
  - idt/docs/04-report/draft-grounding-check.report.md (§1.3, §1.5 D-04/D-06/D-11~D-13, §6)
  - 커밋 72b3632 (승인 게이트 런 종료 + 초안·답변 근거 판정 재작성 루프)
  - idt/src/application/hallucination/grounded_generation.py (GroundedGenerator — 초안·답변 공통 루프)
  - idt/src/domain/hallucination/grounding.py (GroundingVerdict.excluding_found_in, _found_literally)
  - idt/src/domain/hallucination/grounding_edit.py (GroundingEditPolicy.strip_sentences)
  - idt/src/infrastructure/hallucination/prompts.py (<sources>/<generation> 태그 경계, 품질 비판정)
  - idt/src/config.py (grounding_check_enabled=True, grounding_judge_model="gpt-4o", retries 2/1)
  - 커밋 43bfb9d (PR #167, 머지 60dccfb — 펜스 보호·판정 purpose·직답 판정 1회) — v2
  - idt/src/domain/hallucination/grounding_edit.py (_FENCE_MARK, _fence_ranges, strip_sentences) — v2
  - idt/src/application/agent_run/purpose_scope.py · hallucination/grounded_generation.py (_judge_safely, _skip_reason) — v2
  - idt/src/application/agent_builder/direct_answer_node.py (DIRECT_ANSWER_GROUNDING_RETRIES=0) — v2
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.design.md (v0.2 변경 이력 — 재작성 14.5k→23.0k) — v2
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.analysis.md (G4·G5·G6, §2.9 회차 270 비용) — v2
confidence: 0.8
version: 2
created: 2026-10-06
updated: 2026-11-30
reviewer: 배상규 (v1 승인 — v2 재승인 대기)
verified_at: 722658a
---

> v2 (2026-11-30, PR #167): §6(직답 경로의 판정 1회), §7(코드 펜스 보호 — 채팅에도 적용되는 공용 규칙),
> §8(판정 호출 purpose 분리) 추가, §5 비용에 실측 보강. 에이전트 갱신이므로 approved → draft 강등(재승인 필요).

# 근거 판정 재작성 루프

## 문제

문의 63116의 초안·채팅 답변이 근거 어디에도 없는 "대표번호 1877-9900"을 반복 생성했다.
기존 `HallucinationEvaluator` 는 참/거짓만 돌려줘 **무엇을 고칠지** 몰랐고 에이전트 빌더 경로에
연결돼 있지 않았다. 고정 규칙(전화번호 차단 등)은 "어떤 질문에서는 나와도 되는 값"을 판단하지 못해
기각됐다(Plan v0.1→v0.2, 사용자 결정 — 규칙은 판정기 **힌트**로만 남김).

## 검증된 사실

### 1. 루프 구조 — action 초안과 final_answer가 같은 `GroundedGenerator` 를 쓴다

```
생성 → 주장 단위 판정(원문 구간·이유·high/low) → high만 사유 넣어 재작성
     → 상한(초안 2 / 답변 1) 초과 시 판정기가 인용한 구간이 든 문장 제거
```
- 초안이 비면 빈 문자열(호출측이 작성 실패 처리), **답변이 비면 원문 유지**.
- 근거 없음·설정 off·판정기 미주입이면 판정 0회.
- **fail-open**: 판정기 예외는 원문 유지 — 답변·초안을 막지 않는다. 부작용 경로의 최종 방어선은
  [승인 게이트](approval-gate-run-contract.md)다. (크레딧 소진 429 중에도 런은 성공함을 실측)
- 로그에 주장·값 원문을 싣지 않는다.

### 2. 판정 모델 품질이 결과를 좌우한다 — 유틸리티 모델 가정은 틀렸다

| 모델 | 정상 문장(7) | 날조(3) |
|------|------|------|
| gpt-4o-mini | 7/7 오판(조회 결과에 있는 제목·금액까지 "근거 없음" → 정상 문장 삭제) | — |
| gpt-4.1-mini | 오판 0 | **대표번호 누락** — 0 오판이 사실은 미검출 |
| gpt-4o | 오판 최소 | 3/3 검출 |

- 그래서 `grounding_judge_model="gpt-4o"` 전용 분리(판정당 비용 약 15배). 등록 모델에서 못 찾으면
  기본 모델로 폴백, 빈 문자열이면 관리자 유틸리티 모델.
- **양성 대조군(날조 샘플)을 넣지 않은 벤치는 "관대함"을 "정확함"으로 착각한다.**

### 3. 판정 오판을 줄인 결정적 장치

- **원문 그대로 근거에 있는 지적은 결정적 제외**(`excluding_found_in` / `_found_literally`, D-13) —
  원문 인용형 오판 제거, 과삭제 위험 0.
- **프롬프트 태그 경계**(`<sources>…</sources>`, `<generation>`): 근거 코퍼스에 섞인 `[현재 날짜]`
  같은 대괄호 헤더 때문에 판정기가 근거 섹션을 비어 있다고 읽던 문제를 해소(D-12).
- **품질 비판정**: "정보가 부족/모호하다"는 주장이 아니다 — 판정 범위를 "근거로 확인되는가"로 한정.
- 문장 제거는 글 단위 문장 경계·공백 흡수(D-14) — 조각("가능 여부는")·지시어 잔존 방지.

### 4. 스트리밍과의 상충

루프 중간 토큰을 채팅에 흘리면 판정 JSON·중간 재작성본이 노출된다 → 루프 토큰 보류 +
완료 이벤트로 최종본 전송(D-04, `_map_chat_stream` 태그 필터). 대가로 **final_answer 실시간
타이핑 효과가 사라졌다** — 의도된 트레이드오프이므로 "스트리밍이 끊겼다"를 버그로 고치지 말 것.

### 5. 기본 활성 — 비용 주의

`grounding_check_enabled` 기본 **True**(성장 루프 플래그들과 반대). 근거(sources)가 있는 모든
에이전트 런에서 gpt-4o 판정이 최소 1회 돈다. 비용·지연 이상 시 이 플래그와 retries부터 확인.

- (v2) **반대로 "켜져 있다"고 도는 것은 아니다**: sources가 비면 `_skip_reason="no_sources"`로 판정 0회(debug 로그뿐).
  시장 분석 역할은 supervisor 경로에서 워커가 0회라 sources가 늘 비었고, 판정은 한 번도 돌지 않았다. 직답 경로로 바꾸며
  참고 자료를 sources로 넘기자 **처음으로** 돌기 시작했다.
- (v2) 실측(회차 270, 3종목): 판정 gpt-4o 27회·162k 토큰·**$0.86 = 회차 비용의 53%**. 생성(Claude) 27회 $0.75보다 비싸다.
  판정 모델 단가가 생성 모델보다 높으면 토큰 비중보다 비용 비중이 훨씬 크다.

### 6. 재작성 루프는 토큰을 크게 늘린다 — 직답 경로는 판정 1회 (v2)

- 실측(E1, 재무 섹션 1건): 생성→판정→재생성→판정 루프로 **14.5k → 23.0k 토큰(+59%)**. `max_retries=0`(판정 1회 후 근거 없는
  문장만 제거)으로 바꾸자 **11.1k**(생성 5.9k + 판정 5.2k).
- 그래서 직답 노드는 `DIRECT_ANSWER_GROUNDING_RETRIES = 0`을 `_generate_final_answer(max_retries=)`로 넘긴다.
  채팅 final_answer(1)·action 초안(2)은 기존 config 그대로다.
- 판정 1회는 `run()` 루프에서 `attempt == max_retries`가 첫 회에 참이 되어 바로 `_strip`으로 간다 — 별도 경로가 아니다.

### 7. 문장 제거는 코드 펜스 안을 건드리지 않는다 — 공용 규칙 (v2)

- `GroundingEditPolicy.strip_sentences`는 줄 머리 ```` ``` ```` 로 열고 닫는 구간 안의 span 매치를 버리고,
  펜스 경계를 문장 경계로 추가해 **펜스 밖 문장 제거가 펜스 안으로 번지지 않게** 한다. 닫히지 않은 펜스는 글 끝까지 보호.
- 이유: 판단 역할의 마지막 ```json 블록(파서가 읽는 곳)을 판정기가 지적하면 문장 제거가 JSON을 깨뜨린다. 실런 E2에서
  펜스 안 지적 3건이 제거되지 않고 파싱이 json으로 성공함을 확인.
- **정책은 공용이라 채팅·초안 경로도 동작이 바뀌었다**(G4, 의도된 일반 규칙): 펜스 안의 근거 없는 내용은 이제 남는다.
  "답변 코드 블록 안 날조 값이 안 지워진다"는 버그가 아니라 이 규칙이다 — 펜스 안을 검사해야 하는 기능이 생기면 규칙을
  바꾸지 말고 별도 검사를 둔다.

### 8. 판정 호출은 `purpose=hallucination_check` 로 기록된다 (v2)

- 이전에는 판정 LLM 호출이 감싸는 노드의 purpose(final_answer 등)로 `ai_llm_call`에 기록돼, 비용을 목적별로 나눌 수 없었다.
- 지금은 `_judge_safely`가 `purpose_scope(RunPurpose.HALLUCINATION_CHECK)`로 감싸고, 끝나면 **직전 purpose로 되돌린다**
  (`UsageCallback.current_purpose`를 읽어 복원, 런 컨텍스트 없으면 no-op, 콜백 실패는 삼킴). 모든 경로의 판정 호출에 적용되므로
  기존 경로의 purpose 분포도 바뀌었다(G5).
- 한계(G6): 한 런 안에서 판정을 **병렬**로 돌리면 복원 순서가 엉킬 수 있다. 지금은 한 런 안 판정이 직렬이라 실발생 경로가 없다 —
  병렬 판정을 도입할 때 다시 볼 것.
- 함께 바뀐 것: 채팅 final_answer 노드·직답 노드의 답변 생성 호출은 새 값 `RunPurpose.FINAL_ANSWER`("final_answer")로 기록된다
  (`ai_llm_call.purpose`는 VARCHAR(50)이라 마이그레이션 없음). **2026-11-30 이전 행과 purpose별 비용을 비교할 때는 이 경계를 감안**한다.
- 새 LLM 호출 구간의 purpose를 따로 남기고 싶으면 `purpose_scope`를 재사용한다(직접 `set_purpose` 후 복원 누락 금지).

## 다음에 적용하는 법

1. 새 LLM 판정기·검증기를 만들 때는 Design 단계에서 **양성 대조군 포함 미니 벤치**(정상 N + 날조 M)를
   돌려 모델을 고른다. 이후 골든셋을 오프라인 회귀로 고정(보고서 Try — 아직 미구현).
2. 생성 결과를 고치는 기능은 "판정 → 사유 피드백 재작성 → 상한 초과 시 제거" 루프를 재사용한다
   (`GroundedGenerator.run`). 별도 구현 금지.
3. 근거 코퍼스를 프롬프트에 넣을 때는 대괄호 헤더가 섹션 경계를 무너뜨리지 않도록 XML 태그로 감싼다.
4. 판정 실패를 런 실패로 만들지 않는다([degraded vs 예외 전파](degradation-vs-failure-boundary.md) — 쓸 수 있는 결과=원문이 있다).
5. (v2) 새 경로에 판정을 붙이기 전, **그 경로에서 판정이 지금 실제로 도는지**(`grounding skipped reason=no_sources` 로그,
   `ai_llm_call` purpose=hallucination_check 건수)와 판정 모델 단가를 먼저 본다. "유지"가 실제로는 "새로 켬"일 수 있다
   ([[measure-before-keep]]).
6. (v2) 구조화 출력(JSON 블록)을 내는 에이전트는 블록을 ```` ```json ```` 펜스로 감싸게 지시한다 — 펜스 밖에 두면 문장 제거 대상이다.

## 미해결 (이월)

- (v2) 직답 경로 판정 정책 — 후보 ① 직답 판정 끄기(예상 회차 −34%) ② 매수·매도 판단 역할만 판정 ③ 판정 효용(문장 제거 횟수) 측정 후 결정.
  문장 제거 횟수는 DB에 남지 않고 서버 로그 `grounding sentences stripped`에만 있다.

- SC-3 Partial: gpt-4o도 값 없는 채널 안내("영업점 방문")를 high로 잡아 초안이 보수적. 위키 대표번호 시나리오·판정기 장애 주입 L3는 크레딧 소진으로 미수행.
