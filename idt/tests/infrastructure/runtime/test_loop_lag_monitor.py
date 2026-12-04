"""이벤트 루프 멈춤 감지 (ma-round-stall-guard design §3.6, §8.5).

회차 451 의 멈춤은 서버 로그가 없어 원인을 못 찾았다. 루프가 막히면 감시
태스크도 돌지 못하므로, 별도 스레드가 루프 스레드 스택을 남긴다.
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

from src.infrastructure.runtime.loop_lag_monitor import LoopLagMonitor


def _messages(logger, level):
    return [c.args[0] for c in getattr(logger, level).call_args_list if c.args]


def _blocking_sleep_here(seconds: float) -> None:
    time.sleep(seconds)  # 루프를 막는다 — 스택에 이 함수 이름이 남아야 한다


async def test_blocked_loop_is_reported_once_with_stack_then_recovered():
    logger = MagicMock()
    monitor = LoopLagMonitor(logger=logger, lag_s=0.3, beat_s=0.05)
    monitor.start()
    try:
        await asyncio.sleep(0.15)
        _blocking_sleep_here(0.9)
        await asyncio.sleep(0.3)
    finally:
        await monitor.stop()
    warnings = [c for c in logger.warning.call_args_list if c.args]
    blocked = [c for c in warnings if c.args[0] == "event loop blocked"]
    assert len(blocked) == 1  # 사건마다 한 번
    assert "_blocking_sleep_here" in blocked[0].kwargs["stack"]
    assert "event loop recovered" in _messages(logger, "info")


async def test_healthy_loop_logs_nothing():
    logger = MagicMock()
    monitor = LoopLagMonitor(logger=logger, lag_s=0.3, beat_s=0.05)
    monitor.start()
    await asyncio.sleep(0.5)
    await monitor.stop()
    assert "event loop blocked" not in _messages(logger, "warning")


async def test_stop_ends_the_thread():
    monitor = LoopLagMonitor(logger=MagicMock(), lag_s=0.3, beat_s=0.05)
    monitor.start()
    await asyncio.sleep(0.1)
    await monitor.stop()
    assert monitor.thread_alive is False
