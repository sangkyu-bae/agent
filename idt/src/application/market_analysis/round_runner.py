"""회차 1회 실행 — 체제 → 보유 관리 → 후보 → 스캔 → 상한 → 분석·매수 판단 → 성과 → 집계.

Design Ref: stock-analysis-agents §2.2, §10, Plan FR-02~FR-04 · FR-17 · SC-4.
- ① 체제: KOSPI·KOSDAQ 조회. 평일 09:10 이후인데
오늘 KOSPI 봉이 없으면 skipped(HOLIDAY) (U8)
- ② 보유 관리: 후보 수집보다 먼저 — 목표·손절 도달 청산, 그 밖에는 매도 판단
- 상한: RoundCapPolicy — 넘친 종목은 over_cap, 오늘 이미 분석한 종목은 duplicate,
  보유 종목은 held
- 종목 단위 실패(리포트 failed·예외)는 그 종목만 failed, 회차는 done 으로 끝난다
- 동시성: 종목은 max_concurrent_stocks, 에이전트 실행은 max_concurrent_runs 를
  모든 단계가 같이 쓴다
- after_report: 매수 판단(judgement.BuyJudgement).
실패해도 회차·종목 결과를 바꾸지 않는다.
  (토큰, 비용)을 돌려주면 종목·회차 집계에 더한다
- ⑧ close 회차 끝에 성과 스냅샷
- 판단 역할(buy_judge·sell_judge) 매핑이 없으면 회차 시작 전 failed (§10)
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from src.application.market_analysis.bounded import (
    Bounded,
    BoundedStatus,
    StallBudget,
    bounded,
)
from src.application.market_analysis.candidates import (
    ScanUnavailableError,
    collect_candidates,
    scan_candidates,
)
from src.application.market_analysis.macro_brief import (
    BriefOutcome,
    MacroBriefService,
)
from src.application.market_analysis.performance import PerformanceRecorder
from src.application.market_analysis.ports import (
    HeldReader,
    MarketTools,
    RoleAgentStore,
    RoundStore,
    RoundTracer,
)
from src.application.market_analysis.positions import ManageResult, PositionManager
from src.application.market_analysis.regime import MarketRegimeService, MarketSnapshot
from src.application.market_analysis.sectors import SectorResolver
from src.application.market_analysis.tracing import (
    NoopTracer,
    round_span_name,
    stock_span_name,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.report import AnalysisTarget, ReportStatus
from src.domain.market_analysis.round import (
    RoundCapPolicy,
    RoundCounts,
    RoundItemDraft,
    RoundSchedulePolicy,
    SignaledCandidate,
    SkipReason,
)
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import (
    AgentRole,
    ItemStatus,
    RoundKind,
    RoundStatus,
)

AfterReport = Callable[
    [AnalysisTarget, Any, MarketAnalysisSetting, str], Awaitable[Any]
]
JUDGE_ROLES = (AgentRole.BUY_JUDGE, AgentRole.SELL_JUDGE)
_ZERO = Decimal("0")
_STOCK_ERRORS = {
    BoundedStatus.TIMEOUT: "STOCK_TIMEOUT",
    BoundedStatus.ABANDONED: "STOCK_TIMEOUT",
    BoundedStatus.INNER_CANCELLED: "STOCK_CANCELLED",
}


class RoundRunner:
    def __init__(
        self,
        *,
        tools: MarketTools,
        pipeline: Any,
        rounds: RoundStore,
        held: HeldReader,
        logger: LoggerInterface,
        now_utc: Callable[[], datetime],
        after_report: AfterReport | None = None,
        market: MarketRegimeService | None = None,
        positions: PositionManager | None = None,
        performance: PerformanceRecorder | None = None,
        roles: RoleAgentStore | None = None,
        tracer: RoundTracer | None = None,
        sectors: SectorResolver | None = None,
        brief: MacroBriefService | None = None,
        budget: StallBudget | None = None,
    ) -> None:
        # ma-round-stall-guard §3.5·§3.7 — 단계 상한과 지금 단계(감시 태스크가 읽는다)
        self._budget = budget or StallBudget()
        self._stages: dict[int, str] = {}
        self._tools = tools
        self._sectors = sectors
        self._brief = brief
        self._tracer: RoundTracer = tracer or NoopTracer()
        self._pipeline = pipeline
        self._rounds = rounds
        self._held = held
        self._logger = logger
        self._now_utc = now_utc
        self._after_report = after_report
        self._market = market or MarketRegimeService(
            tools=tools, regimes=None, logger=logger
        )
        self._positions = positions
        self._performance = performance
        self._roles = roles

    async def run(
        self,
        *,
        round_id: int,
        trade_date: date,
        kind: RoundKind,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> None:
        hhmm = RoundSchedulePolicy.to_kst(self._now_utc()).strftime("%H:%M")
        async with self._tracer.span(
            round_span_name(round_id, kind, hhmm),
            inputs={
                "round_id": round_id,
                "trade_date": trade_date.isoformat(),
                "kind": kind.value,
            },
            metadata={"round_id": round_id, "request_id": request_id},
        ):
            await self._run_guarded(round_id, trade_date, kind, setting, request_id)

    async def _run_guarded(
        self,
        round_id: int,
        trade_date: date,
        kind: RoundKind,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> None:
        try:
            await self._run(round_id, trade_date, kind, setting, request_id)
        except asyncio.CancelledError:
            # ma-round-stall-guard §3.2 — CancelledError 는 except Exception 을 빠져나가
            # 회차가 running 으로 남았다(회차 451·474). 닫고 그대로 올린다.
            await self._close_cancelled(round_id, request_id)
            raise
        except Exception as e:  # noqa: BLE001 — 회차 행이 running 으로 남지 않게
            self._logger.error(
                "market_analysis round failed",
                exception=e,
                request_id=request_id,
                round_id=round_id,
            )
            await self._rounds.finish_round(
                round_id=round_id,
                status=RoundStatus.FAILED,
                counts=RoundCounts(),
                error=f"ROUND_ERROR: {str(e)[:300]}",
                request_id=request_id,
            )
        finally:
            self._stages.pop(round_id, None)

    def current_stage(self, round_id: int) -> str:
        """지금 도는 단계 이름 — 감시 태스크가 실패 사유에 쓴다 (design §3.4)."""
        return self._stages.get(round_id, "unknown")

    async def _close_cancelled(self, round_id: int, request_id: str) -> None:
        task = asyncio.current_task()
        external = task is not None and task.cancelling() > 0
        reason = "ROUND_CANCELLED" if external else "ROUND_INNER_CANCELLED"
        stage = self.current_stage(round_id)
        self._logger.error(
            "market_analysis round cancelled",
            request_id=request_id,
            round_id=round_id,
            reason=reason,
            stage=stage,
        )
        try:
            await asyncio.shield(
                self._rounds.fail_if_running(
                    round_id=round_id, error=f"{reason}({stage})", request_id=request_id
                )
            )
        except Exception as e:  # noqa: BLE001 — 닫기 실패는 회수(recover)에 맡긴다
            self._logger.error(
                "market_analysis cancelled round close failed",
                exception=e,
                request_id=request_id,
                round_id=round_id,
            )

    @contextlib.asynccontextmanager
    async def _stage(
        self, round_id: int, name: str, request_id: str
    ) -> AsyncIterator[None]:
        """단계 시작·끝·소요를 남긴다 — 다음 멈춤의 위치를 알 수 있게 (design §3.5)."""
        self._stages[round_id] = name
        started = time.perf_counter()
        log = {"request_id": request_id, "round_id": round_id, "stage": name}
        self._logger.info("market_analysis stage started", **log)
        outcome = "ok"
        try:
            yield
        except BaseException as e:
            outcome = type(e).__name__
            raise
        finally:
            elapsed = round(time.perf_counter() - started, 3)
            self._logger.info(
                "market_analysis stage finished",
                elapsed_s=elapsed,
                outcome=outcome,
                **log,
            )

    async def _run(
        self,
        round_id: int,
        trade_date: date,
        kind: RoundKind,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> None:
        if not setting.kis_server_id:
            await self._fail(round_id, "KIS_NOT_CONFIGURED", request_id)
            return
        if not setting.run_as_user_id:
            await self._fail(round_id, "RUN_AS_USER_MISSING", request_id)
            return
        missing = await self._missing_judge_roles(request_id)
        if missing:
            await self._fail(
                round_id, f"ROLE_UNMAPPED({','.join(missing)})", request_id
            )
            return

        # ① 체제
        async with self._stage(round_id, "regime", request_id):
            snapshot = await self._market.snapshot(setting, request_id)
        if snapshot.kis_error:
            # Design §10: KIS 서버 비활성·인증 실패 → 회차 failed ('신호 없음'과 구분)
            await self._fail(
                round_id, f"KIS_UNAVAILABLE({snapshot.kis_error})", request_id
            )
            return
        now_kst = RoundSchedulePolicy.to_kst(self._now_utc())
        if RoundSchedulePolicy.is_holiday(now_kst, snapshot.kospi_day):
            await self._rounds.skip(
                round_id=round_id, reason=SkipReason.HOLIDAY, request_id=request_id
            )
            return
        await self._market.save(
            trade_date=trade_date, snapshot=snapshot, request_id=request_id
        )
        # ①-1 시장 브리프 (macro-sector-brief §2.1) — 실패는 빈 결과(회차는 계속)
        async with self._stage(round_id, "brief", request_id):
            briefed = await self._build_brief(
                round_id, trade_date, setting, snapshot, request_id
            )
        run_slots = asyncio.Semaphore(max(1, setting.max_concurrent_runs))

        # ② 보유 관리 — 후보보다 먼저 (청산된 종목은 오늘 다시 후보가 될 수 있다)
        if self._positions is not None:
            async with (
                self._stage(round_id, "manage", request_id),
                self._tracer.span("보유 관리"),
            ):
                managed = await self._manage(
                    setting, snapshot, kind, run_slots, request_id
                )
        else:
            managed = ManageResult()

        # ③④⑤ 후보 · 스캔 · 상한
        scan_error: str | None = None
        signaled: list[SignaledCandidate] = []
        async with (
            self._stage(round_id, "scan", request_id),
            self._tracer.span("후보·신호 스캔") as span,
        ):
            candidates = await collect_candidates(
                self._tools, setting, request_id=request_id
            )
            try:
                signaled = await scan_candidates(
                    self._tools,
                    setting,
                    candidates,
                    request_id=request_id,
                    chunk_limit_s=self._budget.scan_chunk_max_s,
                    grace_s=self._budget.step_grace_s,
                    logger=self._logger,
                )
            except ScanUnavailableError as e:
                scan_error = e.code
            span.set_output({"candidates": len(candidates), "signaled": len(signaled)})
        if scan_error is not None:
            # '신호 0건'과 '스캔 못 함'을 구분한다 (실화면 확인 결함)
            # Check M-4: 브리프를 만든 뒤라면 그 토큰·비용은 회차에 남긴다
            await self._fail(
                round_id,
                f"SCAN_FAILED({scan_error})",
                request_id,
                RoundCounts(tokens=briefed.tokens, cost_usd=briefed.cost_usd),
            )
            return
        decision = RoundCapPolicy.decide(
            signaled,
            analyzed_today=await self._rounds.analyzed_symbols(
                trade_date=trade_date, request_id=request_id
            ),
            held=await self._held.held_symbols(request_id),
            max_per_round=setting.max_per_round,
            max_per_day=setting.max_per_day,
            attempts_today=await self._rounds.analysis_attempts(
                trade_date=trade_date, request_id=request_id
            ),
        )
        drafts = [
            *(self._draft(c, ItemStatus.QUEUED) for c in decision.selected),
            *(self._draft(c, ItemStatus.OVER_CAP) for c in decision.over_cap),
            *(self._draft(c, ItemStatus.HELD) for c in decision.held),
            *(self._draft(c, ItemStatus.DUPLICATE) for c in decision.duplicate),
        ]
        ids = (
            await self._rounds.add_items(
                round_id=round_id, items=drafts, request_id=request_id
            )
            if drafts
            else {}
        )

        # ⑤-1 섹터 (ma-judgement-criteria §2.1 ④) — 분석 대상 전체를 한 번에
        async with self._stage(round_id, "sectors", request_id):
            sectors = await self._resolve_sectors(
                [c.symbol for c in decision.selected], setting, request_id
            )

        # ⑥ 종목 분석 + 매수 판단
        stock_slots = asyncio.Semaphore(max(1, setting.max_concurrent_stocks))

        async def analyze(candidate: SignaledCandidate) -> tuple[bool, int, Decimal]:
            async with stock_slots:
                return await self._analyze_bounded(
                    candidate.symbol,
                    ids[candidate.symbol],
                    request_id,
                    candidate,
                    sectors.get(candidate.symbol),
                    ids[candidate.symbol],
                    round_id,
                    trade_date,
                    kind,
                    setting,
                    snapshot,
                    run_slots,
                    request_id,
                    briefed,
                )

        async with self._stage(round_id, "analyze", request_id):
            results = await asyncio.gather(*(analyze(c) for c in decision.selected))

        # ⑧ 성과 스냅샷 (close 회차)
        if kind is RoundKind.CLOSE:
            async with self._stage(round_id, "performance", request_id):
                await self._record_performance(
                    trade_date, snapshot, setting, request_id
                )

        analyzed = sum(1 for ok, _, _ in results if ok)
        await self._rounds.finish_round(
            round_id=round_id,
            status=RoundStatus.DONE,
            counts=RoundCounts(
                candidates=len(candidates),
                signaled=len(signaled),
                analyzed=analyzed,
                over_cap=len(decision.over_cap),
                failed=len(results) - analyzed,
                tokens=managed.tokens + briefed.tokens + sum(t for _, t, _ in results),
                cost_usd=managed.cost_usd
                + briefed.cost_usd
                + sum((c for _, _, c in results), _ZERO),
            ),
            error=None,
            request_id=request_id,
        )

    async def _build_brief(
        self,
        round_id: int,
        trade_date: date,
        setting: MarketAnalysisSetting,
        snapshot: MarketSnapshot,
        request_id: str,
    ) -> BriefOutcome:
        if self._brief is None:
            return BriefOutcome.empty()
        async with self._tracer.span("시장 브리프") as span:
            # 브리프 서비스 자체도 상한을 둔다 — 이건 서비스 밖 멈춤까지 덮는 바깥 상한
            grace = self._budget.step_grace_s
            result = await bounded(
                self._brief.build(
                    round_id=round_id,
                    trade_date=trade_date,
                    setting=setting,
                    market_context=snapshot.context,
                    request_id=request_id,
                ),
                limit_s=self._budget.brief_max_s + 2 * grace,
                grace_s=grace,
                label=f"brief round={round_id}",
                logger=self._logger,
                request_id=request_id,
            )
            out = result.value if result.ok else None
            if out is None:
                return BriefOutcome.empty()
            brief = out.brief
            span.set_output(
                {
                    "brief_id": brief.id if brief else None,
                    "llm_status": str(brief.llm_status) if brief else None,
                    "events": len(brief.risk_events) if brief else 0,
                    "tokens": out.tokens,
                }
            )
            return out

    async def _missing_judge_roles(self, request_id: str) -> list[str]:
        if self._roles is None:
            return []
        mapping = await self._roles.get_all(request_id)
        return [role.value for role in JUDGE_ROLES if not mapping.get(role)]

    async def _manage(
        self,
        setting: MarketAnalysisSetting,
        snapshot: MarketSnapshot,
        kind: RoundKind,
        run_slots: asyncio.Semaphore,
        request_id: str,
    ) -> ManageResult:
        if self._positions is None:
            return ManageResult()
        # 보유 관리 실패·멈춤이 신규 분석을 막지 않는다 (bounded 가 경고를 남긴다)
        result = await bounded(
            self._positions.manage(
                setting,
                regime=snapshot.regime.regime.value,
                provisional=kind is RoundKind.INTRADAY,
                run_slots=run_slots,
                request_id=request_id,
            ),
            limit_s=self._budget.manage_max_s,
            grace_s=self._budget.step_grace_s,
            label="position management",
            logger=self._logger,
            request_id=request_id,
        )
        if result.ok and result.value is not None:
            return result.value
        return ManageResult()

    async def _resolve_sectors(
        self, symbols: list[str], setting: MarketAnalysisSetting, request_id: str
    ) -> dict[str, SectorInfo]:
        if self._sectors is None or not symbols:
            return {}
        try:
            return await self._sectors.resolve(symbols, setting, request_id=request_id)
        except Exception as e:  # noqa: BLE001 — 섹터를 몰라도 분석은 계속한다
            self._logger.warning(
                "market_analysis sector resolve failed",
                exception=e,
                request_id=request_id,
            )
            return {}

    async def _record_performance(
        self,
        trade_date: date,
        snapshot: MarketSnapshot,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> None:
        if self._performance is None:
            return
        try:
            await self._performance.record(
                trade_date=trade_date,
                snapshot=snapshot,
                setting=setting,
                request_id=request_id,
            )
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis performance snapshot failed",
                exception=e,
                request_id=request_id,
            )

    async def _analyze_bounded(
        self, symbol: str, item_id: int, request_id: str, *args: Any
    ) -> tuple[bool, int, Decimal]:
        """종목 하나가 멈춰도 그 종목만 failed (design §3.7)."""
        result: Bounded[tuple[bool, int, Decimal]] = await bounded(
            self._analyze(*args),
            limit_s=self._budget.stock_max_s,
            grace_s=self._budget.stock_grace_s,
            label=f"stock {symbol}",
            logger=self._logger,
            request_id=request_id,
        )
        if result.ok and result.value is not None:
            return result.value
        await self._rounds.update_item(
            item_id=item_id,
            status=ItemStatus.FAILED,
            error=_STOCK_ERRORS.get(result.status, "STOCK_ERROR"),
            request_id=request_id,
        )
        return False, 0, _ZERO

    async def _analyze(
        self,
        candidate: SignaledCandidate,
        sector: SectorInfo | None,
        item_id: int,
        round_id: int,
        trade_date: date,
        kind: RoundKind,
        setting: MarketAnalysisSetting,
        snapshot: MarketSnapshot,
        run_slots: asyncio.Semaphore,
        request_id: str,
        briefed: BriefOutcome | None = None,
    ) -> tuple[bool, int, Decimal]:
        async with self._tracer.span(
            stock_span_name(candidate.name, candidate.symbol),
            inputs={"symbol": candidate.symbol, "signals": candidate.signals},
            metadata={"round_id": round_id, "symbol": candidate.symbol},
        ) as span:
            ok, tokens, cost = await self._analyze_stock(
                candidate,
                sector,
                item_id,
                round_id,
                trade_date,
                kind,
                setting,
                snapshot,
                run_slots,
                request_id,
                briefed,
            )
            span.set_output({"ok": ok, "tokens": tokens, "cost_usd": str(cost)})
            return ok, tokens, cost

    async def _analyze_stock(
        self,
        candidate: SignaledCandidate,
        sector: SectorInfo | None,
        item_id: int,
        round_id: int,
        trade_date: date,
        kind: RoundKind,
        setting: MarketAnalysisSetting,
        snapshot: MarketSnapshot,
        run_slots: asyncio.Semaphore,
        request_id: str,
        briefed: BriefOutcome | None = None,
    ) -> tuple[bool, int, Decimal]:
        await self._rounds.update_item(
            item_id=item_id, status=ItemStatus.ANALYZING, request_id=request_id
        )
        target = AnalysisTarget(
            symbol=candidate.symbol,
            name=candidate.name,
            trade_date=trade_date,
            signals=candidate.signals,
            provisional=kind is RoundKind.INTRADAY
            or any(s.get("provisional") for s in candidate.signals),
            market_context=snapshot.context,
            round_id=round_id,
            regime=snapshot.regime.regime.value,
            sector=sector,
            brief=briefed.brief if briefed else None,
            index_bars=dict(briefed.index_bars) if briefed else {},
            index_daily=dict(snapshot.index_bars),
        )
        try:
            result = await self._pipeline.run(
                target, setting, run_slots=run_slots, request_id=request_id
            )
        except Exception as e:  # noqa: BLE001 — 한 종목 실패가 회차를 멈추지 않는다
            self._logger.warning(
                "market_analysis stock analysis failed",
                exception=e,
                request_id=request_id,
                symbol=candidate.symbol,
            )
            await self._rounds.update_item(
                item_id=item_id,
                status=ItemStatus.FAILED,
                error=f"PIPELINE_ERROR: {str(e)[:300]}",
                request_id=request_id,
            )
            return False, 0, _ZERO

        ok = result.status is not ReportStatus.FAILED
        tokens, cost = result.tokens, result.cost_usd
        if ok:
            extra_tokens, extra_cost = await self._judge(
                target, result, setting, request_id
            )
            tokens, cost = tokens + extra_tokens, cost + extra_cost
        await self._rounds.update_item(
            item_id=item_id,
            status=ItemStatus.DONE if ok else ItemStatus.FAILED,
            report_id=result.report_id,
            tokens=tokens,
            cost_usd=cost,
            error=None if ok else "REPORT_FAILED",
            request_id=request_id,
        )
        return ok, tokens, cost

    async def _judge(
        self,
        target: AnalysisTarget,
        result: Any,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> tuple[int, Decimal]:
        if self._after_report is None:
            return 0, _ZERO
        try:
            extra = await self._after_report(target, result, setting, request_id)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis after_report failed",
                exception=e,
                request_id=request_id,
                symbol=target.symbol,
            )
            return 0, _ZERO
        if isinstance(extra, tuple) and len(extra) == 2:
            return int(extra[0]), Decimal(extra[1])
        return 0, _ZERO

    @staticmethod
    def _draft(candidate: SignaledCandidate, status: ItemStatus) -> RoundItemDraft:
        return RoundItemDraft(
            symbol=candidate.symbol,
            name=candidate.name,
            signals=candidate.signals,
            status=status.value,
            volume=candidate.volume,
        )

    async def _fail(
        self,
        round_id: int,
        error: str,
        request_id: str,
        counts: RoundCounts | None = None,
    ) -> None:
        await self._rounds.finish_round(
            round_id=round_id,
            status=RoundStatus.FAILED,
            counts=counts or RoundCounts(),
            error=error,
            request_id=request_id,
        )
