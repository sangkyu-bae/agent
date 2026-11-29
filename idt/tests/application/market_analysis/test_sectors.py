"""섹터 확정 — KIS 일괄 조회 + DART 보충.

ma-judgement-criteria design §2.1 ④, §3.4.

회차당 KIS get_sector_info 1번.
KIS 마스터가 업종을 비운 종목만 DART find_corp 로 보충한다.
실패는 예외가 아니라 '미확인' 섹터다 — 회차는 계속된다.
"""

from __future__ import annotations

import dataclasses
from unittest.mock import MagicMock

from src.application.market_analysis.sectors import SectorResolver
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeTools

SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    dart_server_id="dart-1",
    run_as_user_id="7",
)


def _item(symbol, board, code=None, name=None, level=None, reason=None):
    return {
        "symbol": symbol,
        "board": board,
        "sector_code": code,
        "sector_name": name,
        "level": level,
        "reason": reason,
    }


def _tools(items, corp=None):
    tools = FakeTools()
    tools.payloads["get_sector_info"] = {"items": items}
    tools.payloads["find_corp"] = lambda args: (corp or {}).get(
        args["symbol"], {"symbol": args["symbol"], "industry_code": ""}
    )
    return tools


async def _resolve(tools, symbols, setting=SETTING):
    return await SectorResolver(tools=tools, logger=MagicMock()).resolve(
        symbols, setting, request_id="r"
    )


async def test_kis_sectors_are_used_as_is():
    tools = _tools(
        [
            _item("005930", "kospi", "0013", "전기·전자", "mid"),
            _item("105560", "kospi", "0021", "금융", "large"),
        ]
    )
    got = await _resolve(tools, ["005930", "105560"])

    assert got["005930"] == SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")
    assert got["105560"].name == "금융" and got["105560"].level == "large"
    kis = [c for c in tools.calls if c[1] == "get_sector_info"]
    assert kis == [
        (ToolSource.KIS, "get_sector_info", {"symbols": ["005930", "105560"]})
    ]
    assert not any(c[1] == "find_corp" for c in tools.calls)


async def test_master_gaps_are_filled_from_dart_with_the_board_index_code():
    tools = _tools(
        [_item("030520", "kosdaq", reason="MASTER_NO_SECTOR")],
        corp={"030520": {"symbol": "030520", "industry_code": "58222"}},
    )
    got = await _resolve(tools, ["030520"])

    assert got["030520"] == SectorInfo("IT 서비스", "1033", "dart", "ksic", "kosdaq")
    assert [c for c in tools.calls if c[1] == "find_corp"] == [
        (ToolSource.DART, "find_corp", {"symbol": "030520"})
    ]


async def test_unmapped_ksic_stays_unknown_but_keeps_the_board_and_reason():
    tools = _tools(
        [_item("000001", "kosdaq", reason="MASTER_NO_SECTOR")],
        corp={"000001": {"symbol": "000001", "industry_code": "99"}},
    )
    got = await _resolve(tools, ["000001"])
    assert got["000001"] == SectorInfo(
        None, None, "unknown", None, "kosdaq", reason="MASTER_NO_SECTOR"
    )


async def test_without_dart_server_gaps_stay_unknown():
    tools = _tools([_item("030520", "kosdaq", reason="MASTER_NO_SECTOR")])
    setting = dataclasses.replace(SETTING, dart_server_id=None)
    got = await _resolve(tools, ["030520"], setting)
    assert got["030520"].name is None and got["030520"].board == "kosdaq"
    assert not any(c[1] == "find_corp" for c in tools.calls)


async def test_kis_failure_makes_every_sector_unknown():
    tools = _tools([])
    tools.fail.add("get_sector_info")
    got = await _resolve(tools, ["005930", "000660"])
    # Check I-1: 실패는 사유로 남긴다 (근거 상태 SOURCE_UNAVAILABLE)
    failed = SectorInfo.unknown(reason="SOURCE_UNAVAILABLE")
    assert got == {"005930": failed, "000660": failed}


async def test_dart_failure_keeps_the_stock_unknown():
    tools = _tools([_item("030520", "kosdaq", reason="MASTER_NO_SECTOR")])
    tools.fail.add("find_corp")
    got = await _resolve(tools, ["030520"])
    assert got["030520"].name is None


async def test_without_kis_server_nothing_is_called():
    tools = _tools([])
    setting = dataclasses.replace(SETTING, kis_server_id=None)
    got = await _resolve(tools, ["005930"], setting)
    assert got == {"005930": SectorInfo.unknown()} and tools.calls == []


async def test_no_symbols_is_a_no_op():
    tools = _tools([])
    assert await _resolve(tools, []) == {} and tools.calls == []


async def test_symbols_are_sent_in_chunks_of_one_hundred():
    symbols = [f"{n:05d}0" for n in range(150)]
    tools = _tools([])
    await _resolve(tools, symbols)
    sizes = [len(c[2]["symbols"]) for c in tools.calls if c[1] == "get_sector_info"]
    assert sizes == [100, 50]


async def test_kis_reasons_are_kept_for_unknown_sectors():
    """Check I-1 — SC-1 '미확인은 사유 기록'."""
    tools = _tools(
        [
            _item("999990", None, reason="NOT_LISTED"),
            _item("000002", "kospi", code="0099", reason="UNKNOWN_SECTOR_CODE"),
        ]
    )
    got = await _resolve(
        tools, ["999990", "000002"], dataclasses.replace(SETTING, dart_server_id=None)
    )
    assert got["999990"].reason == "NOT_LISTED"
    assert got["000002"].reason == "UNKNOWN_SECTOR_CODE"
