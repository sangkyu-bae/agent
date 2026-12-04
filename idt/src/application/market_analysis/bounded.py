"""단계 상한·유예 — 회차가 한 단계 때문에 끝나지 않는 일을 막는다.

Design Ref: ma-round-stall-guard §3.1 — 회차 451·474(2026-12-03)는 단계가 끝나지
않거나 취소 예외가 새어 나와 회차가 running 으로 남았다. `asyncio.wait_for` 는 취소한
작업이 끝날 때까지 기다리므로, 취소를 무시하는 작업 앞에서는 상한이 무력하다.

- 상한 안에 끝나면 결과(OK) 또는 예외 분류(FAILED·INNER_CANCELLED)
- 상한을 넘으면 취소하고 유예만 기다린다 — 끝나면 TIMEOUT, 아니면 버리고 ABANDONED
- bounded 를 부른 쪽이 취소되면 안쪽도 취소하고 CancelledError 를 그대로 올린다
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from enum import StrEnum
from typing import Generic, TypeVar

from src.domain.logging.interfaces.logger_interface import LoggerInterface

T = TypeVar("T")


class BoundedStatus(StrEnum):
    OK = "ok"
    TIMEOUT = "timeout"
    """상한 → 취소 → 유예 안에 끝남."""
    ABANDONED = "abandoned"
    """유예 안에도 끝나지 않아 버렸다 — 태스크는 뒤에서 계속 돌 수 있다."""
    INNER_CANCELLED = "inner_cancelled"
    """우리가 취소하지 않았는데 CancelledError 로 끝났다 (새어 나온 취소)."""
    FAILED = "failed"


@dataclass(frozen=True)
class Bounded(Generic[T]):
    status: BoundedStatus
    value: T | None = None
    error: BaseException | None = None
    elapsed_s: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status is BoundedStatus.OK


@dataclass(frozen=True)
class StallBudget:
    """단계 상한·유예(초) — design §3.7. 값은 DI 에서 환경변수로 덮는다."""

    brief_max_s: float = 90.0
    manage_max_s: float = 600.0
    scan_chunk_max_s: float = 90.0
    stock_max_s: float = 900.0
    round_max_s: float = 3600.0
    step_grace_s: float = 10.0
    stock_grace_s: float = 15.0
    round_grace_s: float = 30.0


async def bounded(
    work: Awaitable[T],
    *,
    limit_s: float,
    grace_s: float,
    label: str,
    logger: LoggerInterface,
    request_id: str,
) -> Bounded[T]:
    started = time.perf_counter()
    task = asyncio.ensure_future(work)
    try:
        done, _ = await asyncio.wait({task}, timeout=limit_s)
        cancelled_by_us = not done
        if cancelled_by_us:
            task.cancel()
            done, _ = await asyncio.wait({task}, timeout=grace_s)
    except asyncio.CancelledError:
        task.cancel()  # 바깥 취소 — 안쪽도 멈추게 하고 삼키지 않는다
        raise
    result = _classify(task, bool(done), cancelled_by_us)
    result = Bounded(result.status, result.value, result.error, _since(started))
    if not result.ok:
        _log(logger, result, label, limit_s, request_id)
    if result.status is BoundedStatus.ABANDONED:
        task.add_done_callback(_late_finish(logger, label, request_id))
    return result


def _classify(task: asyncio.Future, done: bool, cancelled_by_us: bool) -> Bounded:
    if not done:
        return Bounded(BoundedStatus.ABANDONED)
    if task.cancelled():
        status = (
            BoundedStatus.TIMEOUT if cancelled_by_us else BoundedStatus.INNER_CANCELLED
        )
        return Bounded(status)
    error = task.exception()
    if error is not None:
        status = BoundedStatus.TIMEOUT if cancelled_by_us else BoundedStatus.FAILED
        return Bounded(status, error=error)
    if cancelled_by_us:  # 취소를 받고도 값을 돌려줬다 — 상한은 이미 넘었다
        return Bounded(BoundedStatus.TIMEOUT, value=task.result())
    return Bounded(BoundedStatus.OK, value=task.result())


def _since(started: float) -> float:
    return round(time.perf_counter() - started, 3)


def _log(
    logger: LoggerInterface,
    result: Bounded,
    label: str,
    limit_s: float,
    request_id: str,
) -> None:
    extra = {
        "request_id": request_id,
        "label": label,
        "status": result.status.value,
        "limit_s": limit_s,
        "elapsed_s": result.elapsed_s,
    }
    if result.error is not None:
        logger.warning(
            "market_analysis bounded stopped", exception=result.error, **extra
        )
    else:
        logger.warning("market_analysis bounded stopped", **extra)


def _late_finish(logger: LoggerInterface, label: str, request_id: str):
    def callback(task: asyncio.Future) -> None:
        # 버린 태스크가 나중에 끝나면 남긴다 (자원 점유 추적, design §5 Risk)
        error = None if task.cancelled() else task.exception()
        logger.info(
            "market_analysis bounded abandoned task finished",
            request_id=request_id,
            label=label,
            cancelled=task.cancelled(),
            error=type(error).__name__ if error else None,
        )

    return callback
