"""조회 — 대시보드 · 인사이트 계산과 목록·상세 위임 (module-8, view 권한).

Design Ref: stock-analysis-agents §5.1 · §5.2 GET /dashboard, §6 PerformancePolicy.
- KPI 는 청산 건으로만 계산한다(실현 수익). 보유 목록만 현재가·평가 수익률을 붙인다
- 신호 규칙별 성과 = 청산 건의 진입 근거
리포트에 있던 규칙마다 거래 수·승률·평균 수익률.
  한 거래에 규칙이 여럿이면 규칙마다 센다
- 다음 회차 = 설정 시각 중 다음 평일 시각(휴장일은 모른다)
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from src.application.market_analysis.macro_brief import brief_view
from src.application.market_analysis.ports import (
    BriefStore,
    MarketTools,
    OutcomeReader,
    QueryStore,
    SettingReader,
)
from src.application.market_analysis.quotes import fetch_quotes
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.account import PerformancePolicy
from src.domain.market_analysis.entry_diagnostics import GateRow, summarize_gates
from src.domain.market_analysis.macro_brief import MarketBrief
from src.domain.market_analysis.round import RoundSchedulePolicy
from src.domain.market_analysis.sector import sector_distribution
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.shadow_review import summarize_devices

PAGE_MAX = 100
EQUITY_POINTS = 250
RECENT_JOURNALS = 10


def _f(value: Decimal) -> float:
    return float(value)


def clamp_page(page: int, size: int) -> tuple[int, int]:
    return max(1, page), min(max(1, size), PAGE_MAX)


def _iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.replace(tzinfo=UTC).isoformat()


class MarketAnalysisQueries:
    def __init__(
        self,
        *,
        store: QueryStore,
        settings: SettingReader,
        now_utc: Callable[[], datetime],
        tools: MarketTools | None = None,
        logger: LoggerInterface | None = None,
        briefs: BriefStore | None = None,
        outcomes: OutcomeReader | None = None,
    ) -> None:
        self._store = store
        self._briefs = briefs
        self._outcomes = outcomes
        self._settings = settings
        self._now_utc = now_utc
        self._tools = tools
        self._logger = logger

    async def dashboard(self, request_id: str) -> dict[str, Any]:
        setting = await self._settings.get(request_id)
        trades = await self._store.closed_trades(request_id)
        summary = PerformancePolicy.summary(
            [
                (Decimal(str(t["profit_rate"])), Decimal(str(t["slot_weight"])))
                for t in trades
            ],
            slot_count=setting.slot_count,
            holding_days=[int(t["holding_days"]) for t in trades],
        )
        held = await self._store.open_summary(request_id)
        sectors = await self._store.open_sectors(request_id)
        now = self._now_utc()
        return {
            "as_of": RoundSchedulePolicy.to_kst(now).date().isoformat(),
            "switch": {
                "enabled": setting.enabled,
                "next_round": _iso(
                    RoundSchedulePolicy.next_slot(now, setting.round_times)
                )
                if setting.enabled
                else None,
            },
            # ma-judgement-criteria §4.2 — 보유 포지션 섹터 분포 (미확인 묶음 포함)
            "sector_distribution": sector_distribution(sectors),
            "kpi": {
                "open_positions": held["open_positions"],
                "used_slots": held["used_slots"],
                "slot_count": setting.slot_count,
                "closed_trades": summary.closed,
                "win_rate": _f(summary.win_rate),
                "avg_profit_rate": _f(summary.avg_profit_rate),
                "avg_holding_days": _f(summary.avg_holding_days),
                "realized_cum_rate": _f(summary.realized_cum_rate),
            },
            "equity": await self._store.equity_series(EQUITY_POINTS, request_id),
            "regime": await self._store.latest_regime(request_id),
            "last_round": await self._store.last_round(request_id),
            # macro-sector-brief §4.2 — 최신 시장 브리프 (강도표 전체는 회차 상세에)
            "brief": brief_view(
                await self._brief(None, request_id), setting, compact=True
            ),
        }

    async def insights(self, request_id: str) -> dict[str, Any]:
        trades = await self._store.closed_trades(request_id)
        by_rule: dict[str, list[Decimal]] = {}
        for t in trades:
            for rule in sorted(set(t.get("rules") or [])):
                by_rule.setdefault(rule, []).append(Decimal(str(t["profit_rate"])))
        rules = [
            {
                "rule": rule,
                "trades": len(rates),
                "win_rate": _f(
                    (
                        Decimal(sum(1 for r in rates if r > 0)) / len(rates) * 100
                    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                ),
                "avg_profit_rate": _f(
                    (sum(rates, Decimal("0")) / len(rates)).quantize(
                        Decimal("0.0001"), rounding=ROUND_HALF_UP
                    )
                ),
            }
            for rule, rates in sorted(
                by_rule.items(), key=lambda kv: (-len(kv[1]), kv[0])
            )
        ]
        return {
            "principles": await self._store.principles(request_id),
            "journals": await self._store.recent_journals(RECENT_JOURNALS, request_id),
            "rule_performance": rules,
        }

    # ── 목록·상세 — 저장소에 그대로 위임 (페이지 크기만 자른다) ──────────────

    async def positions(
        self, *, status: str, page: int, size: int, request_id: str
    ) -> dict[str, Any]:
        page, size = clamp_page(page, size)
        items, total = await self._store.list_positions(
            status=status, page=page, size=size, request_id=request_id
        )
        if status == "open" and items:
            items = await self._with_quotes(items, request_id)
        return {"items": items, "total": total, "page": page, "size": size}

    async def _with_quotes(
        self, items: list[dict[str, Any]], request_id: str
    ) -> list[dict[str, Any]]:
        """보유 표 현재가·평가 수익률 (module-9 결정).
        시세가 없으면 null — 0 이 아니다."""
        prices: dict[str, Decimal] = {}
        if self._tools is not None and self._logger is not None:
            setting = await self._settings.get(request_id)
            prices = await fetch_quotes(
                self._tools,
                setting,
                [str(i["symbol"]) for i in items],
                logger=self._logger,
                request_id=request_id,
            )
        out = []
        for item in items:
            price = prices.get(str(item["symbol"]))
            entry = item.get("entry_price")
            rate = (
                _f(PerformancePolicy.profit_rate(Decimal(str(entry)), price))
                if price is not None and entry
                else None
            )
            out.append(
                {
                    **item,
                    "current_price": None if price is None else _f(price),
                    "unrealized_rate": rate,
                }
            )
        return out

    async def position(
        self, position_id: int, request_id: str
    ) -> dict[str, Any] | None:
        return await self._store.position_detail(position_id, request_id)

    async def decisions(
        self, *, kind: str, decision: str | None, page: int, size: int, request_id: str
    ) -> dict[str, Any]:
        page, size = clamp_page(page, size)
        items, total = await self._store.list_decisions(
            kind=kind, decision=decision, page=page, size=size, request_id=request_id
        )
        items = await self._with_outcomes(items, kind, request_id)
        return {"items": items, "total": total, "page": page, "size": size}

    async def _with_outcomes(
        self, items: list[dict[str, Any]], kind: str, request_id: str
    ) -> list[dict[str, Any]]:
        """ma-outcome-tracking §4.4 — 매수 판단에 사후 결과를 붙인다.

        조회가 실패해도 목록은 그대로 낸다(outcome 만 null).
        """
        views: dict[int, dict[str, Any]] = {}
        if kind == "buy" and items and self._outcomes is not None:
            try:
                views = await self._outcomes.outcome_views(
                    [int(i["id"]) for i in items], request_id
                )
            except Exception as e:  # noqa: BLE001 — 결과 칸만 비운다
                self._warn_outcomes(e, request_id)
        return [{**i, "outcome": views.get(int(i["id"]))} for i in items]

    def _warn_outcomes(self, error: Exception, request_id: str) -> None:
        if self._logger is not None:
            self._logger.warning(
                "market_analysis outcome lookup failed",
                exception=error,
                request_id=request_id,
            )

    async def entry_gate_stats(
        self,
        *,
        period: str = "7d",
        regime: str | None = None,
        include_provisional: bool = True,
        min_rr: Decimal | None = None,
        max_stop_pct: Decimal | None = None,
        request_id: str,
    ) -> dict[str, Any]:
        """ma-entry-gate-diagnostics §4 — 미진입 사유 집계·what-if (진입 판정 불변)."""
        setting = await self._settings.get(request_id)
        since = self._period_since(period)
        rows = await self._store.buy_gate_rows(since=since, request_id=request_id)
        if not include_provisional:
            rows = [r for r in rows if not r.provisional]
        by_regime = Counter(r.regime or "unknown" for r in rows)
        # analysis M-2 — 체제 없는 행은 by_regime 과 같이 "unknown" 으로 맞춘다
        picked = _by_regime(rows, regime)
        summary = summarize_gates(
            picked,
            limits=setting.price_limits,
            overrides=_price_overrides(setting),
            whatif_min_rr=min_rr,
            whatif_max_stop_pct=max_stop_pct,
        )
        return {
            "period": period,
            "since": since.replace(tzinfo=UTC).isoformat(),
            "filters": {"regime": regime, "include_provisional": include_provisional},
            **summary,
            # 체제 선택지 — 체제 필터 전 기간 전체 기준 (미확정 제외는 반영)
            "by_regime": dict(sorted(by_regime.items())),
            # ma-shadow-review §3.3 — shadow 판단 장치 표 (매도 기록도 같은 필터)
            "devices": summarize_devices(
                picked,
                await self._sell_rows(since, regime, include_provisional, request_id),
                setting,
            ),
        }

    async def _sell_rows(
        self,
        since: datetime,
        regime: str | None,
        include_provisional: bool,
        request_id: str,
    ) -> list[GateRow]:
        """ma-shadow-review §2.1 — 매도 기록에 매수와 같은 미확정·체제 필터."""
        rows = await self._store.gate_rows(
            kind="sell", since=since, request_id=request_id
        )
        if not include_provisional:
            rows = [r for r in rows if not r.provisional]
        return _by_regime(rows, regime)

    def _period_since(self, period: str) -> datetime:
        """관심종목 탭과 같은 기준 — today 는 서울 오늘 00:00, 7d·30d 는 지금부터."""
        now = self._now_utc()
        if period == "today":
            kst = RoundSchedulePolicy.to_kst(now)
            midnight = kst.replace(hour=0, minute=0, second=0, microsecond=0)
            return now - (kst - midnight)
        return now - timedelta(days=30 if period == "30d" else 7)

    async def reports(
        self,
        *,
        symbol: str | None,
        trade_date: Any,
        page: int,
        size: int,
        request_id: str,
    ) -> dict[str, Any]:
        page, size = clamp_page(page, size)
        items, total = await self._store.list_reports(
            symbol=symbol,
            trade_date=trade_date,
            page=page,
            size=size,
            request_id=request_id,
        )
        return {"items": items, "total": total, "page": page, "size": size}

    async def report(self, report_id: int, request_id: str) -> dict[str, Any] | None:
        return await self._store.report_detail(report_id, request_id)

    async def rounds(self, *, page: int, size: int, request_id: str) -> dict[str, Any]:
        page, size = clamp_page(page, size)
        items, total = await self._store.list_rounds(
            page=page, size=size, request_id=request_id
        )
        return {"items": items, "total": total, "page": page, "size": size}

    async def _brief(self, round_id: int | None, request_id: str) -> MarketBrief | None:
        """회차(round_id) 또는 최신 브리프.

        Check M-3: 조회 실패는 화면 전체를 막지 않는다(브리프 칸만 비운다).
        """
        if self._briefs is None:
            return None
        try:
            if round_id is None:
                return await self._briefs.latest(request_id)
            return await self._briefs.by_round(round_id, request_id)
        except Exception as e:  # noqa: BLE001 — 브리프 칸만 비운다
            if self._logger is not None:
                self._logger.warning(
                    "market_analysis brief lookup failed",
                    exception=e,
                    request_id=request_id,
                    round_id=round_id,
                )
            return None

    async def round(self, round_id: int, request_id: str) -> dict[str, Any] | None:
        detail = await self._store.round_detail(round_id, request_id)
        if detail is None:
            return None
        brief = await self._brief(round_id, request_id)
        setting = await self._settings.get(request_id)
        return {**detail, "brief": brief_view(brief, setting, compact=False)}


def _price_overrides(setting: MarketAnalysisSetting) -> dict[str, dict[str, float]]:
    """ma-regime-price-limits §4.2 — 카드에 보일 체제별 덮어쓰기."""
    return {
        "min_rr": {k: float(v) for k, v in setting.min_rr_by_regime.items()},
        "max_stop_pct": {
            k: float(v) for k, v in setting.max_stop_pct_by_regime.items()
        },
    }


def _by_regime(rows: list[GateRow], regime: str | None) -> list[GateRow]:
    """analysis M-2 — 체제 없는 행은 by_regime 과 같이 "unknown" 으로 맞춘다."""
    return [r for r in rows if regime is None or (r.regime or "unknown") == regime]
