"""틱 1회 — 시각 판정 → 선점 → 건너뜀/실행, 기동 시 회수
(design §2.2, U7·U11·U14, Plan SC-2)."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from src.application.market_analysis.scheduler import RoundScheduler
from src.domain.market_analysis.round import SkipReason
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import RoundKind

from .fakes import FakeRounds

ON = dataclasses.replace(MarketAnalysisSetting.defaults(), enabled=True)
THU_1005 = datetime(2026, 11, 26, 1, 5)  # 목 서울 10:05
SAT_1005 = datetime(2026, 11, 28, 1, 5)
THU_1815 = datetime(2026, 11, 26, 9, 15)  # 서울 18:15


class FakeSettings:
    def __init__(self, setting):
        self.setting = setting

    async def get(self, request_id):
        return self.setting


class FakeRunner:
    def __init__(self, gate: asyncio.Event | None = None):
        self.calls = []
        self.gate = gate

    async def run(self, *, round_id, trade_date, kind, setting, request_id):
        self.calls.append((round_id, trade_date, kind))
        if self.gate:
            await self.gate.wait()


def _scheduler(setting=ON, now=THU_1005, rounds=None, runner=None):
    rounds = rounds or FakeRounds()
    runner = runner or FakeRunner()
    s = RoundScheduler(
        settings=FakeSettings(setting),
        rounds=rounds,
        runner=runner,
        logger=MagicMock(),
        now_utc=lambda: now,
    )
    return s, rounds, runner


async def test_disabled_switch_records_skip_and_never_runs_u7():
    s, rounds, runner = _scheduler(setting=dataclasses.replace(ON, enabled=False))
    actions = await s.tick("r")
    assert actions == [("10:00", f"skipped:{SkipReason.DISABLED}")]
    (r,) = rounds.rounds.values()
    assert (r["status"], r["skip_reason"]) == ("skipped", SkipReason.DISABLED)
    assert runner.calls == []


async def test_same_slot_is_claimed_once_u14():
    s, rounds, runner = _scheduler()
    assert await s.tick("r") == [("10:00", "started")]
    await s.wait_idle()
    assert await s.tick("r") == []  # 30초 뒤 같은 슬롯 — 이미 선점됨
    assert len(runner.calls) == 1 and len(rounds.rounds) == 1


async def test_weekend_is_skipped():
    s, rounds, runner = _scheduler(now=SAT_1005)
    assert await s.tick("r") == [("10:00", f"skipped:{SkipReason.WEEKEND}")]
    assert runner.calls == []


async def test_close_slot_runs_with_close_kind():
    s, _, runner = _scheduler(now=THU_1815)
    await s.tick("r")
    await s.wait_idle()
    assert runner.calls[0][2] is RoundKind.CLOSE


async def test_busy_when_a_round_is_still_running():
    gate = asyncio.Event()
    rounds = FakeRounds()
    s, rounds, runner = _scheduler(
        rounds=rounds,
        runner=FakeRunner(gate),
        setting=dataclasses.replace(ON, round_times=("10:00", "10:05")),
    )
    actions = await s.tick("r")
    assert actions == [("10:00", "started"), ("10:05", f"skipped:{SkipReason.BUSY}")]
    gate.set()
    await s.wait_idle()


async def test_busy_when_another_instance_runs():
    rounds = FakeRounds()
    from datetime import date

    from src.domain.market_analysis.value_objects import RoundTrigger

    await rounds.try_claim(
        trade_date=date(2026, 11, 26),
        slot="09:00",
        kind=RoundKind.INTRADAY,
        trigger=RoundTrigger.MANUAL,
        request_id="r",
    )
    s, rounds, runner = _scheduler(rounds=rounds)
    assert await s.tick("r") == [("10:00", f"skipped:{SkipReason.BUSY}")]


async def test_recover_abandons_only_stale_running_rounds_u11():
    """2026-11-30: 다른 프로세스의 기동이 진행 중 회차(활동 4분 전)를 abandoned 로
    덮었다. 마지막 활동이 30분 넘게 끊긴 회차만 회수한다."""
    rounds = FakeRounds()
    ago = {1: timedelta(minutes=40), 2: timedelta(minutes=4), 3: timedelta(hours=3)}
    for rid, status in ((1, "running"), (2, "running"), (3, "done")):
        rounds.rounds[rid] = {"status": status, "last_activity": THU_1005 - ago[rid]}
    s, rounds, _ = _scheduler(rounds=rounds)
    assert await s.recover("r") == 1
    assert [rounds.rounds[i]["status"] for i in (1, 2, 3)] == [
        "abandoned",
        "running",
        "done",
    ]


async def test_recover_with_nothing_stale_does_not_write():
    rounds = FakeRounds()
    rounds.rounds[1] = {"status": "running", "last_activity": THU_1005}
    s, rounds, _ = _scheduler(rounds=rounds)
    assert await s.recover("r") == 0
    assert rounds.abandon_calls == 0


async def test_stop_cancels_running_round():
    gate = asyncio.Event()
    s, _, _ = _scheduler(runner=FakeRunner(gate))
    await s.tick("r")
    assert s.running
    await s.stop()
    assert not s.running


# ── module-8: 지금 실행 (trigger=manual) ─────────────────────────────────────


async def test_run_now_ignores_switch_and_claims_manual_slot():
    from src.domain.market_analysis.value_objects import RoundTrigger

    s, rounds, runner = _scheduler(setting=dataclasses.replace(ON, enabled=False))
    rid = await s.run_now(RoundKind.CLOSE, "r")
    await s.wait_idle()
    assert rid == 1 and runner.calls == [(1, THU_1005.date(), RoundKind.CLOSE)]
    r = rounds.rounds[1]
    assert (r["slot"], r["trigger"], r["kind"]) == (
        "10:05",
        RoundTrigger.MANUAL,
        RoundKind.CLOSE,
    )


@pytest.mark.parametrize(
    ("now", "kind"),
    [(THU_1005, RoundKind.INTRADAY), (THU_1815, RoundKind.CLOSE)],
    ids=["10:05-intraday", "18:15-close"],
)
async def test_run_now_without_kind_follows_the_clock(now, kind):
    """2026-11-27: 11:38 수동 회차가 장마감으로 돌아 장중 값을 확정값처럼 다뤘다.
    종류를 안 주면 자동 회차와 같은 규칙(15:30 기준)으로 정한다."""
    s, rounds, runner = _scheduler(now=now)
    rid = await s.run_now(None, "r")
    await s.wait_idle()
    assert rounds.rounds[rid]["kind"] is kind
    assert runner.calls[0][2] is kind


async def test_run_now_is_refused_while_a_round_runs_or_same_minute_twice():
    gate = asyncio.Event()
    s, rounds, runner = _scheduler(runner=FakeRunner(gate))
    assert await s.run_now(RoundKind.INTRADAY, "r") == 1
    assert await s.run_now(RoundKind.INTRADAY, "r") is None  # 실행 중
    gate.set()
    await s.wait_idle()
    rounds.rounds[1]["status"] = "done"
    assert await s.run_now(RoundKind.INTRADAY, "r") is None  # 같은 분 = 같은 슬롯


# ── ma-round-stall-guard §3.3·§3.4·§8.3: 회차 전체 상한과 끝 확인 ──


def _small_budget():
    from src.application.market_analysis.bounded import StallBudget

    return StallBudget(round_max_s=0.2, round_grace_s=0.1)


def _guarded(runner, logger=None):
    rounds = FakeRounds()
    s = RoundScheduler(
        settings=FakeSettings(ON),
        rounds=rounds,
        runner=runner,
        logger=logger or MagicMock(),
        now_utc=lambda: THU_1005,
        budget=_small_budget(),
    )
    return s, rounds


class StageRunner(FakeRunner):
    def current_stage(self, round_id):
        return "analyze"


class StubbornRunner(StageRunner):
    async def run(self, **kw):
        self.calls.append(kw["round_id"])
        loop = asyncio.get_running_loop()
        end = loop.time() + 1.0
        while loop.time() < end:
            try:
                await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                continue


async def test_round_over_budget_is_cancelled_and_failed_with_stage():
    s, rounds = _guarded(StageRunner(gate=asyncio.Event()))  # 끝나지 않는 회차
    rid = await s.run_now(RoundKind.INTRADAY, "r")
    await asyncio.sleep(0.6)
    assert rounds.failed_if_running == [(rid, "ROUND_TIMEOUT(analyze)")]
    assert s.running is False
    assert await rounds.any_running(exclude_id=None, request_id="r") is False


async def test_round_ignoring_cancel_is_let_go_after_grace():
    s, rounds = _guarded(StubbornRunner())
    rid = await s.run_now(RoundKind.INTRADAY, "r")
    await asyncio.sleep(0.6)  # 상한 0.2 + 유예 0.1 — 러너는 1초 버틴다
    assert rounds.failed_if_running == [(rid, "ROUND_TIMEOUT(analyze)")]
    assert s.running is False  # 다음 회차를 막지 않는다
    await asyncio.sleep(0.6)  # 버린 태스크가 끝나도록


async def test_round_task_error_is_logged_when_it_ends():
    class Boom(FakeRunner):
        async def run(self, **kw):
            raise RuntimeError("boom")

    logger = MagicMock()
    s, rounds = _guarded(Boom(), logger)
    await s.run_now(RoundKind.INTRADAY, "r")
    await asyncio.sleep(0.05)
    messages = [c.args[0] for c in logger.error.call_args_list if c.args]
    assert "market_analysis round task ended with error" in messages


async def test_normal_round_is_not_touched_by_watch():
    s, rounds = _guarded(StageRunner())
    await s.run_now(RoundKind.INTRADAY, "r")
    await asyncio.sleep(0.4)
    assert rounds.failed_if_running == []
