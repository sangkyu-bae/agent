"""사후 성과 저장소 (SQLite 실제 세션) — ma-outcome-tracking design §3.4, §8.2 R1~R5."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.domain.market_analysis.outcome import (
    HorizonResult,
    HorizonState,
    Outcome,
    OutcomeStatus,
    Reach,
)
from src.domain.market_analysis.outcome_run import (
    OutcomeDraft,
    RunResult,
    RunStatus,
    RunTrigger,
)
from src.infrastructure.market_analysis.models import (
    MaDecisionModel,
    MaDecisionOutcomeModel,
    MaOutcomeRunModel,
    MaReportModel,
)
from src.infrastructure.market_analysis.outcome_repository import OutcomeRepository
from src.infrastructure.persistence.models.base import Base

D = Decimal
NOW = datetime(2026, 12, 17, 10, 0)
TODAY = date(2026, 12, 17)
STALE = NOW - timedelta(minutes=17)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    models = (MaDecisionModel, MaReportModel, MaDecisionOutcomeModel, MaOutcomeRunModel)
    tables = [m.__table__ for m in models]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _repo(factory) -> OutcomeRepository:
    return OutcomeRepository(factory, MagicMock())


async def _start(repo, *, auto=True, now=NOW, stale=STALE):
    return await repo.try_start(
        trigger=RunTrigger.AUTO if auto else RunTrigger.MANUAL,
        auto_date=TODAY if auto else None,
        now=now,
        stale_before=stale,
        request_id="r",
    )


async def _finish(repo, run_id, status=RunStatus.DONE, **kw):
    return await repo.finish(
        run_id=run_id, result=RunResult(status=status, **kw), now=NOW, request_id="r"
    )


async def _runs(factory):
    async with factory() as s:
        stmt = select(MaOutcomeRunModel).order_by(MaOutcomeRunModel.id)
        return (await s.execute(stmt)).scalars().all()


# ── R1~R3 선점 ─────────────────────────────────────────────────────────────


async def test_second_start_is_rejected_while_running_r1(factory):
    repo = _repo(factory)
    assert await _start(repo) is not None
    assert await _start(repo) is None
    assert await _start(repo, auto=False) is None


async def test_auto_once_a_day_but_manual_any_time_r2(factory):
    repo = _repo(factory)
    run_id = await _start(repo)
    failures = [{"symbol": "005930", "code": "KIS_TIMEOUT"}]
    assert await _finish(
        repo,
        run_id,
        RunStatus.PARTIAL,
        last_day=TODAY,
        targets=3,
        saved=2,
        failures=failures,
    )
    assert await repo.has_auto(TODAY, STALE, "r") is True
    assert await _start(repo) is None  # 그날 자동은 끝
    first = await _start(repo, auto=False)
    assert first is not None and await _finish(repo, first)
    assert await _start(repo, auto=False) is not None
    (auto, *_rest) = await _runs(factory)
    assert (auto.status, auto.targets, auto.saved) == ("partial", 3, 2)
    assert auto.failures == failures and auto.active_key is None


async def test_stale_run_is_released_and_cannot_unlock_the_new_one_r3(factory):
    repo = _repo(factory)
    dead = await _start(repo, now=STALE - timedelta(seconds=1))
    assert await repo.has_auto(TODAY, STALE, "r") is False
    alive = await _start(repo)
    assert alive is not None and alive != dead
    # 죽은 줄 알았던 실행이 늦게 끝나도 새 실행의 선점은 그대로다
    assert await _finish(repo, dead) is False
    old, new = await _runs(factory)
    assert (old.status, old.auto_date, old.active_key) == ("abandoned", None, None)
    assert (new.status, new.active_key) == ("running", "active")


async def test_abandoned_finish_lets_auto_start_again(factory):
    repo = _repo(factory)
    run_id = await _start(repo)
    assert await _finish(repo, run_id, RunStatus.ABANDONED)
    assert await _start(repo) is not None


# ── R4 저장 ────────────────────────────────────────────────────────────────


def _draft(
    decision_id=1,
    *,
    raw="100",
    board="kospi",
    ret="5",
    status=None,
    fill=None,
    fill_reach=None,
    fill_reach_date=None,
):
    return OutcomeDraft(
        decision_id=decision_id,
        symbol="005930",
        base_price=D("100"),
        board=board,
        raw_close=None if raw is None else D(raw),
        last_day=TODAY,
        outcome=Outcome(
            base_date=date(2026, 12, 10),
            factor=D("0.2"),
            horizons={
                5: HorizonResult(HorizonState.OK, D(ret), D("1.5"), D("7"), D("-3")),
                10: HorizonResult(HorizonState.HALTED),
                20: HorizonResult(),
            },
            reach=Reach.STOP,
            reach_date=date(2026, 12, 14),
            fill_reach=fill_reach,
            fill_reach_date=fill_reach_date,
        ),
        status=status or OutcomeStatus.TRACKING,
        fill=fill,
    )


async def _rows(factory):
    async with factory() as s:
        return (await s.execute(select(MaDecisionOutcomeModel))).scalars().all()


async def test_saving_twice_keeps_one_row_and_fixed_raw_close_r4(factory):
    repo = _repo(factory)
    assert await repo.save([_draft()], NOW, "r") == 1
    await repo.save([_draft(raw="999", ret="6")], NOW + timedelta(days=1), "r")
    (row,) = await _rows(factory)
    assert (row.raw_close, row.ret_5, row.adjust_factor) == (D(100), D(6), D("0.2"))
    assert (row.state_5, row.state_10, row.state_20) == ("ok", "halted", None)
    assert (row.excess_5, row.high_5, row.low_5) == (D("1.5"), D(7), D(-3))
    assert (row.reach, row.reach_date) == ("stop", date(2026, 12, 14))
    assert row.created_at == NOW and row.updated_at == NOW + timedelta(days=1)


async def test_unknown_board_does_not_erase_a_known_one(factory):
    repo = _repo(factory)
    await repo.save([_draft()], NOW, "r")
    await repo.save([_draft(board=None)], NOW, "r")
    assert (await _rows(factory))[0].board == "kospi"


# ── R5 대상 ────────────────────────────────────────────────────────────────


async def _decision(
    factory, decision_id, *, kind="buy", price="100", report_id=None, gate=None
):
    async with factory() as s, s.begin():
        s.add(
            MaDecisionModel(
                id=decision_id,
                kind=kind,
                symbol="005930",
                decision="skip",
                price_at_decision=None if price is None else D(price),
                target_price=D("110"),
                stop_loss=D("90"),
                report_id=report_id,
                gate=gate,
                provisional=False,
                created_at=NOW,
            )
        )


async def test_targets_are_priced_buys_not_finished_r5(factory):
    for i in (1, 2, 3, 4):
        await _decision(factory, i)
    await _decision(factory, 5, kind="sell")
    await _decision(factory, 6, price=None)
    repo = _repo(factory)
    await repo.save(
        [
            _draft(2),
            _draft(3, status=OutcomeStatus.DONE),
            _draft(4, status=OutcomeStatus.EXCLUDED),
        ],
        NOW,
        "r",
    )
    new, tracked = await repo.targets("r")
    assert (new.subject.decision_id, new.base_date, new.raw_close) == (1, None, None)
    assert (new.subject.price, new.subject.target) == (D(100), D(110))
    assert tracked.subject.decision_id == 2
    assert (tracked.base_date, tracked.raw_close) == (date(2026, 12, 10), D(100))
    assert (tracked.board, tracked.last_day) == ("kospi", TODAY)


@pytest.mark.parametrize(
    ("header", "board"),
    [
        ({"sector": {"board": "kosdaq"}}, "kosdaq"),
        ({"sector": {"board": None}}, None),
        ({"sector": None}, None),
        (None, None),
    ],
)
async def test_board_comes_from_the_report(factory, header, board):
    async with factory() as s, s.begin():
        s.add(
            MaReportModel(
                id=7,
                symbol="005930",
                trade_date=TODAY,
                provisional=False,
                signals=[],
                header_facts=header,
                status="done",
                created_at=NOW,
            )
        )
    await _decision(factory, 1, report_id=7)
    (target,) = await _repo(factory).targets("r")
    assert target.board == board


# ── module-3: 조회 (design §4.2 · §4.4) ────────────────────────────────────


async def _buy(factory, decision_id, **kw):
    base = {
        "id": decision_id,
        "kind": "buy",
        "symbol": "005930",
        "name": "삼성전자",
        "decision": "skip",
        "score": 5,
        "regime": "bear",
        "gate": {"reasons": ["RR_BELOW_MIN(1.2<2)"], "rr": 1.2},
        "price_at_decision": D("100"),
        "target_price": D("110"),
        "stop_loss": D("90"),
        "provisional": False,
        "created_at": NOW,
    }
    async with factory() as s, s.begin():
        s.add(MaDecisionModel(**{**base, **kw}))


async def _report(factory, report_id, signals):
    async with factory() as s, s.begin():
        s.add(
            MaReportModel(
                id=report_id,
                symbol="005930",
                trade_date=TODAY,
                provisional=False,
                signals=signals,
                status="done",
                created_at=NOW,
            )
        )


async def test_outcome_rows_join_decision_report_and_result(factory):
    await _report(factory, 7, [{"rule": "gap"}, {"rule": "volume_spike"}, {"x": 1}])
    await _buy(factory, 1, report_id=7)
    await _buy(factory, 2, price_at_decision=None, gate=None, regime=None)
    await _buy(factory, 3, kind="sell")
    repo = _repo(factory)
    await repo.save([_draft(1)], NOW, "r")
    first, second = await repo.outcome_rows(
        since=None, include_provisional=True, request_id="r"
    )
    assert (first.decision_id, first.name, first.decision) == (1, "삼성전자", "skip")
    assert (first.price, first.target, first.stop) == (D(100), D(110), D(90))
    assert (first.score, first.regime, first.gate["rr"]) == (5, "bear", 1.2)
    assert first.signals == ("gap", "volume_spike")
    assert (first.status, first.base_date) == ("tracking", date(2026, 12, 10))
    assert first.horizons[5] == HorizonResult(
        HorizonState.OK, D("5"), D("1.5"), D("7"), D("-3")
    )
    assert first.horizons[10].state is HorizonState.HALTED
    assert first.horizons[20].state is None and first.reach is Reach.STOP
    # 결과가 아직 없는 판단 · 판단가 없는 판단도 건수에 잡히도록 돌려준다
    assert (second.decision_id, second.price, second.status) == (2, None, None)
    assert (second.horizons, second.signals, second.gate) == ({}, (), None)


async def test_outcome_rows_filter_by_since_and_provisional(factory):
    await _buy(factory, 1, created_at=NOW - timedelta(days=40))
    await _buy(factory, 2, provisional=True)
    await _buy(factory, 3)
    repo = _repo(factory)

    async def ids(**kw):
        rows = await repo.outcome_rows(request_id="r", **kw)
        return [r.decision_id for r in rows]

    assert await ids(since=None, include_provisional=True) == [1, 2, 3]
    assert await ids(since=NOW - timedelta(days=30), include_provisional=True) == [2, 3]
    assert await ids(since=None, include_provisional=False) == [1, 3]


async def test_outcome_views_by_decision_id(factory):
    repo = _repo(factory)
    await repo.save([_draft(1), _draft(2, ret="-2.5")], NOW, "r")
    assert await repo.outcome_views([], "r") == {}
    views = await repo.outcome_views([2, 9], "r")
    assert list(views) == [2]
    assert views[2] == {
        "status": "tracking",
        "horizon": 5,
        "return_pct": -2.5,
        "excess_pct": 1.5,
        "high_pct": 7.0,
        "low_pct": -3.0,
        "reach": "stop",
        "base_date": "2026-12-10",
        "adjusted": True,
        "halted": True,
    }


async def test_run_state_reports_running_and_the_last_finished_run(factory):
    repo = _repo(factory)
    assert await repo.run_state(STALE, "r") == {
        "running": False,
        "last": None,
        "as_of": None,
    }
    first = await _start(repo)
    assert (await repo.run_state(STALE, "r"))["running"] is True
    failures = [{"symbol": "005930", "code": "EMPTY_BARS"}]
    await _finish(
        repo,
        first,
        RunStatus.PARTIAL,
        last_day=TODAY,
        targets=3,
        saved=2,
        failures=failures,
        error="RUN_TIMEOUT",
    )
    await _start(repo, auto=False)
    state = await repo.run_state(STALE, "r")
    assert state["running"] is True
    assert state["last"] == {
        "status": "partial",
        "trigger": "auto",
        "last_day": TODAY.isoformat(),
        "targets": 3,
        "saved": 2,
        "failed": 1,
        "error": "RUN_TIMEOUT",
        "finished_at": "2026-12-17T10:00:00+00:00",
    }
    # 주인이 사라진 실행은 실행 중으로 보지 않는다
    assert (await repo.run_state(NOW + timedelta(seconds=1), "r"))["running"] is False


async def test_run_state_as_of_is_the_newest_saved_day_not_the_last_run(factory):
    """analysis G-5 — 마지막 실행이 실패로 끝나도 반영 기준일은 남는다."""
    repo = _repo(factory)
    await repo.save([_draft(1), _draft(2)], NOW, "r")
    run_id = await _start(repo)
    await _finish(repo, run_id, RunStatus.FAILED, error="INDEX_UNAVAILABLE")
    state = await repo.run_state(STALE, "r")
    assert state["last"]["last_day"] is None
    assert state["as_of"] == (await _rows(factory))[0].last_day.isoformat()


# ── 채움 값 (ma-level-fill-outcome §3.5) ───────────────────────────────────

GATE_FILL = FillLevels(D("130"), None, False, FillSource.GATE)
GATE = {
    "level_candidates": {
        "mode": "shadow",
        "fill": {"target": "130", "stop": None},
        "price_ok": False,
    }
}


async def _backfill(factory, decision_id, *, target="125", stop=None, ok=True):
    """소급 명령이 쓰는 값 — 채움 값만 넣고 측정 열은 비운다."""
    async with factory() as s, s.begin():
        row = await s.get(MaDecisionOutcomeModel, decision_id)
        row.fill_target = None if target is None else D(target)
        row.fill_stop = None if stop is None else D(stop)
        row.fill_source, row.fill_price_ok = "backfill", ok
        row.fill_reach, row.fill_reach_date, row.fill_last_day = None, None, None


async def test_save_without_fill_only_marks_the_measured_day(factory):
    await _repo(factory).save([_draft()], NOW, "r")
    (row,) = await _rows(factory)
    assert (row.fill_target, row.fill_stop, row.fill_source) == (None, None, None)
    assert (row.fill_price_ok, row.fill_reach, row.fill_reach_date) == (None,) * 3
    assert row.fill_last_day == TODAY


async def test_save_stores_the_fill_and_its_reach(factory):
    draft = _draft(
        fill=GATE_FILL, fill_reach=Reach.TARGET, fill_reach_date=date(2026, 12, 15)
    )
    await _repo(factory).save([draft], NOW, "r")
    (row,) = await _rows(factory)
    assert (row.fill_target, row.fill_stop, row.fill_source) == (D(130), None, "gate")
    assert row.fill_price_ok is False
    assert (row.fill_reach, row.fill_reach_date) == ("target", date(2026, 12, 15))
    assert (row.reach, row.reach_date) == ("stop", date(2026, 12, 14))  # 그대로


async def test_target_fill_comes_from_the_gate_record(factory):
    await _decision(factory, 1, gate=GATE)
    await _decision(factory, 2, gate={"reasons": ["PRICE_LEVELS_MISSING"]})
    await _decision(factory, 3)
    first, second, third = await _repo(factory).targets("r")
    assert (first.fill, first.fill_last_day) == (GATE_FILL, None)
    assert second.fill is None and third.fill is None


async def test_target_fill_falls_back_to_the_stored_backfill(factory):
    await _decision(factory, 1)
    repo = _repo(factory)
    await repo.save([_draft(1)], NOW, "r")
    await _backfill(factory, 1, target=None, stop="92", ok=None)
    (target,) = await repo.targets("r")
    assert target.fill == FillLevels(None, D(92), None, FillSource.BACKFILL)
    assert target.fill_last_day is None


async def test_gate_record_wins_over_a_stored_backfill(factory):
    await _decision(factory, 1, gate=GATE)
    repo = _repo(factory)
    await repo.save([_draft(1)], NOW, "r")
    await _backfill(factory, 1)
    (target,) = await repo.targets("r")
    assert target.fill == GATE_FILL


async def test_finished_backfill_is_a_target_once(factory):
    """Plan FR-07 — 끝난 판단도 소급분이면 채움 측정 전까지 대상이다."""
    for i in (1, 2, 3):
        await _decision(factory, i)
    repo = _repo(factory)
    done = OutcomeStatus.DONE
    await repo.save([_draft(i, status=done) for i in (1, 2, 3)], NOW, "r")
    await _backfill(factory, 1)
    await _backfill(factory, 2)
    assert [t.subject.decision_id for t in await repo.targets("r")] == [1, 2]

    fill = FillLevels(D(125), None, True, FillSource.BACKFILL)
    await repo.save([_draft(1, status=done, fill=fill)], NOW, "r")
    assert [t.subject.decision_id for t in await repo.targets("r")] == [2]


async def test_finished_gate_fill_is_not_measured_again(factory):
    await _decision(factory, 1, gate=GATE)
    repo = _repo(factory)
    await repo.save([_draft(1, status=OutcomeStatus.DONE, fill=GATE_FILL)], NOW, "r")
    assert await repo.targets("r") == []


async def test_outcome_rows_carry_the_fill_and_its_reach(factory):
    await _buy(factory, 1, target_price=None, gate=GATE)
    await _buy(factory, 2, target_price=None)
    await _buy(factory, 3)
    await _buy(factory, 4, target_price=None, gate=GATE)  # 결과가 아직 없다
    repo = _repo(factory)
    hit = date(2026, 12, 15)
    await repo.save(
        [
            _draft(1, fill=GATE_FILL, fill_reach=Reach.TARGET, fill_reach_date=hit),
            _draft(2),
            _draft(3),
        ],
        NOW,
        "r",
    )
    await _backfill(factory, 2, target="125", ok=True)
    rows = await repo.outcome_rows(since=None, include_provisional=True, request_id="r")
    first, second, third, fourth = rows
    assert (first.fill, first.fill_reach) == (GATE_FILL, Reach.TARGET)
    assert second.fill == FillLevels(D(125), None, True, FillSource.BACKFILL)
    assert second.fill_reach is None
    assert (third.fill, third.fill_reach) == (None, None)
    assert (fourth.fill, fourth.fill_reach, fourth.status) == (GATE_FILL, None, None)
