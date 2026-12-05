"""ma-position-sizing §3.1, T-13 — 진입 게이트와 비중 정책은 같은 최소 점수를 쓴다.

`min_score_by_regime` 은 결정 지점 `MarketAnalysisSetting.min_score()` 로만 읽는다.
허용: 결정 지점(setting.py)·설정 검증·저장소·모델·API 매핑.
"""

import dataclasses
import re
from decimal import Decimal
from pathlib import Path

from src.domain.market_analysis.account import BuyVerdict, EntryGatePolicy
from src.domain.market_analysis.position_sizing import decide_slot_weight
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import Regime

_SRC = Path(__file__).resolve().parents[3] / "src"
_ALLOWED_FILES = {
    "domain/market_analysis/setting.py",
    "domain/market_analysis/setting_validation.py",
    "infrastructure/market_analysis/repositories.py",
    "infrastructure/market_analysis/models.py",
    "api/routes/market_analysis_router.py",
}
_READ = re.compile(r"\.min_score_by_regime\b")


def test_min_score_by_regime_is_read_only_through_min_score():
    offenders = [
        f"{path.relative_to(_SRC).as_posix()}:{no}"
        for path in _SRC.rglob("*.py")
        if path.relative_to(_SRC).as_posix() not in _ALLOWED_FILES
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _READ.search(line)
    ]
    assert offenders == []


def test_min_score_defaults_to_ten_for_unknown_regime():
    s = MarketAnalysisSetting.defaults()
    assert s.min_score("bull") == 6 and s.min_score("unknown") == 10


def test_gate_and_sizing_agree_on_the_minimum():
    s = dataclasses.replace(
        MarketAnalysisSetting.defaults(), min_score_by_regime={"neutral": 9}
    )
    verdict = BuyVerdict(
        score=9,
        decision="enter",
        target_price=Decimal("12000"),
        stop_loss=Decimal("9500"),
        investment_period=None,
        rationale="",
        skip_reason=None,
    )
    gate = EntryGatePolicy.check(
        verdict,
        price=Decimal("10000"),
        regime=Regime.NEUTRAL,
        setting=s,
        open_positions=0,
        already_held=False,
        provisional=False,
    )
    sizing = decide_slot_weight(regime=Regime.NEUTRAL, score=9, setting=s)
    assert gate.passed is True  # 9 >= 9
    assert sizing.min_score == 9 and sizing.reasons == ("SCORE_BOUNDARY",)
