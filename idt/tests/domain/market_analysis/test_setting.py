"""모듈 설정 기본값 — stock-analysis-agents design §1.3, §3.3, §5.2."""

from decimal import Decimal

from src.domain.market_analysis.setting import (
    DEFAULT_SIGNAL_RULES,
    MarketAnalysisSetting,
)


def test_defaults_match_design():
    s = MarketAnalysisSetting.defaults()
    # D6·FR-01: 자동 분석은 꺼진 채로 시작한다 — 운영자가 켠다
    assert s.enabled is False
    assert s.round_times == ("10:00", "14:00", "18:10")
    assert (s.max_per_round, s.max_per_day) == (20, 50)
    assert (s.max_concurrent_stocks, s.max_concurrent_runs) == (2, 4)
    assert s.signal_rules == DEFAULT_SIGNAL_RULES
    assert s.ranking_kinds == ("volume", "fluctuation", "volume_power")
    assert s.ranking_limit == 30
    assert s.condition_seqs == ()
    assert s.intraday_entry_allowed is True
    assert s.slot_count == 10
    assert s.min_score_by_regime == {
        "strong_bull": 5,
        "bull": 6,
        "neutral": 6,
        "bear": 7,
        "strong_bear": 8,
    }
    assert s.min_rr == Decimal("2.00")
    assert (s.min_stop_pct, s.max_stop_pct) == (Decimal("2.00"), Decimal("7.00"))
    assert s.max_principles == 10
    assert s.principle_auto_activate is False  # DD9
    assert s.run_as_user_id is None
    assert (s.kis_server_id, s.dart_server_id, s.perplexity_server_id) == (
        None,
        None,
        None,
    )


def test_default_signal_rules_are_the_seven_kis_rules():
    assert DEFAULT_SIGNAL_RULES == (
        "ma_cross",
        "rsi_threshold",
        "bollinger_break",
        "macd_cross",
        "volume_spike",
        "gap",
        "closing_strength",
    )


def test_setting_is_immutable():
    import dataclasses

    import pytest

    s = MarketAnalysisSetting.defaults()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.enabled = True  # type: ignore[misc]


def test_judgement_criteria_defaults():
    """ma-judgement-criteria design §3.2 — 섹터 한도 · 모멘텀 하한 · 청산 기본값."""
    s = MarketAnalysisSetting.defaults()
    assert s.max_same_sector == 3
    assert s.max_sector_ratio == Decimal("0.30")
    assert s.sector_ratio_min_positions == 4
    assert s.min_momentum_by_regime == {
        "strong_bull": 1,
        "bull": 1,
        "neutral": 1,
        "bear": 2,
        "strong_bear": 2,
    }
    assert s.judgement_params is None
    assert s.trail_activation_pct == Decimal("5.00")
    assert (s.trail_pct_bull, s.trail_pct_other) == (Decimal("8.00"), Decimal("5.00"))
    assert s.trend_exit_down_days == 3
    assert s.late_exit_time == "14:00"


def test_macro_brief_defaults():
    """macro-sector-brief design §3.4 — 기본 shadow, 20봉, 시장별 상위·하위 3."""
    s = MarketAnalysisSetting.defaults()
    assert (s.macro_mode, s.macro_bars, s.macro_top_n, s.macro_bottom_n) == (
        "shadow",
        20,
        3,
        3,
    )


def test_macro_basis_defaults_to_median():
    """design §12 O1 — 시장 지수가 한 업종에 끌리는 날을 피해 기본은 중앙값."""
    assert MarketAnalysisSetting.defaults().macro_basis == "median"


# ── ma-regime-price-limits §3.1 — 체제별 손익비·최대 손절폭 (L1) ──────────


def test_l1_price_limits_falls_back_to_defaults():
    import dataclasses

    s = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        min_rr_by_regime={"strong_bear": Decimal("2.5")},
        max_stop_pct_by_regime={"bull": Decimal("9")},
    )
    assert MarketAnalysisSetting.defaults().min_rr_by_regime == {}
    assert MarketAnalysisSetting.defaults().max_stop_pct_by_regime == {}
    sb = s.price_limits("strong_bear")
    assert (sb.min_rr, sb.max_stop_pct, sb.overridden) == (
        Decimal("2.5"),
        Decimal("7.00"),
        True,
    )
    bull = s.price_limits("bull")
    assert (bull.min_rr, bull.max_stop_pct, bull.overridden) == (
        Decimal("2.00"),
        Decimal("9"),
        True,
    )
    both = dataclasses.replace(
        s,
        min_rr_by_regime={"bear": Decimal("3")},
        max_stop_pct_by_regime={"bear": Decimal("5")},
    ).price_limits("bear")
    assert (both.min_rr, both.max_stop_pct, both.overridden) == (
        Decimal("3"),
        Decimal("5"),
        True,
    )
    for regime in ("neutral", None, "unknown"):
        p = s.price_limits(regime)
        assert (p.min_rr, p.max_stop_pct, p.overridden) == (
            Decimal("2.00"),
            Decimal("7.00"),
            False,
        ), regime
