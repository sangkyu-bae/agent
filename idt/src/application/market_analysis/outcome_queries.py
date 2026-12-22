"""매수 판단 사후 성과 집계 조회 (view 권한).

Design Ref: ma-outcome-tracking §4.2
- 계산은 domain/outcome_stats 가 한다. 여기서는 기간·필터와 실행 기록만 붙인다.
- 카드는 관심종목 탭의 기간과 별개로 자기 기간을 가진다 (5거래일 결과는 7일 안에
  거의 없다).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from src.application.market_analysis.outcome_scheduler import STALE_SLACK_S
from src.application.market_analysis.ports import OutcomeReader, SettingReader
from src.domain.market_analysis.outcome import HORIZONS
from src.domain.market_analysis.outcome_stats import summarize_outcomes
from src.domain.market_analysis.shadow_review import SAMPLE_MIN

PERIOD_DAYS: dict[str, int | None] = {"30d": 30, "90d": 90, "all": None}
DEFAULT_PERIOD = "90d"
DEFAULT_HORIZON = HORIZONS[0]


class OutcomeQueries:
    def __init__(
        self,
        *,
        store: OutcomeReader,
        settings: SettingReader,
        now_utc: Callable[[], datetime],
        max_s: float,
    ) -> None:
        self._store = store
        self._settings = settings
        self._now_utc = now_utc
        self._stale_after = timedelta(seconds=max_s + STALE_SLACK_S)

    async def stats(
        self,
        *,
        period: str = DEFAULT_PERIOD,
        horizon: int = DEFAULT_HORIZON,
        regime: str | None = None,
        include_provisional: bool = True,
        request_id: str,
    ) -> dict[str, Any]:
        now = self._now_utc()
        days = PERIOD_DAYS[period]
        since = None if days is None else now - timedelta(days=days)
        setting = await self._settings.get(request_id)
        rows = await self._store.outcome_rows(
            since=since, include_provisional=include_provisional, request_id=request_id
        )
        return {
            "period": period,
            "since": None if since is None else since.replace(tzinfo=UTC).isoformat(),
            "horizon": horizon,
            "filters": {"regime": regime, "include_provisional": include_provisional},
            "sample_min": SAMPLE_MIN,
            **summarize_outcomes(rows, horizon=horizon, setting=setting, regime=regime),
            "run": await self._store.run_state(now - self._stale_after, request_id),
        }
