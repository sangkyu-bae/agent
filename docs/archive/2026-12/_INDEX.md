# Archive Index — 2026-12

| Feature | Phase | Match Rate | Archived At | Path |
|---------|-------|:----------:|-------------|------|
| sector-broad-overlap | completed | 100% (Check, I-1 설계 전제 수정, SC 7/7, PR #172) | 2026-12-01 | [sector-broad-overlap/](sector-broad-overlap/) |
| ma-sell-disclosures | completed | 100% (Check 98.4% → Act-1 Minor 7건, SC 5/6·SC-5 실측 대기, PR #173) | 2026-12-01 | [ma-sell-disclosures/](ma-sell-disclosures/) |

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
