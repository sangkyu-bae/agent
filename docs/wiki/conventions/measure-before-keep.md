---
title: "기존 기능 유지" 결정 전 실제 동작 실측 + 비용 성공 기준은 토큰과 달러 둘 다 + 품질 게이트는 지적·반영 수를 함께
status: draft
source_type: conversation
source_refs:
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.report.md (§1.5 결정 "근거 판정 유지", §4.1 이월, §6.2·§6.3 교훈)
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.analysis.md (§2.9 회차 270 vs 214, SC-3)
  - idt/src/application/hallucination/grounded_generation.py (_skip_reason — sources 비면 "no_sources"로 판정 0회)
  - 커밋 43bfb9d · 7e40a26 (PR #167, 머지 60dccfb)
  - idt/docs/archive/2026-12/direct-answer-grounding-policy/direct-answer-grounding-policy.analysis.md (회차 271 기준선·272 실측, 판정 효용 관찰) — v2
  - idt/docs/archive/2026-12/direct-answer-grounding-policy/direct-answer-grounding-policy.report.md (§1.3, §6.2·§6.3 교훈) — v2
  - idt/src/domain/hallucination/grounding_outcome.py (judged high/stripped 기록) · 커밋 1f0e8e6 · 02c074c (PR #178, 머지 c06dbd2) — v2
confidence: 0.8
version: 2
created: 2026-11-30
updated: 2026-12-01
verified_at: c06dbd2
---

# "기존 기능 유지" 결정 전 실제 동작 실측 + 비용 기준은 달러로도

> 읽는 시점: **Plan에서 실행 경로를 바꾸며 "기존 기능 X는 유지"를 고를 때, 비용·토큰 절감을 성공 기준(SC)으로 적을 때,
> 판정·검증 같은 품질 게이트를 붙이거나 그 비용을 정당화할 때, 실서버 실측을 요청할 때.**
>
> v2 (2026-12-01, PR #178 direct-answer-grounding-policy): 후속 실측(비용 −45%)과 교훈 2건(품질 게이트는 지적·반영 수를 함께,
> 실측 전 서버 코드 출처 확인) 추가.

## 문제

reference-direct-answer(PR #167)는 시장 분석 역할 실행을 supervisor 그래프에서 직답 그래프로 옮겼다.
Plan에서 "근거 판정은 유지"를 골랐고, 성공 기준 SC-3을 "섹션 토큰 30% 감소"로 적었다.

결과(회차 270 vs 214, 3종목):

| 항목 | 214 (이전) | 270 (직답) |
|------|-----------|-----------|
| 답변 생성 비용 | $1.12 | $0.75 (−34%) |
| 근거 판정(gpt-4o) | 0회 | 27회·$0.86 |
| 회차 비용 | $1.12 | **$1.61 (+43%)** |
| 섹션 토큰 | 258k | 206k (−20%, SC-3 미달) |

## 검증된 사실

1. **"유지"한 기능이 이전 경로에서 한 번도 돈 적이 없었다.** 판정 루프는 근거(sources)가 비면 판정을 건너뛴다
   (`_skip_reason="no_sources"`, debug 로그뿐). supervisor 경로에선 워커가 0회라 sources가 늘 비어 있었다. 직답 경로가
   참고 자료를 sources로 넘기자 판정이 **처음 켜졌다** — "유지"가 실제로는 "새로 켬"이었다.
2. **토큰 기준만으로는 비용을 못 본다.** 판정 모델(gpt-4o) 단가가 생성 모델보다 높아, 판정은 토큰으로는 회차의 약 45%(162k/359k)인데
   비용으로는 53%였다. 토큰은 −4%(회차 총)인데 비용은 +43%.
3. Plan의 비용 추정에 이 두 사실(현재 꺼져 있음, 판정 모델 단가)이 빠져 있었다(보고서 §6.2).

### 후속 사이클 결과 (v2, direct-answer-grounding-policy)

판정을 매수·매도 판단 역할에만 남기고 판정 결과를 실행 기록에 남겼다. 회차 272(브랜치, 장중·3종목) vs 271(#167 머지 master):

| 항목 | 271 | 272 |
|------|-----|-----|
| 판정 호출 | 28회 | 3회 |
| 판정 비용 | $0.88 | $0.13 |
| 회차 LLM 비용 | $1.66 | **$0.904 (−45%, 직답 이전 214 대비 −19%)** |
| 섹션 토큰 중앙값 | 9.6k~12.6k | 5.4k~8.0k |

4. **품질 게이트의 효용은 "지적 수"와 "실제 반영 수"를 따로 세야 보인다.** 처음 효용을 기록하자 매수 판단 3건 모두
   `grounding=judged high=1 stripped=0` — 판정기가 근거 없는 주장을 찾았지만 전부 ```` ```json ```` 판단 블록 안이라 펜스 보호로
   아무것도 지워지지 않았다. 판정은 출력을 바꾸지 않고 회차당 약 $0.13만 썼다. 지적 수만 봤다면 "판정이 일한다"로 오독했을 것이다.
5. **실측 회차는 측정하려는 코드에서 돌아야 한다.** 첫 실측 회차(271)는 브랜치 서버가 아닌 master 서버에서 돌아 다시 돌려야 했다
   (보고서 §6.2). 271은 결과적으로 변경 전 기준선이 됐다.

## 다음에 적용하는 법

1. 경로를 바꾸며 "기존 기능 X 유지"를 고르기 전에, **X가 지금 그 경로에서 실제로 실행되는지** 데이터로 확인한다.
   - LLM 호출이면 `ai_llm_call`을 purpose별로 세고(예: `hallucination_check`), 건너뜀 로그(`grounding skipped reason=…`)를 본다.
   - 0회면 결정은 "유지"가 아니라 "새로 켬"이다 — 비용·지연·품질 영향을 새 기능처럼 추정한다.
2. 비용 SC는 **토큰과 달러를 함께** 적고, Plan에 호출 목적별 **모델과 단가**를 적는다. 판정·검증용 모델이 생성 모델보다 비싸면
   달러 기준이 결과를 뒤집을 수 있다.
3. 측정은 머지 전 인프로세스 실런 1건으로 충분히 잡힌다(같은 사이클에서 재작성 루프 +59%를 Do 안에서 잡았다) —
   시장 분석 레시피는 [[market-analysis/overview]] §8.
4. (v2) 판정·검증·필터 같은 품질 게이트를 붙이면 처음부터 **지적(검출) 수와 실제 반영 수를 함께** 기록한다
   (예: `grounding=judged high=n stripped=m`). 둘이 계속 다르면 그 게이트는 비용만 드는 장치다 — 끄거나, 지적을 다른 곳(판단 기록 등)에
   활용하는 쪽으로 결정한다. 결정은 표본을 쌓은 뒤 데이터로.
5. (v2) 사용자에게 실서버 실측을 요청하기 전에 **돌고 있는 서버의 코드 출처**를 확인한다 — 해당 포트 프로세스의 명령줄·작업 디렉토리가
   측정 대상 worktree인지. 아니면 실측 결과에 어느 코드였는지 적고 기준선으로만 쓴다.
6. 관련: [[data-exists-exposure-missing]](있는지 먼저 확인), [[false-green-quality-gates]](DoD 기준 설계),
   [[grounding-rewrite-loop]] §5(판정 비용)·§9(판정 결과 기록).
