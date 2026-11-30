"""업종 강도 수집 — 지수 조회 · 강도표 · 부분 실패 · 동시 호출 상한.

Design Ref: macro-sector-brief §2.1, §3.1, §6 (A1·A2).
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.sector_strength import (
    INDEX_CONCURRENCY,
    SectorStrengthService,
)
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.sector import SECTOR_INDEX_CODES
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeTools

D = Decimal
SETTING = MarketAnalysisSetting(
    kis_server_id="kis", run_as_user_id="7", macro_bars=20, macro_basis="market"
)
# 시장 지수: KOSPI +10%, KOSDAQ 0%
BOARD_END = {"KOSPI": D("110"), "KOSDAQ": D("100")}


def _bars(end: Decimal, *, n: int = 25, provisional: bool = False) -> dict:
    rows = [{"date": f"d{i}", "close": "100"} for i in range(n - 1)]
    rows.append({"date": "today", "close": str(end), "provisional": provisional})
    return {"bars": rows}


def _payload(ends: dict[str, Decimal], provisional: bool = False):
    def build(args: dict) -> dict:
        index = args["index"]
        end = BOARD_END.get(index) or ends.get(index, D("100"))
        return _bars(end, provisional=provisional)

    return build


def _service(tools: FakeTools) -> SectorStrengthService:
    return SectorStrengthService(tools=tools, logger=MagicMock())


async def test_collects_every_sector_and_both_boards():
    tools = FakeTools()
    tools.payloads["get_index_history"] = _payload({"0013": D("115")})
    snap = await _service(tools).collect(SETTING, request_id="r")

    expected = sum(len(v) for v in SECTOR_INDEX_CODES.values())
    assert len(snap.rows) == expected
    assert len(tools.calls) == expected + 2
    assert {c[2]["limit"] for c in tools.calls} == {25}
    assert snap.board_change == {"kospi": D("10.00"), "kosdaq": D("0.00")}
    elec = next(r for r in snap.rows if (r.board, r.code) == ("kospi", "0013"))
    assert (elec.sector, elec.change_pct, elec.rel_pct, elec.rank) == (
        "전기·전자",
        D("15.00"),
        D("5.00"),
        1,
    )
    assert elec.status is EvidenceStatus.OK
    assert snap.provisional is False
    assert set(snap.index_bars) >= {"KOSPI", "KOSDAQ", "0013", "1028"}


async def test_a1_failed_sectors_are_unranked_and_the_rest_continue():
    tools = FakeTools()
    good = _payload({})

    def flaky(args):
        if args["index"] in {"0013", "0008", "1024"}:
            return {"bars": "깨진 응답"}  # 응답은 왔지만 봉이 없다
        return good(args)

    tools.payloads["get_index_history"] = flaky
    snap = await _service(tools).collect(SETTING, request_id="r")
    broken = [r for r in snap.rows if r.code in {"0013", "0008", "1024"}]
    assert all(r.rank is None for r in broken)
    assert all(r.status is EvidenceStatus.NOT_IN_INPUT for r in broken)
    ranked = [r for r in snap.rows if r.rank is not None]
    # 실패 3개 + 집계 지수 '제조' 2개(코스피·코스닥, design §12 O2)
    assert len(ranked) == len(snap.rows) - 3 - 2


async def test_tool_errors_are_source_unavailable():
    tools = FakeTools()
    tools.payloads["get_index_history"] = _payload({})
    tools.fail = {"get_index_history"}
    snap = await _service(tools).collect(SETTING, request_id="r")
    assert all(r.status is EvidenceStatus.SOURCE_UNAVAILABLE for r in snap.rows)
    assert all(r.rank is None for r in snap.rows)
    assert snap.board_change == {"kospi": None, "kosdaq": None}


async def test_missing_board_leaves_change_but_no_rank():
    tools = FakeTools()
    good = _payload({"1028": D("120")})

    def no_kosdaq(args):
        return {"bars": []} if args["index"] == "KOSDAQ" else good(args)

    tools.payloads["get_index_history"] = no_kosdaq
    snap = await _service(tools).collect(SETTING, request_id="r")
    kosdaq = [r for r in snap.rows if r.board == "kosdaq"]
    assert all(r.rank is None and r.rel_pct is None for r in kosdaq)
    elec = next(r for r in kosdaq if r.code == "1028")
    assert elec.change_pct == D("20.00")
    assert snap.board_change["kosdaq"] is None


async def test_provisional_last_bar_marks_rows_and_snapshot():
    tools = FakeTools()
    tools.payloads["get_index_history"] = _payload({}, provisional=True)
    snap = await _service(tools).collect(SETTING, request_id="r")
    assert snap.provisional is True
    assert {r.status for r in snap.rows} == {EvidenceStatus.PROVISIONAL}


async def test_longer_bars_raise_the_fetch_limit():
    tools = FakeTools()
    tools.payloads["get_index_history"] = lambda args: _bars(D("100"), n=41)
    setting = MarketAnalysisSetting(kis_server_id="kis", macro_bars=40)
    await _service(tools).collect(setting, request_id="r")
    assert {c[2]["limit"] for c in tools.calls} == {41}


async def test_no_kis_server_returns_empty_snapshot_without_calls():
    tools = FakeTools()
    snap = await _service(tools).collect(MarketAnalysisSetting(), request_id="r")
    assert snap.rows == () and tools.calls == []


async def test_a2_concurrency_is_capped():
    active = 0
    peak = 0

    class SlowTools(FakeTools):
        async def call(self, **kw):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.001)
            active -= 1
            return await super().call(**kw)

    tools = SlowTools()
    tools.payloads["get_index_history"] = _payload({})
    await _service(tools).collect(SETTING, request_id="r")
    assert 1 < peak <= INDEX_CONCURRENCY


# ── Check I-1 — 참고 자료 강도표는 순위 기준(basis) 값을 쓴다 ─────────────────


def _snapshot_rows():
    from src.application.market_analysis.sector_strength import StrengthSnapshot
    from src.domain.market_analysis.macro_brief import (
        SectorStrength,
        SectorStrengthPolicy,
    )

    def row(sector, change, rel):
        return SectorStrength(
            board="kospi",
            sector=sector,
            code="0000",
            change_pct=D(change),
            rel_pct=None if rel is None else D(rel),
            rank=None,
            status=EvidenceStatus.OK,
        )

    rows = SectorStrengthPolicy.rank(
        [
            row("금속", "4.00", None),
            row("화학", "-2.00", None),
            row("제조", "1.00", None),
        ],
        "median",
    )
    return StrengthSnapshot(rows=tuple(rows), board_change={"kospi": None})


def test_i1_describe_uses_the_ranking_basis_and_survives_missing_market():
    from src.application.market_analysis.sector_strength import describe

    text = describe(_snapshot_rows(), 20, "median")
    assert "업종 중앙값 대비" in text
    assert "1. 금속 +4.00% (중앙값 대비 +3.00%p)" in text
    assert "제조: 순위 제외" in text
    assert "데이터 없음" in text  # 시장 지수 등락만 없다


def test_index_concurrency_is_twelve():
    """실측 후속(2026-11-30): 48회 조회 15.7초 → 동시 호출 상한 12."""
    assert INDEX_CONCURRENCY == 12
