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
    # ma-finance-sector-split: '금융' 대분류(105560)만 DART 재분류 조회
    # — 회사명·KSIC 가 없으면 그대로 '금융'
    assert [c[2]["symbol"] for c in tools.calls if c[1] == "find_corp"] == ["105560"]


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


# ── ma-finance-sector-split §2.1 — '금융' 대분류 재분류 ──


class _CorpTools(FakeTools):
    """find_corp 를 종목별로 — None 이면 그 종목은 CORP_NOT_FOUND 오류."""

    def __init__(self, items, corp):
        super().__init__()
        self.payloads["get_sector_info"] = {"items": items}
        self._corp = corp

    async def call(self, *, source, server_id, tool, args, run_as_user_id, request_id):
        if tool == "find_corp" and self._corp.get(args["symbol"], "missing") is None:
            self.calls.append((source, tool, args))
            self.fail_code = "CORP_NOT_FOUND"
            self.fail.add("find_corp")
            out = await super().call(
                source=source,
                server_id=server_id,
                tool=tool,
                args=args,
                run_as_user_id=run_as_user_id,
                request_id=request_id,
            )
            self.fail.discard("find_corp")
            self.calls.pop()
            return out
        if tool == "find_corp":
            self.payloads["find_corp"] = self._corp.get(
                args["symbol"], {"symbol": args["symbol"], "industry_code": ""}
            )
        return await super().call(
            source=source,
            server_id=server_id,
            tool=tool,
            args=args,
            run_as_user_id=run_as_user_id,
            request_id=request_id,
        )


def _corp(ksic, name):
    return {"industry_code": ksic, "corp_name": name}


FIN_LARGE = _item("003550", "kospi", "0021", "금융", "large")


async def test_finance_large_holding_becomes_holding_company():
    tools = _CorpTools([FIN_LARGE], {"003550": _corp("64992", "(주)LG")})
    got = (await _resolve(tools, ["003550"]))["003550"]
    assert (got.name, got.code, got.source, got.level) == (
        "지주회사",
        None,
        "kis+dart",
        "ksic",
    )
    assert (got.board, got.refined_from, got.rule) == ("kospi", "금융", "holding")


async def test_finance_large_securities_gets_the_kis_index_code():
    item = _item("078020", "kospi", "0021", "금융", "large")
    tools = _CorpTools([item], {"078020": _corp("66121", "LS증권(주)")})
    got = (await _resolve(tools, ["078020"]))["078020"]
    assert (got.name, got.code) == ("증권", "0024")


async def test_finance_mid_and_other_sectors_are_not_looked_up():
    tools = _CorpTools(
        [
            _item("024110", "kospi", "0021", "금융", "mid"),
            _item("005930", "kospi", "0013", "전기·전자", "mid"),
        ],
        {},
    )
    got = await _resolve(tools, ["024110", "005930"])
    assert got["024110"].name == "금융" and got["024110"].refined_from is None
    assert not any(c[1] == "find_corp" for c in tools.calls)


async def test_preferred_share_is_looked_up_with_the_common_code():
    item = _item("003555", "kospi", "0021", "금융", "large")
    tools = _CorpTools([item], {"003555": None, "003550": _corp("64992", "(주)LG")})
    got = (await _resolve(tools, ["003555"]))["003555"]
    assert got.name == "지주회사"
    looked = [c[2]["symbol"] for c in tools.calls if c[1] == "find_corp"]
    assert looked == ["003555", "003550"]


async def test_dart_failure_keeps_finance():
    tools = _CorpTools([FIN_LARGE], {})
    tools.fail.add("find_corp")
    got = (await _resolve(tools, ["003550"]))["003550"]
    assert (got.name, got.source, got.refined_from) == ("금융", "kis", None)


async def test_dart_gap_fill_to_finance_is_refined_too():
    item = _item("900001", "kosdaq", reason="MASTER_NO_SECTOR")
    tools = _CorpTools([item], {"900001": _corp("66199", "OO기업인수목적(주)")})
    got = (await _resolve(tools, ["900001"]))["900001"]
    assert (got.name, got.source, got.refined_from, got.rule) == (
        "스팩",
        "dart",
        "금융",
        "spac_name",
    )
    assert len([c for c in tools.calls if c[1] == "find_corp"]) == 1


async def test_without_dart_server_finance_stays():
    tools = _CorpTools([FIN_LARGE], {"003550": _corp("64992", "(주)LG")})
    setting = dataclasses.replace(SETTING, dart_server_id=None)
    got = (await _resolve(tools, ["003550"], setting))["003550"]
    assert got.name == "금융"
    assert not any(c[1] == "find_corp" for c in tools.calls)


# ── ma-finance-sector-split Check M-1·M-7 ──


async def test_kis_securities_mid_is_not_looked_up():
    """§8.2 #3 — KIS 가 이미 '증권' 중분류로 준 종목은 그대로."""
    item = _item("006800", "kospi", "0024", "증권", "mid")
    tools = _CorpTools([item], {})
    got = (await _resolve(tools, ["006800"]))["006800"]
    assert (got.name, got.code, got.source) == ("증권", "0024", "kis")
    assert not any(c[1] == "find_corp" for c in tools.calls)


async def test_dart_gap_fill_holding_ksic_becomes_holding_company():
    """§8.2 #7 — KIS 업종 없음 + DART 64992 → 보충 경로도 같은 규칙."""
    item = _item("900002", "kosdaq", reason="MASTER_NO_SECTOR")
    tools = _CorpTools([item], {"900002": _corp("64992", "OO홀딩스(주)")})
    got = (await _resolve(tools, ["900002"]))["900002"]
    assert (got.name, got.source, got.refined_from) == ("지주회사", "dart", "금융")


async def test_dart_failure_logs_a_warning():
    """Design §6 — DART 실패·회사 없음이면 '금융' 유지 + 경고 로그."""
    tools = _CorpTools([FIN_LARGE], {})
    tools.fail.add("find_corp")
    logger = MagicMock()
    await SectorResolver(tools=tools, logger=logger).resolve(
        ["003550"], SETTING, request_id="r"
    )
    logger.warning.assert_called_once()
    assert logger.warning.call_args.kwargs["symbol"] == "003550"
