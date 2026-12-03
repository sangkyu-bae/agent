"""ma-correlation-guard §3.5 — 보유 일봉 회차 캐시(K1)·기록(K2)."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.correlation_check import (
    TARGET_MISSING,
    HeldBarsCache,
    check_correlation,
    closes_from_payload,
)
from src.domain.market_analysis.account import Position
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeTools

SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(), kis_server_id="kis-1", run_as_user_id="7"
)


def walk(n: int, seed: int) -> list[float]:
    price, out = 100.0, []
    for i in range(n):
        price *= 1 + ((i * 7 + seed * 13) % 11 - 5) / 100
        out.append(round(price, 4))
    return out


def bars_payload(prices: list[float], provisional_last: bool = False) -> dict:
    start = date(2026, 6, 1)
    rows = [
        {"ts": f"{(start + timedelta(days=i)).isoformat()}T00:00:00", "close": p}
        for i, p in enumerate(prices)
    ]
    if provisional_last:
        rows[-1]["provisional"] = True
    return {"bars": rows}


def position(symbol: str) -> Position:
    return Position(
        id=1,
        symbol=symbol,
        name=f"종목{symbol}",
        sector=None,
        slot_weight=Decimal("1"),
        entry_price=Decimal("10000"),
        entry_at=datetime(2026, 11, 20, 1, 0),
        target_price=Decimal("12000"),
        stop_loss=Decimal("9500"),
    )


def history_tools(by_symbol: dict[str, list[float]]) -> FakeTools:
    tools = FakeTools()
    tools.payloads["get_price_history"] = lambda args: bars_payload(
        by_symbol[args["symbol"]]
    )
    return tools


def history_calls(tools: FakeTools) -> list[str]:
    return [a["symbol"] for _, t, a in tools.calls if t == "get_price_history"]


# 일봉 변환


def test_closes_from_payload_drops_provisional_and_bad_rows():
    payload = bars_payload([100.0, 101.0, 102.0], provisional_last=True)
    payload["bars"].insert(0, {"ts": "2026-05-31", "close": None})
    assert closes_from_payload(payload) == (
        ("2026-06-01", 100.0),
        ("2026-06-02", 101.0),
    )
    assert closes_from_payload(None) == ()
    assert closes_from_payload({"bars": "x"}) == ()


# K1 — 캐시


async def test_same_round_fetches_each_symbol_once():
    tools = history_tools({"005930": walk(70, 1), "000660": walk(70, 2)})
    cache = HeldBarsCache(tools, MagicMock())
    await cache.get(7, ["005930"], SETTING, "r")
    got = await cache.get(7, ["005930", "000660"], SETTING, "r")
    assert history_calls(tools) == ["005930", "000660"]
    assert set(got) == {"005930", "000660"}
    args = next(a for _, t, a in tools.calls if t == "get_price_history")
    assert args == {"symbol": "005930", "interval": "D", "limit": 71}


async def test_new_round_fetches_again():
    tools = history_tools({"005930": walk(70, 1)})
    cache = HeldBarsCache(tools, MagicMock())
    await cache.get(7, ["005930"], SETTING, "r")
    await cache.get(8, ["005930"], SETTING, "r")
    assert history_calls(tools) == ["005930", "005930"]


async def test_no_round_id_is_not_cached():
    tools = history_tools({"005930": walk(70, 1)})
    cache = HeldBarsCache(tools, MagicMock())
    await cache.get(None, ["005930"], SETTING, "r")
    await cache.get(None, ["005930"], SETTING, "r")
    assert history_calls(tools) == ["005930", "005930"]


async def test_failure_is_none_and_logged():
    tools = history_tools({})
    tools.fail.add("get_price_history")
    logger = MagicMock()
    cache = HeldBarsCache(tools, logger)
    got = await cache.get(7, ["005930"], SETTING, "r")
    assert got == {"005930": None}
    assert logger.warning.called


# K2 — 기록


async def _check(mode, held, target=None, round_id=7, **kw):
    tools = history_tools({"000660": walk(70, 1), "035720": walk(70, 4)})
    cache = HeldBarsCache(tools, MagicMock())
    setting = dataclasses.replace(SETTING, correlation_mode=mode, **kw)
    target = (
        closes_from_payload(bars_payload(walk(70, 1))) if target is None else target
    )
    c = await check_correlation(target, "005930", held, cache, setting, round_id, "r")
    return c, tools


async def test_off_is_empty_and_fetches_nothing():
    c, tools = await _check("off", [position("000660")])
    assert (c.reasons, c.gate()) == ((), {})
    assert history_calls(tools) == []


async def test_no_holdings_records_empty_without_fetch():
    c, tools = await _check("shadow", [position("005930")])  # 대상 자신은 제외
    assert c.gate()["correlation"] == {
        "mode": "shadow",
        "window": 60,
        "threshold": 0.7,
        "max_held": 1,
        "pairs": [],
        "correlated": [],
        "would_block": False,
    }
    assert history_calls(tools) == []


async def test_missing_target_bars_records_error():
    c, _ = await _check("live", [position("000660")], target=())
    assert c.gate() == {"correlation": {"mode": "live", "error": TARGET_MISSING}}
    assert c.reasons == ()


async def test_shadow_records_would_block_without_reason():
    c, _ = await _check("shadow", [position("000660"), position("035720")])
    rec = c.gate()["correlation"]
    assert rec["correlated"] == ["000660"] and rec["would_block"] is True
    assert rec["pairs"][0] == {
        "symbol": "000660",
        "corr": 1.0,
        "overlap": 60,
        "note": None,
    }
    assert c.reasons == ()


async def test_live_adds_the_reason():
    c, _ = await _check("live", [position("000660")])
    assert c.reasons == ("CORRELATION_LIMIT(000660 1.00)",)


async def test_params_change_the_judgement():
    c, _ = await _check(
        "live",
        [position("000660")],
        judgement_params={"correlation_max_held": 2},
    )
    rec = c.gate()["correlation"]
    assert rec["max_held"] == 2 and rec["would_block"] is False
    assert c.reasons == ()


def test_bad_close_values_are_skipped():
    payload = {
        "bars": [
            {"ts": "2026-06-01", "close": "abc"},
            {"ts": "2026-06-02", "close": True},
            {"ts": "2026-06-03", "close": "1,200"},
        ]
    }
    assert closes_from_payload(payload) == (("2026-06-03", 1200.0),)


async def test_broken_mode_value_is_treated_as_off():
    c, tools = await _check("bogus", [position("000660")])
    assert (c.reasons, c.gate()) == ((), {})
    assert history_calls(tools) == []


# Analysis G-2·G-3·G-9② (Act-1)


async def test_failure_is_not_cached_and_retried_in_the_same_round():
    tools = history_tools({"005930": walk(70, 1)})
    tools.fail.add("get_price_history")
    cache = HeldBarsCache(tools, MagicMock())
    assert await cache.get(7, ["005930"], SETTING, "r") == {"005930": None}
    tools.fail.clear()
    got = await cache.get(7, ["005930"], SETTING, "r")
    assert got["005930"] is not None
    assert history_calls(tools) == ["005930", "005930"]


async def test_empty_bars_are_unavailable():
    tools = FakeTools()
    tools.payloads["get_price_history"] = {"bars": []}
    cache = HeldBarsCache(tools, MagicMock())
    assert await cache.get(7, ["005930"], SETTING, "r") == {"005930": None}


async def test_concurrent_gets_fetch_once():
    import asyncio

    tools = history_tools({"005930": walk(70, 1)})
    cache = HeldBarsCache(tools, MagicMock())
    await asyncio.gather(
        cache.get(7, ["005930"], SETTING, "r"), cache.get(7, ["005930"], SETTING, "r")
    )
    assert history_calls(tools) == ["005930"]


def test_failed_check_records_error_unless_off():
    from src.application.market_analysis.correlation_check import (
        CHECK_FAILED,
        failed_check,
    )

    off = dataclasses.replace(SETTING, correlation_mode="off")
    assert failed_check(off).gate() == {}
    live = dataclasses.replace(SETTING, correlation_mode="live")
    assert failed_check(live).gate() == {
        "correlation": {"mode": "live", "error": CHECK_FAILED}
    }
