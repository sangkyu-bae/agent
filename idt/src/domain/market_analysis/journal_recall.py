"""비슷한 과거 거래 고르기 — 청산 저널을 판단 시점에 다시 꺼낸다.

Design Ref: ma-journal-recall §3.1 — 같은 종목 3 · 같은 섹터 2 · 같은 진입 체제 1점.
0점은 빼고 점수 → 최근 청산 → 저널 id 순으로 최대 limit 건. 사례는 사실로만 쓰고,
행동 규칙은 활성 원칙이 맡는다. 모드(off/shadow/on)는 판단 시점에 적용한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

RECALL_LIMIT = 3
_WEIGHTS = (("same_symbol", 3), ("same_sector", 2), ("same_regime", 1))


class RecallMode(StrEnum):
    """ma_setting.journal_recall_mode — off 안 함 · shadow 기록만 · on 넣음."""

    OFF = "off"
    SHADOW = "shadow"
    ON = "on"


@dataclass(frozen=True)
class JournalCase:
    journal_id: int
    symbol: str
    name: str | None
    sector: str | None
    entry_regime: str | None
    exit_at: datetime
    exit_reason: str | None
    profit_rate: Decimal | None
    holding_days: int | None
    one_line: str | None
    lessons: tuple[str, ...]


@dataclass(frozen=True)
class PickedCase:
    case: JournalCase
    score: int
    match: tuple[str, ...]


def pick_cases(
    cases: Sequence[JournalCase],
    *,
    symbol: str,
    sector: str | None,
    regime: str | None,
    limit: int = RECALL_LIMIT,
) -> list[PickedCase]:
    scored = [_score(c, symbol, sector, regime) for c in cases]
    picked = [p for p in scored if p.score > 0]
    picked.sort(
        key=lambda p: (p.score, p.case.exit_at, p.case.journal_id), reverse=True
    )
    return picked[:limit]


def _score(
    case: JournalCase, symbol: str, sector: str | None, regime: str | None
) -> PickedCase:
    hits = {
        "same_symbol": case.symbol == symbol,
        "same_sector": bool(sector and case.sector and case.sector == sector),
        "same_regime": bool(regime and case.entry_regime == regime),
    }
    match = tuple(name for name, _ in _WEIGHTS if hits[name])
    score = sum(weight for name, weight in _WEIGHTS if hits[name])
    return PickedCase(case, score, match)
