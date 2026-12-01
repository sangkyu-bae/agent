# Archive Index — 2026-12

> 이 디렉토리는 PDCA 사이클이 완료된 피처 문서를 보관합니다.

| 피처 | 완료일 | Match Rate | 테스트 | 경로 |
|------|--------|-----------|--------|------|
| direct-answer-grounding-policy | 2026-12-01 | 97.2% (gap-detector 정적 · Structural 100 · Functional 96 · Contract 97 · Critical 0 · Important 0 · Minor 5(G1·G2 수정, G3 문서화, G4·G5 기록) · FR 8/8 · SC 6/6) | 신규 BE: GroundingOutcome 3 · grounding_roles 1 · 직답 판정 분기 9(off·disabled·no_sources·공백·judged·펜스 미제거·judge_failed·요약 첫 줄·compile) · UseCase 전달 2 · HTTP 드롭 1 · 계약 2 · 어댑터 1 · 호출 지점 5 · 전체 pytest 14,723 passed / 61 failed = 기준 동일(신규 0) · **회차 272 실측**(판정 28→3회, 회차 LLM $1.66→$0.904) · PR #178 머지 | `direct-answer-grounding-policy/` — **시장 분석 직답 실행의 근거 판정(gpt-4o)을 매수·매도 판단에만 켜고, 판정 결과를 실행 기록에 남긴다**. 출발: reference-direct-answer 회차 실측에서 판정이 회차 비용의 53%. 설계안 C: 내부 전용 `RunAgentRequest.direct_answer_grounding`(기본 True·HTTP 드롭·AST 계약) + 도메인 `AgentRole.grounding_roles()` + `AgentRunner.run(grounding=)` 필수 키워드(호출 지점 5곳 누락은 TypeError) · 판정 결과는 `direct_answer` step 요약 첫 줄 `grounding=judged high=n stripped=m` / `grounding=skipped reason=…` · 판정 루프 `_run_grounded` 공용 추출(채팅 동작 동일). ★ 효용 첫 실측: 매수 판단 3건 모두 `high=1 stripped=0` — 지적이 전부 JSON 판단 블록 안이라 출력이 바뀌지 않음(회차당 $0.13). ★ 교훈: 실측 전 서버의 코드 출처 확인(첫 실측 회차 271이 master 서버) · 품질 장치는 지적 수와 실제 반영 수를 함께 기록. 이월: 매수 판정 활용 방식(기록 활용/끄기/필드 단위 재작성), 매도 판단 실측(보유 종목 회차), G4·G5 |
