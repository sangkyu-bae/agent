"""재무 건전성(F2) 서버 판정 — ma-industry-f2 Design §3 (H1~H4).

계정값은 2026-12-01 로컬 ma_evidence 의 DART 주요계정(연결, 2025 연간) 그대로.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.domain.market_analysis.financial_health import (
    FinancialHealth,
    assess,
    classify_financial,
    period_label,
    server_f2,
)

D = Decimal
SPLIT = {"유동자산": 1, "비유동자산": 1, "유동부채": 1, "비유동부채": 1}
FIN_BS = {
    "자산총계": 81173768149523,
    "부채총계": 74451363015539,
    "자본총계": 6722405133984,
}


# H1 — 금융업 판별


@pytest.mark.parametrize(
    ("code", "bs", "financial", "basis"),
    [
        ("66121", SPLIT, True, "KSIC 66121"),
        ("64110", SPLIT, True, "KSIC 64110"),
        ("651", SPLIT, True, "KSIC 651"),
        ("649", SPLIT, True, "KSIC 649"),
        ("64992", SPLIT, False, "KSIC 64992 지주회사 — 일반"),
        ("631", SPLIT, False, "KSIC 631"),
        (None, FIN_BS, True, "재무상태표 유동/비유동 구분 없음"),
        ("", FIN_BS, True, "재무상태표 유동/비유동 구분 없음"),
        (None, {}, False, "판별 근거 없음"),
        ("264", FIN_BS, True, "재무상태표 유동/비유동 구분 없음"),
    ],
)
def test_h1_classify_financial(code, bs, financial, basis):
    assert classify_financial(code, bs) == (financial, basis)


def test_h1_holding_wins_over_structure():
    """지주회사 코드면 구조가 금융 같아도 일반 — 코드가 먼저."""
    assert classify_financial("64992", FIN_BS) == (False, "KSIC 64992 지주회사 — 일반")


# H2 — 실데이터 (§1.2)

REAL = {
    "키움증권": ("66121", FIN_BS, True, None),
    "유비쿼스홀딩스": (
        "64992",
        {
            **SPLIT,
            "자산총계": 417187552636,
            "부채총계": 33283032452,
            "자본총계": 383904520184,
        },
        False,
        D("8.67"),
    ),
    "삼성전자": (
        "264",
        {
            **SPLIT,
            "자산총계": 566942110000000,
            "부채총계": 130621773000000,
            "자본총계": 436320337000000,
        },
        False,
        D("29.94"),
    ),
    "모베이스전자": (
        "303",
        {
            **SPLIT,
            "자산총계": 774874072694,
            "부채총계": 523763089718,
            "자본총계": 251110982976,
        },
        False,
        D("208.58"),
    ),
    "다우기술": (
        "631",
        {
            **SPLIT,
            "자산총계": 82950227249756,
            "부채총계": 75456002681683,
            "자본총계": 7494224568073,
        },
        False,
        D("1006.86"),
    ),
}


@pytest.mark.parametrize("name", list(REAL))
def test_h2_real_companies(name):
    code, bs, financial, ratio = REAL[name]
    h = assess(code, bs, period="2025 연간, 연결", source="dart_financials")
    assert h.financial is financial, name
    assert h.debt_ratio == ratio, name


# H3 — 서버 F2


def _h(ratio, *, financial=False, missing=None, basis="KSIC 303"):
    return FinancialHealth(
        financial=financial,
        basis=basis,
        debt_ratio=None if ratio is None else D(ratio),
        period="2025 연간, 연결",
        source="dart_financials",
        missing_reason=missing,
    )


@pytest.mark.parametrize(
    ("health", "result", "reason"),
    [
        (_h("199.99"), "pass", "부채비율 199.99% < 200% (2025 연간, 연결)"),
        (_h("200"), "fail", "부채비율 200% ≥ 200% (2025 연간, 연결)"),
        (_h("208.58"), "fail", "부채비율 208.58% ≥ 200% (2025 연간, 연결)"),
        (
            _h(None, missing="자본잠식"),
            "fail",
            "자본잠식 — 자본총계 0 이하 (2025 연간, 연결)",
        ),
        (
            _h(None, missing="재무 누락"),
            "no_data",
            "재무 누락 — 부채총계·자본총계 없음",
        ),
        (
            _h(None, financial=True, basis="KSIC 66121"),
            "no_data",
            "금융업(KSIC 66121) — 부채비율 기준 미적용",
        ),
    ],
)
def test_h3_server_f2(health, result, reason):
    f2 = server_f2(health, D("200"))
    assert (f2.result, f2.reason) == (result, reason)


def test_h3_capital_impairment_from_assess():
    h = assess(
        "303", {**SPLIT, "부채총계": 100, "자본총계": -5}, period="p", source="s"
    )
    assert h.debt_ratio is None and h.missing_reason == "자본잠식"
    h0 = assess(
        "303", {**SPLIT, "부채총계": 100, "자본총계": 0}, period="p", source="s"
    )
    assert h0.missing_reason == "자본잠식"


def test_h3_missing_accounts():
    h = assess("303", {**SPLIT, "부채총계": 100}, period=None, source=None)
    assert h.debt_ratio is None and h.missing_reason == "재무 누락"


def test_h3_financial_skips_ratio():
    h = assess("66121", FIN_BS, period="p", source="s")
    assert h.financial and h.debt_ratio is None and h.missing_reason is None


# H4 — 기간 문자열·직렬화


@pytest.mark.parametrize(
    ("year", "report", "fs", "label"),
    [
        (2025, "annual", "CFS", "2025 연간, 연결"),
        (2026, "q3", "OFS", "2026 3분기, 별도"),
        (2026, "half", "CFS", "2026 반기, 연결"),
        (2026, "q1", "CFS", "2026 1분기, 연결"),
        (2026, "weird", None, "2026 weird"),
        (None, "annual", "CFS", "연간, 연결"),  # Analysis M-5
        (None, None, None, ""),
    ],
)
def test_h4_period_label(year, report, fs, label):
    assert period_label(year, report, fs) == label


def test_h4_to_dict():
    assert _h("208.58").to_dict() == {
        "financial": False,
        "basis": "KSIC 303",
        "debt_ratio": "208.58",
        "period": "2025 연간, 연결",
        "source": "dart_financials",
        "missing_reason": None,
    }
