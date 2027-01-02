"""과거 매수 판단의 서버 채움 값 소급 — 판단 당시 저장된 일봉으로 다시 계산한다.

Design Ref: ma-level-fill-outcome §2.3·§3.7
- 후보 계산은 판단 때 쓰는 `check_level_candidates` 를 그대로 부른다 (규칙은 한 벌).
- 값을 넣기만 한다. 도달 측정은 다음 사후 추적 갱신이 한다.
- 가격 조건 통과 여부는 소급 시점의 설정으로 계산한 값이다 (Plan FR-09).
- KIS 를 호출하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from src.application.market_analysis.level_candidates_check import (
    check_level_candidates,
    level_bars_from_payload,
)
from src.application.market_analysis.ports import FillBackfillStore, SettingReader
from src.domain.market_analysis.account import (
    BuyVerdict,
    EntryGatePolicy,
    GateResult,
    Regime,
)
from src.domain.market_analysis.level_candidates import LevelCandidatesMode
from src.domain.market_analysis.level_fill import (
    BackfillCandidate,
    FillLevels,
    FillSource,
    fill_from_record,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

NO_OUTCOME_ROW = "NO_OUTCOME_ROW"
NO_BARS = "NO_BARS"
NO_FILL = "NO_FILL"
ALREADY_FILLED = "ALREADY_FILLED"


@dataclass(frozen=True)
class BackfillItem:
    """판단 하나의 소급 결과. skipped 가 있으면 저장하지 않는다."""

    decision_id: int
    symbol: str
    fill: FillLevels | None = None
    skipped: str | None = None


class LevelFillBackfill:
    def __init__(
        self,
        *,
        store: FillBackfillStore,
        settings: SettingReader,
        now_utc: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._settings = settings
        self._now_utc = now_utc

    async def plan(self, since: datetime, request_id: str) -> list[BackfillItem]:
        """since(UTC) 이후 판단의 소급 계획 — 아무것도 쓰지 않는다."""
        current = await self._settings.get(request_id)
        setting = replace(
            current, level_candidates_mode=LevelCandidatesMode.SHADOW.value
        )
        candidates = await self._store.candidates(since, request_id)
        return [_item(c, setting) for c in candidates]

    async def apply(self, items: list[BackfillItem], request_id: str) -> int:
        fills = {
            i.decision_id: i.fill
            for i in items
            if i.skipped is None and i.fill is not None
        }
        if not fills:
            return 0
        return await self._store.save_fills(fills, self._now_utc(), request_id)


def _item(c: BackfillCandidate, setting: MarketAnalysisSetting) -> BackfillItem:
    def skip(code: str) -> BackfillItem:
        return BackfillItem(c.decision_id, c.symbol, skipped=code)

    if c.already_filled:
        return skip(ALREADY_FILLED)
    if not c.has_outcome:
        return skip(NO_OUTCOME_ROW)
    try:
        fill = _compute(c, setting)
    except Exception:  # noqa: BLE001 — 한 건의 이상한 일봉으로 전체를 멈추지 않는다
        return skip(NO_BARS)
    if fill is None:
        return skip(NO_FILL)
    return BackfillItem(c.decision_id, c.symbol, fill)


def _compute(c: BackfillCandidate, setting: MarketAnalysisSetting) -> FillLevels | None:
    bars = level_bars_from_payload(c.bars_payload)
    if not bars:
        raise ValueError(NO_BARS)
    regime = _regime(c.regime)
    verdict = BuyVerdict(c.score or 0, "enter", c.target, c.stop, None, "", None)

    def gate(v: BuyVerdict) -> GateResult:
        return EntryGatePolicy.check(
            v,
            price=c.price,
            regime=regime or Regime.NEUTRAL,
            setting=setting,
            open_positions=0,
            already_held=False,
            provisional=False,
        )

    record = check_level_candidates(verdict, c.price, bars, setting, gate).record
    fill = fill_from_record(record)
    if fill is None:
        return None
    # 체제를 모르면 가격 기준을 정할 수 없다 — 통과 여부를 비운다
    return replace(
        fill,
        price_ok=None if regime is None else fill.price_ok,
        source=FillSource.BACKFILL,
    )


def _regime(value: str | None) -> Regime | None:
    try:
        return Regime(value) if value else None
    except ValueError:
        return None
