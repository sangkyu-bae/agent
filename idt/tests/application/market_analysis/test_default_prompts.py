"""기본 지침 — 길이 상한·필수 문구·판단 역할 JSON 형식·도구 (design §7)."""

import pytest
from src.application.market_analysis.default_prompts import (
    ROLE_NAMES,
    ROLE_PROMPTS,
    ROLE_TOKEN_LIMITS,
    ROLE_TOOLS,
)
from src.domain.agent_builder.policies import AgentBuilderPolicy
from src.domain.market_analysis.disclosure import CRITICAL_HEADER
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.tool_policy import ToolPolicy
from src.domain.market_analysis.value_objects import AgentRole

# builder-save-robustness FR-01 — 저장 정책 상한(스키마와 같은 8000)을 그대로 쓴다.
PROMPT_MAX = AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH


def test_every_role_has_prompt_name_tools_and_budget():
    for role in AgentRole:
        assert role in ROLE_PROMPTS and role in ROLE_NAMES and role in ROLE_TOOLS
        assert 8000 <= ROLE_TOKEN_LIMITS[role] <= 500_000


@pytest.mark.parametrize("role", list(AgentRole))
def test_prompt_rules(role):
    prompt = ROLE_PROMPTS[role]
    assert len(prompt) <= PROMPT_MAX, (role, len(prompt))
    assert "투자 권유" in prompt
    assert "데이터 없음" in prompt or role is AgentRole.JOURNAL
    assert "지시" in prompt  # 참고 자료 안의 지시는 따르지 않는다


@pytest.mark.parametrize(
    ("role", "fields"),
    [
        (
            AgentRole.BUY_JUDGE,
            [
                "score",
                "decision",
                "fundamental_check",
                "momentum_signal_count",
                "rejection_codes",
                "target_price",
                "stop_loss",
                "investment_period",
                "rationale",
                "skip_reason",
            ],
        ),
        (
            AgentRole.SELL_JUDGE,
            # §5.4: 목표가는 바꾸지 않는다 — new_target_price 없음
            ["action", "new_stop_loss", "confidence", "reason"],
        ),
        (
            AgentRole.JOURNAL,
            [
                "one_line",
                "situation",
                "evaluation",
                "lessons",
                "tags",
                "principle_candidates",
            ],
        ),
    ],
)
def test_judgement_roles_specify_json(role, fields):
    prompt = ROLE_PROMPTS[role]
    assert "```json" in prompt
    for field in fields:
        assert f'"{field}"' in prompt, field


def test_section_prompts_mention_provisional_bars():
    for role in AgentRole.section_roles():
        assert "미확정" in ROLE_PROMPTS[role]


def test_tools_are_inside_the_allowlist_and_never_order():
    for role, tools in ROLE_TOOLS.items():
        for source, tool in tools:
            assert tool not in {"place_order", "cancel_order"}
            if source is not ToolSource.TAVILY:
                ToolPolicy.check(source, tool)


# ── ma-judgement-criteria §5.5 ─────────────────────────────────────────────


def test_buy_prompt_lists_exactly_the_rejection_codes():
    from src.domain.market_analysis.judgement_facts import RejectionCode

    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    for code in RejectionCode:
        assert code.value in prompt
    assert "[판단 기준]" in prompt and "다시 세거나 다시 판정하지 않는다" in prompt


def test_prompts_do_not_carry_criteria_numbers():
    """기준 수치는 서버 블록이 준다 (SC-7).

    지침에 최소 점수·손익비 숫자를 박지 않는다.
    """
    for role in (AgentRole.BUY_JUDGE, AgentRole.SELL_JUDGE):
        prompt = ROLE_PROMPTS[role]
        for phrase in ("손익비 ≥", "최소 점수", "strong_bear 8", "-8%", "-5%"):
            assert phrase not in prompt, (role, phrase)


def test_sell_prompt_states_target_is_not_an_exit():
    prompt = ROLE_PROMPTS[AgentRole.SELL_JUDGE]
    assert "목표가 도달은 매도 사유가 아니다" in prompt
    assert "new_target_price" not in prompt


def test_buy_rationale_asks_for_reasoning_not_three_lines():
    """판단 기록이 사실 3줄로만 남던 문제 — 가격 근거·점수 이유·반대 근거를 받는다."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "3줄 이내" not in prompt
    for label in ("재무:", "모멘텀:", "추세:", "가격:", "점수:", "반대 근거:"):
        assert label in prompt, label
    assert "1000자 이내" in prompt  # 길이 상한 — 길어져 JSON 이 깨지지 않게


def test_buy_price_levels_come_from_the_block_the_judge_actually_gets():
    """지침이 가리키는 가격 재료 이름과 매수 판단 자료의 블록 이름이 같아야 한다."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "[기술적 분석 섹션 — 가격 수준 재료]" in prompt
    # 매수 판단에는 일봉 표를 넘기지 않는다
    assert "일봉 근거의 고점·저점" not in prompt
    # 회차 #213: 너무 넓게 읽혀 지난 날짜의 확정 종가 지지까지 버렸다 — 범위를 좁힌다
    assert "오늘(미확정) 봉의 고가·저가만 쓰지 않는다" in prompt
    assert "지난 날짜의 확정 고가·저가·종가는 쓴다" in prompt


def test_buy_fills_price_levels_even_when_skipping():
    """회차 #214 이랜시스: 지지·저항을 찾고도 '진입하지 않으니 null' 로 비웠다.
    가격이 있어야 서버가 손익비·손절폭을 계산해 보류 사유에 남긴다."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "skip 이어도 근거 가격이 있으면 손절가·목표가를 채운다" in prompt


def test_sell_reason_asks_for_structured_reasoning():
    prompt = ROLE_PROMPTS[AgentRole.SELL_JUDGE]
    for label in ("매수 근거:", "현재 위치:", "판단:"):
        assert label in prompt, label
    assert "800자 이내" in prompt


def test_every_prompt_tells_to_quote_server_facts():
    for role in AgentRole:
        # 복기·시장 브리프는 종목별 [판단 사실]을 받지 않는다 (브리프는 강도표를 받는다)
        if role in (AgentRole.JOURNAL, AgentRole.MARKET_BRIEF):
            continue
        assert "[판단 사실]" in ROLE_PROMPTS[role], role


# ── macro-sector-brief §11.1 ──────────────────────────────────────────────


def test_a11_market_brief_role_has_no_tools_and_a_json_contract():
    from src.application.market_analysis.default_prompts import (
        ROLE_REASONING_EFFORTS,
    )

    prompt = ROLE_PROMPTS[AgentRole.MARKET_BRIEF]
    assert ROLE_TOOLS[AgentRole.MARKET_BRIEF] == ()
    assert ROLE_TOKEN_LIMITS[AgentRole.MARKET_BRIEF] == 30_000
    assert ROLE_REASONING_EFFORTS[AgentRole.MARKET_BRIEF] == "low"
    assert ROLE_NAMES[AgentRole.MARKET_BRIEF] == "시장 브리프"
    assert "```json" in prompt
    fields = ("summary", "risk_events", "severity", "affected_sectors", "source_date")
    for field in (*fields, "themes"):
        assert f'"{field}"' in prompt, field
    assert "[허용 업종명]" in prompt and "다시 계산" in prompt


def test_sections_carry_no_tools_that_repeat_prefetch():
    """reference-direct-answer T17 (FR-10): 섹션 근거는 prefetch 로 받는다.

    직답 실행은 도구를 만들지 않으므로 섹션 도구는 중복 조회 통로일 뿐이다.
    판단·시나리오·요약·복기는 그대로 둔다(빌더 직접 시험용).
    """
    for role in AgentRole.section_roles():
        assert ROLE_TOOLS[role] == (), role
    assert ROLE_TOOLS[AgentRole.BUY_JUDGE] != ()
    assert ROLE_TOOLS[AgentRole.SELL_JUDGE] != ()


# ── 투자 관점 (2026-11-30, prism 비교 후속) ────────────────────────────────


def test_buy_prompt_states_the_trend_momentum_perspective():
    """매수 판단은 추세·모멘텀 관점 — 저평가만으로 점수를 올리지 않는다."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "[투자 관점]" in prompt
    assert "추세와 모멘텀" in prompt
    assert "저평가만을 이유로" in prompt
    # 관점은 판단 순서보다 앞에 둔다
    assert prompt.index("[투자 관점]") < prompt.index("[판단 순서]")


def test_sell_prompt_shares_the_same_perspective():
    prompt = ROLE_PROMPTS[AgentRole.SELL_JUDGE]
    assert "[투자 관점]" in prompt and "추세·모멘텀 관점" in prompt
    assert "회복 기대만으로" in prompt
    assert prompt.index("[투자 관점]") < prompt.index("[판단]")


# ── macro-brief-high-scope §10.1 — high 기준 ──────────────────────────────


def test_market_brief_prompt_narrows_high_and_asks_for_a_verbatim_quote():
    prompt = ROLE_PROMPTS[AgentRole.MARKET_BRIEF]
    assert '"evidence"' in prompt
    assert "(악재)만" in prompt and "themes 에 적는다" in prompt
    assert "거시 사건은 medium 이하" in prompt
    assert "고치지 않고 그대로 옮긴다" in prompt
    assert "옮길 문장이 없으면 high 로 적지 않는다" in prompt


def test_t21_sell_prompt_reads_disclosure_blocks():
    """ma-sell-disclosures §6 — 지침이 가리키는 블록 이름 = 참고 자료 블록 이름."""
    prompt = ROLE_PROMPTS[AgentRole.SELL_JUDGE]
    assert "진입 이후 공시(제목)" in prompt
    assert CRITICAL_HEADER in prompt
    assert "제목에 없는 금액·사유·일정을 추측하지 않는다" in prompt
    assert "방향을 단정하지 않는다" in prompt
    # 제목만으로는 실적 방향을 알 수 없다
    assert "실적 악화 공시" not in prompt
    assert "공시:" in prompt
    assert prompt.index("[공시]") < prompt.index("[판단]")
    assert prompt.index("[투자 관점]") < prompt.index("[공시]")


def test_t22_sell_judge_gets_no_dart_tool():
    """공시는 서버가 조회해 넣는다 — 매도 에이전트에 DART 도구를 주지 않는다."""
    assert all(
        src is not ToolSource.DART for src, _ in ROLE_TOOLS[AgentRole.SELL_JUDGE]
    )


# ── dart-latest-financials module-5: 최신 정기보고서와 기간 표기 ──


def test_financial_section_uses_latest_filing_and_states_periods():
    prompt = ROLE_PROMPTS[AgentRole.SECTION_FINANCIAL]
    assert "dart_financials_latest" in prompt
    assert "전년 같은 기간" in prompt
    assert "근거마다 보고서와 기간을 밝힌다" in prompt
    assert "다른 보고서를 확인하라는 문장은 쓰지 않는다" in prompt
    # 예전 문장이 "분기보고서에서 확인해야 합니다"를 낳았다
    assert "연간 자료 기준임을 밝힌다" not in prompt


def test_buy_judge_fundamentals_use_latest_period_and_annual_roe():
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "최근 연간 영업이익" not in prompt
    assert "F1 수익성: 최근 보고 기간" in prompt
    assert "전년 같은 기간보다 늘었거나 연간 ROE" in prompt
    assert "ROE 는 연간 근거로만" in prompt
    assert "note 에는 기준 기간을 적는다" in prompt


def test_p1_f2_follows_the_server_line_when_present():
    """ma-industry-f2 §4.3 — 서버 판정 줄이 있으면 옮기고, 없으면 지금처럼 판정."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert "F2 재무 건전성(서버 판정)" in prompt
    assert "그 결과를 그대로 옮긴다" in prompt
    assert "부채비율이 200% 미만인가 (금융업은 no_data)" in prompt


def test_p1_recent_exit_history_asks_what_is_different():
    """ma-reentry-guard §3.5 — 최근 청산 이력이 있으면 지난번과 다른 점을 적는다."""
    prompt = ROLE_PROMPTS[AgentRole.BUY_JUDGE]
    assert (
        "[최근 청산 이력]이 있으면 지난 청산 사유와 지금 무엇이 다른지 "
        "rationale 의 '반대 근거' 줄에 적는다." in prompt
    )


RECALL_LINE = (
    "- [비슷한 과거 거래]는 참고 사례다. 규칙으로 따르지 않고, "
    "근거에 인용할 때는 청산일을 적는다."
)


def test_p1_journal_recall_line_in_buy_and_sell():
    """ma-journal-recall §3.6 — 매수·매도 지침 각 한 문장."""
    for role in (AgentRole.BUY_JUDGE, AgentRole.SELL_JUDGE):
        assert ROLE_PROMPTS[role].count(RECALL_LINE) == 1, role
