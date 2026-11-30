---
title: "기존 기능 유지" 결정 전 실제 동작 실측 + 비용 성공 기준은 토큰과 달러 둘 다
status: draft
source_type: conversation
source_refs:
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.report.md (§1.5 결정 "근거 판정 유지", §4.1 이월, §6.2·§6.3 교훈)
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.analysis.md (§2.9 회차 270 vs 214, SC-3)
  - idt/src/application/hallucination/grounded_generation.py (_skip_reason — sources 비면 "no_sources"로 판정 0회)
  - 커밋 43bfb9d · 7e40a26 (PR #167, 머지 60dccfb)
confidence: 0.8
version: 1
created: 2026-11-30
updated: 2026-11-30
verified_at: 722658a
---

# "기존 기능 유지" 결정 전 실제 동작 실측 + 비용 기준은 달러로도

> 읽는 시점: **Plan에서 실행 경로를 바꾸며 "기존 기능 X는 유지"를 고를 때, 그리고 비용·토큰 절감을 성공 기준(SC)으로 적을 때.**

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

## 다음에 적용하는 법

1. 경로를 바꾸며 "기존 기능 X 유지"를 고르기 전에, **X가 지금 그 경로에서 실제로 실행되는지** 데이터로 확인한다.
   - LLM 호출이면 `ai_llm_call`을 purpose별로 세고(예: `hallucination_check`), 건너뜀 로그(`grounding skipped reason=…`)를 본다.
   - 0회면 결정은 "유지"가 아니라 "새로 켬"이다 — 비용·지연·품질 영향을 새 기능처럼 추정한다.
2. 비용 SC는 **토큰과 달러를 함께** 적고, Plan에 호출 목적별 **모델과 단가**를 적는다. 판정·검증용 모델이 생성 모델보다 비싸면
   달러 기준이 결과를 뒤집을 수 있다.
3. 측정은 머지 전 인프로세스 실런 1건으로 충분히 잡힌다(같은 사이클에서 재작성 루프 +59%를 Do 안에서 잡았다) —
   시장 분석 레시피는 [[market-analysis/overview]] §8.
4. 관련: [[data-exists-exposure-missing]](있는지 먼저 확인), [[false-green-quality-gates]](DoD 기준 설계),
   [[grounding-rewrite-loop]] §5(판정 비용).
