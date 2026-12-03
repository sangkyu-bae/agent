"""보유 관리 — 회차 ② (후보 수집보다 먼저).

Design Ref: stock-analysis-agents §2.2 ②, §7 sell_judge, Plan SC-4 ·
ma-judgement-criteria §5.4 (목표가는 마일스톤, 청산은 손절·트레일링·추세 약화).
1. 보유 종목 시세를 get_quotes 로 한 번에(30개씩) 읽는다
2. 종목마다 일봉 30봉으로 진입 후 최고가를 갱신하고, 목표가 첫 도달 시각을 기록한다
   같은 때 진입 이후 DART 공시를 조회한다(ma-sell-disclosures). 판별 결과는 표시만 —
   모든 매도 기록 gate.disclosures 와 매도 참고 자료에 넣고, 청산 규칙은 바꾸지 않는다
3. ExitPolicy.decide — 손절(모든 회차) → 트레일링 → 추세 약화(late_exit_time 이후 회차)
   에이전트 없이 결정론으로 청산한다. 목표가 도달은 청산이 아니다
4. 그 밖에는 매도 판단 에이전트(hold · sell · adjust).
   adjust 는 손절가 래칫(올리기만, 현재가 미만)만 반영한다. 목표가는 바꾸지 않는다
   파싱 실패·실행 실패는 hold (보유를 바꾸지 않는다)
5. 청산되면 on_closed(position_id) — module-7 저널이 끼는 자리. 실패해도 결과는 그대로
시세가 없는 종목은 이번 회차에 손대지 않는다(0원으로 보지 않는다).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from dataclasses import replace as _replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.evidence import INDICATORS
from src.application.market_analysis.journal_recall_check import (
    JournalRecallCheck,
    check_journal_recall,
    load_cases,
    recall_enabled,
)
from src.application.market_analysis.judgement import (
    active_principles,
    render_principles,
)
from src.application.market_analysis.ports import (
    AgentRunner,
    DecisionStore,
    JournalRecallReader,
    MarketTools,
    PositionStore,
    PrincipleReader,
    RoleAgentStore,
    StructuredExtractor,
)
from src.application.market_analysis.quotes import fetch_quotes
from src.application.market_analysis.sell_disclosures import (
    fetch_disclosures,
    render_disclosure_blocks,
)
from src.application.market_analysis.verdict_parser import parse_sell
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.account import (
    DecisionDraft,
    ExitInput,
    ExitPolicy,
    ExitReason,
    PerformancePolicy,
    Position,
    SellVerdict,
    StopRatchet,
)
from src.domain.market_analysis.disclosure import DisclosureCheck
from src.domain.market_analysis.journal_recall import JournalCase
from src.domain.market_analysis.round import RoundSchedulePolicy
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole, Regime

INDICATORS_MAX = 6_000
HELD_BARS = 30  # 추세 약화(연속 하락 + 20일 평균 거래량 + MA20)에 충분한 봉
MA_BARS = 20
OnClosed = Callable[[int, str], Awaitable[None]]
_EXIT_TEXT = {
    ExitReason.STOP: "손절가 도달",
    ExitReason.TRAIL: "트레일링 스톱 — 최고가 대비 허용 하락폭 초과",
    ExitReason.TREND: "추세 약화 — 연속 하락·거래량 증가·20일선 이탈",
}


@dataclass(frozen=True)
class ManageResult:
    closed: tuple[int, ...] = ()
    adjusted: tuple[int, ...] = ()
    errors: tuple[int, ...] = ()
    judged: int = 0
    unpriced: tuple[str, ...] = ()
    tokens: int = 0
    cost_usd: Decimal = Decimal("0")


@dataclass(frozen=True)
class _Held:
    """진입일 이후 일봉 (오래된 순) + 그 전 봉까지 포함한 전체."""

    closes: list[Decimal]
    volumes: list[int]
    highs_since_entry: list[Decimal]
    closes_since_entry: list[Decimal]
    volumes_since_entry: list[int]


def _dec(value: Any) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


def _held_bars(payload: Any, entry_at: datetime) -> _Held | None:
    rows = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    entry_day = RoundSchedulePolicy.to_kst(entry_at).date().isoformat()
    closes, volumes, highs, since_c, since_v = [], [], [], [], []
    for row in rows:
        close = _dec(row.get("close")) if isinstance(row, dict) else None
        if close is None:
            continue
        volume = row.get("volume") if isinstance(row.get("volume"), int) else 0
        closes.append(close)
        volumes.append(volume)
        if str(row.get("ts", ""))[:10] >= entry_day:
            highs.append(_dec(row.get("high")) or close)
            since_c.append(close)
            since_v.append(volume)
    return _Held(closes, volumes, highs, since_c, since_v)


def _trend_weak(bars: _Held | None, down_days: int) -> bool | None:
    if bars is None or len(bars.closes) < MA_BARS + down_days:
        return None
    ma20 = sum(bars.closes[-MA_BARS:], Decimal(0)) / MA_BARS
    base = bars.volumes[-(MA_BARS + down_days) : -down_days]
    avg = Decimal(sum(base)) / Decimal(len(base))
    return ExitPolicy.trend_weakening(
        bars.closes_since_entry,
        bars.volumes_since_entry,
        avg_volume20=avg,
        ma20=ma20,
        down_days=down_days,
    )


class PositionManager:
    def __init__(
        self,
        *,
        tools: MarketTools,
        runner: AgentRunner,
        roles: RoleAgentStore,
        positions: PositionStore,
        decisions: DecisionStore,
        extractor: StructuredExtractor | None,
        principles: PrincipleReader | None,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        on_closed: OnClosed | None = None,
        journals: JournalRecallReader | None = None,
    ) -> None:
        self._tools = tools
        self._runner = runner
        self._roles = roles
        self._positions = positions
        self._decisions = decisions
        self._extractor = extractor
        self._principles = principles
        self._logger = logger
        self._now_utc = now_utc
        self._on_closed = on_closed
        self._journals = journals

    async def manage(
        self,
        setting: MarketAnalysisSetting,
        *,
        regime: str | None,
        provisional: bool,
        run_slots: asyncio.Semaphore,
        request_id: str,
    ) -> ManageResult:
        held = await self._positions.open_positions(request_id)
        if not held:
            return ManageResult()
        prices = await self._prices(setting, [p.symbol for p in held], request_id)
        agent_id = (await self._roles.get_all(request_id)).get(AgentRole.SELL_JUDGE)
        principles = await active_principles(
            self._principles,
            scope="sell",
            setting=setting,
            logger=self._logger,
            request_id=request_id,
        )
        hhmm = RoundSchedulePolicy.to_kst(self._now_utc()).strftime("%H:%M")
        ctx = _Ctx(
            setting,
            regime,
            provisional,
            agent_id,
            render_principles(principles),
            tuple(p.id for p in principles),
            run_slots,
            late_round=hhmm >= setting.late_exit_time,
            recall=await self._recall_cases(setting, request_id),
        )

        unpriced = tuple(p.symbol for p in held if p.symbol not in prices)
        outcomes = await asyncio.gather(
            *(
                self._safe_one(p, prices[p.symbol], ctx, request_id)
                for p in held
                if p.symbol in prices
            )
        )
        closed = tuple(pid for kind, pid, _, _ in outcomes if kind == "closed")
        for pid in closed:
            await self._notify_closed(pid, request_id)
        return ManageResult(
            closed=closed,
            adjusted=tuple(pid for kind, pid, _, _ in outcomes if kind == "adjusted"),
            errors=tuple(pid for kind, pid, _, _ in outcomes if kind == "error"),
            judged=sum(1 for _, _, tokens, _ in outcomes if tokens is not None),
            unpriced=unpriced,
            tokens=sum(t or 0 for _, _, t, _ in outcomes),
            cost_usd=sum((c for _, _, _, c in outcomes), Decimal("0")),
        )

    async def _safe_one(
        self, position: Position, price: Decimal, ctx: _Ctx, request_id: str
    ) -> tuple[str, int, int | None, Decimal]:
        """중간 점검 M4: 한 포지션의 예외가 다른 포지션 결과·저널을 지우지 않게."""
        try:
            return await self._one(position, price, ctx, request_id)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis position step failed",
                exception=e,
                request_id=request_id,
                position_id=position.id,
            )
            return "error", position.id, None, Decimal("0")

    async def _track(
        self, position: Position, price: Decimal, ctx: _Ctx, request_id: str
    ) -> tuple[Position, _Held | None, DisclosureCheck]:
        """최고가 · 목표가 도달 시각을 갱신해 저장하고, 갱신된 포지션을 돌려준다.

        ma-sell-disclosures §11.1 — 진입 이후 공시를 일봉과 함께 조회한다
        (fetch_disclosures 는 예외를 던지지 않으므로 일봉 결과를 잃지 않는다).
        """
        bars, disclosures = await asyncio.gather(
            self._held_bars(position, ctx.setting, request_id),
            fetch_disclosures(
                self._tools,
                ctx.setting,
                position,
                now=self._now_utc(),
                logger=self._logger,
                request_id=request_id,
            ),
        )
        highs = bars.highs_since_entry if bars is not None else []
        peak = max([position.peak_price or position.entry_price, price, *highs])
        hit_at = position.target_hit_at
        if hit_at is None and ExitPolicy.target_reached(
            price=price, target=position.target_price
        ):
            hit_at = self._now_utc()
        if peak != position.peak_price or hit_at != position.target_hit_at:
            await self._positions.update_tracking(
                position_id=position.id,
                peak_price=peak,
                target_hit_at=hit_at,
                request_id=request_id,
            )
        tracked = _replace(position, peak_price=peak, target_hit_at=hit_at)
        return tracked, bars, disclosures

    async def _one(
        self, position: Position, price: Decimal, ctx: _Ctx, request_id: str
    ) -> tuple[str, int, int | None, Decimal]:
        """(결과 kind, position_id, 판단 토큰 또는 None, 비용)."""
        position, bars, disclosures = await self._track(
            position, price, ctx, request_id
        )
        base = self._base(position, price, ctx, disclosures)
        exit_reason = ExitPolicy.decide(
            ExitInput(
                price=price,
                entry_price=position.entry_price,
                stop_loss=position.stop_loss,
                peak_price=position.peak_price or position.entry_price,
                regime=_regime(ctx.regime),
                late_round=ctx.late_round,
                trend_weak=_trend_weak(bars, ctx.setting.trend_exit_down_days),
            ),
            ctx.setting,
        )
        if exit_reason is not None:
            await self._record_exit(position, price, exit_reason, base, request_id)
            return "closed", position.id, None, Decimal("0")
        if not ctx.agent_id:
            await self._decisions.add(
                _replace(base, skip_reason="ROLE_UNMAPPED"), request_id
            )
            return "held", position.id, None, Decimal("0")
        return await self._judge(position, price, base, ctx, disclosures, request_id)

    def _base(
        self,
        position: Position,
        price: Decimal,
        ctx: _Ctx,
        disclosures: DisclosureCheck,
    ) -> DecisionDraft:
        """Plan SC-3: 모든 매도 기록(결정론 청산·판단 생략·판단)이 이 초안을 잇는다."""
        return DecisionDraft(
            kind="sell",
            symbol=position.symbol,
            name=position.name,
            decision="hold",
            created_at=self._now_utc(),
            position_id=position.id,
            price_at_decision=price,
            regime=ctx.regime,
            provisional=ctx.provisional,
            gate={
                "disclosures": disclosures.to_gate(),
                **_recall(position, ctx).gate(),
            },
        )

    async def _record_exit(
        self,
        position: Position,
        price: Decimal,
        reason: ExitReason,
        base: DecisionDraft,
        request_id: str,
    ) -> None:
        """Plan SC-4: 결정론 청산 + 거래 내역."""
        await self._close(position, price, reason, request_id)
        await self._decisions.add(
            _replace(
                base,
                decision="sell",
                rationale=f"{_EXIT_TEXT[reason]} (결정론 청산)",
                gate={
                    **(base.gate or {}),
                    "exit": reason.value,
                    "price": str(price),
                    "peak": str(position.peak_price),
                },
            ),
            request_id,
        )

    async def _judge(
        self,
        position: Position,
        price: Decimal,
        base: DecisionDraft,
        ctx: _Ctx,
        disclosures: DisclosureCheck,
        request_id: str,
    ) -> tuple[str, int, int | None, Decimal]:
        indicators = await self._indicators(position.symbol, ctx.setting, request_id)
        async with ctx.run_slots:
            outcome = await self._runner.run(
                agent_id=ctx.agent_id or "",
                query=(
                    f"{position.name or position.symbol}({position.symbol}) 보유 종목 "
                    "매도 판단 — 지침의 JSON 코드블록 하나로만 답하라."
                ),
                reference_context=self._context(
                    position, price, indicators, ctx, disclosures
                ),
                run_as_user_id=ctx.setting.run_as_user_id or "",
                request_id=request_id,
                grounding=AgentRole.SELL_JUDGE in AgentRole.grounding_roles(),
            )
        base = _replace(base, run_id=outcome.run_id, principles_used=ctx.principle_ids)
        if outcome.failed:
            await self._decisions.add(
                _replace(base, skip_reason=f"JUDGE_FAILED: {outcome.error}"), request_id
            )
            return "held", position.id, outcome.tokens, outcome.cost_usd
        verdict, _mode = await parse_sell(
            outcome.answer, self._extractor, request_id=request_id
        )
        kind = await self._apply(
            position, price, verdict, base, outcome.answer, request_id
        )
        return kind, position.id, outcome.tokens, outcome.cost_usd

    async def _apply(
        self,
        position: Position,
        price: Decimal,
        verdict: SellVerdict | None,
        base: DecisionDraft,
        answer: str,
        request_id: str,
    ) -> str:
        if verdict is None:
            await self._decisions.add(
                _replace(
                    base, skip_reason="PARSE_FAILED", rationale=answer[:4000] or None
                ),
                request_id,
            )
            return "held"
        draft = _replace(
            base,
            decision=verdict.action,
            confidence=verdict.confidence,
            rationale=verdict.reason[:4000] or None,
            stop_loss=verdict.new_stop_loss,
        )
        if verdict.action == "sell":
            await self._close(position, price, ExitReason.JUDGE, request_id)
            await self._decisions.add(draft, request_id)
            return "closed"
        if verdict.action == "adjust":
            return await self._ratchet(position, price, verdict, draft, request_id)
        await self._decisions.add(draft, request_id)
        return "held"

    async def _ratchet(
        self,
        position: Position,
        price: Decimal,
        verdict: SellVerdict,
        draft: DecisionDraft,
        request_id: str,
    ) -> str:
        """§5.4 손절가 래칫 — 올리기만, 현재가 미만. 목표가는 바꾸지 않는다."""
        new_stop = StopRatchet.apply(
            position.stop_loss, verdict.new_stop_loss, price=price
        )
        if new_stop == position.stop_loss:
            await self._decisions.add(
                _replace(
                    draft,
                    skip_reason=(
                        f"ADJUST_REJECTED(new_stop {verdict.new_stop_loss} — "
                        f"기존 {position.stop_loss} 보다 높고 현재가 {price} 보다 "
                        "낮아야 함)"
                    ),
                ),
                request_id,
            )
            return "held"
        await self._positions.adjust_levels(
            position_id=position.id,
            target_price=position.target_price,
            stop_loss=new_stop,
            request_id=request_id,
        )
        await self._decisions.add(draft, request_id)
        return "adjusted"

    async def _close(
        self, position: Position, price: Decimal, reason: ExitReason, request_id: str
    ) -> None:
        now = self._now_utc()
        await self._positions.close_position(
            position_id=position.id,
            exit_price=price,
            exit_at=now,
            reason=reason,
            profit_rate=PerformancePolicy.profit_rate(position.entry_price, price),
            holding_days=PerformancePolicy.holding_days(position.entry_at, now),
            request_id=request_id,
        )
        self._logger.info(
            "market_analysis position closed",
            request_id=request_id,
            position_id=position.id,
            reason=reason.value,
        )

    async def _notify_closed(self, position_id: int, request_id: str) -> None:
        if self._on_closed is None:
            return
        try:
            await self._on_closed(position_id, request_id)
        except Exception as e:  # noqa: BLE001 — 저널 실패가 청산을 되돌리지 않는다
            self._logger.warning(
                "market_analysis on_closed failed",
                exception=e,
                request_id=request_id,
                position_id=position_id,
            )

    async def _prices(
        self, setting: MarketAnalysisSetting, symbols: list[str], request_id: str
    ) -> dict[str, Decimal]:
        return await fetch_quotes(
            self._tools, setting, symbols, logger=self._logger, request_id=request_id
        )

    async def _held_bars(
        self, position: Position, setting: MarketAnalysisSetting, request_id: str
    ) -> _Held | None:
        outcome = await self._tools.call(
            source=ToolSource.KIS,
            server_id=setting.kis_server_id or "",
            tool="get_price_history",
            args={"symbol": position.symbol, "interval": "D", "limit": HELD_BARS},
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
        if outcome.is_error:
            return None
        return _held_bars(outcome.payload, position.entry_at)

    async def _indicators(
        self, symbol: str, setting: MarketAnalysisSetting, request_id: str
    ) -> str:
        outcome = await self._tools.call(
            source=ToolSource.KIS,
            server_id=setting.kis_server_id or "",
            tool="compute_indicators",
            args={"symbol": symbol, "indicators": INDICATORS},
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
        if outcome.is_error or outcome.payload is None:
            return "데이터 없음"
        return json.dumps(outcome.payload, ensure_ascii=False, separators=(",", ":"))[
            :INDICATORS_MAX
        ]

    async def _recall_cases(
        self, setting: MarketAnalysisSetting, request_id: str
    ) -> tuple[JournalCase, ...] | None | bool:
        if not recall_enabled(self._journals, setting):
            return False
        assert self._journals is not None
        cases = await load_cases(self._journals, self._logger, request_id)
        return None if cases is None else tuple(cases)

    def _context(
        self,
        position: Position,
        price: Decimal,
        indicators: str,
        ctx: _Ctx,
        disclosures: DisclosureCheck,
    ) -> str:
        now = self._now_utc()
        return "\n\n".join(
            [
                (
                    "[포지션]\n"
                    f"{position.name or position.symbol}({position.symbol}) · "
                    f"진입가 {position.entry_price} · 목표가 {position.target_price} · "
                    f"손절가 {position.stop_loss} · "
                    f"보유 {PerformancePolicy.holding_days(position.entry_at, now)}일"
                ),
                # ma-sell-disclosures §5 — [포지션] 바로 다음
                *render_disclosure_blocks(disclosures),
                _tracking_text(position, ctx),
                (
                    f"[현재가]\n{price} (진입 대비 "
                    f"{PerformancePolicy.profit_rate(position.entry_price, price)}%)"
                    + (" · 장중 미확정" if ctx.provisional else "")
                ),
                f"[최근 지표 — 도구 결과 그대로]\n{indicators}",
                f"[매수 당시 근거]\n{position.buy_rationale or '데이터 없음'}",
                # ma-journal-recall §2.1 — on 이고 고른 사례가 있을 때만 (빈 블록 없음)
                *filter(None, [_recall(position, ctx).block]),
                f"[시장 체제]\n{ctx.regime or '데이터 없음'}",
                ctx.principles_text,
            ]
        )


def _recall(position: Position, ctx: _Ctx) -> JournalRecallCheck:
    """회차에 한 번 받은 저널 후보로 포지션마다 고른다 (순수 — 두 번 불러도 같다)."""
    if ctx.recall is False:
        return JournalRecallCheck()
    return check_journal_recall(
        None if ctx.recall is None else ctx.recall,
        symbol=position.symbol,
        sector=position.sector,
        regime=ctx.regime,
        setting=ctx.setting,
    )


def _regime(value: str | None) -> Regime:
    try:
        return Regime(value) if value else Regime.NEUTRAL
    except ValueError:
        return Regime.NEUTRAL


def _tracking_text(position: Position, ctx: _Ctx) -> str:
    """최고가 · 목표가 도달 · 트레일링 상태 — 서버가 관리한다는 사실을 함께 적는다."""
    setting = ctx.setting
    peak = position.peak_price or position.entry_price
    activation = position.entry_price * (1 + setting.trail_activation_pct / 100)
    if peak >= activation:
        band = (
            setting.trail_pct_bull
            if _regime(ctx.regime) in (Regime.STRONG_BULL, Regime.BULL)
            else setting.trail_pct_other
        )
        line = (
            f"트레일링 활성 — 최고가 대비 {band}% 하락 시 서버가 청산"
            f"(기준 {(peak * (1 - band / 100)).quantize(Decimal('1'))})"
        )
    else:
        line = (
            f"트레일링 미활성 — 최고가가 진입가 +{setting.trail_activation_pct}% "
            f"({activation.quantize(Decimal('1'))}) 이상이면 활성"
        )
    hit_at = position.target_hit_at
    hit = (
        f"목표가 도달 ({RoundSchedulePolicy.to_kst(hit_at):%Y-%m-%d %H:%M})"
        " — 매도 사유 아님"
        if hit_at is not None
        else "목표가 미도달"
    )
    return f"[서버 관리 상태]\n최고가 {peak} · {hit}\n{line}"


@dataclass(frozen=True)
class _Ctx:
    setting: MarketAnalysisSetting
    regime: str | None
    provisional: bool
    agent_id: str | None
    principles_text: str
    principle_ids: tuple[int, ...]
    run_slots: asyncio.Semaphore
    late_round: bool = True
    # ma-journal-recall §2.1 — 회차당 1회. False 끔(off·미주입), None 조회 실패
    recall: tuple[JournalCase, ...] | None | bool = False
