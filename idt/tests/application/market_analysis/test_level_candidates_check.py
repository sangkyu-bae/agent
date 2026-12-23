"""ma-missing-price-levels §3.3 — 서버 가격 후보 조립 (모드·기록·payload 변환)."""

import dataclasses
from decimal import Decimal

from src.application.market_analysis.level_candidates_check import (
    check_level_candidates,
    failed_check,
    level_bars_from_payload,
)
from src.domain.market_analysis.account import BuyVerdict, GateResult
from src.domain.market_analysis.level_candidates import LevelBar
from src.domain.market_analysis.setting import MarketAnalysisSetting

D = Decimal
PRICE = D("10000")


def _setting(mode: str) -> MarketAnalysisSetting:
    return dataclasses.replace(
        MarketAnalysisSetting.defaults(), level_candidates_mode=mode
    )


def _verdict(target=None, stop=D("9500")) -> BuyVerdict:
    return BuyVerdict(8, "enter", target, stop, None, "근거", None)


def _bars() -> list[LevelBar]:
    highs = [9700, 9800, 9900, 10500, 9900, 9800, 9700, 9600]
    lows = [9600, 9500, 9400, 9000, 9300, 9400, 9500, 9550]
    return [
        LevelBar(f"2026-01-{i + 1:02d}", D(h), D(lo))
        for i, (h, lo) in enumerate(zip(highs, lows, strict=True))
    ]


def _gate(reasons=("RR_BELOW_MIN(1.00<2.00)", "NO_SLOT")):
    calls: list[BuyVerdict] = []

    def fn(verdict: BuyVerdict) -> GateResult:
        calls.append(verdict)
        return GateResult(not reasons, tuple(reasons), PRICE, D("1.00"), D("5.00"))

    return fn, calls


def test_off_returns_the_verdict_untouched_and_no_record():
    fn, calls = _gate()
    check = check_level_candidates(_verdict(), PRICE, _bars(), _setting("off"), fn)
    assert check.verdict == _verdict() and check.gate() == {} and calls == []


def test_unknown_mode_is_off():
    fn, _ = _gate()
    check = check_level_candidates(_verdict(), PRICE, _bars(), _setting("on"), fn)
    assert check.record is None


def test_shadow_records_the_fill_but_keeps_the_verdict():
    fn, calls = _gate()
    check = check_level_candidates(_verdict(), PRICE, _bars(), _setting("shadow"), fn)
    assert check.verdict == _verdict() and check.reasons == ()
    rec = check.gate()["level_candidates"]
    assert rec["fill"] == {"target": "10500", "stop": None}
    assert rec["supports"] == [{"price": "9000", "date": "2026-01-04", "pct": "-10.00"}]
    assert rec["reasons"] == ["RR_BELOW_MIN"]  # 가격 사유만, 괄호 앞 코드
    assert (rec["price_ok"], rec["would_pass"], rec["applied"]) == (False, False, False)
    assert calls[0].target_price == D("10500")
    assert "error" not in rec


def test_live_returns_the_filled_verdict():
    fn, _ = _gate(reasons=())
    check = check_level_candidates(_verdict(), PRICE, _bars(), _setting("live"), fn)
    assert check.verdict.target_price == D("10500")
    assert check.verdict.stop_loss == D("9500")
    rec = check.record
    assert (rec["applied"], rec["price_ok"], rec["would_pass"]) == (True, True, True)


def test_live_fills_the_stop_with_the_support_price():
    fn, _ = _gate()
    verdict = _verdict(target=D("11000"), stop=None)
    check = check_level_candidates(verdict, PRICE, _bars(), _setting("live"), fn)
    assert check.verdict.stop_loss == D("9000")
    assert check.verdict.target_price == D("11000")
    assert check.record["missing"] == "stop_only"


def test_no_candidate_reasons_reach_the_gate_only_in_live():
    fn, calls = _gate()
    for mode, expected in (("shadow", ()), ("live", ("NO_RESISTANCE_ABOVE",))):
        check = check_level_candidates(_verdict(), PRICE, [], _setting(mode), fn)
        assert check.reasons == expected
        assert check.record["no_candidate"] == ["NO_RESISTANCE_ABOVE"]
        assert check.record["fill"] is None and check.record["would_pass"] is None
    assert calls == []


def test_one_side_still_missing_is_not_applied():
    fn, calls = _gate()
    verdict = _verdict(target=None, stop=None)
    bars = [dataclasses.replace(b, low=D(9400)) for b in _bars()]  # 저점 없음
    check = check_level_candidates(verdict, PRICE, bars, _setting("live"), fn)
    rec = check.record
    assert rec["fill"] == {"target": "10500", "stop": None}
    assert rec["no_candidate"] == ["NO_SUPPORT_BELOW"] and rec["rr"] is None
    assert rec["applied"] is False and calls == []
    assert check.verdict == verdict  # 판정에 못 쓰는 값은 판단에 넣지 않는다
    assert check.reasons == ("NO_SUPPORT_BELOW",)


def test_failed_check_records_the_error_unless_off():
    assert failed_check(_verdict(), _setting("off")).record is None
    check = failed_check(_verdict(), _setting("shadow"))
    assert check.record == {"mode": "shadow", "error": "판정 실패"}
    assert check.verdict == _verdict()


def test_level_bars_from_payload_drops_provisional_and_broken_rows():
    payload = {
        "bars": [
            {"ts": "2026-01-02T00:00:00", "high": "110", "low": 90, "close": 100},
            {"ts": "2026-01-01", "high": 105, "low": 95},
            {"ts": "2026-01-03", "high": 120, "low": 100, "provisional": True},
            {"ts": "2026-01-04", "high": None, "low": 100},
            {"ts": "2026-01-05", "high": 100, "low": 0},
            {"ts": "2026-01-06", "high": "0", "low": "0"},
            "x",
        ]
    }
    assert level_bars_from_payload(payload) == (
        LevelBar("2026-01-01", D(105), D(95)),
        LevelBar("2026-01-02", D(110), D(90)),
    )
    assert level_bars_from_payload(None) == ()
    assert level_bars_from_payload({"bars": "x"}) == ()
