"""사후 성과 집계 조회 — ma-outcome-tracking design §4.2 (A1)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from src.application.market_analysis.outcome_queries import OutcomeQueries
from src.domain.market_analysis.outcome import HorizonResult, HorizonState
from src.domain.market_analysis.outcome_stats import OutcomeRow
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeSettings

D = Decimal
NOW = datetime(2026, 12, 17, 10, 0)
SETTING = MarketAnalysisSetting.defaults()
RUN = {"running": False, "last": {"status": "done"}}
KEYS = {
    "period",
    "since",
    "horizon",
    "filters",
    "sample_min",
    "coverage",
    "overall",
    "by_decision",
    "by_reason",
    "by_signal",
    "by_rr",
    "by_score",
    "by_regime",
    "devices",
    "reach",
    "level_fill",
    "missed",
    "avoided",
    "run",
}


def _row(i, ret, *, regime="neutral", horizon=5):
    return OutcomeRow(
        decision_id=i,
        symbol=f"{i:06d}",
        name=None,
        created_at=NOW,
        price=D(100),
        target=None,
        stop=None,
        decision="skip",
        score=5,
        regime=regime,
        gate={"reasons": ["SCORE_BELOW_MIN(5<6, neutral)"]},
        signals=("gap",),
        status="tracking",
        base_date=date(2026, 12, 1),
        horizons={horizon: HorizonResult(HorizonState.OK, D(ret))},
    )


class FakeReader:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def outcome_rows(self, *, since, include_provisional, request_id):
        self.calls.append((since, include_provisional))
        return self.rows

    async def run_state(self, stale_before, request_id):
        self.stale_before = stale_before
        return RUN


def _queries(rows=()):
    reader = FakeReader(list(rows))
    q = OutcomeQueries(
        store=reader,
        settings=FakeSettings(MarketAnalysisSetting.defaults()),
        now_utc=lambda: NOW,
        max_s=900,
    )
    return q, reader


async def test_response_shape_and_defaults_a1():
    q, reader = _queries([_row(1, "4"), _row(2, "-2"), _row(3, "1", regime="bear")])
    res = await q.stats(request_id="r")
    assert set(res) == KEYS
    assert (res["period"], res["horizon"], res["sample_min"]) == ("90d", 5, 20)
    assert res["since"] == "2026-09-18T10:00:00+00:00"
    assert res["filters"] == {"regime": None, "include_provisional": True}
    assert reader.calls == [(NOW - timedelta(days=90), True)]
    assert (res["overall"]["n"], res["overall"]["median"]) == (3, 1.0)
    c = res["coverage"]
    total = c["measured"] + c["waiting"] + c["halted"] + c["excluded"]
    assert total == c["deduped"] == 3
    assert res["run"] == RUN
    assert reader.stale_before == NOW - timedelta(seconds=900 + 120)
    assert [d["id"] for d in res["devices"]][0:1] != []


@pytest.mark.parametrize(
    ("period", "since"),
    [
        ("30d", NOW - timedelta(days=30)),
        ("90d", NOW - timedelta(days=90)),
        ("all", None),
    ],
)
async def test_period_since(period, since):
    q, reader = _queries()
    res = await q.stats(period=period, request_id="r")
    assert reader.calls == [(since, True)]
    assert (res["since"] is None) == (since is None)
    assert (res["overall"]["n"], res["overall"]["median"]) == (0, None)


async def test_filters_and_horizon_are_applied():
    rows = [_row(1, "4"), _row(2, "9", regime="bear"), _row(3, "7", horizon=10)]
    q, reader = _queries(rows)
    res = await q.stats(
        horizon=10, regime="neutral", include_provisional=False, request_id="r"
    )
    assert reader.calls[0][1] is False
    assert res["filters"] == {"regime": "neutral", "include_provisional": False}
    assert (res["horizon"], res["overall"]["n"], res["overall"]["avg"]) == (10, 1, 7.0)
    # 체제 선택지는 필터 전 기준
    assert {g["key"] for g in res["by_regime"]} == {"neutral"}
    assert res["coverage"]["decisions"] == 2
