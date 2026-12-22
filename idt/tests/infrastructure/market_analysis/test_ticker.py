"""회차 틱 루프 (lifespan 태스크) — design DD6."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from src.infrastructure.market_analysis.ticker import MarketAnalysisTicker


class FakeScheduler:
    def __init__(self, fail_first: bool = False):
        self.recovered = 0
        self.ticks = 0
        self.stopped = 0
        self.fail_first = fail_first

    async def recover(self, request_id):
        self.recovered += 1
        return 0

    async def tick(self, request_id):
        self.ticks += 1
        if self.fail_first and self.ticks == 1:
            raise RuntimeError("db down")
        return []

    async def stop(self):
        self.stopped += 1


async def _spin(ticker, until):
    for _ in range(200):
        if until():
            return
        await asyncio.sleep(0.005)


async def test_recovers_once_then_ticks_repeatedly():
    s = FakeScheduler()
    t = MarketAnalysisTicker(s, interval_sec=0.01, logger=MagicMock())
    t.start()
    await _spin(t, lambda: s.ticks >= 3)
    await t.stop()
    assert s.recovered == 1 and s.ticks >= 3 and s.stopped == 1
    assert not t.running


async def test_recovers_again_every_n_ticks():
    """회수는 '오래된 running 만' 이라 기동 1회로 끝나지 않는다 — 서버가 죽어 남은
    회차가 시간이 지나 오래된 것이 되면 주기 회수가 정리한다."""
    s = FakeScheduler()
    t = MarketAnalysisTicker(s, interval_sec=0.01, logger=MagicMock(), recover_every=2)
    t.start()
    await _spin(t, lambda: s.ticks >= 5)
    await t.stop()
    assert s.recovered >= 3  # 기동 1회 + 2틱마다


async def test_tick_exception_does_not_stop_the_loop():
    s = FakeScheduler(fail_first=True)
    logger = MagicMock()
    t = MarketAnalysisTicker(s, interval_sec=0.01, logger=logger)
    t.start()
    await _spin(t, lambda: s.ticks >= 2)
    await t.stop()
    assert s.ticks >= 2
    assert logger.error.called


async def test_start_twice_keeps_one_loop_and_stop_is_idempotent():
    s = FakeScheduler()
    t = MarketAnalysisTicker(s, interval_sec=0.01, logger=MagicMock())
    t.start()
    t.start()
    await _spin(t, lambda: s.ticks >= 1)
    await t.stop()
    await t.stop()
    assert s.recovered == 1


# ── ma-outcome-tracking §2.1 — 사후 성과 갱신도 같은 틱에서 (C5) ──────────


class FakeOutcomes:
    def __init__(self, fail: bool = False):
        self.ticks = 0
        self.fail = fail

    async def tick(self, request_id):
        self.ticks += 1
        if self.fail:
            raise RuntimeError("outcome down")


async def test_outcome_error_does_not_stop_rounds_c5():
    s, o = FakeScheduler(), FakeOutcomes(fail=True)
    logger = MagicMock()
    t = MarketAnalysisTicker(s, interval_sec=0.01, logger=logger, outcomes=o)
    t.start()
    await _spin(t, lambda: s.ticks >= 3)
    await t.stop()
    assert s.ticks >= 3 and o.ticks >= 2 and logger.error.called


async def test_round_error_does_not_stop_outcomes_c5():
    s, o = FakeScheduler(fail_first=True), FakeOutcomes()
    t = MarketAnalysisTicker(s, interval_sec=10, logger=MagicMock(), outcomes=o)
    t.start()
    await _spin(t, lambda: o.ticks >= 1)
    await t.stop()
    assert (s.ticks, o.ticks) == (1, 1)  # 같은 틱에서 이어서 부른다
