"""사후 성과 갱신 작업 — ma-outcome-tracking design §2.2, §6, §8.2 U1~U9."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from src.application.market_analysis.outcome_updater import OutcomeUpdater
from src.domain.market_analysis.index_chart import IndexBar
from src.domain.market_analysis.level_fill import FillLevels, FillSource
from src.domain.market_analysis.outcome import (
    HorizonState,
    OutcomeStatus,
    Reach,
    Subject,
)
from src.domain.market_analysis.outcome_run import RunStatus, TrackTarget
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeSettings, FakeTools

D = Decimal
SETTING = dataclasses.replace(
    MarketAnalysisSetting.defaults(), kis_server_id="kis", run_as_user_id="7"
)
NOW = datetime(2026, 12, 11, 10, 0)  # 금 KST 19:00


def _weekdays(start: date, end: date) -> list[date]:
    n = (end - start).days + 1
    days = (start + timedelta(days=i) for i in range(n))
    return [d for d in days if d.weekday() < 5]


DAYS = _weekdays(date(2026, 11, 16), date(2026, 12, 11))
D0 = date(2026, 12, 1)  # 화 → 5거래일은 12-08, 확정 8거래일


class FakeIndex:
    def __init__(self, days=None, kosdaq_days=None) -> None:
        self.days = {"KOSPI": days or DAYS, "KOSDAQ": kosdaq_days or days or DAYS}
        self.fail = False
        self.since: list[date] = []

    async def ensure_confirmed(self, since, request_id):
        self.since.append(since)
        if self.fail:
            return None
        return {
            i: [IndexBar(i, d, D(1000), D(1000), D(1000), D(1000)) for d in days]
            for i, days in self.days.items()
        }


class FakeStore:
    def __init__(self, targets=()) -> None:
        self.items = {t.subject.decision_id: t for t in targets}
        self.saved = {}
        self.save_calls = 0
        self.finished = []

    async def targets(self, request_id):
        return [
            t
            for i, t in self.items.items()
            if i not in self.saved or self.saved[i].status is OutcomeStatus.TRACKING
        ]

    async def save(self, drafts, now, request_id):
        self.save_calls += 1
        for d in drafts:
            i = d.decision_id
            self.saved[i] = d
            self.items[i] = dataclasses.replace(
                self.items[i],
                board=d.board or self.items[i].board,
                base_date=d.outcome.base_date,
                raw_close=d.raw_close,
                last_day=d.last_day,
                fill_last_day=d.last_day,
            )
        return len(drafts)

    async def finish(self, *, run_id, result, now, request_id):
        self.finished.append((run_id, result))
        return True


def _target(i=1, symbol="005930", day=D0, *, hour=10, board="kospi", **kw):
    at = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour - 9)
    subject = Subject(i, symbol, at, D(100), D(120), D(80))
    return TrackTarget(subject=subject, board=board, **kw)


def _bars(days=DAYS, close="100", **over):
    return [
        {
            "ts": d.isoformat(),
            "open": close,
            "high": over.get("high", close),
            "low": close,
            "close": close,
            "volume": 10,
            "provisional": False,
        }
        for d in days
    ]


class Kis(FakeTools):
    """종목별 일봉 응답. 값이 문자열이면 그 오류 코드로 실패한다."""

    def __init__(self, **by_symbol) -> None:
        super().__init__()
        self.bars = by_symbol
        self.raw = {}
        self.delay = {}
        self.payloads["get_sector_info"] = {"items": []}

    async def call(self, **kw):
        args = kw["args"]
        if kw["tool"] == "get_price_history":
            symbol = args["symbol"]
            await asyncio.sleep(self.delay.get(symbol, 0))
            source = self.bars if args["adjusted"] else self.raw
            got = source.get(symbol, _bars())
            self.fail = {"get_price_history"} if isinstance(got, str) else set()
            self.fail_code = got if isinstance(got, str) else ""
            payload = got if isinstance(got, dict) else {"bars": got}
            self.payloads["get_price_history"] = payload
        return await super().call(**kw)

    def history(self, adjusted=True):
        return [
            a
            for _, t, a in self.calls
            if t == "get_price_history" and a["adjusted"] is adjusted
        ]


def _updater(store, tools, *, index=None, setting=SETTING, max_s=5.0, stock_s=1.0):
    return OutcomeUpdater(
        store=store,
        index=index or FakeIndex(),
        tools=tools,
        settings=FakeSettings(setting),
        logger=MagicMock(),
        now_utc=lambda: NOW,
        max_s=max_s,
        stock_max_s=stock_s,
        grace_s=0.1,
    )


async def test_one_history_call_per_symbol_u1():
    store = FakeStore([_target(1), _target(2, day=date(2026, 12, 2)), _target(3, "A")])
    tools = Kis()
    result = await _updater(store, tools).run(9, "r")
    assert [a["symbol"] for a in tools.history()] == ["005930", "A"]
    (first, _) = tools.history()
    assert (first["start"], first["end"]) == ("2026-12-01", "2026-12-11")
    assert (result.status, result.targets, result.saved) == (RunStatus.DONE, 3, 3)
    assert result.last_day == DAYS[-1]
    assert store.finished == [(9, result)]
    assert store.saved[1].outcome.horizons[5].ret == D(0)


async def test_rerun_is_identical_and_makes_no_history_call_u2():
    """Plan SC-3 — 두 번 실행해도 같다."""
    store = FakeStore([_target(1), _target(2, "A")])
    await _updater(store, Kis()).run(1, "r")
    before = dict(store.saved)
    tools = Kis()
    result = await _updater(store, tools).run(2, "r")
    assert tools.history() == [] and store.saved == before
    assert (result.status, result.targets, result.saved) == (RunStatus.DONE, 2, 0)


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ("KIS_TIMEOUT", "KIS_TIMEOUT"),
        ([], "EMPTY_BARS"),
        ({"bars": _bars(), "truncated": True}, "TRUNCATED"),
    ],
)
async def test_one_failure_keeps_the_rest_and_is_retried_u3(answer, code):
    store = FakeStore([_target(1, "BAD"), _target(2, "OK")])
    result = await _updater(store, Kis(BAD=answer)).run(1, "r")
    assert set(store.saved) == {2}
    assert result.status is RunStatus.PARTIAL
    assert result.failures == [{"symbol": "BAD", "code": code}]
    tools = Kis()
    result = await _updater(store, tools).run(2, "r")
    assert [a["symbol"] for a in tools.history()] == ["BAD"]
    assert set(store.saved) == {1, 2} and result.status is RunStatus.DONE


async def test_raw_close_needs_no_extra_call_on_the_latest_day_u4():
    store = FakeStore([_target(1, day=DAYS[-1])])
    tools = Kis()
    await _updater(store, tools).run(1, "r")
    assert tools.history(adjusted=False) == []
    assert (store.saved[1].raw_close, store.saved[1].outcome.factor) == (D(100), D(1))


async def test_first_measure_of_a_past_day_reads_raw_once_u4():
    """Plan SC-2 — 1→5 분할 뒤 받은 수정주가를 판단가 기준으로 되돌린다."""
    store = FakeStore([_target(1), _target(2, day=date(2026, 12, 2))])
    tools = Kis(**{"005930": _bars(close="22")})
    tools.raw["005930"] = _bars(close="110")
    await _updater(store, tools).run(1, "r")
    assert len(tools.history(adjusted=False)) == 1
    saved = store.saved[1]
    assert (saved.raw_close, saved.outcome.factor) == (D(110), D("0.2"))
    assert saved.outcome.horizons[5].ret == D(10)  # 100 → 110


async def test_stored_raw_close_is_reused_u4():
    store = FakeStore([_target(1, base_date=D0, raw_close=D(110), last_day=D0)])
    tools = Kis(**{"005930": _bars(close="22")})
    await _updater(store, tools).run(1, "r")
    assert tools.history(adjusted=False) == []
    assert store.saved[1].outcome.horizons[5].ret == D(10)


async def test_provisional_bars_are_never_used_u5():
    bars = _bars()
    for b in bars:
        if b["ts"] == "2026-12-08":  # D0+5
            b.update(provisional=True, close="999")
    store = FakeStore([_target(1)])
    await _updater(store, Kis(**{"005930": bars})).run(1, "r")
    assert store.saved[1].outcome.horizons[5].state is HorizonState.HALTED


async def test_index_failure_stops_the_run_u6():
    index = FakeIndex()
    index.fail = True
    late = FakeIndex(kosdaq_days=DAYS[:-1])
    for broken in (index, late):
        store, tools = FakeStore([_target(1)]), Kis()
        result = await _updater(store, tools, index=broken).run(1, "r")
        assert (result.status, result.error) == (
            RunStatus.FAILED,
            "INDEX_UNAVAILABLE",
        )
        assert tools.calls == [] and store.save_calls == 0


async def test_index_range_reaches_back_before_the_first_decision():
    index = FakeIndex()
    store = FakeStore([_target(1), _target(2, day=date(2026, 12, 4))])
    await _updater(store, Kis(), index=index).run(1, "r")
    assert index.since == [D0 - timedelta(days=10)]


async def test_slow_stock_times_out_alone_u7():
    store, tools = FakeStore([_target(1, "SLOW"), _target(2, "OK")]), Kis()
    tools.delay["SLOW"] = 5
    result = await _updater(store, tools, stock_s=0.05).run(1, "r")
    assert set(store.saved) == {2}
    assert result.failures == [{"symbol": "SLOW", "code": "STOCK_TIMEOUT"}]


async def test_run_budget_keeps_what_was_saved_u7():
    store, tools = FakeStore([_target(1, "OK"), _target(2, "SLOW")]), Kis()
    tools.delay["SLOW"] = 5
    result = await _updater(store, tools, max_s=0.2, stock_s=9).run(1, "r")
    assert set(store.saved) == {1}
    assert (result.status, result.error) == (RunStatus.PARTIAL, "RUN_TIMEOUT")
    assert (result.targets, result.saved) == (2, 1)


async def test_board_lookup_only_for_unknown_symbols_u8():
    store = FakeStore([_target(1, "A"), _target(2, "B", board=None)])
    tools = Kis()
    tools.payloads["get_sector_info"] = {"items": [{"symbol": "B", "board": "kosdaq"}]}
    await _updater(store, tools).run(1, "r")
    asked = [a for _, t, a in tools.calls if t == "get_sector_info"]
    assert asked == [{"symbols": ["B"]}]
    assert store.saved[2].board == "kosdaq"
    assert store.saved[2].outcome.horizons[5].excess == D(0)


async def test_unknown_board_leaves_only_excess_empty_u8():
    store, tools = FakeStore([_target(1, board=None)]), Kis()
    result = await _updater(store, tools).run(1, "r")
    r = store.saved[1].outcome.horizons[5]
    assert (r.ret, r.excess, store.saved[1].board) == (D(0), None, None)
    assert result.status is RunStatus.DONE


async def test_missing_kis_setting_calls_nothing_u9():
    store, tools = FakeStore([_target(1)]), Kis()
    result = await _updater(store, tools, setting=MarketAnalysisSetting.defaults()).run(
        1, "r"
    )
    assert (result.status, result.error) == (RunStatus.FAILED, "KIS_NOT_CONFIGURED")
    assert tools.calls == []


async def test_no_targets_finishes_without_index():
    index = FakeIndex()
    result = await _updater(FakeStore(), Kis(), index=index).run(1, "r")
    assert (result.status, result.targets, index.since) == (RunStatus.DONE, 0, [])


async def test_undecided_base_day_is_left_for_later():
    """오늘 봉이 확정되기 전의 오늘 판단 — 어제를 기준일로 잡지 않는다."""
    store, tools = FakeStore([_target(1, day=date(2026, 12, 14))]), Kis()
    result = await _updater(store, tools).run(1, "r")
    assert store.saved == {} and tools.calls == []
    assert (result.status, result.targets) == (RunStatus.DONE, 1)


async def test_missing_base_bar_excludes_the_decision():
    bars = [b for b in _bars() if b["ts"] != D0.isoformat()]
    store = FakeStore([_target(1)])
    result = await _updater(store, Kis(**{"005930": bars})).run(1, "r")
    saved = store.saved[1]
    assert (saved.status, saved.status_reason) == (
        OutcomeStatus.EXCLUDED,
        "NO_BASE_BAR",
    )
    assert result.status is RunStatus.DONE


async def test_twentieth_day_closes_the_decision():
    days = _weekdays(date(2026, 11, 2), date(2026, 12, 11))
    store = FakeStore([_target(1, day=date(2026, 11, 2))])
    tools = Kis(**{"005930": _bars(days)})
    tools.raw["005930"] = _bars(days)
    await _updater(store, tools, index=FakeIndex(days)).run(1, "r")
    assert store.saved[1].status is OutcomeStatus.DONE


async def test_unexpected_error_is_recorded_not_raised():
    store = FakeStore([_target(1)])
    store.targets = None  # type: ignore[assignment]
    result = await _updater(store, Kis()).run(1, "r")
    assert (result.status, result.error) == (RunStatus.FAILED, "UNEXPECTED")
    assert store.finished == [(1, result)]


async def test_cancel_marks_the_run_abandoned():
    store, tools = FakeStore([_target(1, "SLOW")]), Kis()
    tools.delay["SLOW"] = 5
    task = asyncio.create_task(_updater(store, tools).run(1, "r"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    ((_, result),) = store.finished
    assert result.status is RunStatus.ABANDONED


async def test_late_latest_bar_is_not_taken_as_halted():
    """지수는 왔는데 종목의 최근 봉만 아직 없다 — 하루 기다린 뒤 정한다."""
    days = _weekdays(date(2026, 11, 2), date(2026, 11, 30))  # 11-02 + 20거래일 = 11-30
    first, today = date(2026, 11, 2), days[-1]
    store = FakeStore([_target(1, day=first), _target(2, day=today)])
    tools = Kis(**{"005930": _bars(days[:-1])})
    tools.raw["005930"] = _bars(days[:-1])
    await _updater(store, tools, index=FakeIndex(days)).run(1, "r")
    saved = store.saved[1]
    assert saved.outcome.horizons[20].state is None
    assert (saved.status, saved.last_day) == (OutcomeStatus.TRACKING, days[-2])
    assert 2 not in store.saved  # 오늘 판단도 제외로 굳히지 않는다

    # 다음 거래일에도 그날 봉이 없으면 거래정지로 정한다
    more = [*days, date(2026, 12, 1)]
    tools.bars["005930"] = _bars([d for d in more if d != today])
    tools.raw["005930"] = tools.bars["005930"]
    await _updater(store, tools, index=FakeIndex(more)).run(2, "r")
    assert store.saved[1].outcome.horizons[20].state is HorizonState.HALTED
    assert store.saved[1].status is OutcomeStatus.DONE
    assert store.saved[2].status is OutcomeStatus.EXCLUDED


# ── Act-1 (analysis G-1 · G-8) ─────────────────────────────────────────────

LONG = _weekdays(date(2026, 11, 2), date(2026, 12, 11))
"""LONG[0] 이 기준일이면 20거래일은 LONG[20] 이다."""


def _kis_a(days):
    tools = Kis(A=_bars(days))
    tools.raw["A"] = _bars(days)
    return tools


async def test_runs_while_auto_analysis_is_off_c2():
    """Plan SC-4 — 갱신은 자동 분석 스위치를 보지 않는다."""
    for enabled in (False, True):
        store = FakeStore([_target(1)])
        setting = dataclasses.replace(SETTING, enabled=enabled)
        result = await _updater(store, Kis(), setting=setting).run(1, "r")
        assert (result.status, result.saved) == (RunStatus.DONE, 1)


async def test_unknown_board_keeps_tracking_past_the_last_horizon():
    """시장을 모르면 20거래일이 확정돼도 끝내지 않고 다음 거래일에 다시 찾는다."""
    days = LONG[:21]
    store = FakeStore([_target(1, "A", days[0], board=None)])
    await _updater(store, _kis_a(days), index=FakeIndex(days)).run(1, "r")
    saved = store.saved[1]
    assert saved.status is OutcomeStatus.TRACKING and saved.board is None
    assert saved.outcome.horizons[20].state is HorizonState.OK
    assert saved.outcome.horizons[20].excess is None

    days = LONG[:22]
    tools = _kis_a(days)
    tools.payloads["get_sector_info"] = {"items": [{"symbol": "A", "board": "kospi"}]}
    await _updater(store, tools, index=FakeIndex(days)).run(2, "r")
    saved = store.saved[1]
    assert saved.status is OutcomeStatus.DONE and saved.board == "kospi"
    assert saved.outcome.horizons[20].excess == D(0)


async def test_unknown_board_stops_being_retried_after_a_few_days():
    days = LONG[:26]  # 기준일 뒤 25거래일
    store = FakeStore([_target(1, "A", days[0], board=None)])
    await _updater(store, _kis_a(days), index=FakeIndex(days)).run(1, "r")
    assert store.saved[1].status is OutcomeStatus.DONE
    assert store.saved[1].outcome.horizons[20].excess is None


# ── 채운 가격 기준 도달 (ma-level-fill-outcome §3.6) ───────────────────────

FILL = FillLevels(D(130), None, False, FillSource.GATE)


def _no_target(i=1, symbol="005930", **kw):
    """목표가를 정하지 못한 판단 — 손절가 80 만 있다."""
    at = datetime.combine(D0, datetime.min.time()) + timedelta(hours=1)
    return TrackTarget(Subject(i, symbol, at, D(100), None, D(80)), "kospi", **kw)


async def test_fill_reach_is_measured_from_the_same_history_call():
    store = FakeStore([_no_target(fill=FILL)])
    bars = _bars()
    bars[-3]["high"] = "131"
    tools = Kis(**{"005930": bars})
    await _updater(store, tools).run(1, "r")
    saved = store.saved[1]
    assert len(tools.history()) == 1
    assert saved.fill == FILL
    assert saved.outcome.reach is None  # 판단 값으로는 판정할 수 없다
    assert saved.outcome.fill_reach is Reach.TARGET
    assert saved.outcome.fill_reach_date == DAYS[-3]


async def test_target_without_fill_has_no_fill_result():
    store = FakeStore([_no_target()])
    await _updater(store, Kis()).run(1, "r")
    saved = store.saved[1]
    assert (saved.fill, saved.outcome.fill_reach) == (None, None)


async def test_late_fill_is_measured_though_the_stock_is_up_to_date():
    """소급 직후 — 종목은 최근 거래일까지 반영됐지만 채움 측정은 아직이다."""
    store = FakeStore([_no_target()])
    await _updater(store, Kis()).run(1, "r")
    store.items[1] = dataclasses.replace(store.items[1], fill=FILL, fill_last_day=None)
    tools = Kis()
    result = await _updater(store, tools).run(2, "r")
    assert len(tools.history()) == 1 and result.saved == 1
    assert store.saved[1].fill == FILL


async def test_measured_fill_makes_no_further_call():
    store = FakeStore([_no_target(fill=FILL)])
    await _updater(store, Kis()).run(1, "r")
    tools = Kis()
    result = await _updater(store, tools).run(2, "r")
    assert tools.history() == [] and result.saved == 0


async def test_excluded_decision_keeps_its_fill_without_a_result():
    store = FakeStore([_no_target(fill=FILL)])
    tools = Kis(**{"005930": _bars(DAYS[-5:])})
    await _updater(store, tools).run(1, "r")
    saved = store.saved[1]
    assert saved.status is OutcomeStatus.EXCLUDED
    assert (saved.fill, saved.outcome.fill_reach) == (FILL, None)
