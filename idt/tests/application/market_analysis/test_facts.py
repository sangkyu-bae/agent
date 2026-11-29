"""판단 사실 계산 — 도구 응답 → JudgementFacts.

ma-judgement-criteria design §3.1, §2.2.

입력은 KIS 응답 원형 그대로다(get_price_history bars · compute_indicators values ·
get_investor_flow days · get_index_history bars).
계산은 Decimal, 퍼센트는 소수 둘째 자리.
"""

from __future__ import annotations

from decimal import Decimal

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
