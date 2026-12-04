"""bounded() — 단계 상한·유예 (ma-round-stall-guard design §3.1, §8.1).

회차 451·474 는 취소가 끝나지 않거나 새어 나와 회차가 끝나지 않았다. bounded 는
상한 → 취소 → 유예만 기다리고 반환하며, 바깥 취소는 삼키지 않는다.
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import pytest
from src.application.market_analysis.bounded import BoundedStatus, bounded

LIMIT = 0.2
GRACE = 0.2


async def _run(work, logger=None):
    return await bounded(
        work,
        limit_s=LIMIT,
        grace_s=GRACE,
        label="test",
        logger=logger or MagicMock(),
        request_id="r",
    )


async def test_returns_value_within_limit():
    async def quick():
        return 7

    result = await _run(quick())
    assert result.status is BoundedStatus.OK and result.value == 7


async def test_cooperative_work_times_out_at_limit():
    started = time.perf_counter()
    result = await _run(asyncio.sleep(10))
    took = time.perf_counter() - started
    assert result.status is BoundedStatus.TIMEOUT
    assert LIMIT <= took < LIMIT + GRACE


async def test_work_ignoring_cancel_is_abandoned_after_grace():
    async def stubborn():
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            try:
                await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                continue  # 취소를 삼킨다
        return "late"

    logger = MagicMock()
    started = time.perf_counter()
    async with asyncio.timeout(3):  # 무한 대기면 테스트가 실패로 끝난다
        result = await _run(stubborn(), logger)
    took = time.perf_counter() - started
    assert result.status is BoundedStatus.ABANDONED
    assert took < LIMIT + GRACE + 0.5
    assert logger.warning.called


async def test_inner_cancelled_error_is_reported_not_propagated():
    async def leaks():
        raise asyncio.CancelledError

    result = await _run(leaks())
    assert result.status is BoundedStatus.INNER_CANCELLED


async def test_inner_exception_is_failed_with_error():
    async def boom():
        raise ValueError("x")

    result = await _run(boom())
    assert result.status is BoundedStatus.FAILED
    assert isinstance(result.error, ValueError)


async def test_outer_cancel_propagates_and_cancels_inner():
    inner_cancelled = asyncio.Event()

    async def long():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            inner_cancelled.set()
            raise

    caller = asyncio.create_task(
        bounded(
            long(),
            limit_s=10,
            grace_s=GRACE,
            label="test",
            logger=MagicMock(),
            request_id="r",
        )
    )
    await asyncio.sleep(0.05)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await asyncio.wait_for(inner_cancelled.wait(), 1)
