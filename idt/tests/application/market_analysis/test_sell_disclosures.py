"""보유 중 공시 조회·참고 자료 블록 — ma-sell-disclosures Design §5·§7 (T9~T16)."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from src.application.market_analysis.sell_disclosures import (
    BLOCK_CHARS_MAX,
    fetch_disclosures,
    render_disclosure_blocks,
)
from src.domain.market_analysis.account import Position
from src.domain.market_analysis.disclosure import (
    DisclosureCategory,
    DisclosureCheck,
    DisclosureItem,
    DisclosureStatus,
    Flagged,
)
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeTools

NOW = datetime(2026, 11, 26, 6, 30)  # 서울 15:30
SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(),
    kis_server_id="kis-1",
    dart_server_id="dart-1",
    run_as_user_id="7",
)
POSITION = Position(
    id=1,
    symbol="005930",
    name="삼성전자",
    sector=None,
    slot_weight=Decimal("1"),
    entry_price=Decimal("70000"),
    entry_at=datetime(2026, 11, 21, 1, 0),  # 서울 11-21 10:00
    target_price=Decimal("80000"),
    stop_loss=Decimal("65000"),
)


def _row(day, title, filer="삼성전자"):
    return {
        "date": day,
        "title": title,
        "filer": filer,
        "remark": "유",
        "rcept_no": f"{day.replace('-', '')}000001",
        "url": "https://dart.fss.or.kr",
    }


def _payload(rows, truncated=False):
    return {"items": rows, "total_count": len(rows), "truncated": truncated}


async def _fetch(tools, setting=SETTING, logger=None):
    return await fetch_disclosures(
        tools,
        setting,
        POSITION,
        now=NOW,
        logger=logger or MagicMock(),
        request_id="r",
    )


async def test_t9_off_when_dart_not_configured():
    tools = FakeTools()
    check = await _fetch(tools, dataclasses.replace(SETTING, dart_server_id=None))
    assert check.status is DisclosureStatus.OFF
    assert tools.calls == []


async def test_t10_ok_filters_pre_entry_and_flags_critical():
    tools = FakeTools()
    tools.payloads["list_disclosures"] = _payload(
        [
            _row("2026-11-25", "[기재정정]매매거래정지(기업의 주요경영사항 관련)"),
            _row("2026-11-21", "분기보고서 (2026.09)"),
            _row("2026-11-20", "상장폐지결정"),  # 진입 전 — 빠진다
        ]
    )
    check = await _fetch(tools)
    assert tools.calls == [
        (ToolSource.DART, "list_disclosures", {"symbol": "005930", "days": 5})
    ]
    assert check.status is DisclosureStatus.OK
    assert check.since == date(2026, 11, 21)
    assert [i.date.isoformat() for i in check.items] == ["2026-11-25", "2026-11-21"]
    assert [(f.category, f.corrected) for f in check.critical] == [
        (DisclosureCategory.TRADING_HALT, True)
    ]


async def test_t11_empty_when_nothing_after_entry():
    tools = FakeTools()
    tools.payloads["list_disclosures"] = _payload([_row("2026-11-20", "상장폐지결정")])
    check = await _fetch(tools)
    assert check.status is DisclosureStatus.EMPTY
    assert check.items == () and check.critical == ()


async def test_t12_tool_error_is_failed_with_code():
    tools = FakeTools()
    tools.fail.add("list_disclosures")
    tools.fail_code = "DART_UNAVAILABLE"
    logger = MagicMock()
    check = await _fetch(tools, logger=logger)
    assert check.status is DisclosureStatus.FAILED
    assert check.error_code == "DART_UNAVAILABLE"
    logger.warning.assert_called_once()


async def test_t13_bad_payload_is_failed():
    tools = FakeTools()
    tools.payloads["list_disclosures"] = ["not", "a", "dict"]
    check = await _fetch(tools)
    assert (check.status, check.error_code) == (DisclosureStatus.FAILED, "BAD_PAYLOAD")


async def test_t13b_unreadable_row_is_skipped():
    tools = FakeTools()
    tools.payloads["list_disclosures"] = _payload(
        [
            {"date": "어제", "title": "상장폐지결정"},
            _row("2026-11-24", "공개매수신고서"),
        ]
    )
    check = await _fetch(tools)
    assert [i.title for i in check.items] == ["공개매수신고서"]


async def test_t14_exception_is_failed_and_logged():
    tools = MagicMock()

    async def boom(**_kw):
        raise RuntimeError("down")

    tools.call = boom
    logger = MagicMock()
    check = await _fetch(tools, logger=logger)
    assert (check.status, check.error_code) == (DisclosureStatus.FAILED, "EXCEPTION")
    logger.warning.assert_called_once()
    assert logger.warning.call_args.kwargs["exception"].args == ("down",)


def _item(day, title, filer="삼성전자"):
    return DisclosureItem(
        date=date.fromisoformat(day), title=title, filer=filer, rcept_no=day
    )


def test_t15_critical_block_first_then_list():
    halt = _item(
        "2026-11-25", "[기재정정]매매거래정지(사유)\n줄바꿈", "유가증권시장본부"
    )
    check = DisclosureCheck(
        status=DisclosureStatus.OK,
        since=date(2026, 11, 21),
        items=(halt, _item("2026-11-22", "분기보고서")),
        critical=(Flagged(halt, DisclosureCategory.TRADING_HALT, True),),
    )
    critical, listing = render_disclosure_blocks(check)
    assert critical.startswith("[중대 공시 — 서버 판별]\n")
    assert (
        "- 2026-11-25 · 매매거래정지 · [기재정정]매매거래정지(사유) 줄바꿈 (정정)"
        in critical
    )
    assert listing.startswith(
        "[보유 중 공시 — 진입 이후 2026-11-21~, 제목만 있고 본문은 없음]"
    )
    assert "- 2026-11-22 · 분기보고서 · 삼성전자" in listing
    assert "\n줄바꿈" not in listing


def test_t15b_list_is_capped_by_count_and_chars():
    many = tuple(_item("2026-11-25", f"공시 {n}") for n in range(30))
    check = DisclosureCheck(
        status=DisclosureStatus.OK, since=date(2026, 11, 21), items=many, truncated=True
    )
    (listing,) = render_disclosure_blocks(check)
    assert listing.count("\n- ") == 20
    assert "… 외 10건" in listing
    assert "(DART 100건 초과 — 최신 100건만)" in listing

    long = tuple(_item("2026-11-25", "가" * 300) for _ in range(20))
    (listing,) = render_disclosure_blocks(
        dataclasses.replace(check, items=long, truncated=False)
    )
    assert len(listing) <= BLOCK_CHARS_MAX
    assert "… 외" in listing


def test_t16_status_texts():
    since = date(2026, 11, 21)
    assert render_disclosure_blocks(DisclosureCheck(DisclosureStatus.OFF)) == []
    (empty,) = render_disclosure_blocks(
        DisclosureCheck(DisclosureStatus.EMPTY, since=since)
    )
    assert empty == "[보유 중 공시 — 진입 이후]\n진입 이후 공시 없음 (조회 2026-11-21~)"
    (failed,) = render_disclosure_blocks(
        DisclosureCheck(DisclosureStatus.FAILED, since=since, error_code="EXCEPTION")
    )
    assert (
        failed == "[보유 중 공시 — 진입 이후]\n데이터 없음 (공시 조회 실패: EXCEPTION)"
    )


def test_g1_both_blocks_stay_within_total_cap():
    """analysis G1 — 중대 공시가 많고 길어도 두 블록 합계가 상한 안이다."""
    title = "[기재정정]매매거래정지(기업의 주요경영사항 관련 사유) " * 3
    items = tuple(_item("2026-11-25", f"{title}{n}") for n in range(20))
    flagged = tuple(Flagged(i, DisclosureCategory.TRADING_HALT, True) for i in items)
    check = DisclosureCheck(
        status=DisclosureStatus.OK,
        since=date(2026, 11, 21),
        items=items,
        critical=flagged,
        truncated=True,
    )
    critical, listing = render_disclosure_blocks(check)
    assert len(critical) + 2 + len(listing) <= BLOCK_CHARS_MAX
    assert "… 외 중대" in critical
    assert listing.startswith("[보유 중 공시 — 진입 이후 2026-11-21~")
    assert "(DART 100건 초과 — 최신 100건만)" in listing


def test_g2_filer_newlines_are_flattened():
    check = DisclosureCheck(
        status=DisclosureStatus.OK,
        since=date(2026, 11, 21),
        items=(_item("2026-11-22", "분기보고서", "삼성\n전자"),),
    )
    (listing,) = render_disclosure_blocks(check)
    assert "- 2026-11-22 · 분기보고서 · 삼성 전자" in listing
