"""서버 채움 값 소급 — ma-level-fill-outcome design §2.3·§3.7, §8.2."""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from src.application.market_analysis.level_fill_backfill import (
    ALREADY_FILLED,
    NO_BARS,
    NO_FILL,
    NO_OUTCOME_ROW,
    BackfillItem,
    LevelFillBackfill,
)
from src.domain.market_analysis.level_fill import (
    BackfillCandidate,
    FillLevels,
    FillSource,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

from .fakes import FakeSettings

D = Decimal
NOW = datetime(2026, 12, 26, 1, 0)
SINCE = datetime(2026, 11, 30, 15, 0)


def _payload(*, high_at=10, low_at=5, flat=False):
    """평평한 20봉(고가 100·저가 95)에 고점 120 하나와 저점 90 하나."""
    bars = []
    for i in range(20):
        day = date(2026, 11, 2) + timedelta(days=i)
        high = "120" if i == high_at and not flat else "100"
        low = "90" if i == low_at and not flat else "95"
        bars.append({"ts": day.isoformat(), "high": high, "low": low, "close": "98"})
    return {"bars": bars}


def _candidate(decision_id=1, **over) -> BackfillCandidate:
    base = {
        "decision_id": decision_id,
        "symbol": "005930",
        "score": 6,
        "regime": "neutral",
        "price": D("100"),
        "target": None,
        "stop": D("92"),
        "has_outcome": True,
        "already_filled": False,
        "bars_payload": _payload(),
    }
    return BackfillCandidate(**{**base, **over})


class FakeStore:
    def __init__(self, candidates=()) -> None:
        self.items = list(candidates)
        self.since = None
        self.saved: dict[int, FillLevels] = {}
        self.save_calls = 0

    async def candidates(self, since, request_id):
        self.since = since
        return self.items

    async def save_fills(self, fills, now, request_id):
        self.save_calls += 1
        new = {i: f for i, f in fills.items() if i not in self.saved}
        self.saved.update(new)
        return len(new)


def _backfill(store, setting=None) -> LevelFillBackfill:
    return LevelFillBackfill(
        store=store,
        settings=FakeSettings(setting or MarketAnalysisSetting.defaults()),
        now_utc=lambda: NOW,
    )


async def _plan(*candidates, setting=None):
    store = FakeStore(candidates)
    return await _backfill(store, setting).plan(SINCE, "r"), store


async def test_missing_target_is_filled_with_the_nearest_resistance():
    (item,), store = await _plan(_candidate())
    assert store.since == SINCE
    assert item.skipped is None and item.fill is not None
    assert (item.fill.target, item.fill.stop) == (D(120), None)
    assert item.fill.source is FillSource.BACKFILL
    assert isinstance(item.fill.price_ok, bool)


async def test_missing_stop_is_filled_with_the_nearest_support():
    (item,), _ = await _plan(_candidate(target=D("130"), stop=None))
    assert item.fill is not None
    assert (item.fill.target, item.fill.stop) == (None, D(90))


async def test_price_ok_follows_the_current_setting():
    """손익비 (120-100)/(100-92)=2.5 — 기준을 올리면 미통과가 된다."""
    base = MarketAnalysisSetting.defaults()
    strict = dataclasses.replace(base, min_rr=D("3"), max_stop_pct=D("20"))
    loose = dataclasses.replace(base, min_rr=D("1"), max_stop_pct=D("20"))
    (a,), _ = await _plan(_candidate(), setting=strict)
    (b,), _ = await _plan(_candidate(), setting=loose)
    assert (a.fill.price_ok, b.fill.price_ok) == (False, True)


async def test_setting_off_still_computes_the_fill():
    off = dataclasses.replace(
        MarketAnalysisSetting.defaults(), level_candidates_mode="off"
    )
    (item,), _ = await _plan(_candidate(), setting=off)
    assert item.fill is not None


@pytest.mark.parametrize("regime", [None, "", "sideways-ish"])
async def test_unknown_regime_leaves_price_ok_empty(regime):
    (item,), _ = await _plan(_candidate(regime=regime))
    assert item.fill is not None and item.fill.price_ok is None
    assert item.fill.target == D(120)


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"already_filled": True}, ALREADY_FILLED),
        ({"has_outcome": False}, NO_OUTCOME_ROW),
        ({"bars_payload": None}, NO_BARS),
        ({"bars_payload": {"bars": "x"}}, NO_BARS),
        ({"bars_payload": _payload(flat=True)}, NO_FILL),
    ],
)
async def test_skip_reasons(over, code):
    (item,), _ = await _plan(_candidate(**over))
    assert (item.fill, item.skipped) == (None, code)


async def test_one_bad_candidate_does_not_stop_the_rest():
    bad = _candidate(1, bars_payload={"bars": [{"ts": "2026-11-02", "high": {}}]})
    items, _ = await _plan(bad, _candidate(2))
    assert [(i.decision_id, i.skipped) for i in items] == [(1, NO_BARS), (2, None)]


async def test_apply_saves_only_the_computed_fills():
    items, store = await _plan(_candidate(1), _candidate(2, has_outcome=False))
    backfill = _backfill(store)
    assert await backfill.apply(items, "r") == 1
    assert list(store.saved) == [1]
    assert await backfill.apply(items, "r") == 0  # 다시 실행해도 늘지 않는다


async def test_apply_with_nothing_to_save_makes_no_call():
    store = FakeStore()
    items = [BackfillItem(1, "005930", skipped=NO_FILL)]
    assert await _backfill(store).apply(items, "r") == 0
    assert store.save_calls == 0
