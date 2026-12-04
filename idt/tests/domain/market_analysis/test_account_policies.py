"""가상 계좌 결정론 정책 — 체제 · 진입 게이트 · 청산 · 성과 (design §6, U1~U5)."""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal

import pytest
from src.domain.market_analysis.account import (
    BuyVerdict,
    EntryGatePolicy,
    ExitInput,
    ExitPolicy,
    ExitReason,
    PerformancePolicy,
    RegimePolicy,
    StopRatchet,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

D = Decimal
SETTING = MarketAnalysisSetting.defaults()


# ── 체제 (U5) ──────────────────────────────────────────────────────────────


def _closes(base: float, last20_step: float, n: int = 80) -> list[Decimal]:
    """n 개 종가 — 앞부분은 base 근처, 마지막 20봉은 step 씩 변한다."""
    values = [D(str(base))] * (n - 20)
    values += [D(str(base + last20_step * (i + 1))) for i in range(20)]
    return values


def test_regime_insufficient_bars_is_neutral():
    result = RegimePolicy.decide([D("100")] * 59)
    assert result.regime is Regime.NEUTRAL and result.insufficient is True


def test_regime_strong_bull_and_strong_bear():
    up = RegimePolicy.decide(_closes(100, 0.5))  # +10% in 20 bars, C > MA20 > MA60
    assert up.regime is Regime.STRONG_BULL and up.r20 is not None and up.r20 >= D("5")
    down = RegimePolicy.decide(_closes(100, -0.5))
    assert down.regime is Regime.STRONG_BEAR


def _tail(a: str, b: str, c: str) -> list[Decimal]:
    """60봉: 앞 40봉 a, 다음 19봉 b, 마지막 c.
    closes[-21] = a 라 R20 = c/a − 1, MA20 = (19b + c)/20, MA60 = (40a + 19b + c)/60."""
    return [D(a)] * 40 + [D(b)] * 19 + [D(c)]


@pytest.mark.parametrize(
    ("closes", "expected", "why"),
    [
        # R20 = +5% 정확히 — 강세 기준은 이상(>=)
        (_tail("100", "104", "105"), Regime.STRONG_BULL, "R20=+5 경계"),
        (_tail("100", "104", "104.99"), Regime.BULL, "R20=+4.99"),
        # R20 = −5% 정확히 — 강약세 기준은 이하(<=)
        (_tail("100", "96", "95"), Regime.STRONG_BEAR, "R20=-5 경계"),
        (_tail("100", "96", "95.01"), Regime.BEAR, "R20=-4.99"),
        # C = MA20 — 위도 아래도 아니라 중립(R20 +3% 여도)
        (_tail("100", "103", "103"), Regime.NEUTRAL, "C=MA20"),
        # MA20 = MA60, C 위 — 강세는 MA20 > MA60 엄격이라 강세 아님, 상승(>=)
        (_tail("100", "99", "119"), Regime.BULL, "MA20=MA60, C>MA20, R20=+19"),
        # MA20 = MA60, C 아래 — 하락은 MA20 < MA60 엄격이라 중립
        (_tail("100", "101", "81"), Regime.NEUTRAL, "MA20=MA60, C<MA20, R20=-19"),
    ],
)
def test_regime_boundaries_u5(closes, expected, why):
    """G5 — Design §13.2 U5 경계값 (기존엔 봉 부족·5단계 일반값만)."""
    assert RegimePolicy.decide(closes).regime is expected, why


def test_regime_boundary_fixture_values_are_exact():
    r = RegimePolicy.decide(_tail("100", "99", "119"))
    assert (r.ma20, r.ma60, r.r20) == (D("100.00"), D("100.00"), D("19.00"))


def test_regime_bull_bear_neutral():
    assert RegimePolicy.decide(_closes(100, 0.1)).regime is Regime.BULL  # +2%
    assert RegimePolicy.decide(_closes(100, -0.1)).regime is Regime.BEAR
    flat = [D("100")] * 80
    assert RegimePolicy.decide(flat).regime is Regime.NEUTRAL


# ── 진입 게이트 (U1~U3) ─────────────────────────────────────────────────────


def _buy(**kw) -> BuyVerdict:
    base = dict(
        score=8,
        decision="enter",
        target_price=D("10800"),
        stop_loss=D("9500"),
        investment_period="단기",
        rationale="근거",
        skip_reason=None,
    )
    base.update(kw)
    return BuyVerdict(**base)


def _gate(
    verdict,
    price=D("10000"),
    regime=Regime.BULL,
    open_count=0,
    held=False,
    provisional=False,
    setting=SETTING,
):
    return EntryGatePolicy.check(
        verdict,
        price=price,
        regime=regime,
        setting=setting,
        open_positions=open_count,
        already_held=held,
        provisional=provisional,
    )


def test_gate_passes_when_everything_fits():
    r = _gate(_buy(target_price=D("12000")))  # stop 5%, RR 4.0
    assert r.passed and r.reasons == ()
    assert r.rr == D("4.00") and r.stop_pct == D("5.00")


def test_u1_score_below_regime_minimum():
    r = _gate(_buy(score=6, target_price=D("12000")), regime=Regime.BEAR)
    assert not r.passed and "SCORE_BELOW_MIN(6<7, bear)" in r.reasons


def test_u2_rr_below_minimum():
    r = _gate(_buy())  # stop 5%, RR (10800-10000)/(10000-9500)=1.6
    assert not r.passed and "RR_BELOW_MIN(1.60<2.00)" in r.reasons


def test_u3_no_slot():
    r = _gate(_buy(target_price=D("12000")), open_count=10)
    assert not r.passed and "NO_SLOT" in r.reasons


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"decision": "skip"}, "DECISION_SKIP"),
        ({"target_price": None}, "PRICE_LEVELS_MISSING"),
        ({"stop_loss": D("10100")}, "LEVELS_INVALID"),
        (
            {"stop_loss": D("9000"), "target_price": D("13000")},
            "STOP_TOO_WIDE(10.00>7.00)",
        ),
        (
            {"stop_loss": D("9950"), "target_price": D("12000")},
            "STOP_TOO_TIGHT(0.50<2.00)",
        ),
    ],
)
def test_gate_reasons(kwargs, reason):
    r = _gate(_buy(**kwargs))
    assert not r.passed and reason in r.reasons


def test_gate_collects_every_reason_and_blocks_held_and_intraday_off():
    setting = dataclasses.replace(SETTING, intraday_entry_allowed=False)
    r = _gate(
        _buy(score=1, target_price=D("12000")),
        held=True,
        provisional=True,
        setting=setting,
        open_count=10,
    )
    assert {"ALREADY_HELD", "INTRADAY_ENTRY_OFF", "NO_SLOT"} <= set(r.reasons)
    assert any(x.startswith("SCORE_BELOW_MIN") for x in r.reasons)


# ── 청산 (U4) ──────────────────────────────────────────────────────────────


def test_profit_rate_and_holding_days():
    assert PerformancePolicy.profit_rate(D("10000"), D("10550")) == D("5.5000")
    assert PerformancePolicy.profit_rate(D("10000"), D("9500")) == D("-5.0000")
    assert (
        PerformancePolicy.holding_days(
            datetime(2026, 11, 20, 1), datetime(2026, 11, 26, 9)
        )
        == 6
    )


def test_performance_summary():
    closed = [(D("5.0"), D("1")), (D("-2.0"), D("1")), (D("3.0"), D("0.5"))]
    s = PerformancePolicy.summary(closed, slot_count=10, holding_days=[2, 4, 6])
    assert s.closed == 3 and s.wins == 2
    assert s.win_rate == D("66.67")
    assert s.realized_cum_rate == D("0.4500")  # (5 - 2 + 1.5) / 10
    assert s.avg_profit_rate == D("2.0000") and s.avg_holding_days == D("4.0")
    empty = PerformancePolicy.summary([], slot_count=10, holding_days=[])
    assert (empty.closed, empty.win_rate, empty.realized_cum_rate) == (
        0,
        D("0"),
        D("0"),
    )


# ── ma-judgement-criteria §5.3 — 진입 게이트 추가 사유 ─────────────────────


def _gate_v2(**kw):
    base = dict(
        price=D("10000"),
        regime=Regime.BULL,
        setting=SETTING,
        open_positions=0,
        already_held=False,
        provisional=False,
    )
    base.update(kw)
    return EntryGatePolicy.check(_buy(target_price=D("12000")), **base)


def test_v2_defaults_keep_the_old_behaviour():
    assert _gate_v2().passed


def test_momentum_below_the_regime_minimum_is_blocked():
    r = _gate_v2(momentum_count=1, regime=Regime.BEAR)
    assert not r.passed and "MOMENTUM_BELOW_MIN(1<2, bear)" in r.reasons
    assert _gate_v2(momentum_count=1, regime=Regime.BULL).passed


def test_trend_gate_hit_is_blocked_but_unknown_is_not():
    assert "TREND_GATE" in _gate_v2(trend_gate_hit=True).reasons
    assert _gate_v2(trend_gate_hit=None).passed
    assert _gate_v2(trend_gate_hit=False).passed


def test_sector_reasons_are_added_as_given():
    r = _gate_v2(sector_reasons=("SECTOR_LIMIT(전기·전자 3>=3)",))
    assert not r.passed and r.reasons == ("SECTOR_LIMIT(전기·전자 3>=3)",)


def test_g1_extra_reasons_default_keeps_result():
    """G1 — 인자 없이 부르면 기존 결과와 같다 (ma-fundamental-gate §3.6 이름 변경)."""
    assert _gate_v2() == _gate_v2(extra_reasons=())


def test_g1_extra_reasons_are_added_last():
    reason = "RECENT_LOSS_EXIT(1회, 마지막 2026-11-26, 11일 남음)"
    r = _gate_v2(
        sector_reasons=("SECTOR_LIMIT(전기·전자 3>=3)",), extra_reasons=(reason,)
    )
    assert not r.passed
    assert r.reasons == ("SECTOR_LIMIT(전기·전자 3>=3)", reason)


# ── ma-judgement-criteria §5.4 — 청산 v2 (목표가는 마일스톤) ───────────────


def _exit(**kw):
    base = dict(
        price=D("10000"),
        entry_price=D("10000"),
        stop_loss=D("9500"),
        peak_price=D("10000"),
        regime=Regime.BULL,
        late_round=True,
        trend_weak=False,
    )
    base.update(kw)
    return ExitPolicy.decide(ExitInput(**base), SETTING)


def test_stop_is_checked_in_every_round():
    assert _exit(price=D("9500"), late_round=False) is ExitReason.STOP


def test_reaching_the_target_is_not_an_exit():
    assert _exit(price=D("13000"), peak_price=D("13000")) is None
    assert ExitPolicy.target_reached(price=D("12000"), target=D("12000")) is True
    assert ExitPolicy.target_reached(price=D("11999"), target=D("12000")) is False


def test_trailing_is_inactive_until_the_peak_clears_the_activation_gain():
    # 고점 +4% 만 — 활성 전이라 고점 대비 -5% 여도 청산 아님
    assert _exit(peak_price=D("10400"), price=D("9800")) is None


def test_trailing_uses_the_wider_band_in_bull_regimes():
    # 고점 11000(+10%) · 상승 체제 8% → 10120 이하에서 청산
    assert _exit(peak_price=D("11000"), price=D("10121")) is None
    assert _exit(peak_price=D("11000"), price=D("10120")) is ExitReason.TRAIL


def test_trailing_uses_the_tighter_band_otherwise():
    # 그 외 체제 5% → 10450 이하
    assert (
        _exit(peak_price=D("11000"), price=D("10450"), regime=Regime.NEUTRAL)
        is ExitReason.TRAIL
    )
    assert _exit(peak_price=D("11000"), price=D("10451"), regime=Regime.BEAR) is None


def test_trailing_and_trend_wait_for_a_late_round():
    assert _exit(peak_price=D("11000"), price=D("10000"), late_round=False) is None
    assert _exit(trend_weak=True, late_round=False) is None
    assert _exit(trend_weak=True) is ExitReason.TREND


def test_stop_wins_over_trailing():
    assert _exit(peak_price=D("11000"), price=D("9400")) is ExitReason.STOP


@pytest.mark.parametrize(
    ("old", "new", "price", "expected"),
    [
        (D("9500"), D("9800"), D("10000"), D("9800")),  # 올림
        (D("9500"), D("9300"), D("10000"), D("9500")),  # 내림 거부
        (D("9500"), D("10000"), D("10000"), D("9500")),  # 현재가 이상 거부
        (D("9500"), None, D("10000"), D("9500")),
    ],
)
def test_stop_ratchet_only_moves_up_and_stays_below_price(old, new, price, expected):
    assert StopRatchet.apply(old, new, price=price) == expected


def _trend(closes, volumes, avg=D("1000"), ma20=D("10000"), days=3):
    return ExitPolicy.trend_weakening(
        [D(str(c)) for c in closes],
        [int(v) for v in volumes],
        avg_volume20=avg,
        ma20=ma20,
        down_days=days,
    )


def test_trend_weakening_needs_consecutive_falls_with_volume_below_ma20():
    # 진입일 10000 → 3일 연속 하락, 거래량 평균 ≥ 20일 평균, 종가 < MA20
    assert _trend([10000, 9900, 9800, 9700], [900, 1200, 1100, 1000]) is True


def test_trend_weakening_false_cases():
    assert (
        _trend([10000, 9900, 9950, 9700], [0, 1500, 1500, 1500]) is False
    )  # 연속 아님
    assert _trend([10000, 9900, 9800, 9700], [0, 500, 500, 500]) is False  # 거래량 부족
    assert (
        _trend([10000, 9900, 9800, 9700], [0, 1500, 1500, 1500], ma20=D("9600"))
        is False
    )  # 20일선 위


def test_trend_weakening_without_enough_bars_since_entry_is_unknown():
    assert _trend([10000, 9900], [0, 1500]) is None
    assert _trend([10000, 9900, 9800, 9700], [0, 1500, 1500, 1500], ma20=None) is None


# ── macro-sector-brief §3.3 — 점수 보정 (D9·D10) ─────────────────────────────


def test_d9_zero_adjustment_keeps_the_old_result():
    verdict = _buy(score=6, target_price=D("12000"))
    old = _gate(verdict, regime=Regime.BEAR)
    new = EntryGatePolicy.check(
        verdict,
        price=D("10000"),
        regime=Regime.BEAR,
        setting=SETTING,
        open_positions=0,
        already_held=False,
        provisional=False,
        score_adjustment=0,
    )
    assert new == old
    assert "SCORE_BELOW_MIN(6<7, bear)" in new.reasons


def _adjusted(score, adjustment, regime=Regime.BEAR):
    return EntryGatePolicy.check(
        _buy(score=score, target_price=D("12000")),
        price=D("10000"),
        regime=regime,
        setting=SETTING,
        open_positions=0,
        already_held=False,
        provisional=False,
        score_adjustment=adjustment,
    )


def test_d10_plus_one_lifts_score_over_minimum():
    assert _adjusted(6, 1).passed


def test_d10_minus_one_drops_score_below_minimum():
    r = _adjusted(7, -1)
    assert not r.passed and "SCORE_BELOW_MIN(6<7, bear)" in r.reasons


def test_d10_effective_score_is_clamped():
    strict = dataclasses.replace(
        SETTING, min_score_by_regime={**SETTING.min_score_by_regime, "bear": 10}
    )
    r = EntryGatePolicy.check(
        _buy(score=10, target_price=D("12000")),
        price=D("10000"),
        regime=Regime.BEAR,
        setting=strict,
        open_positions=0,
        already_held=False,
        provisional=False,
        score_adjustment=1,
    )
    assert r.passed
    assert "SCORE_BELOW_MIN(1<7, bear)" in _adjusted(1, -1).reasons


# ── ma-regime-price-limits §5.1 — 체제별 가격 사유 (L2) ──────────────────

REGIME_LIMITS = dataclasses.replace(
    SETTING,
    min_rr_by_regime={"strong_bear": D("2.5")},
    max_stop_pct_by_regime={"strong_bear": D("4")},
)


def test_l2_same_price_passes_default_regime_but_not_overridden_one():
    v = _buy(target_price=D("11200"))  # stop 5%, RR 2.4
    assert _gate(v, regime=Regime.BULL, setting=REGIME_LIMITS).passed
    r = _gate(v, regime=Regime.STRONG_BEAR, setting=REGIME_LIMITS)
    assert "RR_BELOW_MIN(2.40<2.50, strong_bear)" in r.reasons
    assert "STOP_TOO_WIDE(5.00>4.00, strong_bear)" in r.reasons


def test_l2_without_override_reason_strings_are_unchanged():
    r = _gate(_buy(stop_loss=D("9000")), regime=Regime.STRONG_BEAR)
    assert "RR_BELOW_MIN(0.80<2.00)" in r.reasons
    assert "STOP_TOO_WIDE(10.00>7.00)" in r.reasons
