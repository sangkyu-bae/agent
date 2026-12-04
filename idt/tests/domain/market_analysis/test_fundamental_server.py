"""ma-server-f1-f3 §3.1 — F1(수익성)·F3(성장성) 서버 판정 (domain 순수 규칙)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.domain.market_analysis.fundamental_server import (
    AccountKind,
    Amounts,
    EarningsFacts,
    account_kind,
    format_won,
    server_f1,
    server_f3,
)

LATEST = "2026 3분기보고서 (1~9월 누적)"
ANNUAL = "2025 사업보고서 (연간)"
FIVE = Decimal("5")


def _e(**kw) -> EarningsFacts:
    base = dict(
        latest_period=LATEST,
        latest_operating=Amounts(4_410_000_000, 2_000_000_000),
        latest_revenue=Amounts(120_000_000_000, 100_000_000_000),
        annual_period=ANNUAL,
        annual_operating=Amounts(3_000_000_000, 1_000_000_000),
        annual_revenue=Amounts(130_000_000_000, 110_000_000_000),
        annual_net_income=6_000_000_000,
        annual_equity=100_000_000_000,
        financial=False,
    )
    base.update(kw)
    return EarningsFacts(**base)


# ── F1 ──


def test_f1_latest_cumulative_operating_profit_positive_passes():
    r = server_f1(_e())
    assert r.result == "pass"
    assert r.reason == f"{LATEST} 영업이익 44.1억 원 — 흑자"


def test_f1_falls_back_to_annual_when_latest_missing():
    r = server_f1(
        _e(latest_operating=None, annual_operating=Amounts(-39_590_701_112, None))
    )
    assert r.result == "fail"
    assert r.reason == f"{ANNUAL} 영업이익 -395.9억 원 — 적자"


def test_f1_latest_without_current_value_uses_annual():
    r = server_f1(_e(latest_operating=Amounts(None, None)))
    assert r.result == "pass" and ANNUAL in r.reason


def test_f1_zero_is_fail():
    assert server_f1(_e(latest_operating=Amounts(0, 1))).result == "fail"


def test_f1_no_operating_profit_anywhere_is_no_data():
    r = server_f1(_e(latest_operating=None, annual_operating=None))
    assert r.result == "no_data"
    assert r.reason == "계정 없음: 영업이익"


# ── F3 ──


def test_f3_revenue_growth_passes():
    r = server_f3(_e(), FIVE)
    assert (r.result, r.basis) == ("pass", "revenue")
    assert r.reason == (
        f"{LATEST} 매출 1,200.0억 원 — 전년 같은 기간 1,000.0억 원 대비 +20.00%"
    )


def test_f3_revenue_down_but_roe_over_threshold_passes():
    r = server_f3(_e(latest_revenue=Amounts(90, 100)), FIVE)
    assert (r.result, r.basis, r.roe) == ("pass", "roe", Decimal("6.00"))
    assert r.reason == f"매출 감소(-10.00%) · {ANNUAL} ROE 6% ≥ 5%"


def test_f3_revenue_down_and_roe_under_threshold_fails():
    """실측 에코프로비엠 — ROE 4.5."""
    r = server_f3(
        _e(
            latest_revenue=Amounts(90, 100),
            annual_net_income=4_500,
            annual_equity=100_000,
        ),
        FIVE,
    )
    assert (r.result, r.basis, r.roe) == ("fail", "roe", Decimal("4.50"))
    assert r.reason == f"매출 감소(-10.00%) · {ANNUAL} ROE 4.5% < 5%"


def test_f3_roe_exactly_at_threshold_passes():
    r = server_f3(
        _e(latest_revenue=Amounts(90, 100), annual_net_income=5, annual_equity=100),
        FIVE,
    )
    assert r.result == "pass"


def test_f3_financial_ignores_revenue_and_uses_roe():
    r = server_f3(
        _e(financial=True, annual_net_income=4_000, annual_equity=100_000), FIVE
    )
    assert (r.result, r.basis) == ("fail", "roe")
    assert r.reason == f"금융업 — {ANNUAL} ROE 4% < 5%"


def test_f3_falls_back_to_annual_revenue_when_latest_missing():
    r = server_f3(_e(latest_revenue=None), FIVE)
    assert (r.result, r.basis) == ("pass", "revenue")
    assert r.reason.startswith(f"{ANNUAL} 매출 1,300.0억 원 — 전기 1,100.0억 원")


def test_f3_no_revenue_and_no_roe_is_no_data():
    r = server_f3(
        _e(latest_revenue=None, annual_revenue=None, annual_net_income=None), FIVE
    )
    assert (r.result, r.basis) == ("no_data", None)
    assert r.reason == "계정 없음: 매출액 비교·ROE"


def test_f3_negative_equity_does_not_compute_roe():
    r = server_f3(
        _e(latest_revenue=Amounts(90, 100), annual_net_income=10, annual_equity=-5),
        FIVE,
    )
    assert (r.result, r.roe) == ("no_data", None)


def test_f3_revenue_down_without_roe_is_no_data():
    """매출 OR ROE — 매출이 줄고 ROE 를 모르면 F3 는 정할 수 없다."""
    r = server_f3(_e(latest_revenue=Amounts(90, 100), annual_net_income=None), FIVE)
    assert (r.result, r.basis) == ("no_data", None)
    assert r.reason == f"{LATEST} 매출 감소(-10.00%) · ROE 계산 불가"


def test_f3_previous_zero_or_negative_has_no_rate():
    r = server_f3(_e(latest_revenue=Amounts(10, 0)), FIVE)
    assert r.result == "pass" and "%" not in r.reason


# ── 계정 분류 · 금액 표기 ──


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("영업이익", AccountKind.OPERATING),
        ("영업이익(손실)", AccountKind.OPERATING),
        ("매출액", AccountKind.REVENUE),
        ("당기순이익(손실)", AccountKind.NET_INCOME),
        ("당기순이익", AccountKind.NET_INCOME),
        ("영업비용", None),
        ("법인세차감전 순이익", None),
        ("총포괄손익", None),
    ],
)
def test_account_kind(name, kind):
    assert account_kind(name) == kind


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (4_410_000_000, "44.1억 원"),
        (-39_590_701_112, "-395.9억 원"),
        (50_000_000, "50,000,000원"),
        (0, "0원"),
    ],
)
def test_format_won(value, text):
    assert format_won(value) == text


def test_earnings_to_dict_is_plain_json():
    d = _e().to_dict()
    assert d["latest_operating"] == {
        "current": 4_410_000_000,
        "previous": 2_000_000_000,
    }
    assert d["financial"] is False and d["annual_equity"] == 100_000_000_000


def test_f3_financial_without_roe_says_so_without_revenue():
    """Analysis G-2 — 금융업은 매출을 보지 않으므로 근거에 매출을 적지 않는다."""
    r = server_f3(_e(financial=True, annual_net_income=None), FIVE)
    assert (r.result, r.basis) == ("no_data", None)
    assert r.reason == "금융업 — 계정 없음: ROE"
