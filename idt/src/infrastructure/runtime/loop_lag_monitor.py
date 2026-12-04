"""이벤트 루프 멈춤 감지 — 루프가 오래 돌지 않으면 루프 스레드 스택을 남긴다.

Design Ref: ma-round-stall-guard §3.6 — 회차 451(2026-12-03)은 1시간 넘게 멈췄는데
서버 로그가 없어 원인을 확정하지 못했다. 루프가 막히면 asyncio 상한·감시 태스크도
돌지 못하므로, 루프 밖 스레드가 하트비트를 보고 스택을 기록한다.

- 루프 안 태스크가 beat_s 마다 하트비트를 찍는다
- 데몬 스레드가 하트비트가 lag_s 넘게 끊기면 루프 스레드 스택을 사건마다 한 번 warning
- 회복되면 멈춘 초와 함께 info
- 로그만 남기고 앱 동작은 바꾸지 않는다
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
import threading
import time
import traceback

from src.domain.logging.interfaces.logger_interface import LoggerInterface

DEFAULT_LAG_S = 10.0
DEFAULT_BEAT_S = 1.0


class LoopLagMonitor:
    def __init__(
        self,
        *,
        logger: LoggerInterface,
        lag_s: float = DEFAULT_LAG_S,
        beat_s: float = DEFAULT_BEAT_S,
    ) -> None:
        self._logger = logger
        self._lag_s = lag_s
        self._beat_s = beat_s
        self._beat = time.monotonic()
        self._loop_thread_id: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._heartbeat: asyncio.Task | None = None

    @property
    def thread_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """실행 중인 루프에서 부른다 (lifespan)."""
        self._loop_thread_id = threading.get_ident()
        self._beat = time.monotonic()
        self._stop.clear()
        self._heartbeat = asyncio.get_running_loop().create_task(
            self._beat_forever(), name="loop-lag-heartbeat"
        )
        self._thread = threading.Thread(
            target=self._watch, name="loop-lag-monitor", daemon=True
        )
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        if self._heartbeat is not None:
            self._heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._heartbeat
        if self._thread is not None:
            await asyncio.to_thread(self._thread.join, self._beat_s * 5)

    async def _beat_forever(self) -> None:
        while True:
            self._beat = time.monotonic()
            await asyncio.sleep(self._beat_s)

    def _watch(self) -> None:
        blocked_since: float | None = None
        while not self._stop.wait(self._beat_s):
            lag = time.monotonic() - self._beat
            if lag > self._lag_s and blocked_since is None:
                blocked_since = self._beat
                self._report_blocked(lag)
            elif lag <= self._lag_s and blocked_since is not None:
                stalled = round(time.monotonic() - blocked_since, 1)
                self._logger.info("event loop recovered", stalled_s=stalled)
                blocked_since = None

    def _report_blocked(self, lag: float) -> None:
        frame = sys._current_frames().get(self._loop_thread_id or -1)
        stack = "".join(traceback.format_stack(frame)) if frame else "(스택 없음)"
        self._logger.warning(
            "event loop blocked", lag_s=round(lag, 1), stack=stack[-8000:]
        )
