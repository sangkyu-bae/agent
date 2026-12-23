"""서버 가격 후보 — 확정 일봉의 고점·저점에서 저항·지지 후보를 뽑는다.

Design Ref: ma-missing-price-levels §3.1·§3.2 — 입력이 같으면 결과가 같은 순수 함수.
고점은 앞 3봉 이상·뒤 3봉 초과(저점은 반대). 가까운 순, 1% 안은 하나로, 방향별 3개.
판단이 고른 값은 덮어쓰지 않는다(Plan FR-10). 판정 기준은 상수다(FR-04).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

PIVOT_SPAN = 3
"""양쪽 비교 봉 수."""
MERGE_PCT = Decimal("1")
"""이 비율(%) 안에 붙은 후보는 하나로 본다."""
MAX_PER_SIDE = 3
MIN_BARS = PIVOT_SPAN + 2

NO_RESISTANCE = "NO_RESISTANCE_ABOVE"
NO_SUPPORT = "NO_SUPPORT_BELOW"

_HUNDRED = Decimal("100")


class LevelCandidatesMode(StrEnum):
    """ma_setting.level_candidates_mode — off 안 함 · shadow 기록만 · live 채움."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class LevelBar:
    """확정 일봉 한 개 (장중 미확정 봉은 넣지 않는다 — FR-03)."""

    day: str
    high: Decimal
    low: Decimal


@dataclass(frozen=True)
class Candidate:
    price: Decimal
    day: str
    """근거 봉 날짜."""


@dataclass(frozen=True)
class LevelCandidates:
    resistances: tuple[Candidate, ...]
    supports: tuple[Candidate, ...]


@dataclass(frozen=True)
class Filled:
    """서버가 채운 쪽만 값이 있다."""

    target: Decimal | None
    stop: Decimal | None

    @property
    def any(self) -> bool:
        return self.target is not None or self.stop is not None


def find_candidates(bars: Sequence[LevelBar], price: Decimal | None) -> LevelCandidates:
    """bars 는 오래된 순 확정 봉. 현재가 위 고점·아래 저점을 가까운 순으로."""
    if price is None or len(bars) < MIN_BARS:
        return LevelCandidates((), ())
    highs = _pivots(bars, lambda b: b.high, lambda a, b: a > b)
    lows = _pivots(bars, lambda b: b.low, lambda a, b: a < b)
    return LevelCandidates(
        resistances=_nearest([c for c in highs if c.price > price], price),
        supports=_nearest([c for c in lows if c.price < price], price),
    )


def fill_levels(
    target: Decimal | None, stop: Decimal | None, found: LevelCandidates
) -> Filled:
    """비어 있는 쪽만 가장 가까운 후보로. 지지 가격은 그대로 쓴다(호가 계산 없음)."""
    return Filled(
        target=found.resistances[0].price
        if target is None and found.resistances
        else None,
        stop=found.supports[0].price if stop is None and found.supports else None,
    )


def no_candidate_reasons(
    target: Decimal | None, stop: Decimal | None, found: LevelCandidates
) -> tuple[str, ...]:
    """비었는데 후보도 없는 쪽의 코드 (FR-09)."""
    out: list[str] = []
    if target is None and not found.resistances:
        out.append(NO_RESISTANCE)
    if stop is None and not found.supports:
        out.append(NO_SUPPORT)
    return tuple(out)


def _pivots(
    bars: Sequence[LevelBar],
    value: Callable[[LevelBar], Decimal],
    beats: Callable[[Decimal, Decimal], bool],
) -> list[Candidate]:
    """앞 봉에는 지지 않고(같아도 됨) 뒤 3봉은 모두 이기는 봉."""
    out: list[Candidate] = []
    for i in range(1, len(bars) - PIVOT_SPAN):
        v = value(bars[i])
        left = bars[max(0, i - PIVOT_SPAN) : i]
        right = bars[i + 1 : i + 1 + PIVOT_SPAN]
        if any(beats(value(b), v) for b in left):
            continue
        if all(beats(v, value(b)) for b in right):
            out.append(Candidate(v, bars[i].day))
    return out


def _nearest(cands: list[Candidate], price: Decimal) -> tuple[Candidate, ...]:
    kept: list[Candidate] = []
    for c in sorted(cands, key=lambda c: (abs(c.price - price), c.day)):
        if all(_apart(c.price, k.price) for k in kept):
            kept.append(c)
        if len(kept) == MAX_PER_SIDE:
            break
    return tuple(kept)


def _apart(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) / b * _HUNDRED > MERGE_PCT
