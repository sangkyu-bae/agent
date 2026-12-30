"""ma-candidate-selection module-3 — 재표집과 판정 (Design §3.7, U10·U11)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from src.domain.market_analysis.selection_rules import CANDIDATES, SelectionRule
from src.domain.market_analysis.selection_verdict import (
    CONFIRM_FROM,
    Verdict,
    blockers,
    bootstrap,
    compare,
    judge,
)

A, B, C = CANDIDATES
D0 = date(2026, 12, 30)


def _days(values):
    return {D0 + timedelta(days=i): float(v) for i, v in enumerate(values)}


def _cmp(five, ten=None, regimes=None, rule=A):
    ten = five if ten is None else ten
    zero = lambda v: _days([0] * len(v))  # noqa: E731
    return compare(
        rule,
        {5: _days(five), 10: _days(ten)},
        {5: zero(five), 10: zero(ten)},
        regimes or {},
    )


# ── U10 ──────────────────────────────────────────────────────────────────────


def test_bootstrap_of_equal_values_is_that_value():
    b = bootstrap([1.5] * 12)
    assert b.ci95 == b.ci983 == b.block95 == pytest.approx((1.5, 1.5))


def test_bootstrap_is_seeded_and_wider_for_higher_level():
    values = [(-1) ** i * i for i in range(30)]
    a, b = bootstrap(values), bootstrap(values)
    assert a == b
    assert a.block983[0] < a.block95[0] < a.block95[1] < a.block983[1]
    assert a.ci983[0] < a.ci95[0] < sum(values) / 30 < a.ci95[1] < a.ci983[1]


def test_block_interval_is_wider_for_correlated_days():
    b = bootstrap([1.0] * 10 + [-1.0] * 10 + [1.0] * 10 + [-1.0] * 10)
    assert b.block95[1] - b.block95[0] > (b.ci95[1] - b.ci95[0]) * 1.3


def test_bootstrap_without_days_is_none():
    assert bootstrap([]) is None


def test_compare_uses_only_shared_days():
    rule = {5: {D0: 3.0, D0 + timedelta(days=1): 1.0}, 10: {}}
    base = {5: {D0: 1.0, D0 + timedelta(days=9): 7.0}, 10: {}}
    c = compare(A, rule, base, {D0: "bear"})
    assert (c.by_horizon[5].n, c.by_horizon[5].mean, c.by_horizon[5].wins) == (1, 2, 1)
    assert c.by_horizon[5].by_regime == {"bear": (1, 2.0)}
    assert c.by_horizon[10].n == 0 and c.by_horizon[10].mean is None


# ── U11 ──────────────────────────────────────────────────────────────────────

GOOD = [2, 1] * 20


def _judge(first, reasons=()):
    others = [_cmp([1] * 40, rule=r) for r in (B, C)]
    return judge([first, *others], blockers=reasons)[A]


def test_pass_needs_every_condition():
    assert _judge(_cmp(GOOD)).verdict is Verdict.PASS
    assert _judge(_cmp(GOOD)).reasons == ()


@pytest.mark.parametrize(
    ("comparison", "count"),
    [
        (_cmp([5, -4.8] * 20), 2),  # 평균은 양수지만 두 구간이 모두 0 을 포함
        (_cmp(GOOD, [-1] * 40), 1),
        (
            _cmp(
                [-0.1] * 10 + [2] * 30,
                regimes={D0 + timedelta(days=i): "bear" for i in range(10)},
            ),
            1,
        ),
        (_cmp([-1] * 40), 4),  # 체제를 모르는 날도 한 묶음으로 본다
    ],
)
def test_fail_lists_unmet_conditions(comparison, count):
    j = _judge(comparison)
    assert j.verdict is Verdict.FAIL and len(j.reasons) == count


def test_neighbouring_days_that_move_together_do_not_pass():
    """날짜가 독립이라고 보면 합격이지만 5일 묶음으로 보면 아니다."""
    c = _cmp(([3.4] * 5 + [-1.2] * 5) * 4)
    assert c.final[5].interval.ci983[0] > 0
    j = _judge(c)
    assert j.verdict is Verdict.FAIL
    assert len(j.reasons) == 1 and "5일 묶음" in j.reasons[0]


def test_only_the_first_forty_days_are_judged():
    """불합격 뒤 합격이 나올 때까지 다시 실행할 수 없다."""
    assert _judge(_cmp(GOOD + [-9] * 40)).verdict is Verdict.PASS
    late = _cmp([-1] * 40 + [9] * 200)
    assert late.by_horizon[5].mean > 0
    assert _judge(late).verdict is Verdict.FAIL
    assert (late.by_horizon[5].n, late.final[5].n, late.interim[5].n) == (240, 40, 20)


def test_small_regime_is_not_judged():
    regimes = {D0 + timedelta(days=i): "bear" for i in range(9)}
    j = _judge(_cmp([-0.1] * 9 + [2] * 31, regimes=regimes))
    assert j.verdict is Verdict.PASS


def test_wait_until_forty_days_on_both_horizons():
    assert _judge(_cmp([1] * 39)).verdict is Verdict.WAIT
    j = _judge(_cmp([1] * 45, [1] * 39))
    assert j.verdict is Verdict.WAIT and "39일" in j.reasons[0]


def _run(*series):
    compared = [_cmp(v, rule=r) for r, v in zip(CANDIDATES, series, strict=True)]
    out = judge(compared, blockers=())
    assert len({j.verdict for j in out.values()}) == 1
    return out[A]


def test_stop_when_all_three_are_not_better_in_the_first_twenty_days():
    stopped = _run([0] * 20, [-1] * 20, [-2] * 20)
    assert stopped.verdict is Verdict.STOP and "20일" in stopped.reasons[0]
    assert _run([0.1] * 20, [-1] * 20, [-2] * 20).verdict is Verdict.WAIT
    assert _run([0] * 19, [-1] * 19, [-2] * 19).verdict is Verdict.WAIT


def test_interim_check_happens_once():
    # 20일째에 통과했으면 그 뒤에 나빠져도 중단하지 않는다
    later_bad = [1] * 20 + [-9] * 13
    assert _run(later_bad, later_bad, later_bad).verdict is Verdict.WAIT
    # 20일째에 중단했으면 그 뒤에 좋아져도 중단이다
    later_good = [-1] * 20 + [9] * 40
    assert _run(later_good, later_good, later_good).verdict is Verdict.STOP


def test_blocked_judgement_says_why():
    j = _judge(_cmp(GOOD), reasons=("이유",))
    assert (j.verdict, j.reasons) == (Verdict.EXPLORE, ("이유",))


def test_judge_ignores_controls():
    out = judge([_cmp(GOOD, rule=r) for r in SelectionRule], blockers=())
    assert set(out) == set(CANDIDATES)


def test_blockers():
    base = {"since": CONFIRM_FROM, "scan_price": True, "failed_ratio": 0.05}
    assert blockers(**base) == ()
    # 앞부분을 빼고 판정할 수 없다. 탐색 기간을 섞어도 안 된다
    for days in (-1, 1, 21):
        got = blockers(**{**base, "since": CONFIRM_FROM + timedelta(days=days)})
        assert len(got) == 1 and "--since" in got[0]
    assert "종가" in blockers(**{**base, "scan_price": False})[0]
    assert "일봉" in blockers(**{**base, "failed_ratio": 0.051})[0]
