# ma-judgement-criteria Design Document

> **Summary**: 섹터를 KIS 마스터 업종(+DART 보충)으로 정하고, 판단 사실을 코드로 계산해 기준 블록과 함께 넘기며, 진입·청산 규칙이 같은 기준을 코드로 다시 적용한다.
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front · agent_mcp(mcp-kis-server)
> **Author**: 배상규
> **Date**: 2026-11-29
> **Status**: Draft v0.6
> **Planning Doc**: [ma-judgement-criteria.plan.md](../../01-plan/features/ma-judgement-criteria.plan.md)
> **Architecture**: Option C — Pragmatic Balance (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터가 데이터가 아니라 모델 문장이고, 매수 점수 기준이 비어 있어 판단을 재현·설명할 수 없다 |
| **WHO** | 시장 분석 운영자(MARKET_ANALYSIS_MANAGE 권한자) — 기준값을 설정하고 판단 결과를 검토하는 사람 |
| **RISK** | KIS 마스터 업종 공백(코스닥 12%), 기준이 엄격해져 모든 후보 skip, 시스템 지침 4,000자 상한 |
| **SUCCESS** | 실회차 섹터 확정률 ≥95%, 섹터 한도 규칙 동작, 같은 입력 점수 편차 ≤1, 건너뜀 사유 100% 코드화 |
| **SCOPE** | m1 KIS → m2 도메인·V106 → m3 판단 사실 → m4 기준 블록·지침 → m5 청산 → m6 API·화면 → m7 실측 |

---

## 0. 확인한 사실 (Plan Open Questions 해소)

| ID | 결과 | 근거 |
|----|------|------|
| O1 | KIS 마스터 뒤쪽 고정폭 `[3:7]` 지수업종 대분류, `[7:11]` 중분류. `[11:15]` 소분류는 전 종목 `0000`(사용 불가). 업종명은 `idxcode.mst`(줄 = 시장구분 1자 + 코드 4자 + 이름 40자, cp949) | 2026-11-29 공개 파일 실측. 삼성전자·SK하이닉스 0027 제조/0013 전기·전자, 기아·현대차 0015 운송장비·부품, 셀트리온 0009 제약, KB금융 0021 금융, NAVER 0029 IT 서비스, 에코프로(지주) 1014 금융 |
| O1-a | 코스피 보통주: 중분류 없음 321건은 대부분 비제조 대분류(금융·유통·건설 등)라 대분류로 충분. 대·중 모두 없음 2건 | 실측 |
| O1-b | **코스닥 보통주 250건(약 12%)은 대·중분류가 모두 `0000`** — 한컴·KG이니시스·아이티센엔텍 등 IT·소프트웨어. 지수 마스터에는 코스닥 `1033 IT 서비스`·`1032 통신`이 있다 | 실측 → DART 보충(사용자 결정) |
| O1-c | 같은 업종이 시장별로 코드가 다르다(코스피 0013 / 코스닥 1028 전기·전자). **한도·분포는 업종명으로 묶는다**, 코드는 지수 조회용 | 실측 |
| O2 | 마스터 업종코드 = 업종 지수 코드 체계(`idxcode`). KIS `get_index_history` 는 현재 `MarketIndex` enum 3종만 받음 → 코드 입력 추가 필요. 실호출 확인은 m1 | `mcp_kis_server/domain/models.py:60` |
| O3 | 일봉 상한 `kis_bars_max_rows=200`(설정) → 기본값 260 으로 상향(사용자 결정) | `mcp_kis_server/config.py:62` |
| O4 | 목표가 도달은 **청산 사유가 아니다** — 마일스톤으로 기록하고, 청산은 손절·트레일링·추세 약화로 한다. 손절가는 올리기만 한다(래칫). prism-insight 의 청산 *개념*을 따르되 코드·문장은 새로 쓰고 수치는 설정값으로 둔다(사용자 결정, AGPL 경계) | 사용자 결정 2026-11-29 |
| O5 | worktree `../wt/ma-lookup-cache` 는 이 기능과 무관(정리는 사용자 판단) | — |

---

## 1. Overview

### 1.1 Design Goals

1. **사실은 코드가 계산한다** — 이동평균 위치, 거래량 배수, 연속 순매수, 52주 고점, 섹터 지수 흐름, 모멘텀 신호 개수, 추세 게이트, 섹터 한도.
2. **기준은 한 곳(설정)에 있다** — 기준 블록(모델용)과 진입·청산 규칙(코드용)이 같은 `MarketAnalysisSetting` 을 읽는다.
3. **모델은 해석과 점수만** — 코드 사실과 다르게 쓴 값은 코드 값으로 덮고 불일치를 기록한다.
4. **운영자 수정본을 존중한다** — 지침은 버튼으로만 기본값으로 바꾼다.

### 1.2 Design Principles

- Thin DDD: 규칙(정책)은 domain, 계산 흐름은 application, MCP·DB 는 infrastructure.
- 새 테이블 없음. 판단 사실·거절 코드는 기존 JSON 컬럼(`ma_report.header_facts`, `ma_decision.gate`)에 담는다.
- 자료가 없으면 실패가 아니라 **근거 상태 코드**로 남기고 회차는 계속한다.
- prism-insight(AGPL) 문장·수치표 복사 금지. 기준표·지침 문장은 이 문서에서 새로 정한다.

---

## 2. Architecture

### 2.0 Architecture Comparison

| 기준 | A 최소 변경 | B 깨끗한 분리 | **C 실용 균형 (선택)** |
|------|------------|--------------|-----------------------|
| 새 파일 | 0 | ~12 | idt 5 + KIS 2 |
| 섹터 조회 | 종목별 `get_quote` 에 필드 추가 | 섹터 서비스·포트 분리 | KIS 일괄 도구 `get_sector_info` |
| 파일 비대화 | evidence·account 300줄+ 증가 | 없음 | 기존 파일은 호출만 늘어남 |
| 추상화 | 낮음 | 신호마다 전략 클래스(과함) | 순수 함수 + 값 타입 |
| 위험 | 회귀 범위 큼 | 일정·리뷰 부담 | 중간 |

### 2.1 Component Diagram

```
[round_runner]
   │ ① 체제(기존) ─ ② 보유 점검(positions: peak·래칫·청산) ─ ③ 후보·신호(기존)
   │ ④ 분석 대상 확정 ──► sectors.resolve(symbols) ──► KIS get_sector_info (회차 1회)
   │                                         └─(빈 값)─► DART find_corp.industry_code → KSIC 표
   │ ⑤ 종목별 pipeline
   │      evidence.plan_prefetch (+DAILY 250, +SECTOR_INDEX, +BOARD_INDEX)
   │      facts.compute(...) ─► JudgementFacts + EvidenceStatus
   │      섹션 6개(참고 자료 = 근거 + 판단 사실 블록) → 전략 → 요약
   │ ⑥ judgement(after_report)
   │      criteria_block.render(setting, regime, facts, sector_check) ─► 매수 판단 참고 자료
   │      verdict_parser → 코드 재검증(신호 수·게이트·점수 상한) → EntryGatePolicy(+섹터)
   ▼
[ma_report.header_facts{sector, judgement_facts, evidence_status}] [ma_decision.gate{...}] [ma_position{sector_code, peak_price, target_hit_at}]
```

### 2.2 Data Flow (매수)

```
도구 결과(일봉·수급·현재가·업종지수·시장지수)
  → facts.compute  (application, 순수)
  → momentum_signals / trend_gate / overheat  (domain, 순수)
  → criteria_block.render  (설정값 + 사실 → 텍스트)
  → 매수 판단 에이전트(JSON)
  → verdict_parser(BuyVerdict v2)
  → reconcile(코드 사실 우선) → SectorConcentrationPolicy → EntryGatePolicy
  → ma_decision(gate JSON) / 포지션 생성
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `application/market_analysis/sectors.py` | `MarketTools`(KIS `get_sector_info`), DART 근거, `domain.sector` | 섹터 확정 |
| `application/market_analysis/facts.py` | `domain.judgement_facts` | 도구 결과 → 사실 |
| `application/market_analysis/criteria_block.py` | `domain.setting`, `domain.judgement_facts` | 기준 블록 문자열 |
| `judgement.py` | 위 3개, `domain.account`, `domain.sector` | 재검증·진입 |
| `positions.py` | `domain.account`(ExitPolicy v2·StopRatchet) | 청산 |
| KIS `get_sector_info` | 종목 마스터 + 지수 마스터(일 1회 캐시) | 업종 |

---

## 3. Data Model

### 3.1 Domain 값 타입 (신규)

```python
# domain/market_analysis/sector.py
@dataclass(frozen=True)
class SectorInfo:
    name: str | None          # 한도·분포 키 (예: "전기·전자")
    code: str | None          # 시장별 업종지수 코드 (예: "0013", "1028") — 지수 조회용
    source: str               # "kis" | "dart" | "unknown"
    level: str | None         # "mid" | "large" | "ksic"

KSIC_TO_SECTOR: dict[str, str]   # KSIC 앞 2자리 → KIS 업종명 (§3.4)

class SectorConcentrationPolicy:
    @staticmethod
    def check(sector: SectorInfo, held: Sequence[str | None], setting) -> tuple[str, ...]:
        """SECTOR_LIMIT(n>=max_same_sector), SECTOR_RATIO((n+1)/(m+1) > max_sector_ratio, m>=sector_ratio_min_positions).
        sector.name 이 None 이면 () — 호출부가 SECTOR_UNKNOWN 을 정보로 기록."""
```

```python
# domain/market_analysis/judgement_facts.py
class EvidenceStatus(StrEnum):
    OK = "OK"; NOT_REQUESTED = "NOT_REQUESTED"; SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    NOT_IN_INPUT = "NOT_IN_INPUT"; PROVISIONAL = "PROVISIONAL"

@dataclass(frozen=True)
class JudgementFacts:
    close: Decimal | None
    ma: dict[int, Decimal | None]          # 5·20·60·120
    ma20_slope_pct: Decimal | None         # (MA20 오늘 / MA20 5봉 전 - 1)*100
    ma60_slope_pct: Decimal | None
    gap_ma20_pct: Decimal | None           # (종가/MA20 - 1)*100
    volume_ratio: Decimal | None           # 당일 거래량 / 직전 20일 평균
    rsi14: Decimal | None                  # compute_indicators 값 그대로
    foreign_streak: int | None             # 연속 순매수(+)/순매도(-) 일수
    institution_streak: int | None
    smart_streak: int | None               # 외국인+기관 합계 기준
    smart_net_5d: int | None               # 5일 누적 순매수 금액(백만원)
    high_n: Decimal | None                 # 받은 봉의 최고가
    high_n_bars: int                       # 실제 봉 수 (250 미만이면 블록에 '최근 N봉 고점')
    near_high_pct: Decimal | None          # 종가 / high_n * 100
    breakout: bool | None                  # 종가 > 직전 20봉 최고가
    sector_change_20d: Decimal | None      # 업종지수 20봉 등락률
    board_change_20d: Decimal | None       # KOSPI(0001)/KOSDAQ(1001) 20봉 등락률
    sector_above_ma20: bool | None
    provisional: bool
    status: dict[str, EvidenceStatus]      # 키: daily, investor, sector_index, board_index, indicators

class MomentumSignal(StrEnum):
    VOLUME_SURGE = "VOLUME_SURGE"      # volume_ratio >= p.volume_surge (기본 2.0)
    SMART_MONEY = "SMART_MONEY"        # smart_streak >= p.smart_days (기본 3)
    NEAR_HIGH = "NEAR_HIGH"            # near_high_pct >= p.near_high_pct (기본 95)
    SECTOR_UP = "SECTOR_UP"            # sector_change_20d > max(0, board_change_20d) and sector_above_ma20
    BREAKOUT = "BREAKOUT"              # breakout and volume_ratio >= p.breakout_volume (기본 1.5)

@dataclass(frozen=True)
class JudgementParams:                 # ma_setting.judgement_params(JSON) 로 덮어쓴다
    volume_surge: Decimal = Decimal("2.0"); smart_days: int = 3; near_high_pct: Decimal = Decimal("95")
    breakout_volume: Decimal = Decimal("1.5"); trend_gate_gap_pct: Decimal = Decimal("-5")
    overheat_rsi: Decimal = Decimal("80"); overheat_gap_pct: Decimal = Decimal("20")

def momentum_signals(f: JudgementFacts, p: JudgementParams) -> tuple[MomentumSignal, ...]
def trend_gate(f: JudgementFacts, p: JudgementParams) -> bool | None
    """종가 < MA60 이고 MA20 기울기 < 0 이고 gap_ma20_pct <= trend_gate_gap_pct. 재료 없으면 None(막지 않음)."""
def overheated(f: JudgementFacts, p: JudgementParams) -> bool | None
    """rsi14 >= overheat_rsi 이고 gap_ma20_pct >= overheat_gap_pct 이고 smart_net_5d < 0."""
```

- **장중 미확정 봉**: `provisional=True` 이면 `VOLUME_SURGE`·`BREAKOUT` 은 판정하지 않는다(당일 거래량 미확정) — 블록에 '장중 미확정으로 제외' 표시.

### 3.2 MarketAnalysisSetting 추가 필드

| 필드 | 타입 | 기본 | 용도 |
|------|------|------|------|
| `max_same_sector` | int | 3 | SECTOR_LIMIT |
| `max_sector_ratio` | Decimal | 0.30 | SECTOR_RATIO |
| `sector_ratio_min_positions` | int | 4 | 비율 검사 시작 보유 수 |
| `min_momentum_by_regime` | dict[str,int] | strong_bull 1·bull 1·neutral 1·bear 2·strong_bear 2 | MOMENTUM_BELOW_MIN |
| `judgement_params` | dict \| None | None → `JudgementParams()` | 신호·게이트 임계값 |
| `trail_activation_pct` | Decimal | 5.00 | 고점이 진입가 +x% 이상이면 트레일링 활성 |
| `trail_pct_bull` | Decimal | 8.00 | 체제 strong_bull·bull 일 때 고점 대비 하락 허용 |
| `trail_pct_other` | Decimal | 5.00 | 그 외 체제 |
| `trend_exit_down_days` | int | 3 | 추세 약화: 진입 후 연속 하락 종가 일수 |
| `late_exit_time` | str "HH:MM" | "14:00" | 트레일링·추세 약화 청산은 이 시각 이후 회차에서만 |

기존 `min_score_by_regime`·`min_rr`·`max_stop_pct`·`min_stop_pct`·`slot_count` 는 그대로 쓴다. `setting_validation.py` 에 범위 검사 추가(비율 0.1~1.0, 퍼센트 0~50, 시각 형식).

### 3.3 Database Schema — V106 (`V106__ma_judgement_criteria.sql`)

```sql
ALTER TABLE ma_setting
  ADD COLUMN max_same_sector INT NOT NULL DEFAULT 3 COMMENT '같은 섹터 최대 보유 종목 수',
  ADD COLUMN max_sector_ratio DECIMAL(4,2) NOT NULL DEFAULT 0.30 COMMENT '한 섹터 최대 보유 비율(0~1)',
  ADD COLUMN sector_ratio_min_positions INT NOT NULL DEFAULT 4 COMMENT '섹터 비율 검사를 시작하는 보유 종목 수',
  ADD COLUMN min_momentum_by_regime JSON NULL COMMENT '체제별 최소 모멘텀 신호 수(NULL이면 기본값)',
  ADD COLUMN judgement_params JSON NULL COMMENT '모멘텀 신호·추세 게이트 임계값(NULL이면 기본값)',
  ADD COLUMN trail_activation_pct DECIMAL(5,2) NOT NULL DEFAULT 5.00 COMMENT '트레일링 활성 수익률(%)',
  ADD COLUMN trail_pct_bull DECIMAL(5,2) NOT NULL DEFAULT 8.00 COMMENT '상승 체제 고점 대비 허용 하락(%)',
  ADD COLUMN trail_pct_other DECIMAL(5,2) NOT NULL DEFAULT 5.00 COMMENT '그 외 체제 고점 대비 허용 하락(%)',
  ADD COLUMN trend_exit_down_days INT NOT NULL DEFAULT 3 COMMENT '추세 약화 청산 연속 하락 일수',
  ADD COLUMN late_exit_time CHAR(5) NOT NULL DEFAULT '14:00' COMMENT '트레일링·추세 청산을 허용하는 회차 시각(HH:MM)';

ALTER TABLE ma_position
  ADD COLUMN sector_code VARCHAR(8) NULL COMMENT '업종지수 코드(KIS)',
  ADD COLUMN sector_source VARCHAR(8) NULL COMMENT '섹터 출처 kis|dart',
  ADD COLUMN peak_price DECIMAL(14,2) NULL COMMENT '진입 후 최고가(트레일링 기준)',
  ADD COLUMN target_hit_at DATETIME NULL COMMENT '목표가 첫 도달 시각(마일스톤, 청산 아님)';

ALTER TABLE ma_decision
  ADD COLUMN sector_code VARCHAR(8) NULL COMMENT '업종지수 코드(KIS)';
```

- `ma_position.sector`·`ma_decision.sector` 는 의미 유지(업종명). 기존 행은 자유 문장 그대로 둔다 — 분포·한도 계산에서 표준 업종명 목록에 없으면 "미확인"으로 묶는다.
- `exit_reason` 값 추가: `trail`, `trend`(기존 `target` 은 과거 행에만 남는다). 컬럼 길이 확인 후 필요하면 MODIFY(COMMENT 포함).
- 모델(`models.py`)에 같은 `comment=` 반영. `tests/db/test_migration_ddl_comments.py` 통과.
- 로컬 DB: V100~V102·V105 적용됨, V103·V104(document-theme)는 미적용 → V106 단독 적용 가능(Flyway 순서 무관한 로컬 수동 적용).

### 3.4 KSIC → 업종명 보충표 (DART 보충, 코스닥 공백용)

KSIC 앞 2자리(중분류)만 본다. 표에 없으면 `unknown`. 코드는 업종명 → 시장별 지수 코드(지수 마스터 이름 검색)로 붙인다.

| KSIC 2자리 | 업종명 |
|-----------|--------|
| 58, 62, 63 | IT 서비스 |
| 61 | 통신 |
| 59, 60, 90, 91 | 오락·문화 |
| 26 | 전기·전자 |
| 27 | 의료·정밀기기 |
| 21 | 제약 |
| 20 | 화학 |
| 28, 29 | 기계·장비 |
| 30, 31 | 운송장비·부품 |
| 10, 11, 12 | 음식료·담배 |
| 64, 65, 66 | 금융 |
| 41, 42 | 건설 |
| 45, 46, 47 | 유통 |
| 70, 71, 72, 73, 74, 75 | 일반서비스 |

(최종 표는 m2 테스트에서 250건 실측 분포로 보정. 표 이름은 KIS 지수 마스터 업종명과 같아야 한다 — 테스트로 고정.)

### 3.5 JSON 컬럼 확장 (DDL 없음)

`ma_report.header_facts` 에 추가:
```json
{"sector": {"name": "전기·전자", "code": "0013", "source": "kis", "level": "mid"},
 "judgement_facts": {"close": "71200", "ma": {"5": "...", "20": "...", "60": "...", "120": "..."}, "...": "..."},
 "evidence_status": {"daily": "OK", "investor": "OK", "sector_index": "SOURCE_UNAVAILABLE", "board_index": "OK"},
 "signals_code": ["SMART_MONEY", "SECTOR_UP"], "trend_gate": false, "overheated": false}
```

`ma_decision.gate` 에 추가:
```json
{"fundamental_check": {"F1": {"result": "pass", "note": "..."}, "F2": {}, "F3": {}, "F4": {}},
 "momentum": {"code": 2, "model": 3, "mismatch": true, "signals": ["SMART_MONEY", "SECTOR_UP"]},
 "trend_gate": false, "score": {"model": 7, "applied": 7, "capped": false},
 "rejection_codes": ["RR_LOW"], "sector": {"name": "전기·전자", "held_same": 2, "reasons": []},
 "reasons": ["RR_BELOW_MIN(1.6<2.00)"]}
```

---

## 4. API / Tool Specification

### 4.1 KIS MCP (agent_mcp/mcp-kis-server)

| 변경 | 내용 |
|------|------|
| `ListedSymbol` | `sector_large: str \| None`, `sector_mid: str \| None` (`0000` → None) |
| `IndexMasterSource` (신규 `infrastructure/kis_index_master.py`) | `idxcode.mst.zip` 파싱(코드→이름, 시장구분), 날짜별 1회·메모리 캐시, 최소 건수 검사(400). 숫자 4자리가 아닌 줄(파일 끝 `EE199ETN`·`GG000GOLD` 등 특수 항목 5줄)은 건너뛴다 — m1 실호출에서 발견 |
| 도구 `get_sector_info(symbols: list[str])` (신규) | 1~100개. 응답 `items[]: {symbol, board, sector_code, sector_name, level("mid"\|"large"), reason}` — 없으면 code·name null, reason `MASTER_NO_SECTOR`\|`NOT_LISTED` |
| 도구 `get_index_history` | (v0.2) 새 인자 없이 기존 `index` 가 이름(KOSPI·KOSDAQ·KOSPI200) 또는 4자리 업종 코드를 받는다. 코드는 지수 마스터에 있어야 하며 없으면 `INVALID_ARGUMENT`. 응답에 표시 이름 `name` 추가. 대표 지수 이름은 지수 마스터를 받지 않는다 |
| 설정 | `kis_bars_max_rows` 기본 200 → 260 (페이지 반복 확인) |
| 등록 설명 | `registration.json` 도구 설명 갱신(플랫폼 설명 상한 10000 — 이전 사이클에서 상향됨) |

### 4.2 idt HTTP

| Method | Path | 권한 | 변경 |
|--------|------|------|------|
| GET/PUT | `/api/v1/market-analysis/settings` | VIEW/MANAGE | §3.2 필드 추가(검증 422) |
| POST | `/api/v1/market-analysis/role-agents/{role}/reset-prompt` | MANAGE | **신규** — 역할 에이전트 지침을 `ROLE_PROMPTS[role]` 로 교체. 모델·도구·토큰 한도는 건드리지 않는다 |
| GET | `/api/v1/market-analysis/dashboard` | VIEW | `sector_distribution: [{sector, count, ratio}]` 추가(보유 포지션, 미확인 묶음) |
| GET | positions·decisions·reports 조회 | VIEW | `sector_code`, `peak_price`, `target_hit_at`, header_facts 신규 키 노출(dict 응답 그대로) |

`reset-prompt` 상세:
- 200 `{"role": "buy_judge", "agent_id": "...", "prompt_chars": 3120}`
- 404 `MA_ROLE_AGENT_NOT_FOUND`(역할 매핑 없음 — bootstrap 먼저, 모듈 오류 코드 접두 관례), 403 권한 없음, 422 `MA_ROLE_AGENT_INVALID`(알 수 없는 role · 에이전트 없음)
- 구현: `ResetRolePromptUseCase` → `RoleAgentStore.get_all()[role]` → `AgentPromptWriter.replace_prompt(agent_id, system_prompt)` (어댑터가 플랫폼 `UpdateAgentUseCase` 에 `system_prompt` 만 넘김 — 도구 섹션 재조립은 플랫폼 정책 그대로). 누가 바꿨는지(`updated_by`)는 유스케이스 로그에 남긴다 — 플랫폼 에이전트 수정 이력에는 수정자 필드가 없다 (Check M-5 확정)

---

## 5. 판단 기준 — 기준 블록과 지침

### 5.1 기준 블록 (코드 생성, 매수 판단 참고 자료 맨 앞)

`criteria_block.render(setting, regime, facts, sector_check)` 출력 형식:

```
[판단 기준 — 서버 설정값. 아래 값을 바꾸거나 다시 계산하지 않는다]
현재 체제: 하락(bear)
진입 조건(모두 충족): 점수 ≥ 7 · 모멘텀 신호 ≥ 2 · 손익비 ≥ 2.00 · 손절폭 2.00~7.00% · 추세 게이트 통과 · 섹터 한도 통과

[점수 기준표]
9~10  재무 확인 4항목 통과, 모멘텀 신호 3개 이상, 60일선 위에서 60일선 상승
7~8   재무 확인 통과(데이터 없음 1개까지), 모멘텀 신호 2개 이상, 추세 게이트 통과
5~6   모멘텀 신호 1개, 추세 게이트 통과
3~4   모멘텀 신호 0개, 또는 추세 게이트에 걸림(이 경우 최대 4점)
1~2   재무 확인 미달 2개 이상, 또는 확인된 중대 악재 공시
손익비·손절폭은 점수에 넣지 않는다(가격 위치 문제 — 서버가 따로 검사).

[판단 사실 — 서버 계산]
종가 71,200 · 5/20/60/120일선 대비 +1.2% / +3.4% / +8.0% / +12.5% · 20일선 기울기 +0.8%
거래량 20일 평균 대비 1.4배 · 외국인+기관 연속 순매수 4일 · 5일 누적 +3,120백만원
최근 250봉 고점 대비 93.1% · 업종(전기·전자) 20봉 +6.2% / 시장 +2.1%, 업종지수 20일선 위
모멘텀 신호(서버 판정 2개): SMART_MONEY, SECTOR_UP  — 해당 없음: VOLUME_SURGE, NEAR_HIGH, BREAKOUT
추세 게이트: 통과 · 과열: 아님 · 섹터 보유: 전기·전자 2/3종목
근거 상태: 업종지수 OK · 수급 OK · 일봉 OK
```

- 숫자는 전부 `facts`·`setting` 에서 온다. 테스트(SC-7)가 블록 수치 = `EntryGatePolicy` 가 읽는 값임을 고정.
- 섹션 에이전트 6개에는 `[판단 사실]` 부분만 넣는다(기준표 제외).

### 5.2 매수 판단 JSON v2

```json
{"score": 1, "decision": "enter|skip",
 "fundamental_check": {"F1": {"result": "pass|fail|no_data", "note": "한 줄 근거"}, "F2": {}, "F3": {}, "F4": {}},
 "momentum_signal_count": 0,
 "rejection_codes": [],
 "target_price": null, "stop_loss": null, "investment_period": "단기|중기|장기",
 "rationale": "3줄 이내", "skip_reason": null}
```

- 재무 확인: F1 수익성(최근 연간 영업이익 흑자), F2 재무 건전성(부채비율 200% 미만 — 금융업은 `no_data` 허용), F3 성장(매출 증가 또는 ROE 5% 이상), F4 사업 명확성(주요 매출원 식별).
- `rejection_codes` 허용 목록(domain `RejectionCode`): `SCORE_LOW`, `FUNDAMENTAL_FAIL`, `MOMENTUM_LOW`, `TREND_GATE`, `OVERHEATED`, `NEGATIVE_EVENT`, `NO_PRICE_LEVEL`, `DATA_INSUFFICIENT`. 목록 밖 값은 버리고 `gate.unknown_codes` 에 기록.
- `sector` 필드 삭제. 모델이 보내도 무시(파서가 extra 허용·무시).
- 지침 금지 표현: "관망", "추가 확인 필요", "과열 우려"를 **단독 사유**로 쓰지 않는다 — 반드시 코드 하나 이상.

### 5.3 코드 재검증 (`judgement.reconcile`)

1. `momentum_count = len(momentum_signals(facts))` — 모델 값과 다르면 코드 값 사용, `mismatch=true`.
2. `trend_gate(facts)` 가 True 이고 모델 점수 > 4 → 점수 4로 상한(`capped=true`).
3. `SectorConcentrationPolicy.check(sector, held_sector_names, setting)`.
4. `EntryGatePolicy.check(..., momentum_count, trend_gate_hit, sector_reasons)` — 기존 사유 + `MOMENTUM_BELOW_MIN(n<m, regime)`, `TREND_GATE`, `SECTOR_LIMIT(name n>=max)`, `SECTOR_RATIO(name r>max)`.
5. 섹터 미확인 → 막지 않음, `gate.sector.reasons=["SECTOR_UNKNOWN"]`(정보).

### 5.4 청산 (O4 — 목표가는 마일스톤)

`positions.py` 매 회차(보유 점검 단계):

1. 현재가·당일 고가로 `peak_price = max(peak_price, high_today, price)` 갱신.
2. `price >= target_price` 이고 `target_hit_at` 이 비어 있으면 기록(청산하지 않음).
3. `ExitPolicy.check(position, price, regime, late_round, trend_weak)` 우선순위:
   1. `price <= stop_loss` → `STOP` (모든 회차)
   2. 트레일링: `peak_price >= entry*(1+trail_activation_pct/100)` 이고 `price <= peak*(1-trail_pct/100)` 이고 `late_round` → `TRAIL` (trail_pct 는 체제 strong_bull·bull 이면 `trail_pct_bull`, 아니면 `trail_pct_other`)
   3. 추세 약화: 진입일 이후 봉만으로 연속 하락 종가 ≥ `trend_exit_down_days`, 그 기간 평균 거래량 ≥ 20일 평균, 종가 < MA20, 그리고 `late_round` → `TREND`
4. 청산 아니면 매도 판단 에이전트 호출(기존). `adjust` 는 **손절가 상향만** 반영(`StopRatchet.apply(old,new)` = 새 값이 더 높고 현재가보다 낮을 때만). 목표가 변경 요청은 무시하고 기록.
5. `late_round` = **실행 시각(서울)** ≥ `late_exit_time`. 수동 회차·늦게 시작한 회차도 실제 시각 기준으로 판단한다 — 장 마감 전 확정되지 않은 가격으로 청산하지 않기 위함이므로 실행 시각이 맞다 (Check M-4 확정).
6. 보유 종목 일봉: 보유 점검 때 `get_price_history(limit=30)` 1회/종목(추세 약화 재료).

### 5.5 지침 재작성 원칙 (default_prompts)

- 역할별 ≤ 4,000자(테스트). 수치표·기준값은 지침에 쓰지 않는다(기준 블록이 준다).
- 섹션 6개 공통 구조: 역할 1줄 → 분석 순서(3~5단계) → 해석 기준(서버 판단 사실을 그대로 인용, 다시 계산 금지) → 데이터 없음 표기(근거 상태 코드 그대로) → 출력 형식.
- 섹션별 해석 기준 예:
  - 기술적: 60일선 위/아래와 20일선 기울기로 추세를 먼저 말하고, 지지·저항은 일봉 고저점에서만 고른다.
  - 수급: 연속 일수와 5일 누적을 기준으로, 당일 미확정이면 전일까지로 판단.
  - 시장·섹터: 업종 20봉 등락과 시장 대비 차이, 업종지수 20일선 위치. 체제는 다시 판정하지 않는다.
- 매수 판단: 재무 확인 → 서버 신호·게이트 확인 → 점수 기준표로 점수 → 가격 수준(지지·저항에서 선택, 손절은 가까운 지지 아래, 목표는 가까운 저항) → 미진입이면 코드.
- 매도 판단: 매수 근거 유지 여부만 판단. 목표가 도달은 매도 사유가 아니다. 보유 기간은 매도 사유가 아니다. 손절가는 올리기만 제안.
- 문장은 새로 쓴다(AGPL). PR 체크리스트 항목.

---

## 6. UI/UX

### 6.1 화면 변경 (MarketAnalysisPage)

| 탭/컴포넌트 | 변경 |
|------------|------|
| SettingsTab | "섹터 한도"(같은 섹터 최대·비율·비율 시작 보유 수), "모멘텀 신호 최소(체제별)", "청산"(트레일링 활성·허용 하락 상승/그 외·추세 약화 일수·청산 시각) 입력 묶음 추가 |
| RoleAgentTable | 역할 행마다 "기본 지침으로 바꾸기" 버튼 → 확인 대화상자("이 역할의 지침을 기본값으로 덮어씁니다. 직접 고친 내용은 사라집니다.") → 성공 문구 |
| DashboardTab | "섹터별 보유 분포" 카드(상위 5 + 미확인), 비율 막대 |
| PositionsTab·PositionDetail | 섹터 열, 최고가, 목표가 도달 배지, 청산 사유 라벨 `trail`(트레일링)·`trend`(추세 약화) |
| ReportDetail | 머리 사실에 섹터·판단 사실 표·근거 상태, 서버 판정 신호 칩 |
| 판단 목록/상세 | 건너뜀 사유 라벨(새 사유 대문자 키), 모델·서버 신호 수 불일치 표시, 점수 상한 표시 |

### 6.2 Page UI Checklist

#### SettingsTab
- [ ] 섹터 한도 3필드, 모멘텀 체제별 5필드, 청산 5필드 표시·저장
- [ ] 범위 밖 값 → 서버 422 메시지 표시

#### RoleAgentTable
- [ ] 역할별 버튼, 확인 대화상자, 취소 시 호출 없음
- [ ] 성공 후 목록 재조회, 실패 문구(404 → "bootstrap 을 먼저 실행하세요")

#### DashboardTab
- [ ] 섹터 분포 카드(없으면 빈 상태 문구)

#### Positions / Report
- [ ] 섹터·최고가·목표가 도달 배지·새 청산 사유 라벨
- [ ] 리포트 판단 사실 표, 근거 상태 표시

---

## 7. Error Handling

| 상황 | 처리 |
|------|------|
| KIS `get_sector_info` 실패 | 섹터 `unknown`, `evidence_status.sector="SOURCE_UNAVAILABLE"`, 회차 계속 |
| 업종 지수 조회 실패 | `SECTOR_UP` 판정 안 함(None), 블록에 근거 상태 표시 |
| 일봉 < 60봉 | MA60·추세 게이트 None(막지 않음), `NOT_IN_INPUT` |
| 매수 JSON 에 v2 필드 없음(구 지침 에이전트) | 파서가 None 으로 받고 코드 사실로만 재검증(하위 호환) — 운영자에게 reset 권고 문구를 판단 상세에 표시 |
| reset 대상 에이전트 없음 | 404 `ROLE_AGENT_NOT_FOUND` |
| 설정 범위 오류 | 422 필드별 메시지(기존 setting_validation 형식) |

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| Unit (agent_mcp) | 마스터 업종 파싱(코스피·코스닥 고정폭), 지수 마스터 파싱, `get_sector_info`, `get_index_history(code)` | pytest + 실파일 일부 픽스처(공개 배포 파일 잘라 커밋) |
| Unit (idt domain) | SectorConcentrationPolicy, momentum_signals, trend_gate, overheated, EntryGatePolicy v2, ExitPolicy v2, StopRatchet, KSIC 표 이름 = 지수 마스터 이름 | pytest |
| Unit (idt app) | facts.compute(도구 응답 픽스처), sectors.resolve(KIS·DART 보충·실패), criteria_block 렌더, verdict_parser v2, judgement.reconcile, positions 청산 흐름 | pytest |
| 계약 | 지침 ≤4000자(11역할), 기준 블록 수치 = 설정값(SC-7), DDL COMMENT | pytest |
| API | settings 필드·검증, reset-prompt(200/403/404/422), dashboard sector_distribution | TestClient |
| Front | SettingsTab·RoleAgentTable·DashboardTab·Positions·ReportDetail | Vitest + RTL + MSW |
| 실측 | 실회차 2~3회 (m7) | 로컬 서버 + KIS·DART |

### 8.2 L1: API Test Scenarios

| # | Endpoint | Method | Description | Expected |
|---|----------|--------|-------------|----------|
| 1 | /market-analysis/settings | PUT | max_sector_ratio=1.5 | 422 |
| 2 | /market-analysis/settings | PUT | 정상 값 | 200, GET 에 반영 |
| 3 | /market-analysis/role-agents/buy_judge/reset-prompt | POST | MANAGE | 200, 에이전트 지침 = ROLE_PROMPTS |
| 4 | 같은 경로 | POST | VIEW 만 | 403 |
| 5 | /market-analysis/role-agents/unknown/reset-prompt | POST | — | 422 |
| 6 | /market-analysis/dashboard | GET | 포지션 3건(같은 섹터 2) | sector_distribution 2행 |

### 8.3 L2: UI Action Test Scenarios

| # | Page | Action | Expected |
|---|------|--------|----------|
| 1 | 설정 | 섹터 한도 바꾸고 저장 | PUT 본문에 필드, 성공 문구 |
| 2 | 역할 에이전트 | 기본 지침으로 바꾸기 → 취소 | 호출 없음 |
| 3 | 역할 에이전트 | 기본 지침으로 바꾸기 → 확인 | POST 호출, 성공 문구 |
| 4 | 대시보드 | 진입 | 섹터 분포 카드 |

### 8.4 L3: E2E (m7 실회차)

| # | Scenario | 확인 |
|---|----------|------|
| 1 | 회차 실행 | 분석 종목 섹터 확정률(SC-1), 근거 상태 기록 |
| 2 | 같은 종목 2회 분석 | 점수 편차 ≤1 (SC-4, 3종목) |
| 3 | skip 판단 | 사유 코드 100%(SC-5) |
| 4 | 섹터 한도 | [E2E] 포지션 3건 같은 섹터 상태에서 4번째 → SECTOR_LIMIT (SC-2) |
| 5 | 비용 | 종목당 토큰 +20% 이내 |

### 8.5 Seed Data

- 로컬 `[E2E]` 포지션(같은 섹터 3건) — 실측 후 정리.
- KIS 공개 마스터 파일 일부(코스피·코스닥 각 10줄, 지수 마스터 40줄)를 테스트 픽스처로 커밋(공개 배포 파일).

---

## 8.6 module-7 실측 결과 (2026-11-29~30, 인프로세스 · 로컬 KIS/DART/Perplexity · 체제 strong_bear)

일요일이라 수동 회차는 휴장으로 건너뛰므로, 회차와 같은 부품(SectorResolver · pipeline ·
BuyJudgement · MarketRegimeService)을 직접 불렀다. 기준일 2026-11-27(확정 봉).

| SC | 결과 | 근거 |
|----|------|------|
| SC-1 섹터 확정률 | ✅ 100% (82/82) — KIS 76 · DART 보충 6 (코스닥 IT 서비스 1033·통신 1032) | 순위 3종 × 30, 보통주 |
| SC-2 섹터 한도 | ✅ [E2E] 전기·전자 3건 상태에서 삼성전자 판단 gate 에 `SECTOR_LIMIT(전기·전자 3>=3)` (2회 모두) | report 28·31 |
| SC-3 판단 사실 인용 | ✅ 표본(report 28) 서버 값 7개 그대로 인용, 기술적·뉴스 섹션 7/7 | 정확 일치 검사 |
| SC-4 점수 편차 | ✅ 같은 입력 2회 편차 0 (3·3, 6·6, 6·6) | report 28~33 |
| SC-5 미진입 코드 | ✅ 6/6 코드 있음, 목록 밖 0, 모델·서버 신호 수 불일치 0 | gate JSON |
| 비용 | ✅ 결함 ① 수정 후 종목당 $0.34~0.37 (수정 전 $0.60~0.86, 이번 기능 이전 리포트 평균 $0.81) | ma_report · ai_run |

**실측에서 찾아 고친 결함 2건** (v0.5)
1. 일봉 근거를 per_item 6000자에서 **앞(오래된 쪽)부터** 잘라 최근 봉이 빠졌다 → 기술적 분석 에이전트가
   일봉을 다시 받아 섹션 토큰 80k~160k (기존 결함, 250봉으로 악화). 근거에는 최근 60봉만 간단한 표로
   (`DAILY_RENDER_BARS`), 긴 구간 통계는 [판단 사실]. 지침에 "근거가 있으면 일봉·지표 도구를 다시 부르지
   않는다" 1줄. → 섹션 토큰 ~10.5k.
2. 매수 판단이 재무·기업 섹션을 받지 않아 재무 확인 F1~F4 가 대부분 no_data → `PipelineResult.fundamentals`
   (재무·기업 섹션 각 3000자)를 매수 판단 참고 자료 `[재무·기업 섹션 — 재무 확인 재료]` 로. → 3종목 F1~F4
   전부 근거 문장과 함께 판정(부채비율 208.58%·281.0% → F2 fail).

**남김**: 로컬 에이전트 11개 지침 = 새 기본값(이전 지침 백업 파일 scratchpad `m7_prompt_backup.json`),
리포트 28~36·판단 9건, [E2E] 포지션은 삭제함.

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| SectorInfo, KSIC_TO_SECTOR, SectorConcentrationPolicy | Domain | `idt/src/domain/market_analysis/sector.py` (신규) |
| JudgementFacts, MomentumSignal, JudgementParams, RejectionCode, momentum_signals, trend_gate, overheated | Domain | `idt/src/domain/market_analysis/judgement_facts.py` (신규) |
| 설정 필드, EntryGatePolicy v2, ExitPolicy v2, StopRatchet, ExitReason 추가 | Domain | `setting.py`, `account.py`, `setting_validation.py` |
| sectors.resolve | Application | `idt/src/application/market_analysis/sectors.py` (신규) |
| facts.compute | Application | `idt/src/application/market_analysis/facts.py` (신규) |
| criteria_block.render / render_facts | Application | `idt/src/application/market_analysis/criteria_block.py` (신규) |
| prefetch·근거 연결 | Application | `evidence.py`, `pipeline.py`, `round_runner.py` |
| 재검증·진입 | Application | `judgement.py`, `verdict_parser.py` |
| 청산 흐름 | Application | `positions.py` |
| 지침 | Application | `default_prompts.py` |
| ResetRolePromptUseCase, AgentPromptWriter 포트 | Application | `commands.py`, `ports.py` |
| PlatformAgentPromptWriter | Infrastructure | `adapters/agent_creator.py`(같은 파일에 클래스 추가) |
| 모델·레포 컬럼 | Infrastructure | `models.py`, `account_repository.py`, `query_repository.py`, setting 레포 |
| 라우트 | Interfaces | `market_analysis_router.py` |

---

## 10. Coding Convention Reference

- 함수 40줄·if 중첩 2단계 이하(facts.compute 는 항목별 작은 함수로 쪼갠다).
- `Decimal` 계산, 반올림은 표시 단계에서만(`_q2`).
- 주석: `# Design Ref: ma-judgement-criteria §x` / `# Plan SC: SC-n`.
- 프론트: prettier 금지, 사유 라벨 상수는 `src/types/*.ts`(as const), MSW 덮어쓸 핸들러 먼저.
- agent_mcp: `ruff format --check` 만.

---

## 11. Implementation Guide

### 11.1 File Structure

```
agent_mcp/mcp-kis-server/src/mcp_kis_server/
  domain/models.py                     (ListedSymbol 필드)
  infrastructure/kis_master.py         (업종 파싱)
  infrastructure/kis_index_master.py   (신규)
  application/sectors.py               (신규, get_sector_info 서비스)
  application/indexes.py               (code 입력)
  tools/…, server.py, registration.json, config.py(260)
idt/
  db/migration/V106__ma_judgement_criteria.sql
  src/domain/market_analysis/{sector.py, judgement_facts.py}          (신규)
  src/domain/market_analysis/{setting.py, account.py, setting_validation.py, report.py}
  src/application/market_analysis/{sectors.py, facts.py, criteria_block.py}  (신규)
  src/application/market_analysis/{evidence.py, pipeline.py, round_runner.py, judgement.py, verdict_parser.py, positions.py, default_prompts.py, commands.py, queries.py, ports.py}
  src/infrastructure/market_analysis/{models.py, account_repository.py, query_repository.py, repositories.py, adapters/agent_creator.py}
  src/api/routes/market_analysis_router.py, src/api/market_analysis_di.py
idt_front/src/
  types/marketAnalysis*.ts, services/…, hooks/…, mocks/…
  pages/MarketAnalysisPage/{SettingsTab, RoleAgentTable, DashboardTab, PositionsTab, PositionDetail, ReportDetail}.tsx
```

### 11.2 Implementation Order

1. m1 KIS 업종·지수 코드·봉 상한 → 컨테이너 재빌드 → 실호출(O2) 확인
2. m2 domain + V106 + 모델·레포 컬럼
3. m3 sectors·facts·prefetch·header_facts
4. m4 criteria_block·verdict v2·reconcile·지침 11개·정렬 테스트
5. m5 청산 v2(peak·마일스톤·트레일링·추세·래칫)
6. m6 API(settings·reset-prompt·dashboard) + 프론트
7. m7 실회차 실측·기준값 보정

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | 내용 | 의존 |
|--------|-----------|------|------|
| KIS 업종 | module-1 | agent_mcp 마스터 업종·지수 마스터·get_sector_info·지수 code·260봉 | — |
| 도메인·DB | module-2 | sector.py·judgement_facts.py·설정·게이트·청산 정책·V106·모델 | — (m1 과 병렬 가능) |
| 판단 사실 | module-3 | sectors.resolve(KIS+DART)·facts.compute·prefetch·header_facts | m1, m2 |
| 기준·지침 | module-4 | criteria_block·verdict v2·reconcile·지침 11개·정렬 테스트 | m3 |
| 청산 | module-5 | positions 청산 v2·래칫·보유 일봉 | m2 |
| API·화면 | module-6 | settings·reset-prompt·dashboard·프론트 6화면 | m2, m4, m5 |
| 실측 | module-7 | 실회차 SC-1·2·4·5·비용, 기준값 보정 | 전부 |

#### Recommended Session Plan

| Session | Scope | 비고 |
|---------|-------|------|
| 1 | module-1 | agent_mcp PR 따로(별도 저장소). 로컬 KIS 재빌드 |
| 2 | module-2 | 로컬 DB V106 적용(재적용 금지 기록) |
| 3 | module-3 | |
| 4 | module-4 | 가장 큼 — 지침 문장 검토 포함 |
| 5 | module-5 | |
| 6 | module-6 | 프론트 node_modules junction |
| 7 | module-7 + 중간 점검 | `/pdca analyze` 전 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-29 | 초안 — 설계안 C, O1~O3 실측 반영, 결정(DART 보충·prism식 청산·260봉) | 배상규 |
| 0.6 | 2026-11-30 | Check Act-1 반영 — 404 코드 `MA_ROLE_AGENT_NOT_FOUND`, reset 수정자는 로그로만, late_round 는 실행 시각 기준, `SectorInfo.reason`·`evidence_status.sector`(I-1) | 배상규 |
| 0.5 | 2026-11-30 | m7 실측(§8.6) — SC-1~5·비용 통과, 결함 2건 수정(일봉 근거 최근 60봉 표, 재무·기업 섹션을 매수 판단으로) | 배상규 |
| 0.4 | 2026-11-29 | m4 구현 반영 — 매도 JSON 에서 new_target_price 제거(목표가 불변, §5.4), 섹션·전략·요약 참고 자료에도 판단 사실 블록(기준표 제외), skip 사유 문자열은 미진입 코드를 앞에, 코드 없는 skip 은 gate.rejection_code_missing 으로 표시(SC-5 측정), 지침 11개 확정(매수·매도·기술적은 사용자 검토) | 배상규 |
| 0.3 | 2026-11-29 | m2·m3 구현 반영 — `peak_price` DECIMAL(14,2)(모듈 가격 컬럼 관례), `SectorInfo.board` 추가(시장 지수 비교용), DART 보충 종목의 업종 지수 코드를 위해 `SECTOR_INDEX_CODES`(업종명→시장별 지수 코드, idxcode 실측) 추가, `PipelineResult.facts` 로 판단 사실을 m4 재검증에 넘김, 실제 KIS 응답으로 compute_facts 확인(005930) | 배상규 |
| 0.2 | 2026-11-29 | m1 구현 반영 — get_index_history 는 `index` 인자 재사용(새 `code` 인자 없음), 지수 마스터 특수 행 건너뛰기 | 배상규 |
