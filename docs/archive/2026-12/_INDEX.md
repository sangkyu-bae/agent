# Archive Index — 2026-12

| Feature | Phase | Match Rate | Archived At | Path |
|---------|-------|:----------:|-------------|------|
| sector-broad-overlap | completed | 100% (Check, I-1 설계 전제 수정, SC 7/7, PR #172) | 2026-12-01 | [sector-broad-overlap/](sector-broad-overlap/) |
| ma-sell-disclosures | completed | 100% (Check 98.4% → Act-1 Minor 7건, SC 5/6·SC-5 실측 대기, PR #173) | 2026-12-01 | [ma-sell-disclosures/](ma-sell-disclosures/) |
| macro-brief-high-scope | completed | ≈98% (Check 95% → Act-1 G-1, SC 5/7·2 부분, PR #174·#177) | 2026-12-01 | [macro-brief-high-scope/](macro-brief-high-scope/) |
| ma-entry-gate-diagnostics | completed | 100% (Check 96.8% → Act-1 Important 2·Minor 7, SC 6/7·SC-7 실측 대기, PR #182) | 2026-12-01 | [ma-entry-gate-diagnostics/](ma-entry-gate-diagnostics/) |

> 백엔드·프론트 전용 사이클은 `idt/docs/archive/2026-12/`, `idt_front/docs/archive/2026-12/` 에 있다.

---

## 이월 항목 (Carry-over)

> 아카이브 시점에 미완이었던 항목. 후속 사이클 진입 전 확인할 것.

| Feature | 이월 항목 | 성격 | 진입 조건 |
|---------|----------|------|-----------|
| sector-broad-overlap | KIS '금융' 대분류만 있는 종목(코스피 100·코스닥 104)은 대부분 사업 지주사·스팩·창투사 — 지주사끼리, 지주사와 은행이 같은 섹터로 세어진다 (master 부터 있던 문제) | 기존 결함 | 대분류 종목 DART KSIC 세분화 사이클 |
| sector-broad-overlap | 넓은 이름('제조'·'금융') 종목은 시장 브리프 업종 강도 ±1 보정을 받지 못한다 | 기능 확장 | 같은 세분화 사이클 |
| **ma-sell-disclosures** | **배포 후 매도 지침 갱신** — 기존 `sell_judge` 에이전트 지침은 자동으로 바뀌지 않는다. 설정 › 역할별 에이전트 › "기본 지침으로 바꾸기"(로컬은 reset 응답 `prompt_chars` 를 코드 기대값과 대조). 마이그레이션 없음 | 운영 절차 | 배포 직후 |
| ma-sell-disclosures | SC-5 평일 장중 회차 1회 — 매도 참고 자료 `[중대 공시]`·`[보유 중 공시]` 블록, `gate.disclosures`, ② 단계 시간(일봉과 동시 조회) 확인 | 실측 | 평일 장중·보유 포지션 |
| ma-sell-disclosures | DART 실응답에 거래소 공시(I 유형, 비고 `유`·`코`)가 들어오는지 — 로컬 8011 MCP 직접 호출은 `Session terminated` 로 확인 못 함. 빠지면 매매거래정지·관리종목을 놓치므로 별도 소스 검토 | 실측 | SC-5 와 함께 |
| ma-sell-disclosures | 판별 키워드·해제어 보정(표본 기반, 테스트 표와 함께), 중대 공시 자동 청산 여부 재결정 | 설정 조정 | 표본이 쌓인 뒤 |
| ma-sell-disclosures | 결정론 청산 gate 의 `peak` 키가 프론트 `MarketDecision.gate` 타입에 없음(이 기능 이전부터), 판단 기록 화면에 공시 표시 UI 없음 | 경미·스코프 후보 | 판단 기록 화면 작업 시 |
| **macro-brief-high-scope** | **배포 순서: V109 → 백엔드 → 프론트 → `market_brief` 지침 "기본 지침으로 바꾸기"**(reset 응답 `prompt_chars` 1409). V109 는 `ma_market_brief.research_text` 추가라 미적용 시 브리프 조회(ORM 매핑)부터 실패. 로컬은 적용됨 | 배포 의존 | **배포 전 필수** |
| macro-brief-high-scope | 강등 실사례·SC-6 화면 — 장중 실측 브리프(#301)에 high 0건이라 코드 강등 경로가 실데이터에서 아직 안 쓰임. `scripts/replay_macro_brief_risk.py` 로 원문 저장 브리프 재검증 가능 | 실측 | high 가 나오는 회차(로컬 자동 회차 스위치 꺼져 있음 → 수동 run-now) |
| macro-brief-high-scope | 장중 첫 회차(#273)에서 브리프 단계 90초 제한(`MACRO_TIMEOUT_S`) 초과 — 검색·지수 조회만 67초. 이 기능이 바꾼 구간은 아님 | 성능 | 반복되면 단계별 시간 측정 후 제한 조정 |
| macro-brief-high-scope | live 전환 판단 — 강등 분포·`gate.macro.legacy` 와 값이 다른 판단 수 표본 필요. 별칭 넓은 부분 일치(유통·장비) 오탐도 표본에서 확인 | 설정 결정 | 표본이 쌓인 뒤 |
| macro-brief-high-scope | (범위 밖) 회차 #301 매수 판단 run `4f9c5707…`(삼성중공업)이 `direct_answer` 노드(#178)에서 멈춰 회차가 끝나지 않음 | 타 기능 결함 | direct-answer-grounding-policy 쪽 확인 |
| ma-entry-gate-diagnostics | SC-7 평일 장중 회차 1회 — 새 매수 기록에 `gate.levels`, 관심종목 '미진입 사유' 카드의 "가격 조건 진단이 있는 기록" 증가. 마이그레이션·지침 변경 없음 | 실측 | 평일 장중 |
| ma-entry-gate-diagnostics | 규칙 결정(§4 후보 4 반복 손절·7 펀더 게이트·목표가·손익비 기준) — 2026-12-01 로컬 62건: 점수 미달 52, 점수 통과 6 중 손익비 단독 1, what-if 1.5/10% 진입 0. 강세장·점수 통과 표본이 쌓인 뒤 카드 수치로 판단 | 설정 결정 | 표본이 쌓인 뒤 |
| ma-entry-gate-diagnostics | 목표가·손절가 둘 다 비움(21건) 원인 — 진단이 쌓여 "재료 있음"이 많으면 매수 지침, "재료 없음"이 많으면 기술적 분석 섹션 쪽 별도 사이클 | 후속 후보 | 진단 표본이 쌓인 뒤 |
| ma-entry-gate-diagnostics | `judgement._gate_and_enter` 139줄(이 기능 이전부터 40줄 규칙 초과) — 분리 리팩터링 | 기존 부채 | 해당 파일 작업 시 |
