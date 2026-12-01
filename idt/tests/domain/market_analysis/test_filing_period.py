"""정기보고서 선택 규칙 — dart-latest-financials design §3.1, §8.2.

12월 결산 법인의 법정 제출 기한(사업보고서 3/31, 1분기 5/15, 반기 8/14, 3분기 11/14)
다음 날부터 그 보고서를 쓴다.
"""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.market_analysis.filing_period import (
    FilingKind,
    FilingPeriod,
    filing_targets,
)

A = FilingKind.ANNUAL
Q1 = FilingKind.Q1
H = FilingKind.HALF
Q3 = FilingKind.Q3


def _p(year: int, kind: FilingKind) -> FilingPeriod:
    return FilingPeriod(year, kind)


@pytest.mark.parametrize(
    ("today", "latest", "latest_fallback"),
    [
        (date(2026, 1, 1), _p(2025, Q3), _p(2025, H)),
        (date(2026, 3, 31), _p(2025, Q3), _p(2025, H)),
        (date(2026, 4, 1), None, None),
        (date(2026, 5, 15), None, None),
        (date(2026, 5, 16), _p(2026, Q1), None),
        (date(2026, 8, 14), _p(2026, Q1), None),
        (date(2026, 8, 15), _p(2026, H), _p(2026, Q1)),
        (date(2026, 11, 14), _p(2026, H), _p(2026, Q1)),
        (date(2026, 11, 15), _p(2026, Q3), _p(2026, H)),
        (date(2026, 12, 31), _p(2026, Q3), _p(2026, H)),
    ],
)
def test_latest_target_follows_filing_deadlines(today, latest, latest_fallback):
    targets = filing_targets(today)
    assert targets.latest == latest
    assert targets.latest_fallback == latest_fallback


@pytest.mark.parametrize(
    "today",
    [date(2026, 1, 1), date(2026, 3, 31), date(2026, 4, 1), date(2026, 12, 31)],
)
def test_annual_target_is_last_year_with_one_year_fallback(today):
    # 1~3월에도 전년 사업보고서를 먼저 부른다 — 조기 제출 종목을 놓치지 않고,
    # 비면 전전년으로 내려간다 (기존: 1~3월 빈 결과로 끝남)
    targets = filing_targets(today)
    assert targets.annual == _p(2025, A)
    assert targets.annual_fallback == _p(2024, A)


def test_previous_steps_back_one_filing():
    assert _p(2026, Q3).previous() == _p(2026, H)
    assert _p(2026, H).previous() == _p(2026, Q1)
    assert _p(2026, Q1).previous() == _p(2025, A)
    assert _p(2026, A).previous() == _p(2025, A)


def test_period_end_is_balance_sheet_date():
    assert _p(2026, Q1).period_end() == date(2026, 3, 31)
    assert _p(2026, H).period_end() == date(2026, 6, 30)
    assert _p(2026, Q3).period_end() == date(2026, 9, 30)
    assert _p(2025, A).period_end() == date(2025, 12, 31)


def test_label_names_report_and_range():
    assert _p(2026, Q3).label() == "2026 3분기보고서 (1~9월 누적)"
    assert _p(2026, H).label() == "2026 반기보고서 (1~6월 누적)"
    assert _p(2026, Q1).label() == "2026 1분기보고서 (1~3월)"
    assert _p(2025, A).label() == "2025 사업보고서 (연간)"


def test_tool_args_match_dart_get_financials():
    assert _p(2026, Q3).tool_args("005930") == {
        "symbol": "005930",
        "year": 2026,
        "report": "q3",
    }
    assert _p(2025, A).tool_args("005930")["report"] == "annual"


def test_cumulative_flag():
    assert not _p(2025, A).is_interim
    assert _p(2026, Q1).is_interim and _p(2026, Q3).is_interim
