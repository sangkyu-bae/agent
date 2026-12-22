"""회차 틱 루프 — lifespan 백그라운드 태스크.

Design Ref: stock-analysis-agents
DD6 — 플랫폼 워커에는 비에이전트 주기 작업 등록 체계가 없어
모듈이 자기 루프를 갖는다(분리할 때 그대로 옮긴다).
- 시작 시 1회와 RECOVER_EVERY_TICKS 틱마다 recover(오래된 running 회차 회수),
  interval 마다 tick
- tick 예외는 기록만 하고 루프는 계속 돈다
- stop: 루프를 멈추고 스케줄러의 실행 중 회차를 취소한다 (다음 기동의 recover 가 회수)
- application 을 import 하지 않는다 (scheduler 는 recover·tick·stop 을 가진 객체면 된다)
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from typing import Any

from src.domain.logging.interfaces.logger_interface import LoggerInterface

# 30초 틱 기준 5분마다 오래된 running 회차를 회수한다
RECOVER_EVERY_TICKS = 10


class MarketAnalysisTicker:
    def __init__(
        self,
        scheduler: Any,
        *,
        interval_sec: float,
        logger: LoggerInterface,
        recover_every: int = RECOVER_EVERY_TICKS,
        outcomes: Any | None = None,
    ) -> None:
        self._scheduler = scheduler
        # ma-outcome-tracking §2.1 — 사후 성과 갱신 (tick 을 가진 객체, 없으면 안 부름)
        self._outcomes = outcomes
        self._interval = interval_sec
        self._logger = logger
        self._recover_every = max(1, recover_every)
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            return
        self._task = asyncio.create_task(self._loop(), name="market-analysis-ticker")
        self._logger.info("market_analysis ticker started", interval_sec=self._interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
            await self._scheduler.stop()
            self._logger.info("market_analysis ticker stopped")

    async def _recover(self) -> None:
        try:
            await self._scheduler.recover(f"ma-recover-{uuid.uuid4().hex[:8]}")
        except Exception as e:  # noqa: BLE001 — 회수 실패가 루프를 막지 않는다
            self._logger.error("market_analysis recover failed", exception=e)

    async def _tick(self, job: Any, label: str, request_id: str) -> None:
        try:
            await job.tick(request_id)
        except Exception as e:  # noqa: BLE001 — 틱 하나의 실패가 루프를 멈추면 안 된다
            self._logger.error(
                f"market_analysis {label} failed", exception=e, request_id=request_id
            )

    async def _loop(self) -> None:
        await self._recover()
        ticks = 0
        while True:
            ticks += 1
            if ticks % self._recover_every == 0:
                # 회수는 '오래된 running 만' — 실행자가 사라진 회차가 시간이 지나
                # 오래된 것이 되면 여기서 정리된다 (기동 1회로는 못 잡는다)
                await self._recover()
            request_id = f"ma-tick-{uuid.uuid4().hex[:8]}"
            await self._tick(self._scheduler, "tick", request_id)
            if self._outcomes is not None:
                await self._tick(self._outcomes, "outcome tick", request_id)
            await asyncio.sleep(self._interval)
