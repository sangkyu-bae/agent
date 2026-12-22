"""지수 YTD 차트 — 꼬리 적재 + 조회 조립 (`GET /market-analysis/index-chart`).

Design Ref: market-index-ytd-chart §2.2, §4.2, §6
- 지수별로 마지막 저장일 다음 날 ~ 오늘만 KIS get_index_history 로
  받는다 (Plan FR-02). 183일 구간으로 나눠 오래된 구간부터 부르고,
  실패하면 거기서 멈춘다(앞 구간 저장분 유지).
- 확정 봉만 저장하고 장중 봉은 메모리 캐시에만 둔다 (Plan FR-04).
- 캐시 TTL 안의 재조회는 KIS 를 부르지 않는다 (Plan SC-2).
  실패 결과도 TTL 동안 캐시한다.
- 적재 단계는 asyncio.Lock 으로 직렬화 — 동시 조회가 같은 구간을
  두 번 받지 않는다 (Plan FR-09). 락 안에서 지수끼리는 동시에 받는다.
- 캐시가 지나도 모든 지수에 저장분이 있으면 갱신을 백그라운드 한 건으로
  돌리고 저장분으로 바로 응답한다. 첫 적재만 기다린다.
- 실패는 예외가 아니라 source_status(ok·stale·unavailable)로 (Plan FR-07).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.ports import (
    IndexDailyStore,
    MarketTools,
    SettingReader,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.index_chart import (
    FETCH_LIMIT,
    INDEXES,
    IndexBar,
    IndexPoint,
    split_ranges,
    tail_range,
    ytd_points,
)
from src.domain.market_analysis.round import RoundSchedulePolicy
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting

CACHE_TTL_SEC = 300
HOLIDAY_SLACK = timedelta(days=12)
"""시작일과 첫 거래일 사이에 있을 수 있는 휴장 — 명절 연휴와 주말을 합친 길이."""
NOT_CONFIGURED = "KIS_NOT_CONFIGURED"
STORE_FAILED = "STORE_FAILED"
_STATUS_RANK = {"ok": 0, "stale": 1, "unavailable": 2}


@dataclass(frozen=True)
class _Fetched:
    at: datetime
    provisional: IndexBar | None
    error: str | None


def _num(value: Any) -> Decimal | None:
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() and n > 0 else None


def _parse_bars(
    index: str, payload: dict[str, Any], start: date, end: date
) -> list[IndexBar]:
    """값이 이상한 봉은 버린다 (Design §6)."""
    out: list[IndexBar] = []
    for raw in payload.get("bars") or []:
        if not isinstance(raw, dict):
            continue
        try:
            day = date.fromisoformat(str(raw.get("date")))
        except ValueError:
            continue
        prices = [_num(raw.get(k)) for k in ("open", "high", "low", "close")]
        if not start <= day <= end or any(p is None for p in prices):
            continue
        o, h, lo, c = prices
        out.append(
            IndexBar(
                index=index,
                day=day,
                open=o,
                high=h,
                low=lo,
                close=c,  # type: ignore[arg-type]
                provisional=bool(raw.get("provisional")),
            )
        )
    return out


def _point(p: IndexPoint) -> dict[str, Any]:
    return {
        "date": p.day.isoformat(),
        "close": float(p.close),
        "rate": float(p.rate),
        "provisional": p.provisional,
    }


class IndexChartService:
    def __init__(
        self,
        *,
        settings: SettingReader,
        store: IndexDailyStore,
        tools: MarketTools,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        cache_ttl_sec: int = CACHE_TTL_SEC,
    ) -> None:
        self._settings = settings
        self._store = store
        self._tools = tools
        self._logger = logger
        self._now_utc = now_utc
        self._ttl = timedelta(seconds=cache_ttl_sec)
        self._fetched: dict[str, _Fetched] = {}
        self._lock = asyncio.Lock()
        self._background: asyncio.Task[None] | None = None

    async def chart(self, request_id: str) -> dict[str, Any]:
        now = self._now_utc()
        today = RoundSchedulePolicy.to_kst(now).date()
        year_start = date(today.year, 1, 1)
        errors = await self._sync(now, year_start, today, request_id)

        series: dict[str, Any] = {}
        status, first_error = "ok", None
        for index in INDEXES:
            points, read_error = await self._points(
                index, year_start, today, request_id
            )
            error = errors[index] or read_error
            index_status = (
                "ok" if error is None else ("stale" if points else "unavailable")
            )
            if _STATUS_RANK[index_status] > _STATUS_RANK[status]:
                status = index_status
            if error is not None and first_error is None:
                first_error = error
            series[index] = {
                "base_date": points[0].day.isoformat() if points else None,
                "base_close": float(points[0].close) if points else None,
                "points": [_point(p) for p in points],
            }
        return {
            "year": today.year,
            "series": series,
            "regimes": await self._regimes(year_start, today, request_id),
            "source_status": status,
            "source_error": first_error,
            "as_of": now.replace(microsecond=0).isoformat() + "Z",
        }

    async def ensure_confirmed(
        self, since: date, request_id: str
    ) -> dict[str, list[IndexBar]] | None:
        """ma-outcome-tracking §11.1 — since 부터의 확정 봉. 한 지수라도 실패면 None.

        차트 캐시를 보지도 바꾸지도 않는다 — 장중에 남은 캐시로 마감 뒤 봉을
        놓치지 않기 위해서다. 적재 잠금은 차트와 같이 쓴다.
        """
        setting = await self._settings.get(request_id)
        if not setting.kis_server_id or not setting.run_as_user_id:
            return None
        today = RoundSchedulePolicy.to_kst(self._now_utc()).date()
        out: dict[str, list[IndexBar]] = {}
        async with self._lock:
            for index in INDEXES:
                bars = await self._confirmed(index, setting, since, today, request_id)
                if bars is None:
                    return None
                out[index] = bars
        return out

    async def _confirmed(
        self,
        index: str,
        setting: MarketAnalysisSetting,
        since: date,
        today: date,
        request_id: str,
    ) -> list[IndexBar] | None:
        stored = await self._store.bars(index, since, today, request_id)
        # 저장분이 since 보다 한참 뒤에서 시작하면(해가 바뀐 직후) 앞쪽부터 다시 받는다
        covered = bool(stored) and stored[0].day - since <= HOLIDAY_SLACK
        rng = tail_range(stored[-1].day if covered else None, since, today)
        _, error = await self._load(index, setting, rng, today, request_id)
        if error is not None:
            return None
        return await self._store.bars(index, since, today, request_id)

    async def settle(self) -> None:
        """진행 중인 백그라운드 갱신이 끝날 때까지 기다린다 (테스트·종료용)."""
        task = self._background
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    async def _sync(
        self, now: datetime, year_start: date, today: date, request_id: str
    ) -> dict[str, str | None]:
        """캐시가 지났으면 갱신한다.

        모든 지수에 올해 저장분이 있으면 갱신을 백그라운드로 돌리고 직전
        결과로 바로 응답한다 — 장중 봉은 다음 조회부터 반영된다.
        저장분이 없는 지수가 있으면(첫 적재) 빈 차트를 내지 않도록 기다린다.
        """
        if all(self._is_fresh(index, now) for index in INDEXES):
            return self._cached_errors()
        if await self._all_stored(year_start, request_id):
            if self._background is None or self._background.done():
                self._background = asyncio.create_task(
                    self._refresh_in_background(now, year_start, today, request_id)
                )
            return self._cached_errors()
        return await self._refresh_all(now, year_start, today, request_id)

    def _is_fresh(self, index: str, now: datetime) -> bool:
        cached = self._fetched.get(index)
        return cached is not None and now - cached.at < self._ttl

    def _cached_errors(self) -> dict[str, str | None]:
        return {
            index: (cached.error if (cached := self._fetched.get(index)) else None)
            for index in INDEXES
        }

    async def _all_stored(self, year_start: date, request_id: str) -> bool:
        try:
            for index in INDEXES:
                if await self._store.last_date(index, year_start, request_id) is None:
                    return False
        except Exception:  # noqa: BLE001 — 기다리는 경로가 STORE_FAILED 로 답한다
            return False
        return True

    async def _refresh_in_background(
        self, now: datetime, year_start: date, today: date, request_id: str
    ) -> None:
        try:
            await self._refresh_all(now, year_start, today, request_id)
        except Exception as e:  # noqa: BLE001 — 응답은 이미 나갔다, 기록만 남긴다
            self._logger.warning(
                "market_analysis index background refresh failed",
                exception=e,
                request_id=request_id,
            )

    async def _refresh_all(
        self, now: datetime, year_start: date, today: date, request_id: str
    ) -> dict[str, str | None]:
        try:
            setting = await self._settings.get(request_id)
        except Exception as e:  # noqa: BLE001 — gap G-M3: 저장분으로 응답한다
            self._logger.warning(
                "market_analysis setting read failed",
                exception=e,
                request_id=request_id,
            )
            return dict.fromkeys(INDEXES, STORE_FAILED)
        async with self._lock:
            # 지수끼리는 독립이라 동시에 받는다 (KIS 호출은 지수 안에서만 순서대로)
            results = await asyncio.gather(
                *(
                    self._refresh(index, setting, now, year_start, today, request_id)
                    for index in INDEXES
                )
            )
        return dict(zip(INDEXES, results, strict=True))

    async def _refresh(
        self,
        index: str,
        setting: MarketAnalysisSetting,
        now: datetime,
        year_start: date,
        today: date,
        request_id: str,
    ) -> str | None:
        cached = self._fetched.get(index)
        if cached is not None and now - cached.at < self._ttl:
            return cached.error
        if not setting.kis_server_id or not setting.run_as_user_id:
            return NOT_CONFIGURED
        try:
            last = await self._store.last_date(index, year_start, request_id)
        except Exception as e:  # noqa: BLE001 — 조회는 저장분으로 계속한다
            self._logger.warning(
                "market_analysis index store read failed",
                exception=e,
                request_id=request_id,
                index=index,
            )
            return STORE_FAILED
        rng = tail_range(last, year_start, today)
        provisional, error = await self._load(index, setting, rng, today, request_id)
        self._fetched[index] = _Fetched(at=now, provisional=provisional, error=error)
        return error

    async def _load(
        self,
        index: str,
        setting: MarketAnalysisSetting,
        rng: tuple[date, date] | None,
        today: date,
        request_id: str,
    ) -> tuple[IndexBar | None, str | None]:
        """구간을 오래된 순으로 받아 저장 — (오늘 장중 봉, 오류 코드)."""
        provisional: IndexBar | None = None
        error: str | None = None
        for start, end in split_ranges(*rng) if rng else []:
            outcome = await self._tools.call(
                source=ToolSource.KIS,
                server_id=setting.kis_server_id,
                tool="get_index_history",
                args={
                    "index": index,
                    "interval": "D",
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "limit": FETCH_LIMIT,
                },
                run_as_user_id=setting.run_as_user_id,
                request_id=request_id,
            )
            if outcome.is_error or not isinstance(outcome.payload, dict):
                error = outcome.error_code or "TOOL_CALL_FAILED"
                self._logger.warning(
                    "market_analysis index history unavailable",
                    request_id=request_id,
                    index=index,
                    error_code=error,
                    start=start.isoformat(),
                    end=end.isoformat(),
                )
                break
            if outcome.payload.get("truncated"):
                self._logger.warning(
                    "market_analysis index history truncated",
                    request_id=request_id,
                    index=index,
                    start=start.isoformat(),
                    end=end.isoformat(),
                )
            bars = _parse_bars(index, outcome.payload, start, end)
            try:
                await self._store.upsert(bars, request_id)
            except Exception as e:  # noqa: BLE001
                self._logger.warning(
                    "market_analysis index store write failed",
                    exception=e,
                    request_id=request_id,
                    index=index,
                )
                error = STORE_FAILED
                break
            live = [b for b in bars if b.provisional and b.day == today]
            if live:
                provisional = live[-1]
        return provisional, error

    async def _points(
        self, index: str, year_start: date, today: date, request_id: str
    ) -> tuple[list[IndexPoint], str | None]:
        try:
            bars = await self._store.bars(index, year_start, today, request_id)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis index store read failed",
                exception=e,
                request_id=request_id,
                index=index,
            )
            bars, read_error = [], STORE_FAILED
        else:
            read_error = None
        cached = self._fetched.get(index)
        if cached is not None and cached.provisional is not None:
            if cached.provisional.day == today:
                bars = [*bars, cached.provisional]
        return ytd_points(bars), read_error

    async def _regimes(
        self, year_start: date, today: date, request_id: str
    ) -> list[dict[str, str]]:
        try:
            rows = await self._store.regimes(year_start, today, request_id)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis regime read failed", exception=e, request_id=request_id
            )
            return []
        return [{"date": d.isoformat(), "value": r} for d, r in rows]
