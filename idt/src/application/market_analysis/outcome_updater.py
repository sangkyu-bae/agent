"""매수 판단 사후 성과 갱신 1회 — 대상 → 지수 → 종목별 일봉 → 측정 → 저장.

Design Ref: ma-outcome-tracking §2.2, §3.5, §6
- LLM 을 쓰지 않는다. 종목당 일봉 1회, 과거 판단의 첫 측정만 원주가 1회 추가 (D-4).
- 한 종목의 실패·지연은 그 종목만 남기고 다음 실행에서 다시 시도한다 (Plan FR-06).
- 최근 거래일까지 반영된 종목은 조회하지 않는다 — 재실행해도 값이 같다 (Plan SC-3).

Design Ref: ma-level-fill-outcome §3.6 — 받은 일봉으로 채운 가격 기준 도달도 같이 본다.
조회는 늘지 않는다. 채움 측정이 뒤처진 종목만 한 번 더 조회 대상에 남는다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.bounded import Bounded, BoundedStatus, bounded
from src.application.market_analysis.ports import (
    IndexBars,
    MarketTools,
    OutcomeStore,
    SettingReader,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.outcome import (
    LAST_HORIZON,
    DayBar,
    Outcome,
    OutcomeStatus,
    adjust_factor,
    base_date,
    measure,
)
from src.domain.market_analysis.outcome_run import (
    OutcomeDraft,
    RunResult,
    RunStatus,
    TrackTarget,
)
from src.domain.market_analysis.round import RoundSchedulePolicy
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting

CONCURRENCY = 3
LOOKBACK_DAYS = 10
"""휴장일·장전 판단의 기준일이 들어오도록 지수를 더 앞에서부터 읽는다."""
HISTORY_LIMIT = 200
BOARD_BATCH = 100
CALENDAR_INDEX = "KOSPI"
BOARD_RETRY_DAYS = 5
"""20거래일이 지난 뒤에도 시장 구분을 다시 찾아보는 거래일 수."""
NO_BASE_BAR = "NO_BASE_BAR"
RUN_TIMEOUT = "RUN_TIMEOUT"
_TIMED_OUT = (BoundedStatus.TIMEOUT, BoundedStatus.ABANDONED)


class _StockError(Exception):
    """한 종목만 실패로 남기는 사유 코드."""


@dataclass
class _Progress:
    """상한에 걸려도 그때까지의 결과를 남기기 위한 진행 기록."""

    last_day: date | None = None
    targets: int = 0
    saved: int = 0
    failures: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class _Market:
    days: list[date]
    closes: dict[str, dict[date, Decimal]]

    @property
    def latest(self) -> date:
        return self.days[-1]

    def closes_of(self, board: str | None) -> dict[date, Decimal] | None:
        """모르는 시장을 코스피로 보지 않는다 — 초과 수익률만 비운다 (§2.2)."""
        return self.closes.get((board or "").upper())

    def seen_by(self, closes: dict[date, Decimal]) -> _Market:
        """종목의 최근 봉이 아직 없으면 하루 전까지만 본다.

        늦게 들어온 봉을 거래정지로 굳히지 않기 위해서다 — 정말 거래정지면
        다음 거래일 실행에서 그렇게 정해진다.
        """
        return self if self.latest in closes else replace(self, days=self.days[:-1])


@dataclass(frozen=True)
class _Context:
    setting: MarketAnalysisSetting
    market: _Market
    request_id: str


class OutcomeUpdater:
    def __init__(
        self,
        *,
        store: OutcomeStore,
        index: IndexBars,
        tools: MarketTools,
        settings: SettingReader,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        max_s: float,
        stock_max_s: float,
        grace_s: float = 10.0,
    ) -> None:
        self._store = store
        self._index = index
        self._tools = tools
        self._settings = settings
        self._logger = logger
        self._now_utc = now_utc
        self._max_s = max_s
        self._stock_max_s = stock_max_s
        self._grace_s = grace_s

    async def run(self, run_id: int, request_id: str) -> RunResult:
        """선점된 실행 하나를 끝까지 돌리고 실행 기록을 닫는다."""
        progress = _Progress()
        try:
            done = await self._bounded(
                self._execute(progress, request_id), self._max_s, "outcome", request_id
            )
        except asyncio.CancelledError:
            stopped = _result(progress, RunStatus.ABANDONED)
            await self._finish(run_id, stopped, request_id)
            raise
        if not done.ok:
            progress.error = RUN_TIMEOUT if done.status in _TIMED_OUT else "UNEXPECTED"
        result = _result(progress, _status(progress))
        await self._finish(run_id, result, request_id)
        return result

    async def _bounded(
        self, work: Awaitable[Any], limit_s: float, label: str, request_id: str
    ) -> Bounded[Any]:
        return await bounded(
            work,
            limit_s=limit_s,
            grace_s=self._grace_s,
            label=label,
            logger=self._logger,
            request_id=request_id,
        )

    async def _finish(self, run_id: int, result: RunResult, request_id: str) -> None:
        await self._store.finish(
            run_id=run_id, result=result, now=self._now_utc(), request_id=request_id
        )
        self._logger.info(
            "market_analysis outcome run finished",
            request_id=request_id,
            run_id=run_id,
            status=result.status.value,
            targets=result.targets,
            saved=result.saved,
            failed=len(result.failures),
            error=result.error,
        )

    async def _execute(self, progress: _Progress, request_id: str) -> None:
        setting = await self._settings.get(request_id)
        if not setting.kis_server_id or not setting.run_as_user_id:
            progress.error = "KIS_NOT_CONFIGURED"
            return
        targets = await self._store.targets(request_id)
        progress.targets = len(targets)
        if not targets:
            return
        market = await self._market(targets, request_id)
        if market is None:
            progress.error = "INDEX_UNAVAILABLE"
            return
        progress.last_day = market.latest
        ctx = _Context(setting, market, request_id)
        groups = _pending(targets, market)
        boards = await self._boards(groups, ctx)
        limit = asyncio.Semaphore(CONCURRENCY)
        await asyncio.gather(
            *(
                self._stock(symbol, _with_board(items, boards), ctx, progress, limit)
                for symbol, items in groups.items()
            )
        )

    async def _market(
        self, targets: list[TrackTarget], request_id: str
    ) -> _Market | None:
        first = min(
            t.base_date or RoundSchedulePolicy.to_kst(t.subject.decided_at).date()
            for t in targets
        )
        bars = await self._index.ensure_confirmed(
            first - timedelta(days=LOOKBACK_DAYS), request_id
        )
        if not bars or not all(bars.values()):
            return None
        if len({rows[-1].day for rows in bars.values()}) != 1:
            return None  # 한 지수만 늦게 들어왔다 — 초과 수익률이 어긋난다
        closes = {i: {b.day: b.close for b in rows} for i, rows in bars.items()}
        return _Market(sorted(closes[CALENDAR_INDEX]), closes)

    # ── 시장 구분 ───────────────────────────────────────────────────────────

    async def _boards(
        self, groups: dict[str, list[TrackTarget]], ctx: _Context
    ) -> dict[str, str]:
        found = {s: t.board for s, ts in groups.items() for t in ts if t.board}
        unknown = [s for s in groups if s not in found]
        for start in range(0, len(unknown), BOARD_BATCH):
            found.update(await self._lookup(unknown[start : start + BOARD_BATCH], ctx))
        return found

    async def _lookup(self, symbols: list[str], ctx: _Context) -> dict[str, str]:
        payload: dict[str, Any] = {}
        try:
            payload = await self._kis("get_sector_info", {"symbols": symbols}, ctx)
        except Exception as e:  # noqa: BLE001 — 초과 수익률만 비운다 (§6)
            self._logger.warning(
                "market_analysis outcome board lookup failed",
                exception=e,
                request_id=ctx.request_id,
            )
        return {
            str(i["symbol"]): str(i["board"])
            for i in payload.get("items") or []
            if isinstance(i, dict) and i.get("symbol") and i.get("board")
        }

    # ── 종목 하나 ───────────────────────────────────────────────────────────

    async def _stock(
        self,
        symbol: str,
        targets: list[TrackTarget],
        ctx: _Context,
        progress: _Progress,
        limit: asyncio.Semaphore,
    ) -> None:
        async with limit:
            done = await self._bounded(
                self._measure_stock(symbol, targets, ctx),
                self._stock_max_s,
                f"outcome:{symbol}",
                ctx.request_id,
            )
        if done.ok:
            progress.saved += done.value or 0
            return
        progress.failures.append({"symbol": symbol, "code": _failure_code(done)})

    async def _measure_stock(
        self, symbol: str, targets: list[TrackTarget], ctx: _Context
    ) -> int:
        start = min(t.base_date for t in targets if t.base_date)
        bars = await self._history(symbol, start, ctx, adjusted=True)
        closes = {b.day: b.close for b in bars}
        raw = await self._raw_closes(symbol, targets, closes, ctx)
        market = ctx.market.seen_by(closes)
        drafts = [
            _draft(t, bars, closes, raw, market)
            for t in targets
            if t.base_date and t.base_date <= market.latest
        ]
        return await self._store.save(drafts, self._now_utc(), ctx.request_id)

    async def _raw_closes(
        self,
        symbol: str,
        targets: list[TrackTarget],
        closes: dict[date, Decimal],
        ctx: _Context,
    ) -> dict[date, Decimal]:
        """첫 측정 판단의 D0 원주가 종가 (§3.5). 최근 거래일이면 수정주가와 같다."""
        latest = ctx.market.latest
        past = [
            t.base_date
            for t in targets
            if t.raw_close is None and t.base_date in closes and t.base_date != latest
        ]
        known = {latest: closes[latest]} if latest in closes else {}
        if not past:
            return known
        bars = await self._history(symbol, min(past), ctx, adjusted=False)
        return {**{b.day: b.close for b in bars}, **known}

    async def _history(
        self, symbol: str, start: date, ctx: _Context, *, adjusted: bool
    ) -> list[DayBar]:
        args = {
            "symbol": symbol,
            "interval": "D",
            "start": start.isoformat(),
            "end": ctx.market.latest.isoformat(),
            "limit": HISTORY_LIMIT,
            "adjusted": adjusted,
        }
        payload = await self._kis("get_price_history", args, ctx)
        if payload.get("truncated"):
            raise _StockError("TRUNCATED")
        bars = _parse_bars(payload.get("bars"), start, ctx.market.latest)
        if not bars:
            raise _StockError("EMPTY_BARS")  # 빈 응답은 거래정지가 아니다 (§6)
        return bars

    async def _kis(
        self, tool: str, args: dict[str, Any], ctx: _Context
    ) -> dict[str, Any]:
        outcome = await self._tools.call(
            source=ToolSource.KIS,
            server_id=ctx.setting.kis_server_id or "",
            tool=tool,
            args=args,
            run_as_user_id=ctx.setting.run_as_user_id or "",
            request_id=ctx.request_id,
        )
        if outcome.is_error or not isinstance(outcome.payload, dict):
            raise _StockError(outcome.error_code or "TOOL_CALL_FAILED")
        return outcome.payload


# ── 대상 정리 ──────────────────────────────────────────────────────────────


def _pending(
    targets: Iterable[TrackTarget], market: _Market
) -> dict[str, list[TrackTarget]]:
    """기준일이 정해진 판단을 종목으로 묶고, 최근 거래일까지 반영된 종목은 뺀다."""
    groups: dict[str, list[TrackTarget]] = {}
    for t in targets:
        base = t.base_date or base_date(t.subject.decided_at, market.days)
        if base is not None:
            groups.setdefault(t.subject.symbol, []).append(replace(t, base_date=base))
    return {
        symbol: items
        for symbol, items in groups.items()
        if any(t.last_day != market.latest or _fill_stale(t, market) for t in items)
    }


def _fill_stale(target: TrackTarget, market: _Market) -> bool:
    """채움 값이 있는데 채움 측정이 최근 거래일까지 오지 않았다 (소급 직후 등)."""
    return target.fill is not None and target.fill_last_day != market.latest


def _with_board(
    targets: list[TrackTarget], boards: dict[str, str]
) -> list[TrackTarget]:
    return [
        t if t.board else replace(t, board=boards.get(t.subject.symbol))
        for t in targets
    ]


def _draft(
    target: TrackTarget,
    bars: list[DayBar],
    closes: dict[date, Decimal],
    raw_closes: dict[date, Decimal],
    market: _Market,
) -> OutcomeDraft:
    base = target.base_date
    assert base is not None  # _pending 이 정한 값
    if base not in closes:
        return _to_draft(
            target, None, market, Outcome(base), OutcomeStatus.EXCLUDED, NO_BASE_BAR
        )
    raw = target.raw_close or raw_closes.get(base)
    if raw is None:
        raise _StockError("RAW_CLOSE_MISSING")
    outcome = measure(
        target.subject,
        base=base,
        factor=adjust_factor(adjusted_close=closes[base], raw_close=raw),
        bars=bars,
        index_closes=market.closes_of(target.board),
        trading_days=market.days,
        fill=target.fill,
    )
    finished = outcome.done and not _awaits_board(target, base, market)
    status = OutcomeStatus.DONE if finished else OutcomeStatus.TRACKING
    return _to_draft(target, raw, market, outcome, status)


def _awaits_board(target: TrackTarget, base: date, market: _Market) -> bool:
    """시장을 아직 모르면 끝내지 않는다 — 끝난 판단은 다시 측정하지 않아
    지수 대비 값이 계속 비기 때문이다 (§6). 며칠 더 찾고 그만둔다."""
    if target.board:
        return False
    elapsed = sum(1 for d in market.days if d > base)
    return elapsed < LAST_HORIZON + BOARD_RETRY_DAYS


def _to_draft(
    target: TrackTarget,
    raw: Decimal | None,
    market: _Market,
    outcome: Outcome,
    status: OutcomeStatus,
    reason: str | None = None,
) -> OutcomeDraft:
    return OutcomeDraft(
        decision_id=target.subject.decision_id,
        symbol=target.subject.symbol,
        base_price=target.subject.price,
        board=target.board,
        raw_close=raw,
        last_day=market.latest,
        outcome=outcome,
        status=status,
        status_reason=reason,
        fill=target.fill,
    )


# ── 응답 · 결과 ────────────────────────────────────────────────────────────


def _parse_bars(rows: Any, start: date, end: date) -> list[DayBar]:
    """확정 봉만 (Plan FR-02). 값이 이상한 봉은 버린다."""
    out = []
    for row in rows if isinstance(rows, list) else []:
        bar = _bar(row) if isinstance(row, dict) else None
        if bar is not None and start <= bar.day <= end:
            out.append(bar)
    return out


def _bar(row: dict[str, Any]) -> DayBar | None:
    if row.get("provisional"):
        return None
    try:
        day = date.fromisoformat(str(row.get("ts") or "")[:10])
    except ValueError:
        return None
    high, low, close = (_price(row.get(k)) for k in ("high", "low", "close"))
    if high is None or low is None or close is None:
        return None
    volume = row.get("volume")
    return DayBar(day, high, low, close, None if volume is None else int(volume))


def _price(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def _failure_code(done: Bounded[int]) -> str:
    if done.status in _TIMED_OUT:
        return "STOCK_TIMEOUT"
    return str(done.error) if isinstance(done.error, _StockError) else "UNEXPECTED"


def _status(progress: _Progress) -> RunStatus:
    if progress.error and progress.error != RUN_TIMEOUT:
        return RunStatus.FAILED
    if progress.error or progress.failures:
        return RunStatus.PARTIAL
    return RunStatus.DONE


def _result(progress: _Progress, status: RunStatus) -> RunResult:
    return RunResult(
        status=status,
        last_day=progress.last_day,
        targets=progress.targets,
        saved=progress.saved,
        failures=list(progress.failures),
        error=progress.error,
    )
