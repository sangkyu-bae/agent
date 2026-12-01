---
title: 시장 분석 모듈(market_analysis) 개요 — 회차 순서·격리 경계·결정론 게이트·비용 상한·역할별 근거 판정
status: draft
source_type: conversation
source_refs:
  - docs/archive/2026-11/stock-analysis-agents/stock-analysis-agents.report.md (§1.5 결정, §4.1 이월, §5.2 해결, §6 교훈)
  - 커밋 5dd9a6b · f86a641 (PR #137 — 모듈·화면), 34fdf6e (reference_context opt-in)
  - 커밋 61efbe8 (G6 NaN·Infinity), 78e42c7 (G8 failed 재시도 예산), 437b310 (보통주만) — PR #139·#140
  - idt/src/api/market_analysis_di.py (조립 단일 지점, MARKET_ANALYSIS_ENABLED·TICKER_ENABLED)
  - idt/src/application/market_analysis/round_runner.py · scheduler.py · pipeline.py · evidence.py · judgement.py · positions.py · verdict_parser.py · ports.py
  - idt/src/domain/market_analysis/round.py (RoundCapPolicy, EquityPolicy, is_preferred_code)
  - idt/src/infrastructure/market_analysis/ticker.py (모듈 자체 틱 루프 — DD6)
  - idt/src/application/agent_builder/schemas.py (reference_context 내부 전용, HTTP 본문에서 버림)
  - idt/tests/contracts/test_market_analysis_isolation.py (I1~I6)
  - idt/db/migration/V100__create_market_analysis_tables.sql · V101__seed_market_analysis_permissions.sql
  - 커밋 7e40a26 · 43bfb9d (PR #167, 머지 60dccfb — 역할 직답·섹션 도구 비움) — v2
  - idt/src/infrastructure/market_analysis/adapters/agent_runner.py (direct_answer=True 유일 호출자) — v2
  - idt/src/application/market_analysis/default_prompts.py (ROLE_TOOLS 섹션 6역할 빈 튜플) — v2
  - idt/src/application/market_analysis/evidence.py (render_evidence) · infrastructure/market_analysis/models.py (ma_evidence) — v2 실런 레시피
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.analysis.md (§2.7 E1~E3, §2.9 회차 270 vs 214) — v2
  - idt/docs/archive/2026-11/reference-direct-answer/reference-direct-answer.report.md (§4.1 이월, §6 교훈) — v2
  - 커밋 02c074c (PR #178, 머지 c06dbd2 — 근거 판정은 매수·매도 판단에만) — v3
  - idt/src/domain/market_analysis/value_objects.py (AgentRole.grounding_roles) — v3
  - idt/src/application/market_analysis/ports.py (AgentRunner.run grounding 필수 키워드) · pipeline.py·judgement.py·positions.py·journal.py·macro_brief.py (호출 지점 5곳) — v3
  - idt/src/infrastructure/market_analysis/adapters/agent_runner.py (direct_answer_grounding=grounding) — v3
  - idt/docs/archive/2026-12/direct-answer-grounding-policy/direct-answer-grounding-policy.analysis.md (회차 271 기준선·272 실측) — v3
  - idt/docs/archive/2026-12/direct-answer-grounding-policy/direct-answer-grounding-policy.report.md (§1.3, §1.5, §4.1, §6) — v3
confidence: 0.8
version: 3
created: 2026-11-27
updated: 2026-12-01
verified_at: c06dbd2
reviewer: 배상규 (v1 승인 — v2·v3 재승인 대기)
---

> v2 (2026-11-30, PR #167 reference-direct-answer): §1에 **역할 에이전트는 직답 경로로 실행**, §4에 두 번째 내부 전용 필드
> `direct_answer`, §5에 회차 270 비용 실측, §8 **유료 prefetch 없이 인프로세스 실런하는 법** 추가.
> 에이전트 갱신이므로 approved → draft 강등(재승인 필요). 다른 절은 재검증하지 않았다.
>
> v3 (2026-12-01, PR #178 direct-answer-grounding-policy): §1에 **근거 판정은 매수·매도 판단 역할만**, §4에 세 번째 내부 전용 필드
> `direct_answer_grounding`, §5에 회차 272 비용 실측(−45%), §8에 실측 전 서버 코드 출처 확인 추가. 다른 절은 재검증하지 않았다.

# 시장 분석 모듈(market_analysis) 개요

> 읽는 시점: **시장 분석(주식 신호 → 리포트 → 매수·매도 판단 → 가상 계좌) 코드를 처음 고칠 때,
> 회차가 건너뛰어지거나 종목이 후보에서 빠지는 이유를 추적할 때, 분석 비용 상한을 바꿀 때,
> 또는 코어 기능을 "내부 호출자만" 쓰게 열어야 할 때.**

## 문제

KIS MCP 서버는 신호를 사실로만 돌려준다. 신호 종목을 분석하고 판단하고 그 판단이 맞았는지
추적하는 단계는 플랫폼 밖 요구였고, 여신·금융 특화 로직을 코어에 넣지 않는다는 원칙
(`USER-SCENARIOS.md` — 일반화 우선)과 충돌하지 않게 붙여야 했다. 실제 주문은 범위 밖(D1)이다.

## 검증된 사실

### 1. 순서는 코드, 글은 빌더 에이전트 (D3)

회차 1회 순서(`round_runner.py`):

```
① 시장 체제(KOSPI·KOSDAQ, 결정론) — 평일 09:10 이후 오늘 KOSPI 봉이 없으면 skipped(HOLIDAY)
② 보유 관리 — 손절·목표 도달은 에이전트 없이 청산, 나머지는 매도 판단 에이전트(hold·sell·adjust)
③ 후보 수집(순위·조건검색) → EquityPolicy로 보통주만
④ 신호 스캔 → ⑤ RoundCapPolicy(상한·중복·보유 분리)
⑥ 종목별 파이프라인: prefetch(LLM 없음, 근거 블록) → 6섹션(동시) → 전략 → 요약 → 매수 판단
⑦ 성과 스냅샷(마감 회차)
```

- 각 단계의 글·점수는 Agent Builder 에이전트 11개가 만든다(`POST /bootstrap-agents`로 기본 생성).
  운영자는 빌더에서 지침만 바꾸면 다음 분석에 반영된다(SC-7 실측). **단계 순서를 바꾸려면 코드를 고쳐야 한다.**
- 판단 역할(buy_judge·sell_judge) 매핑이 없으면 회차가 시작 전에 failed다.
- (v2) **회차의 역할 실행은 전부 직답 경로다** — `PlatformAgentRunner`가 모든 역할 실행에 `direct_answer=True`를 켠다.
  그래프는 `prompt_guard → direct_answer → pii_masking` 1종(회차 270에서 27/27). supervisor·워커·MCP 도구를 만들지 않으므로
  **회차 안에서 에이전트는 도구를 부르지 않는다** — 근거는 전부 prefetch 근거 블록(`reference_context`)이다.
  - 이유(실측 2026-11-30): supervisor 경로에서 역할 런의 90~100%가 워커 0회 FINISH였고 답은 범용 final_answer 폴백이 썼다.
    그날 오전엔 아무도 답을 쓰지 않아 요청문이 답으로 저장됐다(섹션 24%). "자료를 다 받은 작성자"에게 라우팅 그래프는 맞지 않았다.
  - 같은 에이전트를 채팅·빌더에서 부르면 기존 supervisor 그래프로 돌고 도구를 쓴다(플래그는 HTTP로 켤 수 없다).
- (v3) **근거 판정(gpt-4o)은 매수·매도 판단 역할에만 켠다** — `AgentRole.grounding_roles()` = `{BUY_JUDGE, SELL_JUDGE}`(가상 계좌 주문으로
  이어지는 판단만, 코드 기본값 — DB·화면 설정 없음). 나머지 역할(섹션 6·시나리오·요약·시장 브리프 등)은 판정 없이 생성 1회로 끝나고
  step 요약에 `grounding=skipped reason=off`가 남는다([[grounding-rewrite-loop]] §9).
  - 포트 `AgentRunner.run(..., grounding: bool)`은 **기본값 없는 필수 키워드**다. 호출 지점 5곳(pipeline·judgement·positions·journal·
    macro_brief)이 역할 표로 값을 정하고, 새 호출 지점이 인자를 빠뜨리면 조용히 기본값으로 가지 않고 `TypeError`로 드러난다
    (도입 시 Red 84건으로 누락이 전부 드러남 — 보고서 §1.5). 테스트 `FakeRunner`도 `grounding`을 필수로 받는다.
  - 판단 역할이 판정을 받아도 지적이 ```json 판단 블록 안이면 펜스 보호로 출력이 바뀌지 않는다 — 회차 272 매수 3건이 전부 이 상태(§5).
- (v2) `ROLE_TOOLS`의 섹션 6역할(기술·수급·재무·기업·뉴스·시장)은 **빈 튜플** — 넣었던 도구가 prefetch(`SECTION_EVIDENCE`)와
  같은 데이터를 다시 가져왔다. 매수·매도의 `get_quote`는 빌더 직접 시험용으로 남긴다. **이미 매핑된 에이전트는 bootstrap이
  멱등이라 도구를 그대로 갖는다**(직답에선 무영향, 빌더 시험 때만 보임).

### 2. 진입·청산은 결정론 — LLM 숫자는 입력일 뿐

- 매수 판단 에이전트는 점수·목표가·손절가만 낸다. 진입 여부는 판단 시점 `get_quote` 현재가로
  **게이트가 손익비·손절폭을 다시 계산**한다. 게이트 미통과·보류는 관심종목(`ma_decision` skip + 사유).
- 마지막 슬롯 경쟁: 시세 조회 → 게이트 → 진입 기록은 잠금 안, 에이전트 실행은 잠금 밖.
- 판단 파서(`verdict_parser.py`): 마지막 ```json 블록 → pydantic → 실패 시 보조 LLM 재구조화 1회 →
  그래도 실패면 매수 skip(PARSE_FAILED)·매도 hold. 가격은 **유한수만** 받는다(아래 §5).
- 시세가 없는 보유 종목은 그 회차에 손대지 않는다(0원으로 보지 않는다).

### 3. 격리 경계 — 포트로만 플랫폼과 연결 (D2·D8)

- 조립은 `api/market_analysis_di.py` 한 곳. `main.py`는 `wire/start/close_market_analysis`와
  `_market_analysis_platform`만 안다. 계약 테스트 I1~I6: 코어는 모듈을 import하지 않음(I1),
  main은 DI 모듈만(I2), domain은 표준 라이브러리+자기 패키지만(I3), application은 자기 domain만(I4),
  infrastructure는 application·web을 import하지 않음(I5), 기본값 off(I6).
- `MARKET_ANALYSIS_ENABLED=false`(기본) → 라우터 미등록(404), 플랫폼 의존성도 만들지 않는다.
  `MARKET_ANALYSIS_TICKER_ENABLED=false` → 조회·관리 API는 살고 회차만 안 돈다. 조립 실패는 warning 후 그 부분만 없음.
- 테이블은 `ma_*` 13개(V100), 권한 `MARKET_ANALYSIS_VIEW/MANAGE`(V101). 권한은 role 기본 권한에 넣지 않아
  **부여받은 사용자와 admin만** 메뉴·API가 보인다(그 외 403 `MA_FORBIDDEN`).

### 4. 코어를 "내부 호출자만" 쓰게 여는 방법 — `reference_context` opt-in

- 섹션 본문·근거 블록을 에이전트 입력에 붙이려고 코어 `RunAgentRequest`에
  `reference_context: str | None`(최대 40,000자)을 추가했다. None이면 기존 동작과 같다.
- HTTP 경로(`POST /agents/{id}/run`)는 `RunAgentHttpRequest`가 이 필드를 OpenAPI에서 빼고
  **보내도 버린다**(Check C1 — 처음엔 HTTP로 들어왔다). 이 필드는 프롬프트 가드(`query`만 검사)를
  거치지 않고 마지막 사용자 메시지 뒤에 붙으므로, HTTP로 열리면 **가드 없는 주입 통로**가 된다
  ([[prompt-injection-guard]]). 넘기는 곳은 시장 분석 어댑터뿐이다.
- 일반화: 코어 UseCase에 내부 전용 입력을 열 때는 **내부 DTO 필드 + HTTP DTO에서 제거 + 계약 테스트**
  (`tests/contracts/test_reference_context_callers`, `tests/api/test_run_agent_reference_context_http`) 3종을 같이 둔다.
- (v2) 같은 방식으로 두 번째 내부 전용 필드 **`direct_answer: bool = False`** 를 열었다. `schemas.py`의
  `_INTERNAL_ONLY_FIELDS = ("reference_context", "direct_answer")`를 HTTP DTO가 본문에서 버리고 OpenAPI에서도 숨긴다
  (`SkipJsonSchema`). 호출자는 `agent_runner.py` 1곳(`tests/contracts/test_direct_answer_callers`), HTTP 무시는
  `tests/api/test_run_agent_direct_answer_http` + 실런 E3(본문에 `direct_answer: true` → supervisor 경로).
  **새 내부 전용 필드는 `_INTERNAL_ONLY_FIELDS`에 이름을 더하고 계약 테스트 1쌍을 복제한다.**
  - 한계(G10): 계약 테스트는 `direct_answer=` 키워드만 찾는다 — `model_copy(update=)`·`**kwargs` 우회는 못 잡는다
    (reference_context 계약과 같은 수준).
- (v3) 세 번째 내부 전용 필드 **`direct_answer_grounding: bool = True`** 도 같은 방식이다(`_INTERNAL_ONLY_FIELDS`에 추가, HTTP DTO
  `SkipJsonSchema`·본문 드롭). **기본 True**라 필드를 모르는 호출자는 기존 동작 그대로이고, 끄는 곳은 어댑터
  (`direct_answer_grounding=grounding`) 1곳이다. UseCase는 직답이고 False일 때만 compile에 넘긴다(Check G1).

### 5. 비용·대상 상한 — 실측으로 고친 3건 (PR #139·#140)

| 결함 | 원인 | 지금 규칙 |
|---|---|---|
| G8 하루 상한 초과 | 하루 예산을 "끝났거나 진행 중인 종목 수"로만 셌다. failed 종목은 재시도 가능하므로 계속 실패하면 상한을 넘겨 토큰을 썼다 | 예산 = `max(분석 종목 수, 그 날 done·analyzing·queued·failed 행 수)`. **중복 판정은 그대로**(failed는 재시도 가능) |
| G6 판단 가격 NaN·Infinity | `Decimal("NaN")` 비교는 `InvalidOperation`(ArithmeticError, ValueError 아님)을 내 pydantic이 검증 오류로 못 바꾸고 판단 경로 밖으로 샜다. `Infinity`는 양수라 통과 | 비교 전 `is_finite()` 확인 → 파싱 실패(매수 skip·매도 hold) |
| 후보에 ETF·우선주 혼입 | 거래량 순위 상위가 레버리지·인버스 ETF·ETN(30 중 24) | 한투 증권그룹 `ST`만(리츠 RT·외국주식 FS·DR 제외), 스팩은 이름, **우선주는 6자리 코드 끝자리 ≠ 0**. 그룹을 모르면 확실한 것(7자리 Q 코드 ETN·스팩·우선주)만 빼고 ETF는 이름 목록으로 추측하지 않는다 |

- 회차 상한: 회차당·하루·동시 종목·동시 실행 4개. 넘친 종목은 버리지 않고 `over_cap`으로 남긴다.
  실측 비용은 종목당 약 6만 토큰·약 $0.21(gpt-5.1) — 기본값(회차 20·하루 50)이면 하루 최대 약 $10.5.
- (v2) 직답 전환 후 회차 270(수동·3종목) 실측: 회차 $1.61(종목당 약 $0.54) — 직전 회차 214의 $1.12보다 **+43%**.
  답변 생성(27회)은 $0.75로 −34%였지만, 직답에서 처음 실제로 돈 근거 판정(gpt-4o, 27회·162k 토큰)이 $0.86으로
  **회차 비용의 53%** 다. 섹션 6역할 토큰 합은 −20%(258k→206k), 매수 판단 중앙값은 +40%.
  비용·토큰 이상을 볼 때는 `ai_llm_call`을 purpose(`final_answer` / `hallucination_check`)로 나눠 본다.
  판정 정책(끄기·판단 역할만·효용 측정)은 다음 사이클 이월 — [[grounding-rewrite-loop]] §5.
- (v3) 판정을 매수·매도 판단에만 남긴 뒤 회차 272(장중·3종목, 2026-12-01) vs 회차 271(#167 머지 master, 같은 3종목 규모):

  | 항목 | 271 (전 역할 판정) | 272 (판단 역할만) |
  |------|------|------|
  | 판정(gpt-4o) | 28회·166k 토큰·$0.88 | 3회·26k 토큰·$0.13 |
  | 생성 | Claude $0.75 + 브리프 $0.03 | Claude $0.75 + 브리프 $0.02 |
  | 회차 LLM 비용 | $1.66 | **$0.904 (−45%)** |
  | 섹션 토큰 중앙값 | 9.6k~12.6k | 5.4k~8.0k |

  직답 이전 회차 214($1.12)보다도 −19%. 종목당 약 $0.30. 매도 판단은 272에 보유 종목이 없어 미실측.

### 6. 주기 실행은 모듈 자체 틱 루프 (플랫폼 워커 미사용, DD6)

- [[architecture-overview]] 적용법 6("오래 걸리는 작업·주기 실행은 백그라운드 잡 큐에 편승", [[db-queue-inprocess-worker]])의 **예외**다.
  플랫폼 워커에는 비에이전트 주기 작업 등록 체계가 없어 `MarketAnalysisTicker`(lifespan 태스크, 30초)를 따로 둔다.
  모듈을 떼어낼 때 같이 옮기기 위해서다.
- 다중 인스턴스 1회 실행은 `ma_round` UNIQUE로 보장한다(슬롯마다 회차 행 선점). 스위치 off는 `skipped(DISABLED)`
  기록 후 LLM 0회, 다른 회차 실행 중이면 `skipped(BUSY)`, 기동 시 `recover()`가 running 회차를 abandoned로 회수.

### 7. 리포트 수치 — 근거 블록 원문 + 파생 수치는 코드가 계산

- prefetch가 도구 결과 원문(JSON)을 근거 블록에 싣고, 에이전트 지침은 "근거 블록에 없는 수치 금지".
  실측 973개 수치 중 근거 없는 수치 0.
- 그러나 원값만 주면 LLM이 증감률을 직접 계산하다 틀렸다(44건 중 4건). 재무 증감을 코드가 계산해 근거 블록에
  넣은 뒤(Act-2 G1) 재실측 오차 0. → [[llm-output-trust-boundary]] §6.

### 8. 유료 prefetch 없이 역할 에이전트를 실런하는 법 (v2, 실런 E1~E3에서 검증)

prefetch(KIS·DART·Tavily·Perplexity 조회)를 다시 돌리지 않고 실 DB·실 LLM으로 역할 에이전트 1건을 돌리는 레시피:

1. **회차가 시작되지 않게** `MARKET_ANALYSIS_TICKER_ENABLED=false`(config 기본값은 `True`) — 조회·관리 API와 조립은 살아 있다.
2. 참고 자료는 저장된 근거 행(`ma_evidence`)으로 재조립한다 — `render_evidence(keys, outcomes)`(`application/market_analysis/evidence.py`)에
   역할의 `SECTION_EVIDENCE` 키와 행에서 복원한 결과를 넘기면 회차가 넘기던 것과 같은 근거 블록이 나온다.
3. `TestClient(app)`로 lifespan을 띄우고, 비동기 실행은 `client.portal.call(...)`로 같은 이벤트 루프에서 돌린다
   (`RunAgentRequest(reference_context=…, direct_answer=True)` → `RunAgentUseCase.execute`).
4. 확인은 DB로: `ai_run_step` 순서(`prompt_guard → direct_answer → pii_masking`), `ai_llm_call.purpose`·토큰, 판단 역할은 파서 결과(parse_mode).

Do 안에서 이 실런을 돌려 근거 판정 재작성 루프의 토큰 +59%를 머지 전에 잡았다(보고서 §6.1).

- (v3) 실서버 회차 실측을 요청하기 전에 **실행 중인 서버가 어느 코드인지** 확인한다 — 8000 포트 프로세스의 명령줄·작업 디렉토리가
  worktree인지 메인 체크아웃인지. direct-answer-grounding-policy의 첫 실측 회차(271)는 브랜치가 아니라 master 서버에서 돌아
  다시 돌려야 했다(보고서 §6.2). 결과적으로 271은 "변경 전 기준선"으로 썼다.

## 다음에 적용하는 법

1. 회차가 안 돈다 → 순서대로 `MARKET_ANALYSIS_ENABLED`·`TICKER_ENABLED` → `ma_setting.enabled` →
   `ma_round` 상태(`skipped` 사유 DISABLED·WEEKEND·HOLIDAY·BUSY) → 판단 역할 매핑.
2. 종목이 분석되지 않았다 → `ma_round_item` 상태(`over_cap`·`duplicate`·held)와 EquityPolicy(보통주·ST 그룹) 확인.
3. 상한·예산 로직을 바꿀 때는 **"실패한 시도도 토큰을 썼다"**를 테스트로 유지한다(`test_round_policy.py`).
4. LLM 판단 숫자를 Decimal로 받는 새 파서는 `is_finite()`를 비교 전에 둔다.
5. 이 모듈에 코어 기능이 더 필요하면 §4 방식(내부 opt-in + HTTP 제거 + 계약 테스트)으로 열고, 모듈 쪽은 포트 Protocol을 추가한다.
5-1. (v2) 섹션 에이전트에 도구를 다시 붙여도 **회차에서는 안 쓰인다**(직답은 도구를 만들지 않는다). 데이터가 더 필요하면
   prefetch 근거 키를 추가한다. 역할 에이전트가 "도구를 안 부른다"는 증상은 정상이다.
5-2. (v2) 프롬프트·판정 정책을 바꾼 뒤엔 §8 레시피로 1건 실런해 토큰과 **달러**를 purpose별로 확인한다
   ([[measure-before-keep]]).
6. 배포: V100·V101 + MCP 서버 3종(KIS 재빌드·DART·Perplexity) 등록·키 ([[migration-deploy-deps]]).

## 남은 것 (보고서 §4.1 이월)

(v3, direct-answer-grounding-policy 이월) 매수 판단 판정 효용 활용 또는 제거(지적이 JSON 블록 안이라 출력 미반영, 회차당 $0.13),
매도 판단 판정 실측(보유 종목 회차). 직답 근거 판정 정책은 v3에서 해결.

(v2, reference-direct-answer 이월) ~~직답 근거 판정 정책(비용 +43%의 원인)~~(v3 해결), 직답 그래프 token_limit 검사(G2),
스트림 NODE 이벤트에 direct_answer 누락(G3), 로컬 기존 섹션 에이전트 6개의 남은 도구.

(v1)

G3 리포트 머리 사실에 신호 값, G4 탭 URL화, G5 체제 경계값 테스트, G7 server_finder 예외를 값으로,
G9 `PUT /settings` enabled 기본값, 수급 거래대금 단위 명시, DART·Perplexity 단독 실왕복 기록. (G6·G8은 해결)

## 관련 문서

- [[detachable-module-seam]] · [[ast-source-contract-tests]] — 격리·계약 테스트 패턴
- [[architecture-overview]] §2(g) — 코어에서 본 위치
- [[llm-output-trust-boundary]] — 파생 수치·비유한수
