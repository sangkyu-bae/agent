"""ma-distribution-days §3.1 — 분산일 판정(D1)·평가·사유·지수 선택(D2)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D  # noqa: N817

import pytest
from src.domain.market_analysis.distribution import (
    DistributionMode,
    IndexBar,
    assess_distribution,
    distribution_days,
    distribution_reason,
    index_for_board,
)
from src.domain.market_analysis.judgement_facts import JudgementParams

PCT = D("0.20")


def _day(i: int) -> str:
    return (date(2026, 10, 1) + timedelta(days=i)).isoformat()


def _bars(moves: list[tuple[str, int | None]], start=D("1000"), vol=1000):
    """moves: (전일 대비 % 문자열, 거래량) — 첫 봉은 기준."""
    bars = [IndexBar(_day(0), start, vol, False)]
    close = start
    for i, (pct, v) in enumerate(moves, start=1):
        close = close * (1 + D(pct) / 100)
        bars.append(IndexBar(_day(i), close, v, False))
    return tuple(bars)


# D1 — 분산일 판정


def test_drop_with_higher_volume_is_a_distribution_day():
    bars = _bars([("-0.5", 1200)])
    assert distribution_days(bars, window=1, decline_pct=PCT) == (_day(1),)


def test_drop_with_lower_volume_is_not():
    bars = _bars([("-0.5", 900)])
    assert distribution_days(bars, window=1, decline_pct=PCT) == ()


def test_drop_smaller_than_threshold_is_not():
    bars = _bars([("-0.19", 1200)])
    assert distribution_days(bars, window=1, decline_pct=PCT) == ()


def test_drop_exactly_threshold_counts():
    bars = (
        IndexBar(_day(0), D("1000"), 1000, False),
        IndexBar(_day(1), D("998.0"), 1200, False),  # 정확히 −0.20%
    )
    assert distribution_days(bars, window=1, decline_pct=PCT) == (_day(1),)


@pytest.mark.parametrize("prev_vol, vol", [(None, 1200), (1000, None)])
def test_missing_volume_is_not_counted(prev_vol, vol):
    bars = (
        IndexBar(_day(0), D("1000"), prev_vol, False),
        IndexBar(_day(1), D("990"), vol, False),
    )
    assert distribution_days(bars, window=1, decline_pct=PCT) == ()


def test_provisional_bar_is_excluded():
    confirmed = _bars([("-0.5", 1200)])
    live = IndexBar(_day(2), D("900"), 99999, True)
    # 잠정 봉은 세지도, 비교 기준이 되지도 않는다
    assert distribution_days((*confirmed, live), window=1, decline_pct=PCT) == (
        _day(1),
    )


def test_only_the_latest_window_counts():
    bars = _bars([("-0.5", 1200), ("0.3", 800), ("0.1", 700)])
    assert distribution_days(bars, window=2, decline_pct=PCT) == ()
    assert distribution_days(bars, window=3, decline_pct=PCT) == (_day(1),)


def test_too_few_confirmed_bars_is_undetermined():
    bars = _bars([("-0.5", 1200)])
    assert distribution_days(bars, window=2, decline_pct=PCT) is None


# D2 — 평가·사유·지수 선택


def _many(n_dist: int, window: int = 25):
    """window 개 수익률 중 분산일 n_dist 개 (오른 다음 거래량을 늘리며 내림)."""
    seq: list[tuple[str, int | None]] = []
    for _ in range(n_dist):
        seq += [("0.3", 500), ("-0.5", 2000)]
    seq += [("0.3", 500)] * (window - len(seq))
    return _bars(seq)


def test_threshold_is_inclusive_and_blocks():
    bars = _many(5)
    a = assess_distribution(bars, window=25, decline_pct=PCT, threshold=5)
    assert a.count == 5 and a.would_block is True and len(a.days) == 5
    b = assess_distribution(bars, window=25, decline_pct=PCT, threshold=6)
    assert b.would_block is False


def test_insufficient_bars_is_undetermined():
    a = assess_distribution(
        _bars([("-0.5", 1200)]), window=25, decline_pct=PCT, threshold=5
    )
    assert (a.count, a.would_block, a.reason_code) == (None, False, "insufficient_bars")


def test_reason_text():
    assert distribution_reason("KOSPI", 6, 25) == "DISTRIBUTION_DAYS(KOSPI 6/25)"


@pytest.mark.parametrize(
    ("board", "index"), [("kosdaq", "KOSDAQ"), ("kospi", "KOSPI"), (None, "KOSPI")]
)
def test_index_for_board(board, index):
    assert index_for_board(board) == index


def test_modes():
    assert [m.value for m in DistributionMode] == ["off", "shadow", "live"]


# §3.2 — 판단 임계값 3키


def test_params_defaults_and_ranges():
    p = JudgementParams()
    assert str(p.distribution_decline_pct) == "0.20"
    assert (p.distribution_window, p.distribution_threshold) == (25, 5)
    for bad in (
        {"distribution_decline_pct": "0.09"},
        {"distribution_decline_pct": "1.01"},
        {"distribution_window": 9},
        {"distribution_window": 61},
        {"distribution_threshold": 0},
        {"distribution_threshold": 16},
    ):
        with pytest.raises(ValueError):
            JudgementParams.from_dict(bad)
