"""시장 분산일 게이트 — 매수 판단 조립 (판정 규칙은 domain.distribution).

Design Ref: ma-distribution-days §3.5 — 체제 단계가 받은 지수 봉(AnalysisTarget.
index_daily)에서 매수 대상 시장의 지수를 골라 판정하고, 모드는 여기서만 적용한다.
새 조회는 없다. 재진입·재무·동반 등락 게이트와 같은 모양.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.facts import judgement_params
from src.domain.market_analysis.distribution import (
    DistributionAssessment,
    DistributionMode,
    IndexBar,
    IndexBars,
    assess_distribution,
    distribution_reason,
    index_for_board,
)
from src.domain.market_analysis.report import AnalysisTarget
from src.domain.market_analysis.setting import MarketAnalysisSetting

BARS_SHORT = "지수 봉 부족"
CHECK_FAILED = "판정 실패"


def index_bars_from_payload(rows: Any) -> IndexBars:
    """get_index_history 의 bars → IndexBar. 날짜·종가가 없는 행은 뺀다."""
    if not isinstance(rows, list):
        return ()
    out: list[IndexBar] = []
    for row in rows:
        bar = _bar(row) if isinstance(row, dict) else None
        if bar is not None:
            out.append(bar)
    return tuple(out)


def _bar(row: dict[str, Any]) -> IndexBar | None:
    day, close = str(row.get("date") or "")[:10], _dec(row.get("close"))
    if len(day) != 10 or close is None:
        return None
    return IndexBar(
        day, close, _volume(row.get("volume")), bool(row.get("provisional"))
    )


def _volume(value: Any) -> int | None:
    """정수·정수 문자열("470,174")만, 0 이하·소수·bool 은 None (Analysis G-3)."""
    number = _dec(value)
    if number is None or number <= 0 or number != number.to_integral_value():
        return None
    return int(number)


def _dec(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None


@dataclass(frozen=True)
class DistributionCheck:
    """게이트에 넘길 사유(live 만)와 gate.distribution 기록(off 면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"distribution": self.record}


def distribution_mode(setting: MarketAnalysisSetting) -> DistributionMode:
    try:
        return DistributionMode(setting.distribution_mode)
    except ValueError:
        return DistributionMode.OFF


def target_index(target: AnalysisTarget) -> str:
    return index_for_board(target.sector.board if target.sector else None)


def check_distribution(
    target: AnalysisTarget, setting: MarketAnalysisSetting
) -> DistributionCheck:
    mode = distribution_mode(setting)
    if mode is DistributionMode.OFF:
        return DistributionCheck()
    index = target_index(target)
    params = judgement_params(setting)
    a = assess_distribution(
        target.index_daily.get(index, ()),
        window=params.distribution_window,
        decline_pct=params.distribution_decline_pct,
        threshold=params.distribution_threshold,
    )
    if a.count is None:
        return failed(mode, index, BARS_SHORT)
    live = mode is DistributionMode.LIVE and a.would_block
    reason = distribution_reason(index, a.count, params.distribution_window)
    return DistributionCheck((reason,) if live else (), _record(mode, index, params, a))


def failed(mode: DistributionMode, index: str, error: str) -> DistributionCheck:
    return DistributionCheck(
        record={"mode": mode.value, "index": index, "error": error}
    )


def failed_check(
    target: AnalysisTarget, setting: MarketAnalysisSetting
) -> DistributionCheck:
    """판정 중 예상 밖 예외 — 막지 않고 오류만 기록한다."""
    mode = distribution_mode(setting)
    if mode is DistributionMode.OFF:
        return DistributionCheck()
    return failed(mode, target_index(target), CHECK_FAILED)


def _record(
    mode: DistributionMode, index: str, params: Any, a: DistributionAssessment
) -> dict[str, Any]:
    return {
        "mode": mode.value,
        "index": index,
        "count": a.count,
        "window": params.distribution_window,
        "threshold": params.distribution_threshold,
        "decline_pct": float(params.distribution_decline_pct),
        "days": list(a.days),
        "would_block": a.would_block,
    }
