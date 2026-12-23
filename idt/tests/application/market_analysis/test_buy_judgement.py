"""매수 판단 — 에이전트 점수 + 결정론 게이트 → 진입
또는 관심종목 (design §2.2 ⑥, §6, U9)."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.judgement import BuyJudgement
from src.application.market_analysis.pipeline import PipelineResult
from src.domain.market_analysis.account import ActivePrinciple
from src.domain.market_analysis.report import AnalysisTarget, HeaderFacts, ReportStatus
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

from .fakes import (
    FakeDecisions,
    FakeExtractor,
    FakePositions,
    FakePrinciples,
    FakeRoles,
    FakeRunner,
    FakeTools,
)

NOW = datetime(2026, 11, 26, 1, 10)
SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(), kis_server_id="kis-1", run_as_user_id="7"
)
ENTER = (
    '```json\n{"score": 8, "decision": "enter", "target_price": 12000, '
    '"stop_loss": 9500, "investment_period": "단기", "sector": "반도체", '
    '"rationale": "수급 개선", "skip_reason": null}\n```'
)


def _target(symbol="000660", regime="bull", provisional=False):
    return AnalysisTarget(
        symbol=symbol,
        name=f"종목{symbol}",
        trade_date=date(2026, 11, 26),
        signals=({"rule": "gap"},),
        provisional=provisional,
        market_context="[시장 체제] 상승(bull)",
        round_id=1,
        regime=regime,
    )


def _result(strategy="시나리오", summary="요약"):
    header = HeaderFacts(
        symbol="000660",
        name="종목000660",
        trade_date=date(2026, 11, 26),
        price="10000",
        change="0",
        change_rate="0",
        volume=1,
        as_of="t",
        signals=(),
        provisional=False,
    )
    return PipelineResult(
        report_id=11,
        status=ReportStatus.DONE,
        header=header,
        strategy=strategy,
        summary=summary,
        tokens=0,
        cost_usd=Decimal("0"),
    )


def _judge(
    answer=ENTER,
    price="10000",
    positions=None,
    principles=None,
    roles=None,
    extractor=None,
    fail=False,
):
    tools = FakeTools()
    tools.payloads["get_quote"] = {"symbol": "000660", "price": price}
    runner = FakeRunner(
        answers={"buy_judge": answer}, fail_agents={"buy_judge"} if fail else None
    )
    positions = positions or FakePositions()
    decisions = FakeDecisions()
    judge = BuyJudgement(
        tools=tools,
        runner=runner,
        roles=roles or FakeRoles(),
        positions=positions,
        decisions=decisions,
        extractor=extractor,
        principles=principles,
        logger=MagicMock(),
        now_utc=lambda: NOW,
    )
    return judge, runner, positions, decisions, tools


async def test_enter_opens_position_at_quote_price_sc1():
    judge, runner, positions, decisions, tools = _judge(price="10000")
    cost = await judge(_target(), _result(), SETTING, "r")
    assert cost == (100, Decimal("0.01"))
    (d,) = decisions.rows
    assert d.decision == "enter" and d.score == 8 and d.report_id == 11
    assert d.price_at_decision == Decimal("10000") and d.gate["passed"] is True
    assert d.regime == "bull" and d.run_id == "run-buy_judge"
    (pos,) = positions.rows.values()
    assert pos["entry_price"] == Decimal("10000") and pos["stop_loss"] == Decimal(
        "9500"
    )
    assert pos["buy_decision_id"] == 1 and decisions.links == {1: pos["id"]}
    ctx = runner.runs[0]["reference_context"]
    for part in (
        "[리포트 요약]",
        "[투자 시나리오]",
        "[머리 사실",
        "[계좌 상태]",
        "[판단 기준",  # ma-judgement-criteria §5.1 — 이전 '[진입 규칙' 블록을 대체
        "[활성 매매 원칙]\n없음",
        "[시장 체제]",
    ):
        assert part in ctx
    assert ("kis", "get_quote") in {(c[0].value, c[1]) for c in tools.calls}


async def test_gate_failure_becomes_watchlist_with_reasons():
    # 현재가가 올라 RR 이 1.6 이 되면 게이트에서 막힌다
    judge, _, positions, decisions, _ = _judge(price="10750")
    await judge(_target(), _result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "skip" and d.skip_reason.startswith("GATE: ")
    assert "RR_BELOW_MIN" in d.skip_reason and d.gate["passed"] is False
    assert positions.rows == {}


async def test_llm_skip_keeps_its_reason_and_gate_reason():
    skip = ENTER.replace('"enter"', '"skip"').replace("null}", '"거래량 부족"}')
    judge, _, positions, decisions, _ = _judge(answer=skip)
    await judge(_target(), _result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.skip_reason.startswith("거래량 부족 · GATE: DECISION_SKIP")
    assert positions.rows == {}


async def test_u9_parse_failure_skips_after_extractor():
    ex = FakeExtractor(None)
    judge, _, positions, decisions, _ = _judge(answer="점수 8점", extractor=ex)
    await judge(_target(), _result(), SETTING, "r")
    (d,) = decisions.rows
    assert (d.decision, d.skip_reason, d.rationale) == (
        "skip",
        "PARSE_FAILED",
        "점수 8점",
    )
    assert ex.calls == 1 and positions.rows == {}


async def test_incomplete_report_skips_without_agent():
    judge, runner, _, decisions, _ = _judge()
    assert await judge(_target(), _result(strategy=None), SETTING, "r") == (
        0,
        Decimal("0"),
    )
    assert runner.runs == [] and decisions.rows[0].skip_reason == "REPORT_INCOMPLETE"


async def test_role_unmapped_and_agent_failure():
    roles = FakeRoles({r: r.value for r in AgentRole if r is not AgentRole.BUY_JUDGE})
    judge, runner, _, decisions, _ = _judge(roles=roles)
    await judge(_target(), _result(), SETTING, "r")
    assert runner.runs == [] and decisions.rows[0].skip_reason == "ROLE_UNMAPPED"

    judge, _, _, decisions, _ = _judge(fail=True)
    await judge(_target(), _result(), SETTING, "r")
    assert decisions.rows[0].skip_reason.startswith("JUDGE_FAILED")


async def test_quote_unavailable_does_not_enter():
    judge, _, positions, decisions, tools = _judge()
    tools.fail.add("get_quote")
    await judge(_target(), _result(), SETTING, "r")
    assert decisions.rows[0].skip_reason == "QUOTE_UNAVAILABLE" and positions.rows == {}


async def test_regime_minimum_and_principles_recorded():
    principles = FakePrinciples(
        [ActivePrinciple(3, "갭 상승 다음 날은 진입하지 않는다")]
    )
    judge, runner, _, decisions, _ = _judge(principles=principles)
    await judge(_target(regime="strong_bear"), _result(), SETTING, "r")  # 최소 8점
    (d,) = decisions.rows
    assert d.decision == "enter" and d.principles_used == (3,)
    assert principles.calls == ["buy"]
    assert "갭 상승 다음 날" in runner.runs[0]["reference_context"]


async def test_last_slot_is_not_taken_twice_concurrently():
    positions = FakePositions()
    for i in range(9):
        positions.seed(symbol=f"9{i:05d}")
    judge, _, positions, decisions, _ = _judge(positions=positions)
    await asyncio.gather(
        judge(_target("000001"), _result(), SETTING, "r"),
        judge(_target("000002"), _result(), SETTING, "r"),
    )
    opened = [r for r in positions.rows.values() if r["symbol"] in {"000001", "000002"}]
    assert len(opened) == 1
    assert sorted(d.decision for d in decisions.rows) == ["enter", "skip"]
    assert any("NO_SLOT" in (d.skip_reason or "") for d in decisions.rows)


async def test_m3_position_open_failure_reverts_enter_decision():
    """중간 점검 M3: 진입 판단만 남고 포지션이 없는 상태를 만들지 않는다."""
    judge, _, positions, decisions, _ = _judge()

    async def boom(**kw):
        raise RuntimeError("db down")

    positions.open_position = boom
    import pytest

    with pytest.raises(RuntimeError):
        await judge(_target(), _result(), SETTING, "r")
    assert decisions.reverted == {1: "ENTRY_FAILED: db down"}


# ── ma-judgement-criteria §5.1·§5.3 — 기준 블록 · 코드 재검증 · 시스템 섹터 ──

from src.domain.market_analysis.judgement_facts import (  # noqa: E402
    EvidenceStatus,
    JudgementFacts,
)
from src.domain.market_analysis.sector import SectorInfo  # noqa: E402

D = Decimal
ELEC = SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")


def _facts(**kw):
    base = dict(
        close=D("10000"),
        ma={5: D("9900"), 20: D("9700"), 60: D("9300"), 120: D("9000")},
        ma20_slope_pct=D("0.8"),
        ma60_slope_pct=D("0.3"),
        gap_ma20_pct=D("3.09"),
        volume_ratio=D("1.1"),
        rsi14=D("58"),
        foreign_streak=3,
        institution_streak=3,
        smart_streak=3,
        smart_net_5d=100,
        high_n=D("12000"),
        high_n_bars=250,
        near_high_pct=D("83.33"),
        breakout=False,
        sector_change_20d=D("5"),
        board_change_20d=D("1"),
        sector_above_ma20=True,
        provisional=False,
        status={"daily": EvidenceStatus.OK},
    )
    base.update(kw)
    return JudgementFacts(**base)  # 신호: SMART_MONEY · SECTOR_UP


DOWN = dict(close=D("9000"), ma20_slope_pct=D("-1.2"), gap_ma20_pct=D("-7.2"))


def _v2_result(facts=None):
    return dataclasses.replace(_result(), facts=facts or _facts())


def _v2_target(regime="bull", sector=ELEC):
    return dataclasses.replace(_target(regime=regime), sector=sector)


ENTER_V2 = (
    '```json\n{"score": 8, "decision": "enter", "target_price": 12000, '
    '"stop_loss": 9500, "investment_period": "단기", "momentum_signal_count": 3, '
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}}, '
    '"rejection_codes": [], "rationale": "수급 개선", "skip_reason": null}\n```'
)


async def test_criteria_block_leads_the_context():
    judge, runner, *_ = _judge(answer=ENTER_V2)
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    ctx = runner.runs[0]["reference_context"]
    assert ctx.startswith("[판단 기준")
    assert "모멘텀 신호(서버 판정 2개): SMART_MONEY, SECTOR_UP" in ctx
    assert "[진입 규칙" not in ctx  # 이전 블록은 기준 블록으로 대체


async def test_enter_stores_the_system_sector_and_the_evidence_in_gate():
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "enter"
    assert (d.sector, d.sector_code) == ("전기·전자", "0013")
    assert d.gate["momentum"] == {
        "code": 2,
        "model": 3,
        "mismatch": True,
        "signals": ["SMART_MONEY", "SECTOR_UP"],
    }
    assert d.gate["score"] == {"model": 8, "applied": 8, "capped": False}
    assert d.gate["trend_gate"] is False
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"
    assert d.gate["sector"] == {
        "name": "전기·전자",
        "held_same": 0,
        "overlap": {},
        "reasons": [],
    }
    (pos,) = positions.rows.values()
    assert (pos["sector"], pos["sector_code"], pos["sector_source"]) == (
        "전기·전자",
        "0013",
        "kis",
    )


async def test_server_signal_count_decides_the_momentum_minimum():
    # 하락 체제 최소 2개 — 모델은 3이라 했지만 서버 판정은 1개
    facts = _facts(sector_change_20d=D("-1"))
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(regime="bear"), _v2_result(facts), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "skip" and positions.rows == {}
    assert "MOMENTUM_BELOW_MIN(1<2, bear)" in d.skip_reason
    assert d.gate["momentum"]["code"] == 1 and d.gate["momentum"]["mismatch"]


async def test_trend_gate_caps_the_score_at_four():
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(), _v2_result(_facts(**DOWN)), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "skip" and positions.rows == {}
    assert d.score == 4
    assert d.gate["score"] == {"model": 8, "applied": 4, "capped": True}
    assert (
        "TREND_GATE" in d.skip_reason and "SCORE_BELOW_MIN(4<6, bull)" in d.skip_reason
    )


async def test_sector_limit_blocks_the_fourth_stock():
    positions = FakePositions()
    for symbol in ("000010", "000020", "000030"):
        positions.seed(symbol=symbol, sector="전기·전자")
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2, positions=positions)
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "skip"
    assert "SECTOR_LIMIT(전기·전자 3>=3)" in d.skip_reason
    assert d.gate["sector"]["held_same"] == 3


async def test_a_broad_sector_counts_child_holdings_in_gate_and_context():
    """sector-broad-overlap design §8.3 A-4·A-5 — 게이트·기록·참고 자료가 같은 수."""
    positions = FakePositions()
    for symbol, sector in (
        ("000010", "전기·전자"),
        ("000020", "화학"),
        ("000030", "제약"),
    ):
        positions.seed(symbol=symbol, sector=sector)
    judge, runner, positions, decisions, _ = _judge(
        answer=ENTER_V2, positions=positions
    )
    mfg = SectorInfo("제조", "0027", "kis", "large", "kospi")
    await judge(_v2_target(sector=mfg), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "skip"
    assert "SECTOR_LIMIT(제조 3>=3)" in d.skip_reason
    assert d.gate["sector"] == {
        "name": "제조",
        "held_same": 3,
        "overlap": {"전기·전자": 1, "화학": 1, "제약": 1},
        "reasons": ["SECTOR_LIMIT(제조 3>=3)"],
    }
    ctx = runner.runs[0]["reference_context"]
    assert (
        "섹터 보유: 제조 3/3종목 (상·하위 업종 포함: 전기·전자 1, 화학 1, 제약 1)"
        in ctx
    )


async def test_unknown_sector_is_recorded_but_not_blocked():
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(
        _v2_target(sector=SectorInfo.unknown("kosdaq")), _v2_result(), SETTING, "r"
    )
    (d,) = decisions.rows
    assert d.decision == "enter" and d.sector is None
    assert d.gate["sector"]["reasons"] == ["SECTOR_UNKNOWN"]


async def test_skip_reason_leads_with_rejection_codes():
    answer = (
        '```json\n{"score": 3, "decision": "skip", "rejection_codes": '
        '["MOMENTUM_LOW", "관망"], "rationale": "r", "skip_reason": "신호 부족"}\n```'
    )
    judge, _, _, decisions, _ = _judge(answer=answer)
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.skip_reason.startswith("MOMENTUM_LOW: 신호 부족")
    assert d.gate["rejection_codes"] == ["MOMENTUM_LOW"]
    assert d.gate["unknown_codes"] == ["관망"]


async def test_skip_without_any_code_is_flagged():
    answer = '```json\n{"score": 3, "decision": "skip", "skip_reason": "관망"}\n```'
    judge, _, _, decisions, _ = _judge(answer=answer)
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.gate["rejection_code_missing"] is True


async def test_without_server_facts_the_old_gate_applies():
    """facts 가 없는 결과(구 파이프라인·시세 실패)는 신호·게이트 판정을 하지 않는다."""
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(), _result(), SETTING, "r")
    (d,) = decisions.rows
    assert d.decision == "enter"
    assert d.gate["momentum"]["code"] is None and d.gate["trend_gate"] is None


async def test_judge_sees_financial_and_company_sections():
    """m7 실측: 재무 섹션을 못 봐 F1~F4 가 no_data 로 나왔다."""
    judge, runner, *_ = _judge(answer=ENTER_V2)
    result = dataclasses.replace(
        _v2_result(), fundamentals="## 재무\n영업이익 흑자 · 부채비율 81%"
    )
    await judge(_v2_target(), result, SETTING, "r")
    ctx = runner.runs[0]["reference_context"]
    assert "[재무·기업 섹션 — 재무 확인 재료]" in ctx
    assert "부채비율 81%" in ctx
    # 기준 블록이 여전히 맨 앞
    assert ctx.startswith("[판단 기준")


async def test_judge_sees_technical_section_for_price_levels():
    """2026-11-30 평일 회차: 지침은 '기술적 분석 섹션에서 지지·저항을 고른다'인데
    자료에 섹션이 없어 4/6 판단이 가격을 비웠다."""
    judge, runner, *_ = _judge(answer=ENTER_V2)
    technical = "## 기술적 분석\n지지 94,900원(11-27 저가) · 저항 97,000원"
    result = dataclasses.replace(_v2_result(), technical=technical)
    await judge(_v2_target(), result, SETTING, "r")
    ctx = runner.runs[0]["reference_context"]
    assert "[기술적 분석 섹션 — 가격 수준 재료]" in ctx
    assert "지지 94,900원(11-27 저가)" in ctx
    assert ctx.startswith("[판단 기준")


async def test_missing_technical_section_is_stated_as_no_data():
    judge, runner, *_ = _judge(answer=ENTER_V2)
    result = dataclasses.replace(_v2_result(), technical=None)
    await judge(_v2_target(), result, SETTING, "r")
    ctx = runner.runs[0]["reference_context"]
    assert "[기술적 분석 섹션 — 가격 수준 재료]\n데이터 없음" in ctx


async def test_quote_failure_still_records_the_reconciled_evidence():
    """Check M-3 — 시세가 없어도 F1~F4·신호 수·점수 상한 기록은 남긴다."""
    judge, _, positions, decisions, tools = _judge(answer=ENTER_V2)
    tools.fail.add("get_quote")
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    assert "QUOTE_UNAVAILABLE" in d.skip_reason and positions.rows == {}
    assert d.gate["momentum"]["code"] == 2
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"
    assert d.gate["sector"]["name"] == "전기·전자"


# ── macro-sector-brief §3.3·§3.5 — 시장 브리프 보정 (A8·A9, SC-3·SC-8) ─────────

from src.domain.market_analysis.macro_brief import (  # noqa: E402
    MarketBrief,
    SectorStrength,
    SectorStrengthPolicy,
)
from src.domain.market_analysis.sector import SectorInfo  # noqa: E402


def _strength(sector: str, rel: str) -> SectorStrength:
    return SectorStrength(
        board="kospi",
        sector=sector,
        code="0000",
        change_pct=Decimal(rel),
        rel_pct=Decimal(rel),
        rank=None,
        status=EvidenceStatus.OK,
    )


BRIEF = MarketBrief(
    id=7,
    round_id=1,
    trade_date=date(2026, 11, 26),
    provisional=False,
    bars=20,
    board_change={"kospi": Decimal("0")},
    strengths=tuple(
        SectorStrengthPolicy.rank(
            [
                _strength("금속", "4"),
                _strength("화학", "1"),
                _strength("건설", "-1"),
                _strength("유통", "-4"),
            ]
        )
    ),
    risk_events=(),
    themes=(),
    summary=None,
    llm_status=EvidenceStatus.OK,
    research_status=EvidenceStatus.OK,
    dropped={},
)


def _score_answer(score: int) -> str:
    return ENTER.replace('"score": 8', f'"score": {score}')


def _macro_target(sector: str | None, brief=BRIEF, regime="bear"):
    info = (
        SectorInfo(name=sector, code="0000", source="kis", level="mid", board="kospi")
        if sector
        else None
    )
    return dataclasses.replace(_target(regime=regime), sector=info, brief=brief)


def _mode(mode: str, **kw):
    return dataclasses.replace(
        SETTING, macro_mode=mode, macro_top_n=1, macro_bottom_n=1, **kw
    )


async def test_a8_shadow_records_but_does_not_change_the_decision():
    """SC-3: shadow 는 기록만 — 감점이어도 진입 결정은 그대로."""
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("유통"), _result(), _mode("shadow"), "r")
    d = decisions.rows[0]
    assert d.decision == "enter" and len(positions.rows) == 1
    assert d.gate["macro"] == {
        "mode": "shadow",
        "value": -1,
        "codes": ["BOTTOM_STRENGTH"],
        "brief_id": 7,
        "legacy": {"value": -1, "codes": ["BOTTOM_STRENGTH"]},
        "score": 7,
        "effective_score": 6,
        "min_score": 7,
        "would_pass": False,
        "actual_pass": True,
    }


async def test_a8_shadow_gate_matches_the_no_brief_gate():
    """SC-3: shadow 의 게이트 결과(사유 포함)는 브리프가 없을 때와 같다."""
    plain, _, _, plain_rows, _ = _judge(answer=_score_answer(6))
    await plain(_target(regime="bear"), _result(), SETTING, "r")
    shadow, _, _, shadow_rows, _ = _judge(answer=_score_answer(6))
    await shadow(_macro_target("금속"), _result(), _mode("shadow"), "r")
    a, b = plain_rows.rows[0], shadow_rows.rows[0]
    assert (a.decision, a.skip_reason) == (b.decision, b.skip_reason)
    # ma-extra-confirmation — 추가 확인 기록은 브리프 코드를 담아 내용이 다르다
    skip = {"macro", "sector", "extra_confirmation"}
    assert {k: v for k, v in b.gate.items() if k not in skip} == {
        k: v for k, v in a.gate.items() if k not in skip
    }
    assert b.gate["macro"]["would_pass"] is True  # +1 이면 통과했을 것


async def test_a8_live_minus_one_blocks_entry():
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("유통"), _result(), _mode("live"), "r")
    d = decisions.rows[0]
    assert d.decision == "skip" and positions.rows == {}
    assert "SCORE_BELOW_MIN(6<7, bear)" in d.skip_reason
    assert d.gate["macro"]["actual_pass"] is False


async def test_a8_live_plus_one_lifts_entry():
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(6))
    await judge(_macro_target("금속"), _result(), _mode("live"), "r")
    d = decisions.rows[0]
    assert d.decision == "enter" and len(positions.rows) == 1
    assert d.gate["macro"]["value"] == 1 and d.gate["macro"]["actual_pass"] is True


async def test_off_mode_leaves_no_macro_record():
    judge, _, _, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("유통"), _result(), _mode("off"), "r")
    assert "macro" not in decisions.rows[0].gate


async def test_missing_brief_records_no_brief():
    judge, _, _, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("유통", brief=None), _result(), _mode("shadow"), "r")
    macro = decisions.rows[0].gate["macro"]
    assert (macro["value"], macro["codes"], macro["brief_id"]) == (
        0,
        ["NO_BRIEF"],
        None,
    )


async def test_a9_quote_failure_still_records_the_adjustment():
    judge, _, _, decisions, tools = _judge(answer=_score_answer(7))
    tools.fail = {"get_quote"}
    await judge(_macro_target("유통"), _result(), _mode("shadow"), "r")
    macro = decisions.rows[0].gate["macro"]
    assert macro["value"] == -1
    assert macro["would_pass"] is None and macro["actual_pass"] is None


# ── macro-brief-high-scope §3.3·§4.2 — 기존 규칙 결과를 함께 기록 (FR-08) ──

from src.domain.market_analysis.macro_brief import RiskEvent  # noqa: E402

DOWNGRADED_RATE = RiskEvent(
    title="기준금리 인상",
    severity="medium",
    affected_sectors=("금융", "보험", "부동산", "건설", "유통"),
    source_date=date(2026, 11, 26),
    source=None,
    raw_severity="high",
    downgrade="TOO_MANY_SECTORS",
    evidence="한국은행은 기준금리를 3.25%로 인상했다",
    confirmed_sectors=(),
)


async def test_legacy_records_what_the_old_high_rule_would_have_given():
    """Plan SC-3: 강등된 high 는 새 규칙 0, 기존 규칙 −1 — 둘 다 남는다."""
    brief = dataclasses.replace(BRIEF, risk_events=(DOWNGRADED_RATE,))
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("건설", brief=brief), _result(), _mode("shadow"), "r")
    d = decisions.rows[0]
    assert d.decision == "enter" and len(positions.rows) == 1  # SC-5 진입 불변
    macro = d.gate["macro"]
    assert (macro["value"], macro["codes"]) == (0, [])
    assert macro["legacy"] == {"value": -1, "codes": ["RISK_HIGH"]}
    assert macro["would_pass"] is True


async def test_legacy_is_recorded_without_a_quote_and_without_a_brief():
    brief = dataclasses.replace(BRIEF, risk_events=(DOWNGRADED_RATE,))
    judge, _, _, decisions, tools = _judge(answer=_score_answer(7))
    tools.fail = {"get_quote"}
    await judge(_macro_target("건설", brief=brief), _result(), _mode("shadow"), "r")
    assert decisions.rows[0].gate["macro"]["legacy"]["value"] == -1

    judge, _, _, decisions, _ = _judge(answer=_score_answer(7))
    await judge(_macro_target("건설", brief=None), _result(), _mode("shadow"), "r")
    assert decisions.rows[0].gate["macro"]["legacy"] == {
        "value": 0,
        "codes": ["NO_BRIEF"],
    }


# direct-answer-grounding-policy T14: 근거 판정은 매수·매도 판단에만


async def test_buy_judge_runs_with_grounding():
    judge, runner, *_ = _judge(price="10000")
    await judge(_target(), _result(), SETTING, "r")
    assert [r["grounding"] for r in runner.runs] == [True]


# ── ma-entry-gate-diagnostics §2.2 · §3.2 — gate.levels (J1~J3) ──


async def test_j1_gate_records_levels_from_price_and_facts():
    judge, _, _, decisions, _ = _judge(answer=ENTER_V2)
    technical = (
        "### 지지·저항\n- 지지: 9,500원(11-20 저가)\n- 저항: 12,000원(10-01 고가)"
    )
    result = dataclasses.replace(_v2_result(), technical=technical)
    await judge(_v2_target(), result, SETTING, "r")
    (d,) = decisions.rows
    assert d.gate["levels"] == {
        "missing": "none",
        "material": {"present": True, "supports": 1, "resistances": 1},
        "required_target": "11000",
        "required_target_pct": "10.00",
        "target_gap_pct": "10.00",
        "high_n": "12000",
        "high_n_bars": 250,
        "breakout_needed": False,
        "near_high": False,
        "min_rr": "2.00",
    }


async def test_j1_levels_do_not_change_the_decision(monkeypatch):
    """Plan SC-1 — 진단이 있든 없든(예외로 null) 판정·사유·기록은 같다."""
    import src.application.market_analysis.judgement as judgement_module

    async def run():
        judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
        await judge(_v2_target(regime="bear"), _v2_result(), SETTING, "r")
        return judge, positions, decisions.rows[0]

    _, pos_a, with_levels = await run()

    def boom(**_kw):
        raise RuntimeError("diagnosis broke")

    monkeypatch.setattr(judgement_module, "diagnose_levels", boom)
    judge, pos_b, without = await run()
    assert with_levels.gate["levels"] is not None and without.gate["levels"] is None
    for key in ("passed", "reasons", "price", "rr", "stop_pct"):
        assert with_levels.gate[key] == without.gate[key], key
    assert (with_levels.decision, with_levels.skip_reason) == (
        without.decision,
        without.skip_reason,
    )
    assert len(pos_a.rows) == len(pos_b.rows)
    judge._logger.warning.assert_called_once()  # J3 — 경고 로그, 기록은 저장됨


async def test_j2_quote_failure_records_levels_without_price_math():
    judge, _, _, decisions, tools = _judge(answer=ENTER_V2)
    tools.fail.add("get_quote")
    await judge(_v2_target(), _v2_result(), SETTING, "r")
    (d,) = decisions.rows
    levels = d.gate["levels"]
    assert levels["missing"] == "none"
    assert levels["material"] == {
        "present": False,
        "supports": None,
        "resistances": None,
    }
    assert levels["required_target"] is None and levels["breakout_needed"] is None
    assert levels["near_high"] is False and levels["high_n"] == "12000"


async def test_j2_without_facts_high_and_near_high_are_null():
    judge, _, _, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(), _result(), SETTING, "r")
    levels = decisions.rows[0].gate["levels"]
    assert levels["high_n"] is None and levels["near_high"] is None
    assert levels["required_target"] == "11000"


async def test_m1_unreadable_material_does_not_block_the_record():
    """analysis M-1 — 재료 판독 예외도 진단 실패로만 남고 판단 기록은 저장된다."""
    judge, _, _, decisions, _ = _judge(answer=ENTER_V2)
    result = dataclasses.replace(_v2_result(), technical=12345)  # 문자열이 아님
    await judge(_v2_target(), result, SETTING, "r")
    (d,) = decisions.rows
    assert d.gate["levels"] is None and d.gate["passed"] in (True, False)
    kwargs = judge._logger.warning.call_args.kwargs
    assert kwargs["symbol"] == "000660" and kwargs["request_id"] == "r"


# ── ma-industry-f2 §4 — 재무 건전성(F2) 서버 판정 (J1~J4) ──

from src.domain.market_analysis.financial_health import FinancialHealth  # noqa: E402

HEALTH = FinancialHealth(
    financial=False,
    basis="KSIC 303",
    debt_ratio=D("208.58"),
    period="2025 연간, 연결",
    source="dart_financials",
    missing_reason=None,
)
F2_LINE = "F2 재무 건전성(서버 판정):"
ENTER_F2 = ENTER_V2.replace(
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}}',
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}, '
    '"F2": {"result": "pass", "note": "LLM 판단"}}',
)


async def _run_f2(mode, health=HEALTH):
    setting = dataclasses.replace(SETTING, industry_f2_mode=mode)
    judge, runner, positions, decisions, tools = _judge(answer=ENTER_F2)
    facts = dataclasses.replace(_facts(), health=health)
    await judge(_v2_target(), _v2_result(facts), setting, "r")
    return runner.runs[0]["reference_context"], decisions.rows[0], tools


async def test_j1_off_records_nothing_and_adds_no_line():
    ctx, d, _ = await _run_f2("off")
    assert "fundamental_server" not in d.gate
    assert F2_LINE not in ctx
    assert d.gate["fundamental_check"]["F2"]["result"] == "pass"


async def test_j2_shadow_only_adds_the_gate_record():
    off_ctx, off_d, _ = await _run_f2("off")
    ctx, d, _ = await _run_f2("shadow")
    assert ctx == off_ctx
    assert d.gate["fundamental_check"] == off_d.gate["fundamental_check"]
    assert (d.score, d.decision, d.skip_reason) == (
        off_d.score,
        off_d.decision,
        off_d.skip_reason,
    )
    for key in ("passed", "reasons", "price", "rr", "stop_pct"):
        assert d.gate[key] == off_d.gate[key], key
    assert d.gate["fundamental_server"] == {
        "mode": "shadow",
        "financial": False,
        "basis": "KSIC 303",
        "debt_ratio": "208.58",
        "threshold": "200",
        "period": "2025 연간, 연결",
        "f2": "fail",
        "reason": "부채비율 208.58% ≥ 200% (2025 연간, 연결)",
        "llm_f2": "pass",
        "mismatch": True,
    }


async def test_j3_live_puts_the_line_and_overrides_f2():
    off_ctx, off_d, _ = await _run_f2("off")
    ctx, d, _ = await _run_f2("live")
    assert (
        "F2 재무 건전성(서버 판정): fail — 부채비율 208.58% ≥ 200% "
        "(2025 연간, 연결) · KSIC 303" in ctx
    )
    assert d.gate["fundamental_check"]["F2"] == {
        "result": "fail",
        "note": "서버 판정 — 부채비율 208.58% ≥ 200% (2025 연간, 연결)",
    }
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"
    assert d.gate["fundamental_server"]["mismatch"] is True
    # 진입 게이트는 그대로
    for key in ("passed", "reasons", "price", "rr", "stop_pct"):
        assert d.gate[key] == off_d.gate[key], key


async def test_j4_live_without_health_keeps_the_llm_value():
    ctx, d, _ = await _run_f2("live", health=None)
    assert F2_LINE not in ctx
    assert d.gate["fundamental_check"]["F2"]["result"] == "pass"
    assert d.gate["fundamental_server"] == {
        "mode": "live",
        "f2": None,
        "reason": "판단 사실 없음",
    }


async def test_j_threshold_comes_from_judgement_params():
    setting = dataclasses.replace(
        SETTING,
        industry_f2_mode="shadow",
        judgement_params={"max_debt_ratio_pct": 250},
    )
    judge, _, _, decisions, _ = _judge(answer=ENTER_F2)
    facts = dataclasses.replace(_facts(), health=HEALTH)
    await judge(_v2_target(), _v2_result(facts), setting, "r")
    server = decisions.rows[0].gate["fundamental_server"]
    assert (server["f2"], server["threshold"]) == ("pass", "250")


async def test_j_threshold_is_written_like_the_reason():
    """Analysis M-3 — '250.0' 도 reason 과 같은 '250' 으로 기록한다."""
    setting = dataclasses.replace(
        SETTING,
        industry_f2_mode="shadow",
        judgement_params={"max_debt_ratio_pct": "250.0"},
    )
    judge, _, _, decisions, _ = _judge(answer=ENTER_F2)
    facts = dataclasses.replace(_facts(), health=HEALTH)
    await judge(_v2_target(), _v2_result(facts), setting, "r")
    server = decisions.rows[0].gate["fundamental_server"]
    assert server["threshold"] == "250"
    assert "< 250%" in server["reason"]


# ── ma-reentry-guard §2.1·§3.4·§3.5 — 손실 청산 후 재진입 냉각 (J1~J5) ──

from datetime import timedelta  # noqa: E402

HISTORY_HEAD = "[최근 청산 이력"


def _closed_loss(positions, days_ago=3, rate="-9.42", reason="stop", symbol="000660"):
    return positions.seed(
        symbol=symbol,
        status="closed",
        exit_at=NOW - timedelta(days=days_ago),
        exit_reason=reason,
        exit_price=D("9058"),
        profit_rate=D(rate),
        holding_days=2,
    )


async def _run_reentry(mode, seed=True, **seed_kw):
    setting = dataclasses.replace(SETTING, reentry_mode=mode)
    positions = FakePositions()
    if seed:
        _closed_loss(positions, **seed_kw)
    judge, runner, positions, decisions, tools = _judge(
        answer=ENTER_V2, positions=positions
    )
    await judge(_v2_target(), _v2_result(), setting, "r")
    return runner.runs[0]["reference_context"], decisions.rows[0], positions


def _opened(positions):
    return [r for r in positions.rows.values() if r["status"] == "open"]


async def test_j1_off_records_nothing_but_keeps_the_history_block():
    ctx, d, positions = await _run_reentry("off")
    assert "reentry" not in d.gate
    assert d.decision == "enter" and len(_opened(positions)) == 1
    assert HISTORY_HEAD in ctx  # 이력 주입은 모드와 무관 (Plan FR-05)


async def test_j2_shadow_keeps_the_entry_and_records_would_block():
    off_ctx, off_d, off_pos = await _run_reentry("off")
    ctx, d, positions = await _run_reentry("shadow")
    assert ctx == off_ctx
    assert (d.decision, d.skip_reason) == (off_d.decision, off_d.skip_reason)
    assert d.gate["reasons"] == off_d.gate["reasons"] == []
    assert len(_opened(positions)) == len(_opened(off_pos)) == 1
    assert d.gate["reentry"] == {
        "mode": "shadow",
        "losses": 1,
        "last_loss_at": (NOW - timedelta(days=3)).isoformat(),
        "days_left": 11,
        "cooldown_days": 14,
        "max_losses": 1,
        "would_block": True,
        "exits": [
            {
                "exit_at": (NOW - timedelta(days=3)).isoformat(),
                "reason": "stop",
                "profit_rate": "-9.42",
            }
        ],
    }


async def test_j3_live_blocks_with_the_reason():
    _, d, positions = await _run_reentry("live")
    reason = "RECENT_LOSS_EXIT(1회, 마지막 2026-11-23, 11일 남음)"
    assert d.decision == "skip" and reason in d.gate["reasons"]
    assert d.gate["passed"] is False and d.gate["reentry"]["would_block"] is True
    assert _opened(positions) == []


async def test_j3_live_lets_a_profit_exit_through():
    _, d, positions = await _run_reentry("live", rate="4.10", reason="trail")
    assert d.decision == "enter" and d.gate["reentry"]["would_block"] is False
    assert d.gate["reentry"]["losses"] == 0
    assert len(_opened(positions)) == 1


async def test_j4_history_block_lines_and_limit():
    setting = dataclasses.replace(SETTING, reentry_mode="shadow")
    positions = FakePositions()
    for days, rate, reason in (
        (1, "-2.00", "trend"),
        (5, "3.10", "trail"),
        (8, "-1.00", "judge"),
        (12, "-4.00", "stop"),
    ):
        _closed_loss(positions, days_ago=days, rate=rate, reason=reason)
    _closed_loss(positions, days_ago=2, symbol="005930")  # 다른 종목
    judge, runner, _, decisions, _ = _judge(answer=ENTER_V2, positions=positions)
    await judge(_v2_target(), _v2_result(), setting, "r")
    ctx = runner.runs[0]["reference_context"]
    block = ctx.split(HISTORY_HEAD, 1)[1].split("\n\n", 1)[0]
    assert block.splitlines() == [
        " — 서버 기록. 같은 종목, 최근 14일]",
        "- 2026-11-25 청산 · 추세 약화 · 수익률 -2.00% · 보유 2일",
        "- 2026-11-21 청산 · 트레일링 스톱 · 수익률 3.10% · 보유 2일",
        "- 2026-11-18 청산 · 매도 판단 · 수익률 -1.00% · 보유 2일",
    ]
    reentry = decisions.rows[0].gate["reentry"]
    assert reentry["losses"] == 3 and len(reentry["exits"]) == 3
    # 블록은 판단 기준 블록 다음, 리포트 요약 앞
    at = ctx.index(HISTORY_HEAD)
    assert ctx.index("[판단 기준") < at < ctx.index("[리포트 요약]")


async def test_j4_no_exits_means_no_block_and_a_clean_record():
    ctx, d, _ = await _run_reentry("shadow", seed=False)
    assert HISTORY_HEAD not in ctx
    assert d.gate["reentry"]["losses"] == 0 and d.gate["reentry"]["exits"] == []


async def test_j4_quote_failure_still_records_reentry():
    setting = dataclasses.replace(SETTING, reentry_mode="live")
    positions = FakePositions()
    _closed_loss(positions)
    judge, _, _, decisions, tools = _judge(answer=ENTER_V2, positions=positions)
    tools.fail.add("get_quote")
    await judge(_v2_target(), _v2_result(), setting, "r")
    (d,) = decisions.rows
    assert d.gate["reentry"]["would_block"] is True


async def test_j5_lookup_failure_keeps_judging_without_a_verdict():
    setting = dataclasses.replace(SETTING, reentry_mode="live")
    positions = FakePositions()
    positions.fail_recent_exits = True
    judge, runner, _, decisions, _ = _judge(answer=ENTER_V2, positions=positions)
    await judge(_v2_target(), _v2_result(), setting, "r")
    (d,) = decisions.rows
    assert d.decision == "enter"
    assert d.gate["reentry"] == {"mode": "live", "error": "청산 이력 조회 실패"}
    assert HISTORY_HEAD not in runner.runs[0]["reference_context"]


async def test_j6_live_reentry_also_blocks_the_macro_would_gate():
    """Analysis G-5a — live 재진입 사유는 브리프 가정 게이트(would)에도 들어간다."""
    positions = FakePositions()
    _closed_loss(positions)
    judge, _, positions, decisions, _ = _judge(
        answer=_score_answer(6), positions=positions
    )
    setting = _mode("shadow", reentry_mode="live")
    await judge(_macro_target("금속"), _result(), setting, "r")
    d = decisions.rows[0]
    assert d.decision == "skip" and _opened(positions) == []
    assert d.gate["macro"]["would_pass"] is False  # 브리프만 보면 통과였을 것


async def test_j7_dates_are_shown_in_kst():
    """Analysis G-1 — UTC 15시 이후 청산은 한국 날짜로 하루 뒤."""
    setting = dataclasses.replace(SETTING, reentry_mode="live")
    positions = FakePositions()
    positions.seed(
        symbol="000660",
        status="closed",
        exit_at=datetime(2026, 11, 24, 16, 0),
        exit_reason="stop",
        exit_price=D("9058"),
        profit_rate=D("-9.42"),
        holding_days=2,
    )
    judge, runner, _, decisions, _ = _judge(answer=ENTER_V2, positions=positions)
    await judge(_v2_target(), _v2_result(), setting, "r")
    assert "- 2026-11-25 청산 · 손절가 도달" in runner.runs[0]["reference_context"]
    assert "마지막 2026-11-25" in decisions.rows[0].skip_reason


# ── ma-fundamental-gate §2.1·§3.4 — 약세장 재무 미달 게이트 (J1~J7) ──

ENTER_F_FAIL = ENTER_V2.replace(
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}}',
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}, '
    '"F2": {"result": "fail", "note": "부채비율 250%"}, '
    '"F3": {"result": "no_data", "note": "자료 없음"}}',
)


async def _run_fgate(mode, regime="strong_bear", answer=ENTER_F_FAIL, **kw):
    setting = dataclasses.replace(SETTING, fundamental_gate_mode=mode, **kw)
    judge, runner, positions, decisions, tools = _judge(answer=answer)
    await judge(_v2_target(regime=regime), _v2_result(), setting, "r")
    return decisions.rows[0], positions


async def test_fg_j1_off_records_nothing():
    d, positions = await _run_fgate("off")
    assert "fundamental_gate" not in d.gate
    assert d.decision == "enter" and len(_opened(positions)) == 1


async def test_fg_j2_shadow_keeps_the_entry_and_records_would_block():
    off_d, off_pos = await _run_fgate("off")
    d, positions = await _run_fgate("shadow")
    assert (d.decision, d.skip_reason) == (off_d.decision, off_d.skip_reason)
    assert d.gate["reasons"] == off_d.gate["reasons"] == []
    assert len(_opened(positions)) == len(_opened(off_pos)) == 1
    assert d.gate["fundamental_gate"] == {
        "mode": "shadow",
        "regime": "strong_bear",
        "applies": True,
        "fails": ["F2"],
        "max_fails": 0,
        "would_block": True,
    }


async def test_fg_j3_live_blocks_with_the_reason():
    d, positions = await _run_fgate("live")
    assert d.decision == "skip" and _opened(positions) == []
    assert "FUNDAMENTAL_GATE(F2, strong_bear)" in d.gate["reasons"]
    assert d.gate["fundamental_gate"]["would_block"] is True


async def test_fg_j3_live_allowed_count_lets_it_through():
    d, positions = await _run_fgate(
        "live", judgement_params={"fundamental_max_fails_strong_bear": 1}
    )
    assert d.decision == "enter" and len(_opened(positions)) == 1
    assert d.gate["fundamental_gate"]["max_fails"] == 1
    assert d.gate["fundamental_gate"]["would_block"] is False


async def test_fg_j4_neutral_is_not_judged():
    d, positions = await _run_fgate("live", regime="neutral")
    assert d.decision == "enter" and len(_opened(positions)) == 1
    assert d.gate["fundamental_gate"] == {
        "mode": "live",
        "regime": "neutral",
        "applies": False,
        "fails": None,
        "max_fails": None,
        "would_block": False,
    }


async def test_fg_j5_quote_failure_still_records():
    setting = dataclasses.replace(SETTING, fundamental_gate_mode="live")
    judge, _, _, decisions, tools = _judge(answer=ENTER_F_FAIL)
    tools.fail.add("get_quote")
    await judge(_v2_target(regime="strong_bear"), _v2_result(), setting, "r")
    assert decisions.rows[0].gate["fundamental_gate"]["would_block"] is True


async def test_fg_j6_live_reentry_and_fundamental_reasons_together():
    setting = dataclasses.replace(
        SETTING, fundamental_gate_mode="live", reentry_mode="live"
    )
    positions = FakePositions()
    _closed_loss(positions)
    judge, _, positions, decisions, _ = _judge(answer=ENTER_F_FAIL, positions=positions)
    await judge(_v2_target(regime="strong_bear"), _v2_result(), setting, "r")
    reasons = decisions.rows[0].gate["reasons"]
    assert any(r.startswith("RECENT_LOSS_EXIT(") for r in reasons)
    assert "FUNDAMENTAL_GATE(F2, strong_bear)" in reasons
    assert _opened(positions) == []


async def test_fg_j7_counts_the_server_f2_when_f2_is_live():
    """reconcile 이 F2 를 서버 값(pass)으로 덮어쓰면 LLM 의 fail 은 세지 않는다."""
    setting = dataclasses.replace(
        SETTING, fundamental_gate_mode="live", industry_f2_mode="live"
    )
    healthy = dataclasses.replace(HEALTH, debt_ratio=D("50.00"), basis="KSIC 303")
    judge, _, positions, decisions, _ = _judge(answer=ENTER_F_FAIL)
    facts = dataclasses.replace(_facts(), health=healthy)
    await judge(_v2_target(regime="strong_bear"), _v2_result(facts), setting, "r")
    d = decisions.rows[0]
    assert d.gate["fundamental_check"]["F2"]["result"] == "pass"
    assert d.gate["fundamental_gate"]["fails"] == []
    assert d.decision == "enter"


async def test_fg_j8_live_fundamental_gate_also_blocks_the_macro_would_gate():
    """Analysis G-1 — live 재무 게이트 사유는 브리프 가정 게이트(would)에도 들어간다."""
    answer = _score_answer(6).replace(
        '"skip_reason": null}',
        '"skip_reason": null, '
        '"fundamental_check": {"F2": {"result": "fail", "note": "부채비율 250%"}}}',
    )
    judge, _, positions, decisions, _ = _judge(answer=answer)
    setting = _mode("shadow", fundamental_gate_mode="live")
    await judge(_macro_target("금속"), _result(), setting, "r")
    d = decisions.rows[0]
    assert "FUNDAMENTAL_GATE(F2, bear)" in d.gate["reasons"]
    assert d.gate["macro"]["would_pass"] is False  # 브리프 +1 만 보면 통과였을 것
    assert positions.rows == {}


# ── ma-journal-recall §2.1·§3.4 — 비슷한 과거 거래 (매수) ──

from src.domain.market_analysis.journal_recall import JournalCase  # noqa: E402

from .fakes import FakeJournalRecall  # noqa: E402

RECALL_HEAD = "[비슷한 과거 거래"
CASE = JournalCase(
    journal_id=7,
    symbol="000660",
    name="SK하이닉스",
    sector="전기·전자",
    entry_regime="bull",
    exit_at=datetime(2026, 11, 20, 6, 0),
    exit_reason="stop",
    profit_rate=D("-5.10"),
    holding_days=3,
    one_line="돌파 실패 후 손절",
    lessons=("거래량 없는 돌파는 믿지 않는다",),
)


async def _run_recall(mode, journals="fake", quote_fail=False):
    setting = dataclasses.replace(SETTING, journal_recall_mode=mode)
    judge, runner, positions, decisions, tools = _judge(answer=ENTER_V2)
    fake = FakeJournalRecall([CASE]) if journals == "fake" else journals
    judge._journals = fake
    if quote_fail:
        tools.fail.add("get_quote")
    await judge(_v2_target(), _v2_result(), setting, "r")
    return runner.runs[0]["reference_context"], decisions.rows[0], fake


async def test_jr1_off_does_not_look_up():
    ctx, d, fake = await _run_recall("off")
    assert fake.calls == 0 and "journal_recall" not in d.gate
    assert RECALL_HEAD not in ctx


async def test_jr2_shadow_records_without_changing_the_input():
    off_ctx, _, _ = await _run_recall("off")
    ctx, d, fake = await _run_recall("shadow")
    assert ctx == off_ctx and fake.calls == 1
    assert d.gate["journal_recall"] == {
        "mode": "shadow",
        "candidates": 1,
        "picked": [
            {
                "journal_id": 7,
                "symbol": "000660",
                "score": 6,
                "match": ["same_symbol", "same_sector", "same_regime"],
            }
        ],
    }


async def test_jr3_on_puts_the_block_before_the_report_summary():
    ctx, d, _ = await _run_recall("on")
    at = ctx.index(RECALL_HEAD)
    assert ctx.index("[판단 기준") < at < ctx.index("[리포트 요약]")
    assert "SK하이닉스(000660) · 진입 체제 상승 · 손절가 도달 · -5.10%" in ctx
    assert d.decision == "enter"  # 진입 판정은 바꾸지 않는다


async def test_jr4_quote_failure_still_records():
    _, d, _ = await _run_recall("shadow", quote_fail=True)
    assert d.gate["journal_recall"]["picked"][0]["journal_id"] == 7


async def test_jr5_lookup_failure_keeps_judging():
    ctx, d, _ = await _run_recall("on", journals=FakeJournalRecall(fail=True))
    assert d.decision == "enter" and RECALL_HEAD not in ctx
    assert d.gate["journal_recall"] == {"mode": "on", "error": "저널 조회 실패"}


async def test_jr6_without_a_reader_nothing_is_recorded():
    ctx, d, _ = await _run_recall("on", journals=None)
    assert "journal_recall" not in d.gate and RECALL_HEAD not in ctx


async def test_jr7_missing_target_regime_does_not_match_by_regime():
    """Analysis G-5 — 대상 체제가 없으면 체제 매칭을 하지 않는다(매도와 같게)."""
    neutral_case = dataclasses.replace(
        CASE, symbol="999999", sector=None, entry_regime="neutral"
    )
    setting = dataclasses.replace(SETTING, journal_recall_mode="shadow")
    judge, _, _, decisions, _ = _judge(answer=ENTER_V2)
    judge._journals = FakeJournalRecall([neutral_case])
    target = dataclasses.replace(_v2_target(), regime=None)
    await judge(target, _v2_result(), setting, "r")
    assert decisions.rows[0].gate["journal_recall"]["picked"] == []


# ── ma-correlation-guard §2.1·§3.4 — 보유 종목 동반 등락 (cg_j1~j7) ──

from src.application.market_analysis.correlation_check import (  # noqa: E402
    closes_from_payload,
)

from .test_correlation_check import bars_payload, walk  # noqa: E402

TARGET_CLOSES = closes_from_payload(bars_payload(walk(70, 1)))


def _cg_judge(mode, held=("005930",), answer=ENTER_V2, **kw):
    setting = dataclasses.replace(SETTING, correlation_mode=mode, **kw)
    positions = FakePositions()
    for symbol in held:
        positions.seed(symbol=symbol)
    judge, runner, positions, decisions, tools = _judge(
        answer=answer, positions=positions
    )
    tools.payloads["get_price_history"] = lambda args: bars_payload(
        walk(70, 1) if args["symbol"] == "005930" else walk(70, 4)
    )
    return judge, setting, positions, decisions, tools, runner


def _cg_result():
    return dataclasses.replace(_v2_result(), daily_closes=TARGET_CLOSES)


async def _run_cg(mode, **kw):
    judge, setting, positions, decisions, tools, runner = _cg_judge(mode, **kw)
    await judge(_v2_target(), _cg_result(), setting, "r")
    return decisions.rows[0], positions, tools, runner


def _history_calls(tools):
    return [a["symbol"] for _, t, a in tools.calls if t == "get_price_history"]


async def test_cg_j1_off_records_nothing_and_fetches_nothing():
    d, positions, tools, _ = await _run_cg("off")
    assert "correlation" not in d.gate
    assert _history_calls(tools) == []
    assert d.decision == "enter" and len(_opened(positions)) == 2


async def test_cg_j2_shadow_keeps_the_entry_and_records_would_block():
    off_d, off_pos, _, off_runner = await _run_cg("off")
    d, positions, _, runner = await _run_cg("shadow")
    assert (d.decision, d.skip_reason) == (off_d.decision, off_d.skip_reason)
    assert d.gate["reasons"] == off_d.gate["reasons"]
    assert len(_opened(positions)) == len(_opened(off_pos))
    assert (
        runner.runs[0]["reference_context"] == off_runner.runs[0]["reference_context"]
    )
    rec = d.gate["correlation"]
    assert rec["correlated"] == ["005930"] and rec["would_block"] is True


async def test_cg_j3_live_blocks_with_the_reason():
    d, positions, _, _ = await _run_cg("live")
    assert d.decision == "skip" and len(_opened(positions)) == 1
    assert "CORRELATION_LIMIT(005930 1.00)" in d.gate["reasons"]


async def test_cg_j3_live_uncorrelated_holding_passes():
    d, positions, _, _ = await _run_cg("live", held=("035720",))
    assert d.decision == "enter"
    assert d.gate["correlation"]["correlated"] == []


async def test_cg_j4_live_reason_also_blocks_the_macro_would_gate():
    answer = _score_answer(6)
    judge, _, positions, decisions, tools = _judge(answer=answer)
    positions.seed(symbol="005930")
    tools.payloads["get_price_history"] = lambda args: bars_payload(walk(70, 1))
    setting = _mode("shadow", correlation_mode="live")
    result = dataclasses.replace(_result(), daily_closes=TARGET_CLOSES)
    await judge(_macro_target("금속"), result, setting, "r")
    d = decisions.rows[0]
    assert "CORRELATION_LIMIT(005930 1.00)" in d.gate["reasons"]
    assert d.gate["macro"]["would_pass"] is False


async def test_cg_j5_quote_failure_still_records():
    judge, setting, _, decisions, tools, _ = _cg_judge("live")
    tools.fail.add("get_quote")
    await judge(_v2_target(), _cg_result(), setting, "r")
    assert decisions.rows[0].gate["correlation"]["would_block"] is True


async def test_cg_j6_same_round_fetches_each_holding_once():
    """Plan SC-4 — 회차 안 매수 판단 2건, 보유 종목 일봉은 1회."""
    judge, setting, _, _, tools, _ = _cg_judge("shadow", held=("035720",))
    await judge(_v2_target(), _cg_result(), setting, "r")
    other = dataclasses.replace(_v2_target(), symbol="111111", name="종목111111")
    await judge(other, _cg_result(), setting, "r")
    assert _history_calls(tools).count("035720") == 1
    # Analysis G-9① — 같은 회차에 먼저 진입한 종목도 다음 판단에서 1회 조회한다
    assert _history_calls(tools).count("000660") == 1


async def test_cg_j7_already_held_symbol_is_not_paired():
    d, _, tools, _ = await _run_cg("shadow", held=("000660",))
    assert d.gate["correlation"]["pairs"] == []
    assert _history_calls(tools) == []


async def test_cg_j8_adapter_exception_is_unavailable_not_a_crash():
    """Analysis G-1 — 일봉 조회가 예외를 던져도 판단은 계속되고 그 종목은 판정 제외."""
    judge, setting, positions, decisions, tools, _ = _cg_judge("live")

    def boom(args):
        raise RuntimeError("어댑터 계약 위반")

    tools.payloads["get_price_history"] = boom
    await judge(_v2_target(), _cg_result(), setting, "r")
    d = decisions.rows[0]
    assert d.gate["correlation"]["pairs"][0]["note"] == "bars_unavailable"
    assert d.decision == "enter" and len(_opened(positions)) == 2


async def test_cg_j9_unexpected_check_error_still_records(monkeypatch):
    """Analysis G-1 — 판정 자체가 예외면 오류 기록을 남기고 막지 않는다."""
    import src.application.market_analysis.judgement as jm

    async def broken(*args, **kwargs):
        raise ValueError("계산 실패")

    monkeypatch.setattr(jm, "check_correlation", broken)
    judge, setting, positions, decisions, _, _ = _cg_judge("live")
    await judge(_v2_target(), _cg_result(), setting, "r")
    d = decisions.rows[0]
    assert d.gate["correlation"] == {"mode": "live", "error": "동반 등락 판정 실패"}
    assert d.decision == "enter" and len(_opened(positions)) == 2


# ── ma-distribution-days §2.1·§3.4 — 시장 분산일 (dd_j1~dd_j6) ──

from .test_distribution_check import daily  # noqa: E402


def _dd_target(board="kospi", kospi=6, kosdaq=0):
    sector = dataclasses.replace(ELEC, board=board)
    return dataclasses.replace(
        _v2_target(sector=sector), index_daily=daily(kospi, kosdaq)
    )


async def _run_dd(mode, target=None, answer=ENTER_V2, **kw):
    setting = dataclasses.replace(SETTING, distribution_mode=mode, **kw)
    judge, runner, positions, decisions, tools = _judge(answer=answer)
    await judge(target or _dd_target(), _v2_result(), setting, "r")
    return decisions.rows[0], positions, runner


async def test_dd_j1_off_records_nothing():
    d, positions, _ = await _run_dd("off")
    assert "distribution" not in d.gate
    assert d.decision == "enter" and len(_opened(positions)) == 1


async def test_dd_j2_shadow_keeps_the_entry_and_input():
    off_d, off_pos, off_runner = await _run_dd("off")
    d, positions, runner = await _run_dd("shadow")
    assert (d.decision, d.skip_reason) == (off_d.decision, off_d.skip_reason)
    assert d.gate["reasons"] == off_d.gate["reasons"]
    assert len(_opened(positions)) == len(_opened(off_pos))
    assert (
        runner.runs[0]["reference_context"] == off_runner.runs[0]["reference_context"]
    )
    rec = d.gate["distribution"]
    assert (rec["index"], rec["count"], rec["would_block"]) == ("KOSPI", 6, True)


async def test_dd_j3_live_blocks_with_the_reason():
    d, positions, _ = await _run_dd("live")
    assert d.decision == "skip" and _opened(positions) == []
    assert "DISTRIBUTION_DAYS(KOSPI 6/25)" in d.gate["reasons"]


async def test_dd_j4_live_reason_also_blocks_the_macro_would_gate():
    judge, _, positions, decisions, _ = _judge(answer=_score_answer(6))
    setting = _mode("shadow", distribution_mode="live")
    target = dataclasses.replace(_macro_target("금속"), index_daily=daily(6, 0))
    await judge(target, _result(), setting, "r")
    d = decisions.rows[0]
    assert "DISTRIBUTION_DAYS(KOSPI 6/25)" in d.gate["reasons"]
    assert d.gate["macro"]["would_pass"] is False
    assert positions.rows == {}


async def test_dd_j5_quote_failure_still_records():
    setting = dataclasses.replace(SETTING, distribution_mode="live")
    judge, _, _, decisions, tools = _judge(answer=ENTER_V2)
    tools.fail.add("get_quote")
    await judge(_dd_target(), _v2_result(), setting, "r")
    assert decisions.rows[0].gate["distribution"]["would_block"] is True


async def test_dd_j6_kosdaq_stock_is_judged_on_kosdaq():
    d, positions, _ = await _run_dd("live", target=_dd_target("kosdaq", 6, 1))
    rec = d.gate["distribution"]
    assert (rec["index"], rec["count"]) == ("KOSDAQ", 1)
    assert d.decision == "enter" and len(_opened(positions)) == 1


async def test_dd_j7_unexpected_error_still_records(monkeypatch):
    import src.application.market_analysis.judgement as jm

    def broken(*args, **kwargs):
        raise ValueError("판정 실패")

    monkeypatch.setattr(jm, "check_distribution", broken)
    setting = dataclasses.replace(SETTING, distribution_mode="live")
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_dd_target(), _v2_result(), setting, "r")
    d = decisions.rows[0]
    # Analysis G-7 — 줄에 '분산일' 이 두 번 나오지 않게 오류는 '판정 실패'
    assert d.gate["distribution"] == {
        "mode": "live",
        "index": "KOSPI",
        "error": "판정 실패",
    }
    assert d.decision == "enter" and len(_opened(positions)) == 1
    # Analysis G-2 — 예외 로그에 요청·종목을 남긴다
    kwargs = judge._logger.warning.call_args.kwargs
    assert kwargs["request_id"] == "r" and kwargs["symbol"] == "000660"


# ── ma-regime-price-limits §5.3 — 필요 목표가가 체제 손익비 (L6) ──────────


async def test_l6_levels_use_regime_min_rr():
    s = dataclasses.replace(SETTING, min_rr_by_regime={"bear": Decimal("3")})
    judge, _, _, decisions, _ = _judge(answer=ENTER_V2)
    await judge(_v2_target(regime="bear"), _result(), s, "r")
    levels = decisions.rows[0].gate["levels"]
    assert levels["min_rr"] == "3.00" and levels["required_target"] == "11500"


# ── ma-server-f1-f3 §2.1·§3.5 — F1·F3 서버 판정 (off·shadow·live) ──

from src.domain.market_analysis.fundamental_server import (  # noqa: E402
    Amounts,
    EarningsFacts,
)

EARNINGS = EarningsFacts(
    latest_period="2026 3분기보고서 (1~9월 누적)",
    latest_operating=Amounts(-74_796_347_923, -26_501_594_732),
    latest_revenue=Amounts(120_000_000_000, 100_000_000_000),
    annual_period="2025 사업보고서 (연간)",
    annual_operating=Amounts(-39_590_701_112, None),
    annual_revenue=Amounts(465_018_566_528, None),
    annual_net_income=-143_084_637_075,
    annual_equity=1_197_974_368_242,
    financial=False,
)
F1_REASON = "2026 3분기보고서 (1~9월 누적) 영업이익 -748.0억 원 — 적자"
F3_REASON = (
    "2026 3분기보고서 (1~9월 누적) 매출 1,200.0억 원 — "
    "전년 같은 기간 1,000.0억 원 대비 +20.00%"
)
ENTER_F13 = ENTER_V2.replace(
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}}',
    '"fundamental_check": {"F1": {"result": "pass", "note": "흑자"}, '
    '"F3": {"result": "no_data", "note": "ROE 데이터 없음"}}',
)


async def _run_f13(mode, earnings=EARNINGS, **kw):
    setting = dataclasses.replace(SETTING, fundamental_server_mode=mode, **kw)
    judge, runner, positions, decisions, _ = _judge(answer=ENTER_F13)
    facts = dataclasses.replace(_facts(), earnings=earnings)
    await judge(_v2_target(), _v2_result(facts), setting, "r")
    return runner.runs[0]["reference_context"], decisions.rows[0], positions


async def test_f13_off_records_nothing_and_adds_no_line():
    ctx, d, _ = await _run_f13("off")
    assert "fundamental_f13" not in d.gate
    assert "F1 수익성(서버 판정)" not in ctx
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"


async def test_f13_shadow_only_adds_the_gate_record():
    off_ctx, off_d, _ = await _run_f13("off")
    ctx, d, _ = await _run_f13("shadow")
    assert ctx == off_ctx
    assert d.gate["fundamental_check"] == off_d.gate["fundamental_check"]
    assert (d.score, d.decision) == (off_d.score, off_d.decision)
    assert d.gate["fundamental_f13"] == {
        "mode": "shadow",
        "financial": False,
        "f1": {"result": "fail", "reason": F1_REASON, "llm": "pass", "mismatch": True},
        "f3": {
            "result": "pass",
            "reason": F3_REASON,
            "basis": "revenue",
            "roe": "-11.94",
            "threshold": "5",
            "llm": "no_data",
            "mismatch": True,
        },
        "error": None,
    }


async def test_f13_live_puts_the_lines_and_overrides_f1_f3():
    ctx, d, _ = await _run_f13("live")
    assert f"F1 수익성(서버 판정): fail — {F1_REASON}" in ctx
    assert f"F3 성장성(서버 판정): pass — {F3_REASON}" in ctx
    assert d.gate["fundamental_check"]["F1"] == {
        "result": "fail",
        "note": f"서버 판정 — {F1_REASON}",
    }
    assert d.gate["fundamental_check"]["F3"] == {
        "result": "pass",
        "note": f"서버 판정 — {F3_REASON}",
    }
    assert d.gate["fundamental_f13"]["mode"] == "live"


async def test_f13_live_without_earnings_keeps_the_llm_values():
    ctx, d, _ = await _run_f13("live", earnings=None)
    assert "F1 수익성(서버 판정)" not in ctx
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"
    assert d.gate["fundamental_f13"] == {
        "mode": "live",
        "f1": None,
        "f3": None,
        "reason": "손익 사실 없음",
    }


async def test_f13_error_is_recorded_and_the_llm_values_stay(monkeypatch):
    import src.application.market_analysis.judgement as judgement_module

    def boom(_):
        raise RuntimeError("x")

    monkeypatch.setattr(judgement_module, "server_f1", boom)
    _, d, _ = await _run_f13("live")
    assert d.gate["fundamental_f13"] == {"mode": "live", "error": "RuntimeError"}
    assert d.gate["fundamental_check"]["F1"]["result"] == "pass"


async def test_f13_roe_threshold_comes_from_judgement_params():
    _, d, _ = await _run_f13("shadow", judgement_params={"min_roe_pct": "7.5"})
    assert d.gate["fundamental_f13"]["f3"]["threshold"] == "7.5"


async def test_f13_live_server_f1_fail_feeds_the_fundamental_gate():
    """live 면 재무 게이트가 서버 F1 fail 을 센다 (LLM 은 pass 였다)."""
    setting = dataclasses.replace(
        SETTING, fundamental_server_mode="live", fundamental_gate_mode="live"
    )
    judge, _, positions, decisions, _ = _judge(answer=ENTER_F13)
    facts = dataclasses.replace(_facts(), earnings=EARNINGS)
    await judge(_v2_target(regime="strong_bear"), _v2_result(facts), setting, "r")
    d = decisions.rows[0]
    assert "FUNDAMENTAL_GATE(F1, strong_bear)" in d.gate["reasons"]
    assert d.decision != "enter"


# ── ma-extra-confirmation §2.1 — 약세 체제 추가 확인 (off·shadow·live) ──


async def _run_xc(mode, regime="strong_bear", smart=-10, **kw):
    setting = dataclasses.replace(SETTING, extra_confirmation_mode=mode, **kw)
    judge, _, positions, decisions, _ = _judge(answer=ENTER_V2)
    facts = _facts(smart_net_5d=smart)
    await judge(_v2_target(regime=regime), _v2_result(facts), setting, "r")
    return decisions.rows[0], positions


async def test_xc_off_records_nothing():
    d, _ = await _run_xc("off")
    assert "extra_confirmation" not in d.gate


async def test_xc_shadow_records_without_changing_the_gate():
    off_d, _ = await _run_xc("off")
    d, _ = await _run_xc("shadow")
    rec = d.gate["extra_confirmation"]
    assert (rec["required"], rec["would_block"]) == (1, True)
    assert rec["missed"] == ["flow"] and rec["unknown"] == ["leader"]
    assert rec["macro_codes"] == ["NO_BRIEF"]
    assert (d.decision, d.gate["passed"], d.gate["reasons"]) == (
        off_d.decision,
        off_d.gate["passed"],
        off_d.gate["reasons"],
    )


async def test_xc_live_blocks_with_the_reason():
    d, positions = await _run_xc("live")
    assert "EXTRA_CONFIRMATION(strong_bear 0/1)" in d.gate["reasons"]
    assert d.decision != "enter" and positions.rows == {}


async def test_xc_live_flow_met_adds_no_reason():
    d, _ = await _run_xc("live", smart=100)
    assert not any(r.startswith("EXTRA_CONFIRMATION") for r in d.gate["reasons"])
    assert d.gate["extra_confirmation"]["met"] == ["flow"]


async def test_xc_neutral_regime_records_nothing():
    d, _ = await _run_xc("live", regime="neutral")
    assert "extra_confirmation" not in d.gate


async def test_xc_check_error_is_recorded_and_does_not_block(monkeypatch):
    import src.application.market_analysis.judgement as judgement_module

    def boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(judgement_module, "check_extra_confirmation", boom)
    d, _ = await _run_xc("live")
    assert d.gate["extra_confirmation"] == {
        "mode": "live",
        "regime": "strong_bear",
        "error": "판정 실패",
    }
    assert not any(r.startswith("EXTRA_CONFIRMATION") for r in d.gate["reasons"])


async def test_xc_live_reason_also_reaches_the_macro_would_gate():
    """FR-08 — 브리프 가정 게이트(would)에도 같은 사유가 들어간다."""
    d, _ = await _run_xc("live")
    # Check G-1 — 조건부 단언이면 아무것도 검사하지 않고 통과할 수 있어 무조건 검사한다
    assert d.gate["macro"]["would_pass"] is False
    assert "EXTRA_CONFIRMATION(strong_bear 0/1)" in d.gate["reasons"]
    # 수급이 충족되면(사유 없음) 가정 게이트는 통과 — False 는 추가 확인 사유 때문이다
    met, _ = await _run_xc("live", smart=100)
    assert met.gate["macro"]["would_pass"] is True


# ── ma-finance-sector-split §3.4·SC-3 — 재분류 업종으로 한도·기록 ──


def _held(*sectors):
    return [MagicMock(sector=s) for s in sectors]


def test_holding_held_does_not_count_against_a_bank_candidate():
    from src.application.market_analysis.judgement import sector_check
    from src.domain.market_analysis.sector import SectorInfo

    bank = SectorInfo(
        "금융", "0021", "kis+dart", "ksic", "kospi", refined_from="금융", rule="other"
    )
    reasons, record = sector_check(bank, _held("지주회사"), SETTING)
    assert reasons == () and record["held_same"] == 0


def test_holding_held_counts_against_another_holding():
    from src.application.market_analysis.judgement import sector_check
    from src.domain.market_analysis.sector import SectorInfo

    sk = SectorInfo(
        "지주회사",
        None,
        "kis+dart",
        "ksic",
        "kospi",
        refined_from="금융",
        rule="holding",
    )
    setting = dataclasses.replace(SETTING, max_same_sector=1)
    reasons, record = sector_check(sk, _held("지주회사", "금융"), setting)
    assert record["held_same"] == 1
    assert reasons == ("SECTOR_LIMIT(지주회사 1>=1)",)
    assert (record["refined_from"], record["rule"]) == ("금융", "holding")


def test_unrefined_sector_record_has_no_refinement_keys():
    from src.application.market_analysis.judgement import sector_check
    from src.domain.market_analysis.sector import SectorInfo

    _, record = sector_check(
        SectorInfo("전기·전자", "0013", "kis", "mid", "kospi"), [], SETTING
    )
    assert "refined_from" not in record and "rule" not in record


# ── ma-missing-price-levels §8.3 — 서버 가격 후보 (J1~J9) ──

from src.domain.market_analysis.level_candidates import LevelBar  # noqa: E402

NO_TARGET = ENTER_V2.replace('"target_price": 12000', '"target_price": null')


def _lc_bars(peak: int | None) -> tuple[LevelBar, ...]:
    """현재가 10,000 기준 — peak 가 있으면 01-04 가 고점. 저점은 없다(저가 동일)."""
    highs = [9700, 9800, 9900, peak or 9950, 9900, 9800, 9700, 9600, 9500]
    return tuple(
        LevelBar(f"2026-01-{i + 1:02d}", D(h), D(9400)) for i, h in enumerate(highs)
    )


async def _run_lc(mode, peak=11000, answer=NO_TARGET, quote_fail=False):
    setting = dataclasses.replace(SETTING, level_candidates_mode=mode)
    judge, runner, positions, decisions, tools = _judge(answer=answer)
    if quote_fail:
        tools.fail.add("get_quote")
    result = dataclasses.replace(_v2_result(), level_bars=_lc_bars(peak))
    await judge(_v2_target(), result, setting, "r")
    return decisions.rows[0], positions, runner


async def test_lc_j1_off_records_nothing():
    d, positions, _ = await _run_lc("off")
    assert "level_candidates" not in d.gate
    assert "PRICE_LEVELS_MISSING" in d.gate["reasons"]
    assert d.target_price is None and positions.rows == {}


async def test_lc_j2_shadow_records_without_changing_the_decision():
    off_d, _, _ = await _run_lc("off")
    d, positions, _ = await _run_lc("shadow")
    rec = d.gate["level_candidates"]
    assert rec["mode"] == "shadow" and rec["missing"] == "target_only"
    assert rec["resistances"] == [
        {"price": "11000", "date": "2026-01-04", "pct": "10.00"}
    ]
    assert rec["fill"] == {"target": "11000", "stop": None}
    assert (rec["rr"], rec["stop_pct"]) == ("2.00", "5.00")
    assert (rec["reasons"], rec["price_ok"], rec["would_pass"]) == ([], True, True)
    assert rec["applied"] is False and rec["no_candidate"] == []
    assert (d.decision, d.gate["passed"], d.gate["reasons"], d.target_price) == (
        off_d.decision,
        off_d.gate["passed"],
        off_d.gate["reasons"],
        None,
    )
    assert positions.rows == {}


async def test_lc_j3_live_fill_below_min_rr_changes_the_reason():
    d, positions, _ = await _run_lc("live", peak=10500)
    reasons = d.gate["reasons"]
    assert any(r.startswith("RR_BELOW_MIN") for r in reasons)
    assert "PRICE_LEVELS_MISSING" not in reasons
    assert d.target_price == D("10500") and d.decision != "enter"
    rec = d.gate["level_candidates"]
    assert rec["applied"] is True and rec["reasons"] == ["RR_BELOW_MIN"]
    assert rec["price_ok"] is False and positions.rows == {}
    assert d.gate["levels"]["missing"] == "target_only"  # 진단은 판단의 원래 값


async def test_lc_j4_live_fill_that_passes_opens_the_position():
    d, positions, _ = await _run_lc("live")
    assert d.decision == "enter" and d.target_price == D("11000")
    (pos,) = positions.rows.values()
    assert pos["target_price"] == D("11000") and pos["stop_loss"] == D("9500")


async def test_lc_j5_live_keeps_the_values_the_judge_chose():
    d, _, _ = await _run_lc("live", answer=ENTER_V2)
    rec = d.gate["level_candidates"]
    assert (d.target_price, d.stop_loss) == (D("12000"), D("9500"))
    assert rec["fill"] is None and rec["applied"] is False
    assert rec["missing"] == "none" and rec["would_pass"] is None


async def test_lc_j6_live_without_a_candidate_adds_the_reason():
    d, _, _ = await _run_lc("live", peak=None)
    reasons = d.gate["reasons"]
    assert "PRICE_LEVELS_MISSING" in reasons and "NO_RESISTANCE_ABOVE" in reasons
    assert d.gate["level_candidates"]["no_candidate"] == ["NO_RESISTANCE_ABOVE"]
    shadow_d, _, _ = await _run_lc("shadow", peak=None)
    assert "NO_RESISTANCE_ABOVE" not in shadow_d.gate["reasons"]


async def test_lc_j7_check_error_is_recorded_and_the_judgement_stays(monkeypatch):
    import src.application.market_analysis.judgement as judgement_module

    def boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(judgement_module, "check_level_candidates", boom)
    d, _, _ = await _run_lc("live")
    assert d.gate["level_candidates"] == {"mode": "live", "error": "판정 실패"}
    assert "PRICE_LEVELS_MISSING" in d.gate["reasons"] and d.target_price is None


async def test_lc_j8_quote_failure_records_nothing():
    d, _, _ = await _run_lc("shadow", quote_fail=True)
    assert "level_candidates" not in d.gate
    assert "QUOTE_UNAVAILABLE" in d.skip_reason


async def test_lc_j9_the_judge_input_is_the_same_in_every_mode():
    contexts = [
        (await _run_lc(mode))[2].runs[0]["reference_context"]
        for mode in ("off", "shadow", "live")
    ]
    assert contexts[0] == contexts[1] == contexts[2]
