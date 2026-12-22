"""사후 성과 갱신 시작 조건 — ma-outcome-tracking design §3.4, §8.2 C1~C6."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from src.application.market_analysis.commands import RoundBusyError
from src.application.market_analysis.outcome_scheduler import (
    OutcomeBusyError,
    OutcomeScheduler,
)
from src.domain.market_analysis.outcome_run import RunTrigger

THU_1900 = datetime(2026, 12, 17, 10, 0)


class FakeStore:
    def __init__(self) -> None:
        self.autos: set[date] = set()
        self.active = False
        self.started: list[tuple] = []

    async def has_auto(self, day, stale_before, request_id):
        return day in self.autos

    async def try_start(self, *, trigger, auto_date, now, stale_before, request_id):
        if self.active or auto_date in self.autos:
            return None
        self.active = True
        if auto_date:
            self.autos.add(auto_date)
        self.started.append((trigger, auto_date, now - stale_before))
        return len(self.started)


class FakeUpdater:
    def __init__(self, store) -> None:
        self.store = store
        self.runs: list[int] = []
        self.gate: asyncio.Event | None = None
        self.error: Exception | None = None

    async def run(self, run_id, request_id):
        self.runs.append(run_id)
        if self.gate:
            await self.gate.wait()
        self.store.active = False
        if self.error:
            raise self.error


class FakeRounds:
    busy = False

    async def any_running(self, *, exclude_id, request_id):
        return self.busy


def _scheduler(now=THU_1900):
    store, rounds = FakeStore(), FakeRounds()
    updater = FakeUpdater(store)
    logger = MagicMock()
    s = OutcomeScheduler(
        store=store,
        updater=updater,
        rounds=rounds,
        logger=logger,
        now_utc=lambda: now,
        max_s=900,
    )
    return s, store, updater, rounds


@pytest.mark.parametrize(
    ("now", "starts"),
    [
        (THU_1900 - timedelta(minutes=1), False),  # 18:59
        (THU_1900, True),
        (datetime(2026, 12, 17, 14, 59), True),  # 23:59 — 늦게 켜져도 그날 안이면
        (datetime(2026, 12, 19, 10, 0), False),  # 토
        (datetime(2026, 12, 20, 10, 0), False),  # 일
    ],
)
async def test_start_time_c1(now, starts):
    """Plan SC-4 — 자동 분석 스위치는 아예 보지 않는다 (C2: 설정 의존 없음)."""
    s, store, updater, _ = _scheduler(now)
    assert await s.tick("r") is starts
    await s.wait_idle()
    assert updater.runs == ([1] if starts else [])
    if starts:
        assert store.started[0][:2] == (RunTrigger.AUTO, date(2026, 12, 17))
        assert store.started[0][2] == timedelta(seconds=900 + 120)


async def test_waits_for_the_round_then_starts_c3():
    s, store, updater, rounds = _scheduler()
    rounds.busy = True
    assert await s.tick("r") is False and store.started == []
    rounds.busy = False
    assert await s.tick("r") is True
    await s.wait_idle()
    assert updater.runs == [1]


async def test_auto_runs_once_a_day_c4():
    s, _, updater, _ = _scheduler()
    for _ in range(3):
        await s.tick("r")
        await s.wait_idle()
    assert updater.runs == [1]


async def test_manual_run_ignores_time_and_auto_record():
    s, store, updater, _ = _scheduler(datetime(2026, 12, 19, 1, 0))
    assert await s.run_now("r") == 1
    await s.wait_idle()
    assert await s.run_now("r") == 2
    await s.wait_idle()
    assert [t for t, *_ in store.started] == [RunTrigger.MANUAL] * 2
    assert updater.runs == [1, 2]


async def test_manual_run_is_rejected_when_busy():
    s, store, updater, rounds = _scheduler()
    rounds.busy = True
    with pytest.raises(RoundBusyError):
        await s.run_now("r")
    rounds.busy = False
    updater.gate = asyncio.Event()
    await s.run_now("r")
    assert s.running
    with pytest.raises(OutcomeBusyError):
        await s.run_now("r")
    assert await s.tick("r") is False  # 자동도 겹쳐 시작하지 않는다
    updater.gate.set()
    await s.wait_idle()


async def test_run_on_another_server_rejects_manual():
    s, store, _, _ = _scheduler()
    store.active = True
    with pytest.raises(OutcomeBusyError):
        await s.run_now("r")


async def test_stop_cancels_the_running_job_c6():
    s, _, updater, _ = _scheduler()
    updater.gate = asyncio.Event()
    await s.run_now("r")
    await asyncio.sleep(0)
    await s.stop()
    assert not s.running
    await s.stop()  # 두 번 불러도 된다


async def test_job_error_is_logged_and_next_run_works():
    s, _, updater, _ = _scheduler()
    updater.error = RuntimeError("db down")
    await s.run_now("r")
    await s.wait_idle()
    updater.error = None
    assert await s.run_now("r") == 2
    await s.wait_idle()
