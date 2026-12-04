"""판단 사실 계산 — 도구 응답 → JudgementFacts.

ma-judgement-criteria design §3.1, §2.2.

입력은 KIS 응답 원형 그대로다(get_price_history bars · compute_indicators values ·
get_investor_flow days · get_index_history bars).
계산은 Decimal, 퍼센트는 소수 둘째 자리.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from src.application.market_analysis.facts import compute_facts, judgement_summary
from src.domain.market_analysis.judgement_facts import EvidenceStatus, JudgementParams
from src.domain.market_analysis.report import EvidenceKey
from src.domain.market_analysis.runtime import ToolOutcome, ToolSource

D = Decimal


def _ok(tool: str, payload) -> ToolOutcome:
    return ToolOutcome(source=ToolSource.KIS, tool=tool, payload=payload)


def _err(tool: str) -> ToolOutcome:
    return ToolOutcome(source=ToolSource.KIS, tool=tool, is_error=True, error_code="X")


def _bars(closes, *, highs=None, volumes=None, last_provisional=False):
    highs = highs or closes
    volumes = volumes or [1000] * len(closes)
    rows = []
    for i, (c, h, v) in enumerate(zip(closes, highs, volumes, strict=True)):
        rows.append(
            {
                "ts": f"2026-01-{i + 1:02d}T00:00:00",
                "open": str(c),
                "high": str(h),
                "low": str(c),
                "close": str(c),
                "volume": v,
                "provisional": last_provisional and i == len(closes) - 1,
            }
        )
    return {"bars": rows}


def _index(closes):
    return {
        "bars": [
            {"date": f"d{i}", "close": str(c), "high": str(c), "provisional": False}
            for i, c in enumerate(closes)
        ]
    }


def _investor(foreign, institution):
    return {
        "days": [
            {
                "date": f"d{i}",
                "foreign_net_amount": None if f is None else str(f),
                "institution_net_amount": None if n is None else str(n),
            }
            for i, (f, n) in enumerate(zip(foreign, institution, strict=True))
        ]
    }


def _rising(n=130, start=100):
    return [start + i for i in range(n)]


def _all(daily=None, **extra):
    outcomes = {
        EvidenceKey.DAILY: _ok("get_price_history", daily or _bars(_rising())),
        EvidenceKey.INDICATORS: _ok(
            "compute_indicators", {"values": {"rsi": {"rsi": 61.234}}}
        ),
        EvidenceKey.INVESTOR: _ok(
            "get_investor_flow", _investor([5, 10, 20, 30], [-1, 5, 5, 5])
        ),
        EvidenceKey.SECTOR_INDEX: _ok("get_index_history", _index(_rising(25, 1000))),
        EvidenceKey.BOARD_INDEX: _ok("get_index_history", _index([2000] * 25)),
    }
    outcomes.update(extra)
    return outcomes


# ── 이동평균 · 추세 ────────────────────────────────────────────────────────


def test_moving_averages_slope_and_gap():
    f = compute_facts(_all(), provisional=False)
    # 종가 100..229 → 마지막 229
    assert f.close == D("229")
    assert f.ma == {5: D("227.00"), 20: D("219.50"), 60: D("199.50"), 120: D("169.50")}
    # MA20 오늘 219.5 · 5봉 전 214.5 → (219.5/214.5-1)*100 = 2.33
    assert f.ma20_slope_pct == D("2.33")
    assert f.gap_ma20_pct == D("4.33")  # 229/219.5-1
    assert f.status["daily"] is EvidenceStatus.OK


def test_short_history_leaves_long_averages_empty():
    f = compute_facts(_all(daily=_bars(_rising(30))), provisional=False)
    assert f.ma[20] is not None and f.ma[60] is None and f.ma[120] is None
    assert f.ma60_slope_pct is None


def test_volume_ratio_uses_the_previous_twenty_days():
    volumes = [1000] * 129 + [2500]
    f = compute_facts(_all(daily=_bars(_rising(), volumes=volumes)), provisional=False)
    assert f.volume_ratio == D("2.50")


def test_high_and_breakout():
    closes = [100] * 129 + [120]
    highs = [100] * 100 + [130] + [100] * 28 + [120]
    f = compute_facts(_all(daily=_bars(closes, highs=highs)), provisional=False)
    assert f.high_n == D("130") and f.high_n_bars == 130
    assert f.near_high_pct == D("92.31")
    assert f.breakout is True  # 직전 20봉 고가 100 위


def test_last_provisional_bar_marks_the_facts_provisional():
    f = compute_facts(
        _all(daily=_bars(_rising(), last_provisional=True)), provisional=False
    )
    assert f.provisional is True
    assert f.status["daily"] is EvidenceStatus.PROVISIONAL


# ── 지표 · 수급 ────────────────────────────────────────────────────────────


def test_rsi_comes_from_compute_indicators():
    assert compute_facts(_all(), provisional=False).rsi14 == D("61.23")


def test_streaks_and_five_day_sum():
    f = compute_facts(_all(), provisional=False)
    assert f.foreign_streak == 4  # 4일 연속 순매수
    assert f.institution_streak == 3  # 마지막 3일 순매수
    assert f.smart_streak == 4  # 합계 4, 15, 25, 35
    assert f.smart_net_5d == 79  # 4일치 합


def test_selling_streak_is_negative_and_empty_today_is_skipped():
    inv = _investor([10, -5, -6, None], [0, -1, -2, None])
    f = compute_facts(_all(**{EvidenceKey.INVESTOR: _ok("x", inv)}), provisional=True)
    assert f.foreign_streak == -2 and f.smart_streak == -2


# ── 업종 · 시장 ────────────────────────────────────────────────────────────


def test_sector_and_board_twenty_bar_change():
    f = compute_facts(_all(), provisional=False)
    # 업종 1000..1024 → 1024/1004-1 = 1.99%, 20일 평균 1014.5 위
    assert f.sector_change_20d == D("1.99")
    assert f.sector_above_ma20 is True
    assert f.board_change_20d == D("0.00")


# ── 근거 상태 ─────────────────────────────────────────────────────────────


def test_missing_and_failed_sources_have_status_codes():
    outcomes = _all()
    outcomes[EvidenceKey.SECTOR_INDEX] = _err("get_index_history")
    del outcomes[EvidenceKey.BOARD_INDEX]
    f = compute_facts(outcomes, provisional=False)
    assert f.status["sector_index"] is EvidenceStatus.SOURCE_UNAVAILABLE
    assert f.status["board_index"] is EvidenceStatus.NOT_REQUESTED
    assert f.sector_change_20d is None and f.board_change_20d is None


def test_too_few_bars_is_not_in_input():
    f = compute_facts(
        _all(**{EvidenceKey.SECTOR_INDEX: _ok("x", _index([1, 2, 3]))}),
        provisional=False,
    )
    assert f.status["sector_index"] is EvidenceStatus.NOT_IN_INPUT


def test_nothing_at_all_is_safe():
    f = compute_facts({}, provisional=True)
    assert f.close is None and f.ma[20] is None and f.high_n_bars == 0
    assert set(f.status.values()) == {EvidenceStatus.NOT_REQUESTED}


# ── 요약 (머리 사실 JSON) ──────────────────────────────────────────────────


def test_summary_holds_facts_signals_gate_and_status():
    f = compute_facts(_all(), provisional=False)
    s = judgement_summary(f, JudgementParams())
    assert s["judgement_facts"]["close"] == "229"
    assert "status" not in s["judgement_facts"]
    assert s["evidence_status"]["daily"] == "OK"
    # 연속 순매수 4일 · 종가=고점 · 업종 +1.99% > 시장 0%
    assert s["signals_code"] == ["SMART_MONEY", "NEAR_HIGH", "SECTOR_UP"]
    assert s["trend_gate"] is False and s["overheated"] is False


# ── ma-industry-f2 §3.3 — 재무 건전성 (F1·F2) ──

from src.domain.market_analysis.judgement_facts import JudgementFacts  # noqa: E402


def _dart(tool, payload):
    return ToolOutcome(source=ToolSource.DART, tool=tool, payload=payload)


def _fin(year, report, bs, fs="CFS"):
    return _dart(
        "get_financials",
        {
            "year": year,
            "report": report,
            "fs": fs,
            "items": [
                {"statement": "BS", "account": a, "current_amount": v}
                for a, v in bs.items()
            ]
            + [{"statement": "IS", "account": "매출액", "current_amount": 10}],
        },
    )


SPLIT_BS = {"유동자산": 1, "비유동자산": 1, "유동부채": 1, "비유동부채": 1}
ANNUAL = _fin(2025, "annual", {**SPLIT_BS, "부채총계": 300, "자본총계": 100})
LATEST = _fin(2026, "q3", {**SPLIT_BS, "부채총계": 150, "자본총계": 100})
CORP = _dart("find_corp", {"industry_code": "303"})


def test_f1_latest_report_is_preferred():
    facts = compute_facts(
        {
            EvidenceKey.DART_CORP: CORP,
            EvidenceKey.DART_FINANCIALS: ANNUAL,
            EvidenceKey.DART_FINANCIALS_LATEST: LATEST,
        },
        provisional=False,
    )
    h = facts.health
    assert (h.financial, h.basis) == (False, "KSIC 303")
    assert h.debt_ratio == Decimal("150.00")
    assert (h.period, h.source) == ("2026 3분기, 연결", "dart_financials_latest")


def test_f1_falls_back_to_annual_when_latest_failed_or_empty():
    for latest in (
        ToolOutcome(source=ToolSource.DART, tool="get_financials", is_error=True),
        _fin(2026, "q3", {}),
    ):
        facts = compute_facts(
            {
                EvidenceKey.DART_CORP: CORP,
                EvidenceKey.DART_FINANCIALS: ANNUAL,
                EvidenceKey.DART_FINANCIALS_LATEST: latest,
            },
            provisional=False,
        )
        assert facts.health.debt_ratio == Decimal("300.00")
        assert facts.health.source == "dart_financials"


def test_f1_no_financials_is_missing():
    facts = compute_facts({EvidenceKey.DART_CORP: CORP}, provisional=False)
    h = facts.health
    assert h.debt_ratio is None and h.missing_reason == "재무 누락"
    assert h.period is None and h.source is None


def test_f2_without_corp_code_the_structure_decides():
    bank = _fin(2025, "annual", {"자산총계": 1000, "부채총계": 900, "자본총계": 100})
    facts = compute_facts({EvidenceKey.DART_FINANCIALS: bank}, provisional=False)
    assert facts.health.financial is True
    assert facts.health.basis == "재무상태표 유동/비유동 구분 없음"


def test_f2_nothing_at_all_still_has_a_health_record():
    h = compute_facts({}, provisional=False).health
    assert (h.financial, h.basis, h.missing_reason) == (
        False,
        "판별 근거 없음",
        "재무 누락",
    )


def test_health_is_serialized_in_the_summary_and_defaults_to_none():
    facts = compute_facts(
        {EvidenceKey.DART_CORP: CORP, EvidenceKey.DART_FINANCIALS: ANNUAL},
        provisional=False,
    )
    data = judgement_summary(facts, JudgementParams())["judgement_facts"]
    assert data["health"]["debt_ratio"] == "300.00"
    assert data["health"]["period"] == "2025 연간, 연결"
    # 기존 생성 코드는 health 없이도 만들어진다
    assert JudgementFacts.__dataclass_fields__["health"].default is None


def test_max_debt_ratio_param():
    assert JudgementParams().max_debt_ratio_pct == Decimal("200")
    assert JudgementParams.from_dict(
        {"max_debt_ratio_pct": "250"}
    ).max_debt_ratio_pct == Decimal("250")


def test_unreadable_amount_is_missing_but_other_facts_work():
    broken = _fin(2025, "annual", {**SPLIT_BS, "부채총계": "많음", "자본총계": 100})
    facts = compute_facts({EvidenceKey.DART_FINANCIALS: broken}, provisional=False)
    assert facts.health.missing_reason == "재무 누락"
    assert facts.provisional is False


def test_comma_string_amounts_are_read():
    """Analysis I-1 — DART 금액이 '1,234' 문자열이어도 판정이 사라지지 않는다."""
    text = _fin(
        2025, "annual", {**SPLIT_BS, "부채총계": "2,085,800", "자본총계": "1,000,000"}
    )
    facts = compute_facts({EvidenceKey.DART_FINANCIALS: text}, provisional=False)
    assert facts.health.debt_ratio == Decimal("208.58")


def test_latest_without_totals_falls_back_to_annual():
    """Analysis M-4 — 최신 BS 에 총계가 없으면 연간 재무로 판정한다."""
    no_totals = _fin(2026, "q3", {**SPLIT_BS})
    facts = compute_facts(
        {
            EvidenceKey.DART_CORP: CORP,
            EvidenceKey.DART_FINANCIALS: ANNUAL,
            EvidenceKey.DART_FINANCIALS_LATEST: no_totals,
        },
        provisional=False,
    )
    assert facts.health.debt_ratio == Decimal("300.00")
    assert facts.health.source == "dart_financials"


def test_latest_and_annual_both_without_totals_keep_latest_period():
    no_totals = _fin(2026, "q3", {**SPLIT_BS})
    facts = compute_facts(
        {
            EvidenceKey.DART_FINANCIALS: _fin(2025, "annual", {**SPLIT_BS}),
            EvidenceKey.DART_FINANCIALS_LATEST: no_totals,
        },
        provisional=False,
    )
    assert facts.health.missing_reason == "재무 누락"
    assert facts.health.source == "dart_financials_latest"


def test_nan_threshold_is_rejected():
    """Analysis M-6 — NaN·무한대 기준값은 설정 검증에서 막는다."""
    for bad in ("NaN", "Infinity"):
        with pytest.raises(ValueError):
            JudgementParams.from_dict({"max_debt_ratio_pct": bad})


# ── ma-server-f1-f3 §3.1 — F1·F3 손익 묶음 (DART 추가 호출 없음) ──

from src.domain.market_analysis.fundamental_server import Amounts  # noqa: E402


def _is(account, current, previous=None, cum=None, prev_cum=None):
    return {
        "statement": "IS",
        "account": account,
        "current_amount": current,
        "previous_amount": previous,
        "current_cumulative_amount": cum,
        "previous_cumulative_amount": prev_cum,
    }


def _report(year, report, items, fs="CFS"):
    return _dart(
        "get_financials", {"year": year, "report": report, "fs": fs, "items": items}
    )


Q3_ITEMS = [
    _is("매출액", 195, 80, cum=500, prev_cum=240),
    _is("영업이익", 107, 12, cum=254, prev_cum=23),
    _is("당기순이익(손실)", 75, 10, cum=194, prev_cum=26),
    _is("당기순이익(손실)", 1, 1, cum=1, prev_cum=1),
]
ANNUAL_ITEMS = [
    _is("매출액", 334, 300),
    _is("영업이익(손실)", 44, 30),
    _is("당기순이익(손실)", 45, 20),
    _is("당기순이익(손실)", 999, 999),  # 두 번째 줄은 쓰지 않는다
    {"statement": "BS", "account": "자본총계", "current_amount": 436},
]


def test_earnings_use_cumulative_latest_and_first_net_income_row():
    facts = compute_facts(
        {
            EvidenceKey.DART_CORP: CORP,
            EvidenceKey.DART_FINANCIALS: _report(2025, "annual", ANNUAL_ITEMS),
            EvidenceKey.DART_FINANCIALS_LATEST: _report(2026, "q3", Q3_ITEMS),
        },
        provisional=False,
    )
    e = facts.earnings
    assert e.latest_period == "2026 3분기보고서 (1~9월 누적)"
    assert e.latest_operating == Amounts(254, 23)
    assert e.latest_revenue == Amounts(500, 240)
    assert e.annual_period == "2025 사업보고서 (연간)"
    assert e.annual_operating == Amounts(44, 30)
    assert e.annual_revenue == Amounts(334, 300)
    assert (e.annual_net_income, e.annual_equity) == (45, 436)
    assert e.financial is False


def test_earnings_without_latest_keep_the_annual_only():
    for latest in (
        ToolOutcome(source=ToolSource.DART, tool="get_financials", is_error=True),
        _report(2026, "q3", []),
        None,
    ):
        outcomes = {EvidenceKey.DART_FINANCIALS: _report(2025, "annual", ANNUAL_ITEMS)}
        if latest is not None:
            outcomes[EvidenceKey.DART_FINANCIALS_LATEST] = latest
        e = compute_facts(outcomes, provisional=False).earnings
        assert e.latest_period is None and e.latest_operating is None
        assert e.annual_operating == Amounts(44, 30)


def test_earnings_half_report_without_cumulative_has_no_latest_amounts():
    half = _report(2026, "half", [_is("영업이익", 5, 3)])
    e = compute_facts(
        {EvidenceKey.DART_FINANCIALS_LATEST: half}, provisional=False
    ).earnings
    assert e.latest_operating == Amounts(None, None)


def test_earnings_financial_flag_follows_the_f2_classification():
    bank_corp = _dart("find_corp", {"industry_code": "64191"})
    e = compute_facts(
        {
            EvidenceKey.DART_CORP: bank_corp,
            EvidenceKey.DART_FINANCIALS: _report(2025, "annual", ANNUAL_ITEMS),
        },
        provisional=False,
    ).earnings
    assert e.financial is True


def test_earnings_with_no_financials_is_an_empty_bundle():
    e = compute_facts({}, provisional=False).earnings
    assert (e.latest_period, e.annual_period, e.annual_equity) == (None, None, None)
