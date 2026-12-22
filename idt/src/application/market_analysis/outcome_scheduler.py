"""사후 성과 갱신을 언제 시작하는가 — 하루 한 번 자동 + 수동.

Design Ref: ma-outcome-tracking §3.4, §4.3, §10
- 자동 분석 스위치를 보지 않는다 (Plan FR-05 · SC-4).
- 회차가 실행 중이면 선점하지 않고 다음 틱에서 다시 본다 — KIS 한도를 나눠 쓴다.
- 다중 서버·동시 시작은 저장소의 UNIQUE 선점이 막는다.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from datetime import date, datetime, timedelta

from src.application.market_analysis.commands import RoundBusyError
from src.application.market_analysis.outcome_updater import OutcomeUpdater
from src.application.market_analysis.ports import OutcomeStore, RoundStore
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.outcome_run import RunTrigger, auto_date_at

STALE_SLACK_S = 120.0
"""전체 상한에 이만큼을 더한 시간이 지난 running 실행은 주인이 없는 것으로 본다."""


class OutcomeBusyError(RuntimeError):
    """갱신이 이미 실행 중 (라우터가 409)."""


class OutcomeScheduler:
    def __init__(
        self,
        *,
        store: OutcomeStore,
        updater: OutcomeUpdater,
        rounds: RoundStore,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        max_s: float,
    ) -> None:
        self._store = store
        self._updater = updater
        self._rounds = rounds
        self._logger = logger
        self._now_utc = now_utc
        self._stale_after = timedelta(seconds=max_s + STALE_SLACK_S)
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def tick(self, request_id: str) -> bool:
        """30초 틱 — 시작했으면 True."""
        now = self._now_utc()
        day = auto_date_at(now)
        if day is None or self.running:
            return False
        if await self._store.has_auto(day, now - self._stale_after, request_id):
            return False
        if await self._round_running(request_id):
            return False
        return await self._start(RunTrigger.AUTO, day, now, request_id) is not None

    async def run_now(self, request_id: str) -> int:
        """수동 실행 — 시각·요일·오늘 자동 실행 여부와 무관하다."""
        if await self._round_running(request_id):
            raise RoundBusyError()
        if self.running:
            raise OutcomeBusyError()
        run_id = await self._start(RunTrigger.MANUAL, None, self._now_utc(), request_id)
        if run_id is None:
            raise OutcomeBusyError()
        return run_id

    async def _round_running(self, request_id: str) -> bool:
        return await self._rounds.any_running(exclude_id=None, request_id=request_id)

    async def _start(
        self, trigger: RunTrigger, day: date | None, now: datetime, request_id: str
    ) -> int | None:
        run_id = await self._store.try_start(
            trigger=trigger,
            auto_date=day,
            now=now,
            stale_before=now - self._stale_after,
            request_id=request_id,
        )
        if run_id is None:
            return None
        self._task = asyncio.create_task(
            self._run(run_id, request_id), name=f"market-analysis-outcome-{run_id}"
        )
        self._logger.info(
            "market_analysis outcome run started",
            request_id=request_id,
            run_id=run_id,
            trigger=trigger.value,
        )
        return run_id

    async def _run(self, run_id: int, request_id: str) -> None:
        try:
            await self._updater.run(run_id, request_id)
        except Exception as e:  # noqa: BLE001 — 실행 기록은 상한이 지나면 회수된다
            self._logger.error(
                "market_analysis outcome run crashed",
                exception=e,
                request_id=request_id,
                run_id=run_id,
            )

    async def wait_idle(self) -> None:
        if self._task is not None:
            await self._task

    async def stop(self) -> None:
        if self.running and self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None
