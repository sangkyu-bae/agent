"""보유 종목 동반 등락 게이트 — 매수 판단 조립 (계산·판정은 domain.correlation).

Design Ref: ma-correlation-guard §3.5 — 매수 대상 일봉은 사전 수집을 다시 쓰고
(PipelineResult.daily_closes), 보유 종목 일봉은 회차 단위 캐시로 종목당 1회만
조회한다. 모드는 여기서만 적용한다. 재진입·재무 게이트와 같은 모양.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.facts import judgement_params
from src.application.market_analysis.ports import MarketTools
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.account import Position
from src.domain.market_analysis.correlation import (
    Closes,
    CorrelationAssessment,
    CorrelationMode,
    assess_correlation,
)
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting

TARGET_MISSING = "대상 일봉 없음"
CHECK_FAILED = "동반 등락 판정 실패"
HELD_BAR_EXTRA = 10
"""보유 일봉 limit = 기간 + 1(수익률) + 여유."""


def closes_from_payload(payload: Any) -> Closes:
    """get_price_history 응답 → (날짜, 종가). 잠정(장중) 봉·날짜·종가 없는 행은 뺀다."""
    rows = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return ()
    out: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("provisional"):
            continue
        day, close = str(row.get("ts") or "")[:10], _float(row.get("close"))
        if len(day) == 10 and close is not None:
            out[day] = close
    return tuple(sorted(out.items()))


def _float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(Decimal(str(value).replace(",", "")))
    except InvalidOperation:
        return None


class HeldBarsCache:
    """회차 id 단위 보유 종목 일봉. 회차가 바뀌면 비운다 (Plan FR-05)."""

    def __init__(self, tools: MarketTools, logger: LoggerInterface) -> None:
        self._tools = tools
        self._logger = logger
        self._round: int | None = None
        self._bars: dict[str, Closes | None] = {}
        self._lock = asyncio.Lock()

    async def get(
        self,
        round_id: int | None,
        symbols: Iterable[str],
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> dict[str, Closes | None]:
        wanted = list(dict.fromkeys(symbols))
        if round_id is None:
            return await self._fetch_all(wanted, setting, request_id)
        async with self._lock:
            if round_id != self._round:
                self._round, self._bars = round_id, {}
            missing = [s for s in wanted if s not in self._bars]
            fetched = await self._fetch_all(missing, setting, request_id)
            # Analysis G-2 — 실패(None)는 남기지 않아 다음 판단에서 다시 조회한다
            self._bars.update({s: c for s, c in fetched.items() if c is not None})
            return {s: self._bars.get(s) for s in wanted}

    async def _fetch_all(
        self, symbols: list[str], setting: MarketAnalysisSetting, request_id: str
    ) -> dict[str, Closes | None]:
        got = await asyncio.gather(
            *(self._fetch(s, setting, request_id) for s in symbols)
        )
        return dict(zip(symbols, got, strict=True))

    async def _fetch(
        self, symbol: str, setting: MarketAnalysisSetting, request_id: str
    ) -> Closes | None:
        try:
            outcome = await self._tools.call(
                source=ToolSource.KIS,
                server_id=setting.kis_server_id or "",
                tool="get_price_history",
                args=_history_args(symbol, setting),
                run_as_user_id=setting.run_as_user_id or "",
                request_id=request_id,
            )
        except Exception as e:  # noqa: BLE001 — 판정 제외일 뿐, 판단은 계속 (Analysis G-1)
            self._logger.warning(
                "market_analysis correlation held bars raised",
                exception=e,
                request_id=request_id,
                symbol=symbol,
            )
            return None
        closes = () if outcome.is_error else closes_from_payload(outcome.payload)
        if not closes:  # Analysis G-3 — 빈 응답도 조회 실패로 본다
            self._logger.warning(
                "market_analysis correlation held bars failed",
                request_id=request_id,
                symbol=symbol,
                error=outcome.error_code,
            )
            return None
        return closes


def _history_args(symbol: str, setting: MarketAnalysisSetting) -> dict[str, Any]:
    window = judgement_params(setting).correlation_window
    return {"symbol": symbol, "interval": "D", "limit": window + 1 + HELD_BAR_EXTRA}


def failed_check(setting: MarketAnalysisSetting) -> CorrelationCheck:
    """판정 중 예상 밖 예외 — 막지 않고 오류만 기록한다 (Analysis G-1)."""
    mode = correlation_mode(setting)
    if mode is CorrelationMode.OFF:
        return CorrelationCheck()
    return CorrelationCheck(record={"mode": mode.value, "error": CHECK_FAILED})


@dataclass(frozen=True)
class CorrelationCheck:
    """게이트에 넘길 사유(live 만)와 gate.correlation 기록(off 면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"correlation": self.record}


def correlation_mode(setting: MarketAnalysisSetting) -> CorrelationMode:
    try:
        return CorrelationMode(setting.correlation_mode)
    except ValueError:
        return CorrelationMode.OFF


def held_symbols(held: Iterable[Position], target_symbol: str) -> list[str]:
    """비교할 보유 종목 — 대상 자신은 뺀다(재매수는 already_held 가 막는다)."""
    return [p.symbol for p in held if p.symbol != target_symbol]


async def check_correlation(
    target_closes: Closes,
    target_symbol: str,
    held: list[Position],
    cache: HeldBarsCache,
    setting: MarketAnalysisSetting,
    round_id: int | None,
    request_id: str,
) -> CorrelationCheck:
    mode = correlation_mode(setting)
    if mode is CorrelationMode.OFF:
        return CorrelationCheck()
    if not target_closes:
        return CorrelationCheck(record={"mode": mode.value, "error": TARGET_MISSING})
    symbols = held_symbols(held, target_symbol)
    bars = await cache.get(round_id, symbols, setting, request_id) if symbols else {}
    params = judgement_params(setting)
    a = assess_correlation(
        target_closes,
        bars,
        window=params.correlation_window,
        threshold=float(params.correlation_threshold),
        max_held=params.correlation_max_held,
    )
    # a.reason 은 막힘 대상일 때만 있다 — live 에서만 게이트 사유로 넘긴다
    reasons = (a.reason,) if mode is CorrelationMode.LIVE and a.reason else ()
    return CorrelationCheck(reasons, _record(mode, params, a))


def _record(mode: CorrelationMode, params: Any, a: CorrelationAssessment) -> dict:
    return {
        "mode": mode.value,
        "window": params.correlation_window,
        "threshold": float(params.correlation_threshold),
        "max_held": params.correlation_max_held,
        "pairs": [
            {"symbol": p.symbol, "corr": p.corr, "overlap": p.overlap, "note": p.note}
            for p in a.pairs
        ],
        "correlated": list(a.correlated),
        "would_block": a.would_block,
    }
