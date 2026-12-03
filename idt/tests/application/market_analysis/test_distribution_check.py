"""ma-distribution-days §3.5 — 지수 봉 변환(K1)·기록·모드(K2)."""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from decimal import Decimal

from src.application.market_analysis.distribution_check import (
    BARS_SHORT,
    check_distribution,
    index_bars_from_payload,
)
from src.domain.market_analysis.distribution import IndexBar
from src.domain.market_analysis.report import AnalysisTarget
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting

SETTING = MarketAnalysisSetting.defaults()


def index_rows(n_dist: int, total: int = 30) -> list[dict]:
    """확정 봉 total 개(첫 봉 기준) — 분산일 n_dist 개, 마지막에 장중 봉 하나."""
    rows, close = [], 1000.0
    start = date(2026, 10, 1)

    def add(i: int, pct: float, vol: int, provisional: bool = False) -> None:
        nonlocal close
        close *= 1 + pct / 100
        rows.append(
            {
                "date": (start + timedelta(days=i)).isoformat(),
                "close": f"{close:,.2f}",
                "volume": vol,
                "provisional": provisional,
            }
        )

    moves = []
    for _ in range(n_dist):
        moves += [(0.3, 500), (-0.5, 2000)]
    moves = [(0.3, 500)] * (total - 1 - len(moves)) + moves
    add(0, 0, 500)
    for i, (pct, vol) in enumerate(moves, start=1):
        add(i, pct, vol)
    add(total, -3.0, 99999, provisional=True)
    return rows


def target(board: str | None = "kospi", index_daily=None) -> AnalysisTarget:
    sector = SectorInfo("전기·전자", "0013", "kis", "mid", board)
    return AnalysisTarget(
        symbol="000660",
        name="종목",
        trade_date=date(2026, 11, 26),
        signals=(),
        provisional=False,
        sector=sector,
        index_daily=index_daily if index_daily is not None else {},
    )


def daily(kospi: int, kosdaq: int) -> dict:
    return {
        "KOSPI": index_bars_from_payload(index_rows(kospi)),
        "KOSDAQ": index_bars_from_payload(index_rows(kosdaq)),
    }


# K1 — 봉 변환


def test_rows_become_index_bars():
    rows = [
        {"date": "2026-11-25", "close": "2,601.50", "volume": 470174},
        {"date": "2026-11-26", "close": "2590", "volume": 0, "provisional": True},
        {"date": "2026-11-27", "close": None, "volume": 1},
        "깨진 행",
    ]
    assert index_bars_from_payload(rows) == (
        IndexBar("2026-11-25", Decimal("2601.50"), 470174, False),
        IndexBar("2026-11-26", Decimal("2590"), None, True),
    )


def test_non_list_is_empty():
    assert index_bars_from_payload(None) == ()


# K2 — 기록·모드


def _setting(mode: str, **kw) -> MarketAnalysisSetting:
    return dataclasses.replace(SETTING, distribution_mode=mode, **kw)


def test_off_records_nothing():
    c = check_distribution(target(index_daily=daily(6, 0)), _setting("off"))
    assert (c.reasons, c.gate()) == ((), {})


def test_broken_mode_is_off():
    c = check_distribution(target(index_daily=daily(6, 0)), _setting("bogus"))
    assert c.gate() == {}


def test_shadow_records_would_block_without_reason():
    c = check_distribution(target(index_daily=daily(6, 0)), _setting("shadow"))
    rec = c.gate()["distribution"]
    assert rec["index"] == "KOSPI" and rec["count"] == 6
    assert (rec["window"], rec["threshold"], rec["decline_pct"]) == (25, 5, 0.2)
    assert len(rec["days"]) == 6 and rec["would_block"] is True
    assert c.reasons == ()


def test_live_adds_the_reason():
    c = check_distribution(target(index_daily=daily(6, 0)), _setting("live"))
    assert c.reasons == ("DISTRIBUTION_DAYS(KOSPI 6/25)",)


def test_kosdaq_stock_uses_kosdaq_bars():
    c = check_distribution(target("kosdaq", index_daily=daily(6, 2)), _setting("live"))
    rec = c.gate()["distribution"]
    assert (rec["index"], rec["count"], rec["would_block"]) == ("KOSDAQ", 2, False)
    assert c.reasons == ()


def test_unknown_board_uses_kospi():
    t = dataclasses.replace(target(index_daily=daily(1, 6)), sector=None)
    assert (
        check_distribution(t, _setting("shadow")).gate()["distribution"]["index"]
        == "KOSPI"
    )


def test_missing_bars_records_error():
    c = check_distribution(target(index_daily={}), _setting("live"))
    assert c.gate() == {
        "distribution": {"mode": "live", "index": "KOSPI", "error": BARS_SHORT}
    }
    assert c.reasons == ()


def test_params_change_the_judgement():
    s = _setting("live", judgement_params={"distribution_threshold": 7})
    c = check_distribution(target(index_daily=daily(6, 0)), s)
    assert c.gate()["distribution"]["would_block"] is False and c.reasons == ()


def test_unparseable_close_is_skipped():
    rows = [{"date": "2026-11-25", "close": "abc", "volume": 1}]
    assert index_bars_from_payload(rows) == ()


def test_failed_check_is_empty_when_off():
    from src.application.market_analysis.distribution_check import failed_check

    assert failed_check(target(), _setting("off")).gate() == {}


def test_string_volume_with_commas_is_read():
    """Analysis G-3 — 거래량이 문자열로 와도 읽는다."""
    rows = [{"date": "2026-11-25", "close": "2601.5", "volume": "470,174"}]
    assert index_bars_from_payload(rows)[0].volume == 470174


def test_longest_window_on_kosdaq_with_provisional_bar():
    """Analysis G-1 — 기간 60, 확정 61봉 + 잠정 1봉이면 판정한다."""
    rows = index_rows(0, total=61)
    s = _setting("shadow", judgement_params={"distribution_window": 60})
    t = target("kosdaq", index_daily={"KOSDAQ": index_bars_from_payload(rows)})
    rec = check_distribution(t, s).gate()["distribution"]
    assert rec["count"] == 0 and "error" not in rec
