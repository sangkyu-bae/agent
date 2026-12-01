"""재진입 냉각 판정 — ma-reentry-guard Design §3.1 (R1·R2)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from src.domain.market_analysis.judgement_facts import JudgementParams
from src.domain.market_analysis.reentry import (
    EXIT_LABELS,
    RecentExit,
    ReentryMode,
    assess_reentry,
    reentry_reason,
)

D = Decimal
NOW = datetime(2026, 11, 29, 14, 36)


def _exit(days_ago: float, rate: str | None = "-3.85", **kw) -> RecentExit:
    base = dict(
        exit_at=NOW - timedelta(days=days_ago),
        reason="stop",
        profit_rate=None if rate is None else D(rate),
        holding_days=3,
        entry_price=D("100"),
        exit_price=D("96"),
    )
    return RecentExit(**{**base, **kw})


def _assess(exits, max_losses=1, cooldown=14):
    return assess_reentry(exits, NOW, cooldown_days=cooldown, max_losses=max_losses)


# R1 — 손실 판정


@pytest.mark.parametrize(
    ("rate", "entry", "exit_", "loss"),
    [
        ("-0.01", "100", "99", True),
        ("0", "100", "99", False),  # profit_rate 가 있으면 그것만 본다
        ("1.5", "100", "99", False),
        (None, "100", "99", True),  # 수익률 없으면 가격
        (None, "100", "100", False),
        (None, "100", None, False),  # 둘 다 없으면 손실 아님
    ],
)
def test_r1_is_loss(rate, entry, exit_, loss):
    price = None if exit_ is None else D(exit_)
    e = _exit(1, rate, entry_price=D(entry), exit_price=price)
    assert e.is_loss is loss


# R1 — 냉각 판정 표


def test_r1_loss_13_days_ago_blocks_with_one_day_left():
    a = _assess([_exit(13)])
    assert (a.blocked, a.losses, a.days_left) == (True, 1, 1)
    assert a.last_loss_at == NOW - timedelta(days=13)


def test_r1_loss_15_days_ago_passes():
    a = _assess([_exit(15)])
    assert (a.blocked, a.losses, a.days_left, a.last_loss_at) == (False, 0, None, None)


def test_r1_exactly_cooldown_is_inside():
    assert _assess([_exit(14)]).blocked is True
    assert _assess([_exit(14 + 1 / 86400)]).blocked is False


def test_r1_profit_exit_passes():
    assert _assess([_exit(2, "4.2")]).blocked is False


def test_r1_max_losses_two():
    assert _assess([_exit(3)], max_losses=2).blocked is False
    two = _assess([_exit(3), _exit(10)], max_losses=2)
    assert (two.blocked, two.losses) == (True, 2)
    assert two.last_loss_at == NOW - timedelta(days=3)  # 가장 최근 손실


def test_r1_days_left_rounds_up():
    # 마지막 손실 3일 6시간 전, 14일 냉각 → 10일 18시간 남음 → 11일
    a = _assess([_exit(3.25)])
    assert a.days_left == 11


def test_r1_no_exits():
    a = _assess([])
    assert (a.blocked, a.losses) == (False, 0)


# R2 — 사유 문자열


def test_r2_reason():
    a = _assess([_exit(3.25, exit_at=datetime(2026, 11, 26, 8, 36))])
    assert reentry_reason(a) == "RECENT_LOSS_EXIT(1회, 마지막 2026-11-26, 11일 남음)"


def test_modes_and_labels():
    assert [m.value for m in ReentryMode] == ["off", "shadow", "live"]
    assert EXIT_LABELS["stop"] == "손절가 도달"
    assert EXIT_LABELS["trail"] == "트레일링 스톱"


# 기준값 (Design §3.2)


def test_params_defaults_and_range():
    p = JudgementParams()
    assert (p.reentry_cooldown_days, p.reentry_max_losses) == (14, 1)
    got = JudgementParams.from_dict(
        {"reentry_cooldown_days": 30, "reentry_max_losses": 2}
    )
    assert (got.reentry_cooldown_days, got.reentry_max_losses) == (30, 2)
    for bad in (
        {"reentry_cooldown_days": 0},
        {"reentry_cooldown_days": 91},
        {"reentry_max_losses": 0},
        {"reentry_max_losses": 6},
    ):
        with pytest.raises(ValueError):
            JudgementParams.from_dict(bad)


def test_r2_reason_uses_the_kst_date():
    """Analysis G-1 — 2026-11-26 16:00 UTC = 11-27 01:00 KST."""
    a = _assess([_exit(2, exit_at=datetime(2026, 11, 26, 16, 0))])
    assert "마지막 2026-11-27" in reentry_reason(a)
