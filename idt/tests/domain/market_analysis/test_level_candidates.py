"""ma-missing-price-levels §8.2 — 저항·지지 후보 계산 (D1~D11)."""

from decimal import Decimal

from src.domain.market_analysis.level_candidates import (
    NO_RESISTANCE,
    NO_SUPPORT,
    Candidate,
    LevelBar,
    LevelCandidates,
    fill_levels,
    find_candidates,
    no_candidate_reasons,
)


def _bars(highs: list[int], lows: list[int] | None = None) -> list[LevelBar]:
    lows = lows or [h - 50 for h in highs]
    return [
        LevelBar(f"2026-01-{i + 1:02d}", Decimal(h), Decimal(lo))
        for i, (h, lo) in enumerate(zip(highs, lows, strict=True))
    ]


def _prices(cands: tuple[Candidate, ...]) -> list[int]:
    return [int(c.price) for c in cands]


class TestResistance:
    def test_d1_pivot_high_above_price(self) -> None:
        bars = _bars([100, 110, 120, 200, 130, 120, 110])
        found = find_candidates(bars, Decimal(150))
        assert _prices(found.resistances) == [200]
        assert found.resistances[0].day == "2026-01-04"

    def test_d2_last_three_bars_are_not_pivots(self) -> None:
        bars = _bars([100, 110, 120, 130, 140, 300, 150])
        assert find_candidates(bars, Decimal(120)).resistances == ()

    def test_d3_equal_high_on_the_right_is_not_a_pivot(self) -> None:
        bars = _bars([100, 110, 200, 150, 200, 120, 110, 100, 90])
        # 01-03 은 뒤에 같은 고가가 있어 탈락, 01-05 는 앞에 같은 고가가 있어도 된다
        found = find_candidates(bars, Decimal(150))
        assert [c.day for c in found.resistances] == ["2026-01-05"]

    def test_d4_merges_candidates_within_one_percent(self) -> None:
        bars = _bars([100, 200, 150, 140, 130, 201, 150, 140, 130])
        found = find_candidates(bars, Decimal(160))
        assert _prices(found.resistances) == [200]

    def test_d5_keeps_nearest_three(self) -> None:
        highs: list[int] = []
        for peak in (500, 400, 300, 250, 220):
            highs += [peak, 100, 100, 100]
        found = find_candidates(_bars(highs), Decimal(200))
        assert _prices(found.resistances) == [220, 250, 300]

    def test_d6_price_above_every_high(self) -> None:
        bars = _bars([100, 110, 120, 200, 130, 120, 110])
        assert find_candidates(bars, Decimal(250)).resistances == ()


class TestSupportAndEdges:
    def test_d11_pivot_low_below_price(self) -> None:
        highs = [300] * 7
        lows = [200, 190, 180, 100, 170, 180, 190]
        found = find_candidates(_bars(highs, lows), Decimal(150))
        assert _prices(found.supports) == [100]
        assert found.supports[0].day == "2026-01-04"

    def test_d7_too_few_bars(self) -> None:
        found = find_candidates(_bars([100, 200, 100, 90]), Decimal(150))
        assert found == LevelCandidates((), ())

    def test_five_bars_is_the_minimum(self) -> None:
        found = find_candidates(_bars([100, 200, 100, 90, 80]), Decimal(150))
        assert _prices(found.resistances) == [200]

    def test_first_bar_is_never_a_pivot(self) -> None:
        found = find_candidates(_bars([200, 100, 100, 100, 100]), Decimal(150))
        assert found.resistances == ()

    def test_no_price(self) -> None:
        bars = _bars([100, 110, 120, 200, 130, 120, 110])
        assert find_candidates(bars, None) == LevelCandidates((), ())


_FOUND = LevelCandidates(
    resistances=(Candidate(Decimal(200), "2026-01-04"),),
    supports=(Candidate(Decimal(100), "2026-01-02"),),
)
_EMPTY = LevelCandidates((), ())


class TestFill:
    def test_d8_fills_only_the_missing_target(self) -> None:
        filled = fill_levels(None, Decimal(120), _FOUND)
        assert (filled.target, filled.stop) == (Decimal(200), None)
        assert filled.any

    def test_fills_only_the_missing_stop(self) -> None:
        filled = fill_levels(Decimal(180), None, _FOUND)
        assert (filled.target, filled.stop) == (None, Decimal(100))

    def test_d9_never_overwrites(self) -> None:
        filled = fill_levels(Decimal(180), Decimal(120), _FOUND)
        assert (filled.target, filled.stop) == (None, None)
        assert not filled.any

    def test_d10_no_candidate_reasons(self) -> None:
        assert no_candidate_reasons(None, Decimal(120), _EMPTY) == (NO_RESISTANCE,)
        assert no_candidate_reasons(None, None, _EMPTY) == (NO_RESISTANCE, NO_SUPPORT)
        assert no_candidate_reasons(None, None, _FOUND) == ()
        assert no_candidate_reasons(Decimal(180), Decimal(120), _EMPTY) == ()
