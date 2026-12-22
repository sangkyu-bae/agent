"""조회 — 대시보드 KPI · 다음 회차 · 신호 규칙별 성과 · 페이지 자르기 (design §5.2)."""

from __future__ import annotations

import dataclasses
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

from src.application.market_analysis.queries import MarketAnalysisQueries
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeSettings

NOW = datetime(2026, 11, 26, 1, 5)  # 목 서울 10:05
TRADES = [
    {
        "profit_rate": 5.0,
        "slot_weight": 1.0,
        "holding_days": 2,
        "rules": ["gap", "volume_spike"],
    },
    {"profit_rate": -2.0, "slot_weight": 1.0, "holding_days": 4, "rules": ["gap"]},
    {"profit_rate": 3.0, "slot_weight": 0.5, "holding_days": 6, "rules": []},
]


def _queries(setting=None, trades=TRADES):
    store = AsyncMock()
    store.closed_trades.return_value = trades
    store.open_summary.return_value = {"open_positions": 2, "used_slots": 2.0}
    store.open_sectors.return_value = ["전기·전자", "반도체"]
    store.equity_series.return_value = [{"date": "2026-11-25", "portfolio": 0.45}]
    store.latest_regime.return_value = {"date": "2026-11-26", "value": "bull"}
    store.last_round.return_value = None
    store.principles.return_value = [{"id": 1}]
    store.recent_journals.return_value = []
    store.list_positions.return_value = ([], 0)
    setting = setting or dataclasses.replace(
        MarketAnalysisSetting.defaults(), enabled=True
    )
    return MarketAnalysisQueries(
        store=store, settings=FakeSettings(setting), now_utc=lambda: NOW
    ), store


async def test_dashboard_kpi_next_round_and_parts():
    q, _ = _queries()
    d = await q.dashboard("r")
    assert d["as_of"] == "2026-11-26"
    assert d["switch"] == {"enabled": True, "next_round": "2026-11-26T05:00:00+00:00"}
    k = d["kpi"]
    assert (
        k["open_positions"],
        k["used_slots"],
        k["slot_count"],
        k["closed_trades"],
    ) == (2, 2.0, 10, 3)
    assert k["win_rate"] == 66.67 and k["realized_cum_rate"] == 0.45
    assert k["avg_holding_days"] == 4.0
    assert d["regime"]["value"] == "bull" and d["last_round"] is None
    assert d["equity"][0]["portfolio"] == 0.45


async def test_switch_off_has_no_next_round_and_empty_account_is_zero():
    q, _ = _queries(setting=MarketAnalysisSetting.defaults(), trades=[])
    d = await q.dashboard("r")
    assert d["switch"] == {"enabled": False, "next_round": None}
    assert d["kpi"]["closed_trades"] == 0 and d["kpi"]["win_rate"] == 0.0


async def test_rule_performance_counts_each_rule_per_trade():
    q, _ = _queries()
    rules = (await q.insights("r"))["rule_performance"]
    assert rules == [
        {"rule": "gap", "trades": 2, "win_rate": 50.0, "avg_profit_rate": 1.5},
        {
            "rule": "volume_spike",
            "trades": 1,
            "win_rate": 100.0,
            "avg_profit_rate": 5.0,
        },
    ]


async def test_page_size_is_clamped():
    q, store = _queries()
    page = await q.positions(status="open", page=0, size=1000, request_id="r")
    assert (page["page"], page["size"]) == (1, 100)
    assert store.list_positions.call_args.kwargs["size"] == 100


async def test_open_positions_get_current_price_and_unrealized_rate():
    from unittest.mock import MagicMock

    from .fakes import FakeTools

    store = AsyncMock()
    store.list_positions.return_value = (
        [
            {"symbol": "000660", "entry_price": 10000.0},
            {"symbol": "005930", "entry_price": 70000.0},
        ],
        2,
    )
    tools = FakeTools()
    tools.payloads["get_quotes"] = {"quotes": [{"symbol": "000660", "price": "10550"}]}
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), kis_server_id="kis-1", run_as_user_id="7"
    )
    q = MarketAnalysisQueries(
        store=store,
        settings=FakeSettings(setting),
        now_utc=lambda: NOW,
        tools=tools,
        logger=MagicMock(),
    )
    page = await q.positions(status="open", page=1, size=20, request_id="r")
    a, b = page["items"]
    assert (a["current_price"], a["unrealized_rate"]) == (10550.0, 5.5)
    assert (b["current_price"], b["unrealized_rate"]) == (None, None)  # 시세 없음 ≠ 0
    assert [c[2]["symbols"] for c in tools.calls] == [["000660", "005930"]]

    store.list_positions.return_value = ([{"symbol": "000660", "entry_price": 1.0}], 1)
    tools.calls.clear()
    await q.positions(status="closed", page=1, size=20, request_id="r")
    assert tools.calls == []  # 청산 목록은 시세를 부르지 않는다


async def test_dashboard_has_sector_distribution():
    q, _ = _queries()
    d = await q.dashboard("r")
    assert d["sector_distribution"] == [
        {"sector": "전기·전자", "count": 1, "ratio": 0.5},
        {"sector": "미확인", "count": 1, "ratio": 0.5},
    ]


# ── macro-sector-brief §4.2 — 회차 상세·대시보드의 시장 브리프 ─────────────────

from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402

from src.domain.market_analysis.judgement_facts import EvidenceStatus  # noqa: E402
from src.domain.market_analysis.macro_brief import (  # noqa: E402
    MarketBrief,
    RiskEvent,
    SectorStrength,
    SectorStrengthPolicy,
)


def _row(board, sector, change):
    return SectorStrength(
        board=board,
        sector=sector,
        code="0000",
        change_pct=Decimal(change),
        rel_pct=Decimal(change),
        rank=None,
        status=EvidenceStatus.OK,
    )


BRIEF = MarketBrief(
    id=42,
    round_id=213,
    trade_date=date(2026, 12, 1),
    provisional=True,
    bars=20,
    board_change={"kospi": Decimal("2.31"), "kosdaq": None},
    strengths=tuple(
        SectorStrengthPolicy.rank(
            [
                _row("kospi", "금속", "4"),
                _row("kospi", "화학", "1"),
                _row("kospi", "건설", "-1"),
                _row("kospi", "유통", "-4"),
                _row("kospi", "제조", "0"),
            ],
            "median",
        )
    ),
    risk_events=(
        RiskEvent("화학 규제", "high", ("화학",), date(2026, 11, 30), "정부"),
    ),
    themes=(),
    summary="요약",
    llm_status=EvidenceStatus.OK,
    research_status=EvidenceStatus.OK,
    dropped={"sector": 0, "severity": 0, "date": 0},
    basis="median",
)


class FakeBriefs:
    def __init__(self, brief=BRIEF):
        self.brief = brief

    async def by_round(self, round_id, request_id):
        return self.brief if self.brief and self.brief.round_id == round_id else None

    async def latest(self, request_id):
        return self.brief

    async def save(self, *a, **kw):  # pragma: no cover — 조회 테스트에서는 안 쓴다
        return 1


def _brief_queries(brief=BRIEF):
    q, store = _queries(
        setting=dataclasses.replace(
            MarketAnalysisSetting.defaults(), macro_top_n=1, macro_bottom_n=1
        )
    )
    q._briefs = FakeBriefs(brief)
    store.round_detail.return_value = {"id": 213, "items": []}
    return q, store


async def test_round_detail_carries_the_full_brief():
    q, _ = _brief_queries()
    d = await q.round(213, "r")
    b = d["brief"]
    assert (b["id"], b["round_id"], b["basis"], b["provisional"]) == (
        42,
        213,
        "median",
        True,
    )
    # 중앙값(제조 제외 4개) = 0 → 금속 +4 상위, 유통 −4 하위
    assert [t["sector"] for t in b["top"]["kospi"]] == ["금속"]
    assert [t["sector"] for t in b["bottom"]["kospi"]] == ["유통"]
    assert b["top"]["kosdaq"] == [] and b["ranked"] == {"kospi": 4, "kosdaq": 0}
    assert len(b["strengths"]) == 5
    assert b["risk_events"][0]["affected_sectors"] == ["화학"]
    assert b["board_change"] == {"kospi": 2.31, "kosdaq": None}


async def test_round_without_brief_has_null():
    q, _ = _brief_queries(brief=None)
    assert (await q.round(213, "r"))["brief"] is None


async def test_missing_round_stays_none():
    q, store = _brief_queries()
    store.round_detail.return_value = None
    assert await q.round(999, "r") is None


async def test_dashboard_has_the_latest_brief_without_the_full_table():
    q, _ = _brief_queries()
    b = (await q.dashboard("r"))["brief"]
    assert b["id"] == 42 and "strengths" not in b
    assert b["top"]["kospi"][0]["sector"] == "금속"


async def test_dashboard_without_brief_store_is_null():
    q, _ = _queries()
    assert (await q.dashboard("r"))["brief"] is None


class BrokenBriefs(FakeBriefs):
    async def by_round(self, round_id, request_id):
        raise RuntimeError("db down")

    async def latest(self, request_id):
        raise RuntimeError("db down")


async def test_m3_brief_lookup_failure_keeps_the_page():
    q, _ = _brief_queries()
    q._briefs = BrokenBriefs()
    from unittest.mock import MagicMock

    q._logger = MagicMock()
    assert (await q.round(213, "r"))["brief"] is None
    assert (await q.dashboard("r"))["brief"] is None
    assert q._logger.warning.called


# ── ma-entry-gate-diagnostics §4 — 미진입 사유 집계 (Q1) ──

from datetime import timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402

from src.domain.market_analysis.entry_diagnostics import GateRow  # noqa: E402


def _gate_row(regime, reasons, *, provisional=False, rr="1.6", stop_pct="5"):
    return GateRow(
        created_at=NOW,
        regime=regime,
        provisional=provisional,
        decision="skip",
        skip_reason=None,
        gate={"passed": False, "reasons": reasons, "rr": rr, "stop_pct": stop_pct},
    )


GATE_ROWS = [
    _gate_row("strong_bear", ["DECISION_SKIP", "SCORE_BELOW_MIN(3<8, x)"]),
    _gate_row("neutral", ["RR_BELOW_MIN(1.6<2.00)"]),
    _gate_row("neutral", ["RR_BELOW_MIN(1.6<2.00)"], provisional=True),
]


async def test_q1_period_since_follows_the_watchlist_rules():
    q, store = _queries()
    store.buy_gate_rows.return_value = []
    out = await q.entry_gate_stats(period="7d", request_id="r")
    assert store.buy_gate_rows.call_args.kwargs["since"] == NOW - timedelta(days=7)
    assert out["period"] == "7d" and out["since"] == "2026-11-19T01:05:00+00:00"
    await q.entry_gate_stats(period="today", request_id="r")
    # 서울 11-26 00:00 = UTC 11-25 15:00
    assert store.buy_gate_rows.call_args.kwargs["since"] == datetime(2026, 11, 25, 15)
    await q.entry_gate_stats(period="30d", request_id="r")
    assert store.buy_gate_rows.call_args.kwargs["since"] == NOW - timedelta(days=30)


async def test_q1_filters_and_whatif_defaults_from_settings():
    q, store = _queries()
    store.buy_gate_rows.return_value = GATE_ROWS
    out = await q.entry_gate_stats(period="7d", request_id="r")
    assert out["total"] == 3
    assert out["thresholds"] == {
        "min_rr": 2.0,
        "max_stop_pct": 7.0,
        "regime_overrides": {"min_rr": {}, "max_stop_pct": {}},
    }
    assert out["whatif"]["min_rr"] == 2.0 and out["whatif"]["price_cleared"] == 0

    only = await q.entry_gate_stats(
        period="7d",
        regime="neutral",
        include_provisional=False,
        min_rr=Decimal("1.5"),
        request_id="r",
    )
    assert only["total"] == 1 and only["whatif"]["would_enter"] == 1
    # 체제 선택지는 필터 전 기간 전체 기준 (미확정 제외는 반영)
    assert only["by_regime"] == {"neutral": 1, "strong_bear": 1}
    assert only["filters"] == {"regime": "neutral", "include_provisional": False}


async def test_m2_unknown_regime_matches_rows_without_regime():
    q, store = _queries()
    store.buy_gate_rows.return_value = [
        *GATE_ROWS,
        _gate_row(None, ["DECISION_SKIP"]),
    ]
    out = await q.entry_gate_stats(period="7d", regime="unknown", request_id="r")
    assert out["by_regime"]["unknown"] == 1 and out["total"] == 1


# ── ma-shadow-review §2.1·§3.3 — 판단 장치 표 (Q2) ──


def _row(gate, *, regime="neutral", provisional=False):
    return GateRow(
        created_at=NOW,
        regime=regime,
        provisional=provisional,
        decision="skip",
        skip_reason=None,
        gate=gate,
    )


async def test_q2_devices_are_added_and_sell_rows_are_filtered_too():
    q, store = _queries()
    store.buy_gate_rows.return_value = [
        _row({"passed": True, "reentry": {"would_block": True}}),
        _row({"passed": True, "reentry": {"would_block": True}}, provisional=True),
    ]
    store.gate_rows.return_value = [
        _row({"disclosures": {"error": None, "critical": [{}]}}),
        _row({"disclosures": {"error": None, "critical": []}}, regime="bear"),
        # Analysis G-4 — 매도 행도 미확정 제외
        _row({"disclosures": {"error": None, "critical": [{}]}}, provisional=True),
    ]
    out = await q.entry_gate_stats(
        period="7d", regime="neutral", include_provisional=False, request_id="r"
    )
    assert store.gate_rows.call_args.kwargs["kind"] == "sell"
    assert store.gate_rows.call_args.kwargs["since"] == NOW - timedelta(days=7)
    devices = {d["id"]: d for d in out["devices"]}
    assert (devices["reentry"]["records"], devices["reentry"]["extra"]) == (1, 1)
    assert (
        devices["sell_disclosures"]["records"],
        devices["sell_disclosures"]["hits"],
    ) == (1, 1)
    # 기존 키는 그대로
    assert out["total"] == 1 and "whatif" in out and "reasons" in out


async def test_g4_regime_overrides_flow_into_gate_stats():
    """ma-regime-price-limits Analysis G-4 — 덮어쓴 설정이 카드 응답까지."""
    s = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        enabled=True,
        min_rr_by_regime={"neutral": Decimal("1.5")},
    )
    q, store = _queries(setting=s)
    store.buy_gate_rows.return_value = [
        dataclasses.replace(GATE_ROWS[1], gate={**GATE_ROWS[1].gate, "rr": "1.6"})
    ]
    out = await q.entry_gate_stats(period="7d", request_id="r")
    assert out["thresholds"]["regime_overrides"] == {
        "min_rr": {"neutral": 1.5},
        "max_stop_pct": {},
    }
    assert out["rr"]["at_or_above_min"] == 1


# ── ma-outcome-tracking §4.4 — 목록의 outcome (A4 · A5) ────────────────────


class FakeOutcomes:
    def __init__(self, views=None, error=None):
        self.views, self.error, self.calls = views or {}, error, []

    async def outcome_views(self, decision_ids, request_id):
        self.calls.append(list(decision_ids))
        if self.error:
            raise self.error
        return self.views


def _decision_queries(outcomes, items):
    store = AsyncMock()
    store.list_decisions.return_value = (items, len(items))
    logger = MagicMock()
    q = MarketAnalysisQueries(
        store=store,
        settings=FakeSettings(MarketAnalysisSetting.defaults()),
        now_utc=lambda: NOW,
        logger=logger,
        outcomes=outcomes,
    )
    return q, logger


async def _decisions(q, kind="buy"):
    return await q.decisions(
        kind=kind, decision="skip", page=1, size=20, request_id="r"
    )


async def test_a4_decisions_keep_their_keys_and_gain_outcome():
    items = [{"id": 1, "symbol": "005930"}, {"id": 2, "symbol": "000660"}]
    outcomes = FakeOutcomes({1: {"status": "tracking", "horizon": 5}})
    q, _ = _decision_queries(outcomes, items)
    page = await _decisions(q)
    assert outcomes.calls == [[1, 2]]
    assert page["items"] == [
        {"id": 1, "symbol": "005930", "outcome": {"status": "tracking", "horizon": 5}},
        {"id": 2, "symbol": "000660", "outcome": None},
    ]
    assert (page["total"], page["page"], page["size"]) == (2, 1, 20)


async def test_a4_sell_decisions_and_missing_store_have_null_outcome():
    outcomes = FakeOutcomes({1: {"status": "done"}})
    q, _ = _decision_queries(outcomes, [{"id": 1}])
    assert (await _decisions(q, "sell"))["items"] == [{"id": 1, "outcome": None}]
    assert outcomes.calls == []
    q, _ = _decision_queries(None, [{"id": 1}])
    assert (await _decisions(q))["items"] == [{"id": 1, "outcome": None}]


async def test_a5_outcome_lookup_failure_keeps_the_list():
    q, logger = _decision_queries(FakeOutcomes(error=RuntimeError("db")), [{"id": 1}])
    page = await _decisions(q)
    assert page["items"] == [{"id": 1, "outcome": None}] and page["total"] == 1
    assert logger.warning.called
