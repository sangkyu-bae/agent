"""설정 검증 (design §5.2)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.setting_validation import SettingValidationPolicy

BASE = MarketAnalysisSetting.defaults()


def _errors(**changes):
    return SettingValidationPolicy.validate(dataclasses.replace(BASE, **changes))


def test_defaults_are_valid():
    assert _errors() == {}


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"round_times": ()}, "round_times"),
        ({"round_times": tuple(f"1{i}:00" for i in range(7))}, "round_times"),
        ({"round_times": ("25:00",)}, "round_times"),
        ({"round_times": ("9:00",)}, "round_times"),
        ({"round_times": ("10:00", "10:00")}, "round_times"),
        ({"max_per_round": 0}, "max_per_round"),
        ({"max_per_day": 201}, "max_per_day"),
        ({"max_per_round": 60, "max_per_day": 50}, "max_per_round"),
        ({"max_concurrent_stocks": 9}, "max_concurrent_stocks"),
        ({"max_concurrent_runs": 0}, "max_concurrent_runs"),
        ({"slot_count": 21}, "slot_count"),
        ({"signal_rules": ()}, "signal_rules"),
        ({"signal_rules": ("ma_cross", "moon_phase")}, "signal_rules"),
        ({"ranking_kinds": ("hot",)}, "ranking_kinds"),
        ({"ranking_kinds": (), "condition_seqs": ()}, "ranking_kinds"),
        ({"min_score_by_regime": {"bull": 6}}, "min_score_by_regime"),
        (
            {"min_score_by_regime": {**BASE.min_score_by_regime, "bear": 11}},
            "min_score_by_regime",
        ),
        ({"min_rr": Decimal("0.1")}, "min_rr"),
        ({"min_stop_pct": Decimal("8"), "max_stop_pct": Decimal("7")}, "min_stop_pct"),
        # ma-judgement-criteria §3.2
        ({"max_same_sector": 0}, "max_same_sector"),
        ({"max_same_sector": 21}, "max_same_sector"),
        ({"max_sector_ratio": Decimal("0.05")}, "max_sector_ratio"),
        ({"max_sector_ratio": Decimal("1.5")}, "max_sector_ratio"),
        ({"sector_ratio_min_positions": 0}, "sector_ratio_min_positions"),
        ({"min_momentum_by_regime": {"bull": 1}}, "min_momentum_by_regime"),
        (
            {"min_momentum_by_regime": {**BASE.min_momentum_by_regime, "bear": 6}},
            "min_momentum_by_regime",
        ),
        ({"judgement_params": {"volume_surge": "abc"}}, "judgement_params"),
        ({"judgement_params": {"moon": 1}}, "judgement_params"),
        ({"trail_activation_pct": Decimal("-1")}, "trail_activation_pct"),
        ({"trail_pct_bull": Decimal("0")}, "trail_pct_bull"),
        ({"trail_pct_other": Decimal("51")}, "trail_pct_other"),
        ({"trend_exit_down_days": 1}, "trend_exit_down_days"),
        ({"trend_exit_down_days": 11}, "trend_exit_down_days"),
        ({"late_exit_time": "2pm"}, "late_exit_time"),
        # ma-regime-price-limits §5.5
        ({"min_rr_by_regime": {"moon": Decimal("2")}}, "min_rr_by_regime"),
        ({"min_rr_by_regime": {"bear": Decimal("0.1")}}, "min_rr_by_regime"),
        ({"min_rr_by_regime": {"bear": Decimal("11")}}, "min_rr_by_regime"),
        ({"max_stop_pct_by_regime": {"moon": Decimal("5")}}, "max_stop_pct_by_regime"),
        ({"max_stop_pct_by_regime": {"bull": Decimal("31")}}, "max_stop_pct_by_regime"),
        (
            {"max_stop_pct_by_regime": {"bull": Decimal("1.5")}},
            "max_stop_pct_by_regime",
        ),
    ],
)
def test_invalid_values_are_reported_per_field(changes, field):
    errors = _errors(**changes)
    assert field in errors and errors[field]


def test_condition_search_alone_is_enough():
    assert _errors(ranking_kinds=(), condition_seqs=("0",)) == {}


def test_moon_phase_message_names_the_rule():
    assert "moon_phase" in _errors(signal_rules=("moon_phase",))["signal_rules"]


def test_judgement_params_with_known_keys_are_valid():
    assert _errors(judgement_params={"volume_surge": "2.5", "smart_days": 4}) == {}


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"macro_mode": "on"}, "macro_mode"),
        ({"macro_bars": 4}, "macro_bars"),
        ({"macro_bars": 61}, "macro_bars"),
        ({"macro_top_n": -1}, "macro_top_n"),
        ({"macro_bottom_n": 11}, "macro_bottom_n"),
        ({"macro_basis": "mean"}, "macro_basis"),
    ],
)
def test_macro_brief_values_are_checked(changes, field):
    """macro-sector-brief design §4.2."""
    assert field in _errors(**changes)


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_macro_modes_are_valid(mode):
    assert _errors(macro_mode=mode, macro_top_n=0, macro_bottom_n=10) == {}


# ma-industry-f2 §3.5 — 재무 건전성 서버 판정 모드


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_industry_f2_modes_are_valid(mode):
    assert _errors(industry_f2_mode=mode) == {}


def test_unknown_industry_f2_mode_is_rejected():
    assert "industry_f2_mode" in _errors(industry_f2_mode="on")


def test_max_debt_ratio_is_a_known_judgement_param():
    assert _errors(judgement_params={"max_debt_ratio_pct": 250}) == {}


# ma-reentry-guard §3.3 — 재진입 냉각 모드


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_reentry_modes_are_valid(mode):
    assert _errors(reentry_mode=mode) == {}


def test_unknown_reentry_mode_is_rejected():
    assert "reentry_mode" in _errors(reentry_mode="on")


def test_reentry_params_out_of_range_are_rejected():
    assert "judgement_params" in _errors(judgement_params={"reentry_cooldown_days": 0})


# ma-fundamental-gate §3.3 — 약세장 재무 게이트 모드


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_fundamental_gate_modes_are_valid(mode):
    assert _errors(fundamental_gate_mode=mode) == {}


def test_unknown_fundamental_gate_mode_is_rejected():
    assert "fundamental_gate_mode" in _errors(fundamental_gate_mode="on")


def test_fundamental_max_fails_out_of_range_is_rejected():
    assert "judgement_params" in _errors(
        judgement_params={"fundamental_max_fails_bear": 5}
    )


# ma-journal-recall §3.3 — 과거 거래 주입 모드 (on 은 live 가 아님)


@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
def test_journal_recall_modes_are_valid(mode):
    assert _errors(journal_recall_mode=mode) == {}


def test_live_is_not_a_journal_recall_mode():
    assert "journal_recall_mode" in _errors(journal_recall_mode="live")


# ma-correlation-guard §3.3 — 보유 종목 동반 등락 게이트 모드


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_correlation_modes_are_valid(mode):
    assert _errors(correlation_mode=mode) == {}


def test_unknown_correlation_mode_is_rejected():
    assert "correlation_mode" in _errors(correlation_mode="on")


def test_correlation_threshold_out_of_range_is_rejected():
    assert "judgement_params" in _errors(
        judgement_params={"correlation_threshold": "0.99"}
    )


# ma-distribution-days §3.3 — 시장 분산일 게이트 모드


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_distribution_modes_are_valid(mode):
    assert _errors(distribution_mode=mode) == {}


def test_unknown_distribution_mode_is_rejected():
    assert "distribution_mode" in _errors(distribution_mode="on")


def test_distribution_threshold_out_of_range_is_rejected():
    assert "judgement_params" in _errors(
        judgement_params={"distribution_threshold": 16}
    )


def test_l3_regime_price_overrides_in_range_are_valid():
    assert (
        _errors(
            min_rr_by_regime={"bear": Decimal("2.5"), "strong_bear": Decimal("3")},
            max_stop_pct_by_regime={"strong_bull": Decimal("9")},
        )
        == {}
    )


# ma-server-f1-f3 §3.3 — F1·F3 서버 판정 모드 · ROE 문턱


def test_fundamental_server_mode_defaults_to_shadow():
    assert MarketAnalysisSetting.defaults().fundamental_server_mode == "shadow"


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_fundamental_server_modes_are_valid(mode):
    assert _errors(fundamental_server_mode=mode) == {}


def test_unknown_fundamental_server_mode_is_rejected():
    assert "fundamental_server_mode" in _errors(fundamental_server_mode="on")


@pytest.mark.parametrize("roe", [-1, 101])
def test_min_roe_pct_out_of_range_is_rejected(roe):
    assert "judgement_params" in _errors(judgement_params={"min_roe_pct": roe})


# ma-position-sizing §3.2 — 진입 비중 축소 모드 · 축소 비중 · 경계 점수 여유


def test_position_sizing_defaults():
    s = MarketAnalysisSetting.defaults()
    assert (s.position_sizing_mode, s.reduced_slot_weight, s.sizing_score_margin) == (
        "shadow",
        Decimal("0.50"),
        0,
    )


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_position_sizing_modes_are_valid(mode):
    assert _errors(position_sizing_mode=mode) == {}


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"position_sizing_mode": "on"}, "position_sizing_mode"),
        ({"reduced_slot_weight": Decimal("0.09")}, "reduced_slot_weight"),
        ({"reduced_slot_weight": Decimal("1.01")}, "reduced_slot_weight"),
        ({"sizing_score_margin": -1}, "sizing_score_margin"),
        ({"sizing_score_margin": 3}, "sizing_score_margin"),
    ],
)
def test_t6_position_sizing_values_out_of_range_are_rejected(changes, field):
    assert field in _errors(**changes)


@pytest.mark.parametrize("weight", ["0.10", "1.00"])
def test_reduced_slot_weight_bounds_are_valid(weight):
    assert _errors(reduced_slot_weight=Decimal(weight)) == {}


def test_reduced_slot_weight_with_three_decimals_is_rejected():
    errors = _errors(reduced_slot_weight=Decimal("0.555"))
    assert errors["reduced_slot_weight"] == "소수 둘째 자리까지 입력합니다"


# ma-extra-confirmation §3.2 — 약세 체제 추가 확인 모드 · 체제별 필요 개수


def test_extra_confirmation_defaults():
    s = MarketAnalysisSetting.defaults()
    assert s.extra_confirmation_mode == "shadow"
    assert s.extra_confirmation_by_regime == {
        "strong_bull": 0,
        "bull": 0,
        "neutral": 0,
        "bear": 1,
        "strong_bear": 1,
    }


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_extra_confirmation_modes_are_valid(mode):
    assert _errors(extra_confirmation_mode=mode) == {}


def test_unknown_extra_confirmation_mode_is_rejected():
    assert "extra_confirmation_mode" in _errors(extra_confirmation_mode="on")


@pytest.mark.parametrize("by_regime", [{"bear": 3}, {"bear": -1}, {"crash": 1}])
def test_extra_confirmation_by_regime_out_of_range_is_rejected(by_regime):
    assert "extra_confirmation_by_regime" in _errors(
        extra_confirmation_by_regime=by_regime
    )


def test_extra_confirmation_by_regime_subset_is_valid():
    assert _errors(extra_confirmation_by_regime={"bear": 2}) == {}


# ma-missing-price-levels §4.2 — 서버 가격 후보 모드


def test_level_candidates_default_is_shadow():
    assert MarketAnalysisSetting.defaults().level_candidates_mode == "shadow"


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_level_candidates_modes_are_valid(mode):
    assert _errors(level_candidates_mode=mode) == {}


def test_unknown_level_candidates_mode_is_rejected():
    assert "level_candidates_mode" in _errors(level_candidates_mode="on")


# ma-high-position §3.2 — 고점 대비 위치 모드 · 체제별 기준 · 최소 봉 수 (S2)


def test_high_position_defaults():
    s = MarketAnalysisSetting.defaults()
    assert s.high_position_mode == "shadow"
    assert s.high_position_by_regime == {
        "neutral": Decimal("70"),
        "bear": Decimal("70"),
        "strong_bear": Decimal("70"),
    }


@pytest.mark.parametrize(("mode", "ok"), [("off", 1), ("live", 1), ("on", 0)])
def test_high_position_mode(mode, ok):
    assert ("high_position_mode" not in _errors(high_position_mode=mode)) is bool(ok)


@pytest.mark.parametrize(
    ("by_regime", "ok"),
    [
        ({}, True),  # 모든 체제에서 판정 안 함
        ({"bull": Decimal("30")}, True),
        ({"bull": Decimal("95")}, True),
        ({"bull": Decimal("29")}, False),
        ({"bull": Decimal("96")}, False),
        ({"crash": Decimal("70")}, False),
    ],
)
def test_high_position_by_regime(by_regime, ok):
    errors = _errors(high_position_by_regime=by_regime)
    assert ("high_position_by_regime" not in errors) is ok


@pytest.mark.parametrize(("bars", "ok"), [(59, 0), (60, 1), (250, 1), (251, 0)])
def test_high_position_min_bars(bars, ok):
    errors = _errors(judgement_params={"high_position_min_bars": bars})
    assert ("judgement_params" not in errors) is bool(ok)
