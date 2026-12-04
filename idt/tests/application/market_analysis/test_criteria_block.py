"""판단 기준 블록 · 판단 사실 블록 (ma-judgement-criteria design §5.1).

블록의 수치는 전부 설정값과 서버 사실에서 온다. SC-7: 블록에 적힌 기준값과
EntryGatePolicy 가 읽는 값이 같아야 한다 — 같은 설정 객체로 둘을 만들어 맞춘다.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from src.application.market_analysis.criteria_block import render_criteria, render_facts
from src.domain.market_analysis.account import BuyVerdict, EntryGatePolicy
from src.domain.market_analysis.judgement_facts import (
    EvidenceStatus,
    JudgementFacts,
    JudgementParams,
)
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

D = Decimal
SETTING = MarketAnalysisSetting.defaults()
ELEC = SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")


def _facts(**kw) -> JudgementFacts:
    base = dict(
        close=D("71200"),
        ma={5: D("70300"), 20: D("68900"), 60: D("65900"), 120: D("63200")},
        ma20_slope_pct=D("0.80"),
        ma60_slope_pct=D("0.30"),
        gap_ma20_pct=D("3.34"),
        volume_ratio=D("1.40"),
        rsi14=D("58.10"),
        foreign_streak=2,
        institution_streak=4,
        smart_streak=4,
        smart_net_5d=3120,
        high_n=D("76500"),
        high_n_bars=250,
        near_high_pct=D("93.07"),
        breakout=False,
        sector_change_20d=D("6.20"),
        board_change_20d=D("2.10"),
        sector_above_ma20=True,
        provisional=False,
        status={
            "daily": EvidenceStatus.OK,
            "indicators": EvidenceStatus.OK,
            "investor": EvidenceStatus.OK,
            "sector_index": EvidenceStatus.OK,
            "board_index": EvidenceStatus.OK,
        },
    )
    base.update(kw)
    return JudgementFacts(**base)


def _block(setting=SETTING, regime=Regime.BEAR, facts=None, held=None):
    return render_criteria(
        setting,
        regime,
        _facts() if facts is None else facts,
        ELEC,
        held=["전기·전자", "전기·전자"] if held is None else held,
        params=JudgementParams(),
    )


def test_entry_conditions_come_from_the_setting_for_the_regime():
    text = _block()
    assert "현재 체제: 하락(bear)" in text
    assert "점수 ≥ 7" in text and "모멘텀 신호 ≥ 2" in text
    assert "손익비 ≥ 2.00" in text and "손절폭 2.00~7.00%" in text
    assert "같은 섹터 최대 3종목" in text


def test_score_rubric_is_included_and_price_levels_are_left_out_of_the_score():
    text = _block()
    assert "[점수 기준표]" in text
    for band in ("9~10", "7~8", "5~6", "3~4", "1~2"):
        assert band in text
    assert "최대 4점" in text  # 추세 게이트에 걸리면
    assert "손익비·손절폭은 점수에 넣지 않는다" in text


def test_server_facts_signals_gate_and_sector_holdings():
    text = _block()
    assert "[판단 사실 — 서버 계산" in text
    assert "종가 71200" in text
    assert "외국인+기관 연속 순매수 4일" in text
    assert "최근 250봉 고점 대비 93.07%" in text
    assert "업종(전기·전자) 20봉 +6.20% / 시장 +2.10%" in text
    assert "모멘텀 신호(서버 판정 2개): SMART_MONEY, SECTOR_UP" in text
    assert "추세 게이트: 통과" in text
    assert "섹터 보유: 전기·전자 2/3종목" in text


def test_trend_gate_hit_and_provisional_volume_note():
    falling = _facts(
        close=D("60000"), ma20_slope_pct=D("-1.5"), gap_ma20_pct=D("-12.9")
    )
    text = _block(facts=falling)
    assert "추세 게이트: 걸림 (점수 최대 4점)" in text
    text = _block(facts=_facts(provisional=True))
    assert "장중 미확정 봉 — VOLUME_SURGE·BREAKOUT 은 판정하지 않음" in text


def test_missing_facts_are_labelled_with_status_codes():
    facts = _facts(
        sector_change_20d=None,
        sector_above_ma20=None,
        status={"sector_index": EvidenceStatus.SOURCE_UNAVAILABLE},
    )
    text = _block(facts=facts)
    assert "업종 데이터 없음 (SOURCE_UNAVAILABLE)" in text
    assert "자료가 없다는 사실만으로 감점하지 않는다" in text


def test_unknown_sector_is_stated():
    text = render_criteria(
        SETTING,
        Regime.BULL,
        _facts(),
        SectorInfo.unknown("kosdaq"),
        held=[],
        params=JudgementParams(),
    )
    assert "섹터: 미확인 — 섹터 한도를 적용하지 않음" in text


def test_broad_sector_holdings_list_the_overlapping_names():
    """sector-broad-overlap §4.2 A-1 — 넓은 업종명은 하위 업종 보유와 함께 센다."""
    mfg = SectorInfo("제조", "0027", "kis", "large", "kospi")
    text = render_criteria(
        SETTING,
        Regime.BULL,
        _facts(),
        mfg,
        held=["전기·전자", "유통", "화학"],
        params=JudgementParams(),
    )
    assert "섹터 보유: 제조 2/3종목 (상·하위 업종 포함: 전기·전자 1, 화학 1)" in text


def test_exact_holdings_keep_the_short_line():
    """A-2 — 같은 이름만 겹치면 괄호를 붙이지 않는다."""
    text = _block(held=["전기·전자", "전기·전자", "화학"])
    assert "섹터 보유: 전기·전자 2/3종목\n" in text + "\n"
    assert "상·하위 업종 포함" not in text


def test_no_facts_at_all():
    text = render_criteria(
        SETTING, Regime.BULL, None, None, held=[], params=JudgementParams()
    )
    assert "판단 사실: 데이터 없음" in text
    assert "점수 ≥ 6" in text  # 기준은 그대로


def test_section_block_has_facts_but_no_rubric():
    text = render_facts(_facts(), ELEC, JudgementParams())
    assert "[판단 사실 — 서버 계산" in text and "SMART_MONEY" in text
    assert "[점수 기준표]" not in text and "진입 조건" not in text


# ── SC-7 지침-코드 정렬 ─────────────────────────────────────────────────────


def _verdict(score: int) -> BuyVerdict:
    return BuyVerdict(
        score=score,
        decision="enter",
        target_price=D("12000"),
        stop_loss=D("9500"),
        investment_period="단기",
        rationale="r",
        skip_reason=None,
    )


@pytest.mark.parametrize("regime", list(Regime))
def test_block_minimums_are_exactly_what_the_gate_enforces(regime):
    setting = dataclasses.replace(
        SETTING,
        min_score_by_regime={r.value: 3 + i for i, r in enumerate(Regime)},
        min_momentum_by_regime={r.value: i % 3 for i, r in enumerate(Regime)},
    )
    score = setting.min_score_by_regime[regime.value]
    momentum = setting.min_momentum_by_regime[regime.value]
    text = render_criteria(
        setting, regime, _facts(), ELEC, held=[], params=JudgementParams()
    )
    assert f"점수 ≥ {score}" in text and f"모멘텀 신호 ≥ {momentum}" in text

    def gate(s: int, m: int):
        return EntryGatePolicy.check(
            _verdict(s),
            price=D("10000"),
            regime=regime,
            setting=setting,
            open_positions=0,
            already_held=False,
            provisional=False,
            momentum_count=m,
        )

    assert gate(score, momentum).passed
    assert not gate(score - 1, momentum).passed
    if momentum > 0:
        assert not gate(score, momentum - 1).passed


def test_l4_entry_conditions_use_regime_price_limits():
    """ma-regime-price-limits §5.2."""
    import dataclasses
    from decimal import Decimal

    s = dataclasses.replace(
        SETTING,
        min_rr_by_regime={"bear": Decimal("2.5")},
        max_stop_pct_by_regime={"bear": Decimal("6")},
    )
    text = _block(setting=s)
    assert "손익비 ≥ 2.5" in text and "손절폭 2.00~6%" in text
    other = _block(setting=s, regime=Regime.BULL)
    assert "손익비 ≥ 2.00" in other and "손절폭 2.00~7.00%" in other
