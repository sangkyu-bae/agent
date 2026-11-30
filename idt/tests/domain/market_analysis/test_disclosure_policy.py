"""보유 중 공시 판별 — ma-sell-disclosures Design §3 (T1~T8)."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from src.domain.market_analysis.disclosure import (
    DisclosureAlertPolicy,
    DisclosureCategory,
    DisclosureCheck,
    DisclosureItem,
    DisclosureStatus,
    Flagged,
)

C = DisclosureCategory


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("상장폐지결정", C.DELISTING),
        ("상장폐지 사유 발생", C.DELISTING),
        ("매매거래정지(기업의 주요경영사항 관련)", C.TRADING_HALT),
        ("주권매매거래정지", C.TRADING_HALT),
        ("관리종목지정(감사의견 거절)", C.ADMIN_ISSUE),
        ("투자주의환기종목지정", C.ADMIN_ISSUE),
        ("공개매수신고서", C.TENDER_OFFER),
        ("감사보고서제출(의견거절)", C.AUDIT_OPINION),
        ("감사의견 비적정설에 대한 조회공시 요구", C.AUDIT_OPINION),
        ("한정의견 감사보고서", C.AUDIT_OPINION),
        ("회생절차개시신청", C.INSOLVENCY),
        ("파산신청", C.INSOLVENCY),
        ("부도발생", C.DEFAULT),
        ("영업정지", C.DEFAULT),
        ("횡령ㆍ배임혐의발생", C.MISCONDUCT),
        ("불성실공시법인지정", C.UNFAITHFUL),
    ],
)
def test_t1_critical_categories(title, expected):
    assert DisclosureAlertPolicy.classify(title) == (expected, False)


@pytest.mark.parametrize(
    "title",
    ["매매거래정지해제", "관리종목지정해제", "상장폐지사유해소", "매매거래재개"],
)
def test_t2_release_words_make_it_general(title):
    assert DisclosureAlertPolicy.classify(title) == (None, False)


def test_t3_correction_prefix_is_stripped_and_marked():
    assert DisclosureAlertPolicy.classify(
        "[기재정정]매매거래정지(기업의 주요경영사항 관련)"
    ) == (C.TRADING_HALT, True)
    assert DisclosureAlertPolicy.classify("[첨부정정][기재정정]상장폐지결정") == (
        C.DELISTING,
        True,
    )


def test_t4_bank_suspension_is_default_not_trading_halt():
    assert DisclosureAlertPolicy.classify("당좌거래정지(은행거래정지)") == (
        C.DEFAULT,
        False,
    )


@pytest.mark.parametrize(
    "title",
    [
        "주요사항보고서(유상증자결정)",
        "영업(잠정)실적(공정공시)",
        "임원ㆍ주요주주특정증권등소유상황보고서",
        "[기재정정]분기보고서 (2026.09)",
        "",
    ],
)
def test_t5_general_titles(title):
    category, _ = DisclosureAlertPolicy.classify(title)
    assert category is None


@pytest.mark.parametrize(
    ("entry", "now", "days"),
    [
        (datetime(2026, 11, 26, 1, 0), datetime(2026, 11, 26, 6, 30), 1),
        (datetime(2026, 11, 21, 1, 0), datetime(2026, 11, 26, 6, 30), 5),
        (datetime(2026, 9, 27, 1, 0), datetime(2026, 11, 26, 6, 30), 30),
    ],
)
def test_t6_window_days(entry, now, days):
    assert DisclosureAlertPolicy.window_days(entry, now) == days


def _item(day: str, title: str = "공시") -> DisclosureItem:
    return DisclosureItem(
        date=date.fromisoformat(day), title=title, filer="회사", rcept_no=day
    )


def test_t7_since_entry_uses_kst_day():
    # 2026-11-25 16:00 UTC = 11-26 01:00 KST → 진입일 11-26
    entry = datetime(2026, 11, 25, 16, 0)
    assert DisclosureAlertPolicy.entry_day(entry) == date(2026, 11, 26)
    items = [_item("2026-11-27"), _item("2026-11-26"), _item("2026-11-25")]
    kept = DisclosureAlertPolicy.since_entry(items, entry)
    assert [i.date.isoformat() for i in kept] == ["2026-11-27", "2026-11-26"]


def test_t8_to_gate_shapes():
    off = DisclosureCheck(status=DisclosureStatus.OFF).to_gate()
    assert off == {
        "status": "off",
        "since": None,
        "count": 0,
        "truncated": False,
        "error": None,
        "critical": [],
    }
    failed = DisclosureCheck(
        status=DisclosureStatus.FAILED,
        since=date(2026, 11, 20),
        error_code="DART_UNAVAILABLE",
    ).to_gate()
    assert failed["status"] == "failed" and failed["error"] == "DART_UNAVAILABLE"
    assert failed["since"] == "2026-11-20"

    halt = _item("2026-11-28", "[기재정정]매매거래정지")
    ok = DisclosureCheck(
        status=DisclosureStatus.OK,
        since=date(2026, 11, 20),
        items=(halt, _item("2026-11-24")),
        critical=(Flagged(halt, C.TRADING_HALT, True),),
        truncated=True,
    ).to_gate()
    assert ok["count"] == 2 and ok["truncated"] is True
    assert ok["critical"] == [
        {
            "date": "2026-11-28",
            "category": "trading_halt",
            "title": "[기재정정]매매거래정지",
            "rcept_no": "2026-11-28",
            "corrected": True,
        }
    ]


def test_flag_all_keeps_order_and_marks_corrections():
    items = [
        _item("2026-11-28", "[기재정정]상장폐지결정"),
        _item("2026-11-27", "분기보고서"),
        _item("2026-11-26", "공개매수신고서"),
    ]
    flagged = DisclosureAlertPolicy.flag_all(items)
    assert [(f.category, f.corrected) for f in flagged] == [
        (C.DELISTING, True),
        (C.TENDER_OFFER, False),
    ]


# analysis G3·G4 — 공백 정규화, 철회·종결·종료는 일반


@pytest.mark.parametrize(
    "title",
    ["공개매수철회신고서", "회생절차종결결정", "회생절차 종료", "상장폐지결정 철회"],
)
def test_g4_withdrawal_and_closing_words_make_it_general(title):
    assert DisclosureAlertPolicy.classify(title) == (None, False)


def test_g3_any_unicode_whitespace_is_ignored():
    assert DisclosureAlertPolicy.classify("매매\t거래　정지\n(사유)") == (
        C.TRADING_HALT,
        False,
    )


def test_t8b_empty_gate_shape():
    gate = DisclosureCheck(
        status=DisclosureStatus.EMPTY, since=date(2026, 11, 21)
    ).to_gate()
    assert gate == {
        "status": "empty",
        "since": "2026-11-21",
        "count": 0,
        "truncated": False,
        "error": None,
        "critical": [],
    }
