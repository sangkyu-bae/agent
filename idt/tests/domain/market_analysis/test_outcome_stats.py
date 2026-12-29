"""사후 성과 집계 — ma-outcome-tracking design §3.2, §8.2 S1~S7."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.domain.market_analysis.outcome import HorizonResult, HorizonState, Reach
from src.domain.market_analysis.outcome_stats import (
    OutcomeRow,
    dedupe,
    summarize_outcomes,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

D = Decimal
SETTING = MarketAnalysisSetting.defaults()
DAY = date(2026, 12, 1)
AT = datetime(2026, 12, 1, 2)
_ids = iter(range(1, 100_000))


def _ok(ret, excess=None) -> HorizonResult:
    return HorizonResult(
        HorizonState.OK, D(str(ret)), None if excess is None else D(str(excess))
    )


def _row(ret=None, *, symbol=None, horizons=None, **kw) -> OutcomeRow:
    i = next(_ids)
    if horizons is None:
        horizons = {} if ret is None else {5: _ok(ret)}
    base = {
        "decision_id": i,
        "symbol": symbol or f"{i:06d}",
        "name": None,
        "created_at": AT,
        "price": D(100),
        "target": None,
        "stop": None,
        "decision": "skip",
        "score": 5,
        "regime": "neutral",
        "gate": {"reasons": ["SCORE_BELOW_MIN(5<6, neutral)"], "passed": False},
        "signals": ("gap",),
        "status": "tracking",
        "base_date": DAY,
        "horizons": horizons,
        "reach": None,
    }
    return OutcomeRow(**{**base, **kw})


def _sum(rows, horizon=5, regime=None):
    return summarize_outcomes(rows, horizon=horizon, setting=SETTING, regime=regime)


def _by(items, key="key"):
    return {i[key]: i for i in items}


# ── S1 중복 묶기 ───────────────────────────────────────────────────────────


def test_same_symbol_and_base_date_counts_once_s1():
    rows = [
        _row(n, symbol="A", created_at=AT + timedelta(hours=n), score=n)
        for n in (1, 3, 2)
    ]
    assert [r.score for r in dedupe(rows)] == [3]  # 마지막 판단
    overall = _sum(rows)["overall"]
    assert (overall["n"], overall["raw_n"], overall["avg"]) == (1, 3, 3.0)


def test_different_base_dates_stay_apart_s1():
    rows = [_row(1, symbol="A"), _row(2, symbol="A", base_date=date(2026, 12, 2))]
    assert len(dedupe(rows)) == 2


def test_rows_without_base_date_group_by_kst_day():
    late = datetime(2026, 12, 1, 16)  # KST 12-02 01:00
    rows = [
        _row(symbol="A", base_date=None),
        _row(symbol="A", base_date=None, created_at=AT + timedelta(hours=1)),
        _row(symbol="A", base_date=None, created_at=late),
    ]
    assert len(dedupe(rows)) == 2


# ── S2 사유 ────────────────────────────────────────────────────────────────


def _reasons(*codes):
    return {"reasons": list(codes), "passed": False}


def test_reasons_count_each_and_only_s2():
    rows = [
        _row(1, gate=_reasons("RR_BELOW_MIN(0.6<2.00)", "STOP_TOO_WIDE(9>7)")),
        _row(3, gate=_reasons("RR_BELOW_MIN(1.1<2.00)")),
        # 에이전트 보류가 같이 붙어도 규칙 사유는 하나뿐이다
        _row(5, gate=_reasons("RR_BELOW_MIN(1.2<2.00)", "DECISION_SKIP")),
    ]
    got = _by(_sum(rows)["by_reason"])
    assert (got["RR_BELOW_MIN"]["n"], got["RR_BELOW_MIN"]["only_n"]) == (3, 2)
    assert (got["STOP_TOO_WIDE"]["n"], got["STOP_TOO_WIDE"]["only_n"]) == (1, 0)
    assert (got["DECISION_SKIP"]["n"], got["DECISION_SKIP"]["only_n"]) == (1, 0)


def test_entered_rows_are_not_in_reasons():
    rows = [_row(1, decision="enter", gate=_reasons()), _row(2, gate=None)]
    out = _sum(rows)
    assert out["by_reason"] == []
    assert _by(out["by_decision"])["enter"]["n"] == 1


# ── S3 통계 값 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("n", "short"), [(19, True), (20, False)])
def test_sample_short_boundary_s3(n, short):
    assert _sum([_row(1) for _ in range(n)])["overall"]["sample_short"] is short


def test_average_median_up_rate_s3():
    out = _sum([_row(r) for r in (-2, -1, 0, 30)])["overall"]
    assert (out["avg"], out["median"], out["up_rate"]) == (6.75, -0.5, 25.0)
    assert _sum([_row(r) for r in (1, 2, 9)])["overall"]["median"] == 2.0


def test_empty_group_is_null_not_zero_s3():
    out = _sum([])["overall"]
    assert out["n"] == 0 and out["sample_short"] is True
    assert {out[k] for k in ("avg", "median", "up_rate", "excess_median")} == {None}


def test_excess_counts_only_known_rows():
    rows = [_row(horizons={5: _ok(3, 1)}), _row(horizons={5: _ok(5, 4)}), _row(1)]
    out = _sum(rows)["overall"]
    assert (out["n"], out["excess_n"], out["excess_avg"]) == (3, 2, 2.5)


# ── S4 손익비 구간 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("rr", "key"),
    [
        (None, "none"),
        ("None", "none"),
        ("-0.5", "lt_1"),
        ("0.99", "lt_1"),
        ("1", "1_1.5"),
        ("1.5", "1.5_2"),
        ("2.00", "2_3"),
        ("3", "gte_3"),
    ],
)
def test_rr_bucket_lower_bound_is_inclusive_s4(rr, key):
    got = _sum([_row(1, gate={**_reasons("X"), "rr": rr})])["by_rr"]
    assert [g["key"] for g in got] == [key]


def test_rr_and_score_keep_bucket_order():
    rows = [_row(1, gate={"rr": rr}, score=s) for rr, s in (("3", 9), (None, 10))]
    rows += [_row(1, gate={"rr": "0.1"}, score=None)]
    out = _sum(rows)
    assert [g["key"] for g in out["by_rr"]] == ["none", "lt_1", "gte_3"]
    assert [g["key"] for g in out["by_score"]] == ["none", "9", "10"]


# ── S5 판단 장치 ───────────────────────────────────────────────────────────


def test_devices_compare_blocked_and_clear_s5():
    def gate(record):
        return {"reasons": [], "distribution": record}

    rows = [
        _row(-4, gate=gate({"would_block": True})),
        _row(2, gate=gate({"would_block": False})),
        _row(8, gate=gate({"error": "지수 봉 부족"})),
        _row(9, gate={"reasons": []}),
        _row(9, gate=None),
    ]
    devices = _by(_sum(rows)["devices"], "id")
    assert set(devices) == {
        "reentry",
        "fundamental_gate",
        "correlation",
        "distribution",
        "extra_confirmation",
        "high_position",
    }
    d = devices["distribution"]
    assert (d["blocked"]["n"], d["blocked"]["avg"]) == (1, -4.0)
    assert (d["clear"]["n"], d["clear"]["avg"]) == (1, 2.0)
    assert d["mode"] == SETTING.distribution_mode


# ── S6 놓친 기회·회피한 손실 ───────────────────────────────────────────────


def test_missed_and_avoided_s6():
    rows = [_row(n) for n in (1, 2, 3, 4, 5, 6, -1, -9, 0)]
    long = _row(horizons={5: _ok(-50), 10: _ok(40, 30)})
    entered = _row(99, decision="enter")
    out = _sum([*rows, long, entered])
    assert [m["return_pct"] for m in out["missed"]] == [40.0, 6.0, 5.0, 4.0, 3.0]
    top = out["missed"][0]
    assert (top["horizon"], top["excess_pct"]) == (10, 30.0)
    assert top["reasons"] == ["SCORE_BELOW_MIN"]
    assert [a["return_pct"] for a in out["avoided"]] == [-9.0, -1.0]


# ── S7 건수 ────────────────────────────────────────────────────────────────


def test_coverage_adds_up_s7():
    rows = [
        _row(1),
        _row(horizons={5: HorizonResult(HorizonState.HALTED)}),
        _row(),
        _row(status=None, base_date=None),
        _row(status="excluded"),
        _row(price=None),
        _row(1, symbol="A"),
        _row(2, symbol="A"),
    ]
    c = _sum(rows)["coverage"]
    assert c == {
        "decisions": 8,
        "no_price": 1,
        "deduped": 6,
        "measured": 2,
        "waiting": 2,
        "halted": 1,
        "excluded": 1,
    }


def test_regime_filter_keeps_regime_choices():
    rows = [_row(1), _row(2, regime="bear"), _row(3, regime=None)]
    out = _sum(rows, regime="bear")
    assert out["overall"]["n"] == 1
    assert {g["key"] for g in out["by_regime"]} == {"neutral", "bear", "unknown"}


def test_reach_counts_separate_waiting_from_no_levels():
    levels = {"target": D(110), "stop": D(90)}
    rows = [
        _row(1, reach=Reach.TARGET, **levels),
        _row(1, reach=Reach.STOP, **levels),
        _row(1, **levels),
        _row(1),
    ]
    assert _sum(rows)["reach"] == {
        "target": 1,
        "stop": 1,
        "both": 0,
        "none": 0,
        "waiting": 1,
        "no_levels": 1,
    }


def test_signals_count_each():
    got = _by(_sum([_row(1, signals=("gap", "ma_cross")), _row(3)])["by_signal"])
    assert (got["gap"]["n"], got["ma_cross"]["n"]) == (2, 1)


# ── §4.4 목록의 outcome ────────────────────────────────────────────────────


def _view(horizons, *, status="tracking", factor="1", reach=None):
    from src.domain.market_analysis.outcome_stats import outcome_view

    return outcome_view(
        status=status,
        base_date=DAY,
        factor=D(factor),
        horizons=horizons,
        reach=reach,
    )


def test_view_takes_the_longest_confirmed_horizon():
    ten = HorizonResult(HorizonState.OK, D("-3.2345"), D("-1.1"), D("4"), D("-6.3"))
    got = _view({5: _ok(1), 10: ten, 20: HorizonResult()}, reach=Reach.STOP)
    assert got == {
        "status": "tracking",
        "horizon": 10,
        "return_pct": -3.23,
        "excess_pct": -1.1,
        "high_pct": 4.0,
        "low_pct": -6.3,
        "reach": "stop",
        "base_date": DAY.isoformat(),
        "adjusted": False,
        "halted": False,
    }


def test_view_waiting_halted_excluded_and_adjusted():
    waiting = _view({5: HorizonResult()}, factor="0.2")
    assert (waiting["horizon"], waiting["return_pct"]) == (None, None)
    assert (waiting["adjusted"], waiting["halted"]) == (True, False)
    halted = _view({5: _ok(2), 10: HorizonResult(HorizonState.HALTED)})
    assert (halted["horizon"], halted["halted"]) == (5, True)
    excluded = _view({5: _ok(2)}, status="excluded")
    assert (excluded["status"], excluded["horizon"]) == ("excluded", None)


# ── 서버 후보로 채웠다면 (ma-level-fill-outcome §3.8) ──────────────────────

EMPTY_REACH = dict.fromkeys(("target", "stop", "both", "none", "waiting", "invalid"), 0)


def _filled(ret=None, *, ok=None, source=FillSource.GATE, target="120", **kw):
    """목표가를 못 정한 판단(손절가 90) + 서버가 채웠을 목표가."""
    fill = FillLevels(None if target is None else D(target), None, ok, source)
    return _row(ret, stop=D(90), fill=fill, **kw)


def test_level_fill_is_empty_without_filled_rows():
    block = _sum([_row(1), _row(2)])["level_fill"]
    assert (block["n"], block["backfilled"]) == (0, 0)
    assert block["reach"] == EMPTY_REACH and block["reach_price_ok"] == EMPTY_REACH
    for key in ("price_ok", "price_fail"):
        assert (block[key]["key"], block[key]["n"], block[key]["avg"]) == (key, 0, None)


def test_level_fill_reach_counts_add_up_to_n():
    rows = [
        _filled(1, fill_reach=Reach.TARGET),
        _filled(1, fill_reach=Reach.STOP),
        _filled(1, fill_reach=Reach.BOTH),
        _filled(1, fill_reach=Reach.NONE, status="done"),
        _filled(1),  # 아직 판정 전
        _filled(1, target="100"),  # 채운 목표가가 판단가와 같다
        _row(1, fill=FillLevels(D(120), None, None, FillSource.GATE)),  # 손절가 없음
        _filled(1, status="excluded"),
        _row(1, reach=Reach.TARGET, target=D(110), stop=D(90)),  # 채움 없음
    ]
    block = _sum(rows)["level_fill"]
    assert block["reach"] == {
        "target": 1,
        "stop": 1,
        "both": 1,
        "none": 1,
        "waiting": 1,
        "invalid": 2,
    }
    assert block["n"] == sum(block["reach"].values()) == 7


def test_level_fill_does_not_change_the_plain_reach_line():
    rows = [_filled(1, fill_reach=Reach.TARGET), _row(1)]
    out = _sum(rows)
    assert out["reach"]["no_levels"] == 2 and out["reach"]["target"] == 0


def test_level_fill_counts_backfilled_rows():
    rows = [_filled(1), _filled(1, source=FillSource.BACKFILL)]
    block = _sum(rows)["level_fill"]
    assert (block["n"], block["backfilled"]) == (2, 1)


def test_level_fill_splits_returns_by_price_ok():
    rows = [
        _filled(10, ok=True, fill_reach=Reach.TARGET),
        _filled(4, ok=True),
        _filled(-2, ok=False, fill_reach=Reach.STOP),
        _filled(-6, ok=False, fill_reach=Reach.TARGET),
        _filled(50, ok=None, fill_reach=Reach.TARGET),  # 통과 여부를 모른다
        _row(99),  # 채움 없음
    ]
    block = _sum(rows)["level_fill"]
    ok, fail = block["price_ok"], block["price_fail"]
    assert (ok["n"], ok["avg"], ok["up_rate"]) == (2, 7.0, 100.0)
    assert (fail["n"], fail["avg"], fail["up_rate"]) == (2, -4.0, 0.0)
    assert ok["sample_short"] is True
    assert block["reach_price_ok"] == {**EMPTY_REACH, "target": 1, "waiting": 1}
    assert block["reach"]["target"] == 3


def test_level_fill_groups_need_a_measured_horizon():
    rows = [_filled(3, ok=True), _filled(ok=True)]  # 두 번째는 5거래일 전
    block = _sum(rows)["level_fill"]
    assert (block["n"], block["price_ok"]["n"]) == (2, 1)


def test_level_fill_follows_the_regime_filter_and_dedupe():
    rows = [
        _filled(1, ok=True, regime="bear"),
        _filled(2, ok=True),
        _filled(3, ok=True, symbol="A", created_at=AT),
        _filled(4, ok=True, symbol="A", created_at=AT + timedelta(hours=1)),
    ]
    assert _sum(rows)["level_fill"]["n"] == 3  # 같은 종목·기준일은 1건
    block = _sum(rows, regime="bear")["level_fill"]
    assert (block["n"], block["price_ok"]["avg"]) == (1, 1.0)
