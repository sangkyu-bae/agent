"""매수 판단 — 리포트 뒤 (회차 ⑥의 after_report 자리).

Design Ref: stock-analysis-agents §2.2 ⑥, §6 EntryGatePolicy, §7 buy_judge, §10.
에이전트는 점수와 가격 근거만 낸다. 진입 여부는 판단 시점 `get_quote` 현재가로
결정론 게이트가 다시 계산한다(Plan SC-1 의 마지막 단계, §1.1-2).
- 전략·요약이 없는 리포트 → skip(REPORT_INCOMPLETE), 에이전트를 부르지 않는다
- 파싱 실패(보조 LLM 도 실패) → skip(PARSE_FAILED) (U9)
- 게이트 미통과·보류 → 관심종목(ma_decision skip, 사유 = 판단 사유 + 게이트 사유)
- 슬롯 경쟁: 시세 조회 → 게이트 → 진입 기록은
잠금 안에서 한다 (동시 2종목이 마지막 슬롯을
  같이 쓰지 않게). 에이전트 실행은 잠금 밖이다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from dataclasses import replace as _replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from src.application.market_analysis.correlation_check import (
    CorrelationCheck,
    HeldBarsCache,
    check_correlation,
    correlation_mode,
    failed_check,
    held_symbols,
)
from src.application.market_analysis.criteria_block import render_criteria
from src.application.market_analysis.distribution_check import (
    DistributionCheck,
    check_distribution,
)
from src.application.market_analysis.distribution_check import (
    failed_check as dist_failed_check,
)
from src.application.market_analysis.extra_confirmation_check import (
    ExtraConfirmationCheck,
    check_extra_confirmation,
)
from src.application.market_analysis.extra_confirmation_check import (
    failed_check as xc_failed_check,
)
from src.application.market_analysis.facts import judgement_params
from src.application.market_analysis.fundamental_gate_check import (
    FundamentalGateCheck,
    check_fundamental_gate,
)
from src.application.market_analysis.high_position_check import (
    HighPositionCheck,
    check_high_position,
)
from src.application.market_analysis.high_position_check import (
    failed_check as high_failed_check,
)
from src.application.market_analysis.journal_recall_check import (
    JournalRecallCheck,
    check_journal_recall,
    load_cases,
    recall_enabled,
)
from src.application.market_analysis.level_candidates_check import (
    LevelCandidatesCheck,
    check_level_candidates,
)
from src.application.market_analysis.level_candidates_check import (
    failed_check as lc_failed_check,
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
from src.application.market_analysis.quotes import quote_price
from src.application.market_analysis.reentry_check import (
    ReentryCheck,
    check_reentry,
    render_exit_history,
)
from src.application.market_analysis.verdict_parser import parse_buy
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.account import (
    ActivePrinciple,
    BuyVerdict,
    DecisionDraft,
    EntryGatePolicy,
    GateResult,
    Position,
    effective_score,
)
from src.domain.market_analysis.correlation import Closes, CorrelationMode
from src.domain.market_analysis.entry_diagnostics import (
    diagnose_levels,
    read_material,
)
from src.domain.market_analysis.financial_health import (
    F2Mode,
    plain_number,
    server_f2,
)
from src.domain.market_analysis.fundamental_server import (
    ServerCheck,
    annual_roe,
    server_f1,
    server_f3,
)
from src.domain.market_analysis.judgement_facts import (
    JudgementFacts,
    JudgementParams,
    momentum_signals,
    trend_gate,
)
from src.domain.market_analysis.level_candidates import LevelBar
from src.domain.market_analysis.macro_brief import (
    BriefMode,
    MacroAdjustment,
    MacroAdjustmentPolicy,
)
from src.domain.market_analysis.position_sizing import (
    FULL_WEIGHT,
    SizingMode,
    applied_weight,
    decide_slot_weight,
    sizing_record,
)
from src.domain.market_analysis.reentry import RecentExit
from src.domain.market_analysis.report import AnalysisTarget
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.sector import (
    SectorConcentrationPolicy,
    SectorInfo,
    overlapping_holdings,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole, Regime

TREND_GATE_MAX_SCORE = 4  # 추세 게이트에 걸리면 점수 상한 (§5.1 기준표)
STRATEGY_MAX = 12_000
SUMMARY_MAX = 4_000
RATIONALE_MAX = 4_000
JudgeCost = tuple[int, Decimal]
_NO_COST: JudgeCost = (0, Decimal("0"))


async def active_principles(
    reader: PrincipleReader | None,
    *,
    scope: str,
    setting: MarketAnalysisSetting,
    logger: LoggerInterface,
    request_id: str,
) -> list[ActivePrinciple]:
    """활성 원칙 (module-7). 읽기 실패는 원칙 없이 판단한다."""
    if reader is None or setting.max_principles <= 0:
        return []
    try:
        return await reader.active(
            scope=scope, limit=setting.max_principles, request_id=request_id
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "market_analysis principles unavailable", exception=e, request_id=request_id
        )
        return []


def render_principles(principles: list[ActivePrinciple]) -> str:
    if not principles:
        return "[활성 매매 원칙]\n없음"
    return "[활성 매매 원칙]\n" + "\n".join(f"- {p.text}" for p in principles)


def render_account(positions: list[Position], setting: MarketAnalysisSetting) -> str:
    used = sum((p.slot_weight for p in positions), Decimal("0"))
    lines = [
        f"[계좌 상태]\n보유 {len(positions)}종목 · "
        f"사용 슬롯 {used}/{setting.slot_count}"
    ]
    lines += [
        f"- {p.name or p.symbol}({p.symbol}) 진입가 {p.entry_price} · "
        f"목표가 {p.target_price} · 손절가 {p.stop_loss}"
        for p in positions
    ]
    return "\n".join(lines)


@dataclass(frozen=True)
class _Reconciled:
    """모델 판단을 서버 사실로 다시 맞춘 결과 (ma-judgement-criteria §5.3)."""

    verdict: BuyVerdict
    momentum_count: int | None
    trend_gate_hit: bool | None
    evidence: dict[str, Any]


def reconcile(
    verdict: BuyVerdict,
    facts: JudgementFacts | None,
    params: JudgementParams,
    f2_mode: str = F2Mode.OFF,
    f13_mode: str = F2Mode.OFF,
) -> _Reconciled:
    """서버 신호 수로 덮어쓰고, 추세 게이트에 걸리면 점수를 4점으로 묶는다."""
    verdict, f2_record = _server_f2(verdict, facts, params, f2_mode)
    verdict, f13_record = _server_f13(verdict, facts, params, f13_mode)
    hits = None if facts is None else momentum_signals(facts, params)
    gate_hit = None if facts is None else trend_gate(facts, params)
    applied = min(verdict.score, TREND_GATE_MAX_SCORE) if gate_hit else verdict.score
    count = None if hits is None else len(hits)
    model = verdict.momentum_signal_count
    evidence = {
        "fundamental_check": verdict.fundamental_check,
        "momentum": {
            "code": count,
            "model": model,
            "mismatch": count is not None and model is not None and model != count,
            "signals": [] if hits is None else [h.value for h in hits],
        },
        "trend_gate": gate_hit,
        "score": {
            "model": verdict.score,
            "applied": applied,
            "capped": applied != verdict.score,
        },
        "rejection_codes": list(verdict.rejection_codes),
        "unknown_codes": list(verdict.unknown_codes),
        "rejection_code_missing": verdict.decision == "skip"
        and not verdict.rejection_codes,
    }
    if f2_record is not None:
        evidence["fundamental_server"] = f2_record
    if f13_record is not None:
        evidence["fundamental_f13"] = f13_record
    return _Reconciled(_replace(verdict, score=applied), count, gate_hit, evidence)


def _server_f2(
    verdict: BuyVerdict,
    facts: JudgementFacts | None,
    params: JudgementParams,
    mode: str,
) -> tuple[BuyVerdict, dict[str, Any] | None]:
    """ma-industry-f2 §4.1 — shadow 는 기록만, live 는 F2 를 서버 값으로 덮어쓴다."""
    if mode == F2Mode.OFF:
        return verdict, None
    health = facts.health if facts is not None else None
    if health is None:
        return verdict, {"mode": mode, "f2": None, "reason": "판단 사실 없음"}
    f2 = server_f2(health, params.max_debt_ratio_pct)
    llm = ((verdict.fundamental_check or {}).get("F2") or {}).get("result")
    record = {
        "mode": mode,
        "financial": health.financial,
        "basis": health.basis,
        "debt_ratio": None if health.debt_ratio is None else str(health.debt_ratio),
        "threshold": plain_number(params.max_debt_ratio_pct),
        "period": health.period,
        "f2": f2.result,
        "reason": f2.reason,
        "llm_f2": llm,
        "mismatch": llm is not None and llm != f2.result,
    }
    if mode != F2Mode.LIVE:
        return verdict, record
    check = {**(verdict.fundamental_check or {})}
    check["F2"] = {"result": f2.result, "note": f"서버 판정 — {f2.reason}"}
    return _replace(verdict, fundamental_check=check), record


def _server_f13(
    verdict: BuyVerdict,
    facts: JudgementFacts | None,
    params: JudgementParams,
    mode: str,
) -> tuple[BuyVerdict, dict[str, Any] | None]:
    """ma-server-f1-f3 §2.1 — F2 와 같은 순서: shadow 기록만, live F1·F3 덮어쓰기."""
    if mode == F2Mode.OFF:
        return verdict, None
    earnings = facts.earnings if facts is not None else None
    if earnings is None:
        return verdict, {
            "mode": mode,
            "f1": None,
            "f3": None,
            "reason": "손익 사실 없음",
        }
    try:
        f1 = server_f1(earnings)
        f3 = server_f3(earnings, params.min_roe_pct)
        roe = annual_roe(earnings)
    except Exception as exc:  # noqa: BLE001 — 판정 실패는 기록만, LLM 값 유지 (FR-11)
        return verdict, {"mode": mode, "error": type(exc).__name__}
    check = verdict.fundamental_check or {}
    record = _f13_record(mode, earnings.financial, check, f1, f3, roe, params)
    if mode != F2Mode.LIVE:
        return verdict, record
    merged = {**check}
    for key, server in (("F1", f1), ("F3", f3)):
        merged[key] = {"result": server.result, "note": f"서버 판정 — {server.reason}"}
    return _replace(verdict, fundamental_check=merged), record


def _f13_record(
    mode: str,
    financial: bool,
    check: dict[str, Any],
    f1: ServerCheck,
    f3: ServerCheck,
    roe: Decimal | None,
    params: JudgementParams,
) -> dict[str, Any]:
    """§3.5 gate.fundamental_f13 — 서버 값·근거·LLM 값·불일치 (Analysis G-1 분리)."""
    return {
        "mode": mode,
        "financial": financial,
        "f1": _f13_item(f1, check, "F1"),
        "f3": {
            **_f13_item(f3, check, "F3"),
            "basis": f3.basis,
            "roe": None if roe is None else str(roe),
            "threshold": plain_number(params.min_roe_pct),
        },
        "error": None,
    }


def _f13_item(server: ServerCheck, check: dict[str, Any], key: str) -> dict[str, Any]:
    llm = (check.get(key) or {}).get("result")
    return {
        "result": server.result,
        "reason": server.reason,
        "llm": llm,
        "mismatch": llm is not None and llm != server.result,
    }


def sector_check(
    sector: SectorInfo | None, held: list[Position], setting: MarketAnalysisSetting
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """(진입 규칙 사유, gate JSON 기록).

    섹터를 모르면 막지 않고 SECTOR_UNKNOWN 만 남긴다.
    """
    known = sector if sector is not None else SectorInfo.unknown()
    names = [p.sector for p in held]
    reasons = SectorConcentrationPolicy.check(known, names, setting)
    # Design Ref: sector-broad-overlap §4.1 — 정책과 같은 겹침 계산으로 기록한다
    overlap = overlapping_holdings(known.name, names)
    record = {
        "name": known.name,
        "held_same": sum(overlap.values()),
        "overlap": overlap,
        "reasons": list(reasons) if known.name else ["SECTOR_UNKNOWN"],
    }
    # ma-finance-sector-split §3.4 — 재분류했을 때만 근거를 남긴다(이전 기록 모양 유지)
    if known.refined_from is not None:
        record["refined_from"] = known.refined_from
        record["rule"] = known.rule
    return reasons, record


def verdict_reason(verdict: BuyVerdict) -> str | None:
    """미진입 코드를 앞에 둔 사유 문자열 (SC-5)."""
    codes = ",".join(verdict.rejection_codes)
    if codes and verdict.skip_reason:
        return f"{codes}: {verdict.skip_reason}"
    return codes or verdict.skip_reason


# ── 진입부 묶음 (Design Ref: ma-high-position §2.2) ─────────────────────────


@dataclass(frozen=True)
class _EntryInput:
    """진입부가 받는 재료 — 판단 결과와 판단 전에 끝낸 조회."""

    target: AnalysisTarget
    checked: _Reconciled
    base: DecisionDraft
    setting: MarketAnalysisSetting
    regime: Regime
    request_id: str
    level_input: _LevelInput
    reentry: ReentryCheck
    recall: JournalRecallCheck
    target_closes: Closes
    smart_net_5d: int | None
    level_bars: Sequence[LevelBar]


@dataclass(frozen=True)
class _Checks:
    """판단 시점 게이트 묶음 — 게이트를 더할 때 여기에 넣는다.

    사유 순서와 기록 키 순서는 저장 형식이다 (test_buy_entry_stages R1·R2).
    """

    reentry: ReentryCheck
    fund: FundamentalGateCheck
    recall: JournalRecallCheck
    dist: DistributionCheck
    xc: ExtraConfirmationCheck
    corr: CorrelationCheck = CorrelationCheck()
    high: HighPositionCheck = HighPositionCheck()

    @property
    def reasons(self) -> tuple[str, ...]:
        """진입을 막는 사유 (live 만). 매매일지는 기록만 하므로 없다."""
        return (
            *self.reentry.reasons,
            *self.fund.reasons,
            *self.corr.reasons,
            *self.dist.reasons,
            *self.xc.reasons,
            *self.high.reasons,
        )

    def gate(self) -> dict[str, Any]:
        return {
            **self.reentry.gate(),
            **self.fund.gate(),
            **self.recall.gate(),
            **self.corr.gate(),
            **self.dist.gate(),
            **self.xc.gate(),
            **self.high.gate(),
        }


@dataclass(frozen=True)
class _EntryState:
    """단계마다 채워지는 판정 재료 — 시세·보유는 잠금 안에서 채운다."""

    checks: _Checks
    macro: MacroAdjustment | None
    legacy: MacroAdjustment | None
    held: list[Position]
    price: Decimal | None = None
    levels: dict | None = None


@dataclass(frozen=True)
class _Decided:
    draft: DecisionDraft
    verdict: BuyVerdict
    """가격 후보가 채운 뒤의 판단 (채우지 않았으면 원래 판단)."""
    gate: GateResult
    adjustment: int
    """게이트에 실제로 쓴 브리프 보정 (live 가 아니면 0)."""


def _entry_draft(e: _EntryInput) -> DecisionDraft:
    verdict, sector = e.checked.verdict, e.target.sector
    return _replace(
        e.base,
        score=verdict.score,
        target_price=verdict.target_price,
        stop_loss=verdict.stop_loss,
        investment_period=verdict.investment_period,
        sector=sector.name if sector else None,
        sector_code=sector.code if sector and sector.name else None,
        rationale=verdict.rationale[:RATIONALE_MAX] or None,
    )


class BuyJudgement:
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
        self._journals = journals
        # ma-correlation-guard §3.5 — 보유 종목 일봉 회차 캐시 (조회는 기존 도구)
        self._held_bars = HeldBarsCache(tools, logger)
        self._entry_lock = asyncio.Lock()

    async def __call__(
        self,
        target: AnalysisTarget,
        result: Any,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> JudgeCost:
        regime = Regime(target.regime) if target.regime else Regime.NEUTRAL
        base = DecisionDraft(
            kind="buy",
            symbol=target.symbol,
            name=target.name,
            decision="skip",
            created_at=self._now_utc(),
            report_id=result.report_id,
            regime=regime.value,
            provisional=target.provisional,
        )
        if not result.strategy or not result.summary:
            await self._record(
                base, skip_reason="REPORT_INCOMPLETE", request_id=request_id
            )
            return _NO_COST
        agent_id = (await self._roles.get_all(request_id)).get(AgentRole.BUY_JUDGE)
        if not agent_id:
            await self._record(base, skip_reason="ROLE_UNMAPPED", request_id=request_id)
            return _NO_COST

        principles = await active_principles(
            self._principles,
            scope="buy",
            setting=setting,
            logger=self._logger,
            request_id=request_id,
        )
        held = await self._positions.open_positions(request_id)
        exits = await self._recent_exits(
            target.symbol, base.created_at, setting, request_id
        )
        recall = await self._recall(target, setting, request_id)
        await self._warm_held_bars(target, held, setting, request_id)
        outcome = await self._runner.run(
            agent_id=agent_id,
            query=(
                f"{target.name}({target.symbol}) 매수 판단 — "
                "지침의 JSON 코드블록 하나로만 답하라."
            ),
            reference_context=self._context(
                target, result, setting, regime, held, principles, exits, recall.block
            ),
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
            grounding=AgentRole.BUY_JUDGE in AgentRole.grounding_roles(),
        )
        cost: JudgeCost = (outcome.tokens, outcome.cost_usd)
        base = _replace(
            base,
            run_id=outcome.run_id,
            principles_used=tuple(p.id for p in principles),
        )
        if outcome.failed:
            await self._record(
                base,
                skip_reason=f"JUDGE_FAILED: {outcome.error}",
                request_id=request_id,
            )
            return cost
        verdict, _mode = await parse_buy(
            outcome.answer, self._extractor, request_id=request_id
        )
        if verdict is None:
            await self._record(
                _replace(base, rationale=outcome.answer[:RATIONALE_MAX] or None),
                skip_reason="PARSE_FAILED",
                request_id=request_id,
            )
            return cost
        checked = reconcile(
            verdict,
            getattr(result, "facts", None),
            judgement_params(setting),
            setting.industry_f2_mode,
            setting.fundamental_server_mode,
        )
        await self._gate_and_enter(
            _EntryInput(
                target=target,
                checked=checked,
                base=base,
                setting=setting,
                regime=regime,
                request_id=request_id,
                level_input=_level_input(target, result),
                reentry=check_reentry(exits, setting, base.created_at),
                recall=recall,
                target_closes=getattr(result, "daily_closes", ()),
                smart_net_5d=_smart_net_5d(result),
                level_bars=getattr(result, "level_bars", ()),
            )
        )
        return cost

    async def _gate_and_enter(self, e: _EntryInput) -> None:
        """단계 순서: 잠금 전 판정 → 시세 → 게이트 → 진입 (ma-high-position §2.1).

        보유 조회부터 포지션 연결까지 잠금 안에 둔다 — 마지막 슬롯을 두 번 쓰지 않게.
        """
        state = self._pre_checks(e)
        draft = _entry_draft(e)
        async with self._entry_lock:
            state = await self._quote_stage(e, state)
            if state.price is None:
                await self._record_no_quote(e, state, draft)
                return
            decided = self._decide_gate(e, state, state.price, draft)
            if not decided.gate.passed:
                await self._record(
                    decided.draft,
                    skip_reason=_join(
                        verdict_reason(decided.verdict),
                        "GATE: " + ", ".join(decided.gate.reasons),
                    ),
                    request_id=e.request_id,
                )
                return
            position_id = await self._enter(e, decided, state.price)
        self._logger.info(
            "market_analysis position opened",
            request_id=e.request_id,
            symbol=e.target.symbol,
            position_id=position_id,
        )

    def _pre_checks(self, e: _EntryInput) -> _EntryState:
        """① 시세가 필요 없는 판정."""
        # macro-sector-brief §3.3 — 보정은 off 가 아니면 늘 계산해 기록한다
        macro = _macro_adjustment(e.target, e.checked, e.setting)
        legacy = _macro_adjustment(e.target, e.checked, e.setting, legacy=True)
        checks = _Checks(
            reentry=e.reentry,
            fund=check_fundamental_gate(
                e.checked.verdict.fundamental_check, e.regime, e.setting
            ),
            recall=e.recall,
            dist=self._distribution(e.target, e.setting, e.request_id),
            # ma-extra-confirmation §2.1 — 브리프 보정 코드와 5일 누적 순매수로 판정
            xc=self._extra_confirmation(
                e.regime, e.smart_net_5d, macro, e.setting, e.request_id
            ),
        )
        return _EntryState(checks=checks, macro=macro, legacy=legacy, held=[])

    async def _quote_stage(self, e: _EntryInput, state: _EntryState) -> _EntryState:
        """② 보유 → 동반 등락 → 시세 → 고점 대비 위치·가격 진단 (잠금 안)."""
        held = await self._positions.open_positions(e.request_id)
        corr = await self._correlation(
            e.target, e.target_closes, held, e.setting, e.request_id
        )
        quote = await self._tools.call(
            source=ToolSource.KIS,
            server_id=e.setting.kis_server_id or "",
            tool="get_quote",
            args={"symbol": e.target.symbol},
            run_as_user_id=e.setting.run_as_user_id or "",
            request_id=e.request_id,
        )
        price = None if quote.is_error else quote_price(quote.payload)
        return _replace(
            state,
            checks=_replace(
                state.checks, corr=corr, high=self._high_position(e, price)
            ),
            held=held,
            price=price,
            levels=self._levels(
                e.checked.verdict,
                price,
                e.setting,
                e.regime,
                e.level_input,
                e.request_id,
            ),
        )

    async def _record_no_quote(
        self, e: _EntryInput, state: _EntryState, draft: DecisionDraft
    ) -> None:
        """Check M-3: 시세가 없어도 재검증 기록(F1~F4·신호 수·점수 상한)은 남긴다."""
        verdict = e.checked.verdict
        _, sector_record = sector_check(e.target.sector, state.held, e.setting)
        gate = {
            **e.checked.evidence,
            "sector": sector_record,
            **state.checks.gate(),
            **_macro_gate(
                state.macro, e.setting, verdict.score, e.regime, legacy=state.legacy
            ),
            "levels": state.levels,
        }
        await self._record(
            _replace(draft, gate=gate),
            skip_reason=_join(verdict_reason(verdict), "QUOTE_UNAVAILABLE"),
            request_id=e.request_id,
        )

    def _decide_gate(
        self, e: _EntryInput, state: _EntryState, price: Decimal, draft: DecisionDraft
    ) -> _Decided:
        """③ 가격 후보 → 진입 게이트 → 기록."""
        sector_reasons, sector_record = sector_check(
            e.target.sector, state.held, e.setting
        )
        args = _gate_args(e, state, price, sector_reasons)
        macro = state.macro
        # Plan SC-3: shadow 면 실제 게이트는 보정 0 — 결과가 브리프 없을 때와 같다
        live = macro.value if macro and e.setting.macro_mode == BriefMode.LIVE else 0
        # ma-missing-price-levels §2.2 — live 면 비운 쪽을 서버 후보로 채워 판정한다
        lc = self._level_candidates(
            e.checked.verdict,
            price,
            e.level_bars,
            e.setting,
            lambda v: EntryGatePolicy.check(v, **args, score_adjustment=live),
            e.request_id,
        )
        final = {**args, "extra_reasons": (*args["extra_reasons"], *lc.reasons)}
        gate = EntryGatePolicy.check(lc.verdict, **final, score_adjustment=live)
        would = None
        if macro:
            would = EntryGatePolicy.check(
                lc.verdict, **final, score_adjustment=macro.value
            ).passed
        record = _gate_record(e, state, lc, gate, would, sector_record)
        draft = _replace(
            draft,
            target_price=lc.verdict.target_price,
            stop_loss=lc.verdict.stop_loss,
            gate=record,
            price_at_decision=price,
        )
        return _Decided(draft, lc.verdict, gate, live)

    async def _enter(self, e: _EntryInput, decided: _Decided, price: Decimal) -> int:
        """④ 비중 → 판단 기록 → 포지션 → 연결. 포지션 실패는 판단을 되돌린다."""
        # ma-position-sizing §2.2 — 게이트 통과 뒤 비중 (shadow 는 기록만)
        draft, weight = self._sized(
            decided.draft,
            decided.verdict.score,
            decided.adjustment,
            e.regime,
            e.setting,
            e.target,
            e.request_id,
        )
        decision_id = await self._decisions.add(
            _replace(draft, decision="enter"), e.request_id
        )
        try:
            position_id = await self._open_position(
                e, decided, draft.sector, price, decision_id, weight
            )
        except Exception as exc:
            # 중간 점검 M3: 포지션 없는 enter 판단을 남기지 않는다
            await self._decisions.mark_entry_failed(
                decision_id=decision_id,
                reason=f"ENTRY_FAILED: {str(exc)[:300]}",
                request_id=e.request_id,
            )
            raise
        await self._decisions.link_position(
            decision_id=decision_id, position_id=position_id, request_id=e.request_id
        )
        return position_id

    async def _open_position(
        self,
        e: _EntryInput,
        decided: _Decided,
        sector_name: str | None,
        price: Decimal,
        decision_id: int,
        weight: Decimal,
    ) -> int:
        """Plan SC-4 재료: 진입가 = 판단 시점 현재가, 목표·손절 = 게이트를 통과한 값."""
        sector, verdict = e.target.sector, decided.verdict
        return await self._positions.open_position(
            symbol=e.target.symbol,
            name=e.target.name,
            sector=sector_name,
            sector_code=decided.draft.sector_code,
            sector_source=sector.source if sector and sector.name else None,
            entry_price=price,
            entry_at=self._now_utc(),
            target_price=verdict.target_price or price,
            stop_loss=verdict.stop_loss or price,
            buy_decision_id=decision_id,
            request_id=e.request_id,
            slot_weight=weight,
        )

    def _sized(
        self,
        draft: DecisionDraft,
        score: int,
        adjustment: int,
        regime: Regime,
        setting: MarketAnalysisSetting,
        target: AnalysisTarget,
        request_id: str,
    ) -> tuple[DecisionDraft, Decimal]:
        """ma-position-sizing §2.2 — gate.sizing 기록과 실제 진입 비중.

        점수는 게이트가 쓴 보정 점수다. 실패는 진입을 막지 않는다(Plan FR-10).
        """
        mode = setting.position_sizing_mode
        if mode == SizingMode.OFF:
            return draft, FULL_WEIGHT
        try:
            result = decide_slot_weight(
                regime=regime,
                score=effective_score(score, adjustment),
                setting=setting,
            )
        except Exception as e:
            self._logger.warning(
                "market_analysis sizing failed",
                exception=e,
                request_id=request_id,
                symbol=target.symbol,
            )
            error = {"mode": mode, "error": type(e).__name__}
            return _with_gate(draft, "sizing", error), FULL_WEIGHT
        record = sizing_record(result, mode, margin=setting.sizing_score_margin)
        return _with_gate(draft, "sizing", record), applied_weight(result, mode)

    def _context(
        self,
        target: AnalysisTarget,
        result: Any,
        setting: MarketAnalysisSetting,
        regime: Regime,
        held: list[Position],
        principles: list[ActivePrinciple],
        exits: list[RecentExit] | None = None,
        recall_block: str = "",
    ) -> str:
        header = result.header.render() if result.header is not None else ""
        criteria = render_criteria(
            setting,
            regime,
            getattr(result, "facts", None),
            target.sector,
            held=[p.sector for p in held],
            params=judgement_params(setting),
        )
        history = render_exit_history(
            exits, judgement_params(setting).reentry_cooldown_days
        )
        parts = [
            criteria,
            history,
            recall_block,
            f"[리포트 요약]\n{result.summary[:SUMMARY_MAX]}",
            f"[투자 시나리오]\n{result.strategy[:STRATEGY_MAX]}",
            _fundamentals_block(getattr(result, "fundamentals", None)),
            _technical_block(getattr(result, "technical", None)),
            header,
            target.market_context,
            render_account(held, setting),
            render_principles(principles),
        ]
        return "\n\n".join(p for p in parts if p)

    async def _recall(
        self,
        target: AnalysisTarget,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> JournalRecallCheck:
        """ma-journal-recall §2.1 — 판단마다 저널 후보 1회 조회 (고르기·모드는 응용)."""
        if not recall_enabled(self._journals, setting):
            return JournalRecallCheck()
        assert self._journals is not None
        cases = await load_cases(self._journals, self._logger, request_id)
        sector = target.sector.name if target.sector else None
        return check_journal_recall(
            cases,
            symbol=target.symbol,
            sector=sector,
            # Analysis G-5 — 체제 없음은 None 그대로(neutral 매칭 안 함, 매도와 같게)
            regime=target.regime or None,
            setting=setting,
        )

    def _distribution(
        self,
        target: AnalysisTarget,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> DistributionCheck:
        """ma-distribution-days §6 — 판정 예외여도 기록은 남긴다(막지 않음)."""
        try:
            return check_distribution(target, setting)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis distribution check failed",
                exception=e,
                request_id=request_id,
                symbol=target.symbol,
            )
            return dist_failed_check(target, setting)

    def _extra_confirmation(
        self,
        regime: Regime,
        smart_net_5d: int | None,
        macro: MacroAdjustment | None,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> ExtraConfirmationCheck:
        """ma-extra-confirmation §6 — 판정 예외여도 기록은 남긴다(막지 않음)."""
        codes = None if macro is None else [str(c) for c in macro.codes]
        try:
            return check_extra_confirmation(regime.value, smart_net_5d, codes, setting)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis extra confirmation check failed",
                exception=e,
                request_id=request_id,
            )
            return xc_failed_check(regime.value, setting)

    def _high_position(
        self, e: _EntryInput, price: Decimal | None
    ) -> HighPositionCheck:
        """ma-high-position §6 — 판정 예외여도 기록은 남긴다(막지 않음)."""
        facts, regime = e.level_input.facts, e.regime.value
        try:
            return check_high_position(
                regime,
                price,
                facts.high_n if facts else None,
                facts.high_n_bars if facts else None,
                e.setting,
            )
        except Exception as exc:  # noqa: BLE001
            self._logger.warning(
                "market_analysis high position check failed",
                exception=exc,
                request_id=e.request_id,
                symbol=e.target.symbol,
            )
            return high_failed_check(regime, e.setting)

    def _level_candidates(
        self,
        verdict: BuyVerdict,
        price: Decimal,
        bars: Sequence[LevelBar],
        setting: MarketAnalysisSetting,
        gate_fn: Callable[[BuyVerdict], GateResult],
        request_id: str,
    ) -> LevelCandidatesCheck:
        """ma-missing-price-levels §6 — 계산 예외여도 판단 기록은 남긴다."""
        try:
            return check_level_candidates(verdict, price, bars, setting, gate_fn)
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis level candidates check failed",
                exception=e,
                request_id=request_id,
            )
            return lc_failed_check(verdict, setting)

    async def _correlation(
        self,
        target: AnalysisTarget,
        target_closes: Closes,
        held: list[Position],
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> CorrelationCheck:
        """Analysis G-1 — 판정이 예외로 끝나도 판단 기록은 남긴다(막지 않음)."""
        try:
            return await check_correlation(
                target_closes,
                target.symbol,
                held,
                self._held_bars,
                setting,
                target.round_id,
                request_id,
            )
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "market_analysis correlation check failed",
                exception=e,
                request_id=request_id,
            )
            return failed_check(setting)

    async def _warm_held_bars(
        self,
        target: AnalysisTarget,
        held: list[Position],
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> None:
        """ma-correlation-guard §2.1 — 보유 일봉을 미리 채워 잠금 안 조회를 줄인다."""
        symbols = held_symbols(held, target.symbol)
        if symbols and correlation_mode(setting) is not CorrelationMode.OFF:
            await self._held_bars.get(target.round_id, symbols, setting, request_id)

    async def _recent_exits(
        self,
        symbol: str,
        now: datetime,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> list[RecentExit] | None:
        """ma-reentry-guard §6 — 조회 실패는 None (판단은 계속, 판정하지 않음)."""
        days = judgement_params(setting).reentry_cooldown_days
        try:
            return await self._positions.recent_exits(
                symbol=symbol,
                since=now - timedelta(days=days),
                request_id=request_id,
            )
        except Exception as e:  # noqa: BLE001 — 이력 조회가 판단을 막지 않는다
            self._logger.warning(
                "market_analysis recent exits lookup failed",
                exception=e,
                symbol=symbol,
                request_id=request_id,
            )
            return None

    def _levels(
        self,
        verdict: BuyVerdict,
        price: Decimal | None,
        setting: MarketAnalysisSetting,
        regime: Regime,
        level_input: _LevelInput | None,
        request_id: str,
    ) -> dict | None:
        """ma-entry-gate-diagnostics §3.2 — 판정과 무관한 shadow 진단.

        실패해도 기록은 남긴다(levels=None).
        """
        li = level_input or _LevelInput(None, None, None)
        facts = li.facts
        try:
            # analysis M-1 — 재료 판독도 try 안에서 (판독 실패가 기록을 막지 않게)
            material = read_material(li.technical)
            return diagnose_levels(
                target=verdict.target_price,
                stop=verdict.stop_loss,
                price=price,
                min_rr=setting.price_limits(regime.value).min_rr,  # §5.3
                high_n=facts.high_n if facts else None,
                high_n_bars=facts.high_n_bars if facts else None,
                near_high_pct=facts.near_high_pct if facts else None,
                near_high_threshold=judgement_params(setting).near_high_pct,
                material=material,
            )
        except Exception as e:  # noqa: BLE001 — 진단 실패가 판단 기록을 막지 않는다
            self._logger.warning(
                "market_analysis level diagnosis failed",
                exception=e,
                symbol=li.symbol,
                request_id=request_id,
            )
            return None

    async def _record(
        self, draft: DecisionDraft, *, skip_reason: str, request_id: str
    ) -> None:
        await self._decisions.add(
            _replace(draft, decision="skip", skip_reason=skip_reason[:1000]), request_id
        )


def _smart_net_5d(result: Any) -> int | None:
    facts = getattr(result, "facts", None)
    return None if facts is None else facts.smart_net_5d


def _macro_adjustment(
    target: AnalysisTarget,
    checked: _Reconciled,
    setting: MarketAnalysisSetting,
    *,
    legacy: bool = False,
) -> MacroAdjustment | None:
    """시장 브리프 보정 (macro-sector-brief §3.2). 모드 off 면 None(기록 안 함).

    legacy 면 high 검증 이전 규칙 결과 — 기록만 한다 (macro-brief-high-scope FR-08).
    """
    if setting.macro_mode == BriefMode.OFF:
        return None
    policy = MacroAdjustmentPolicy.legacy if legacy else MacroAdjustmentPolicy.decide
    return policy(
        target.sector,
        target.brief,
        top_n=setting.macro_top_n,
        bottom_n=setting.macro_bottom_n,
        trend_gate_hit=checked.trend_gate_hit,
    )


def _gate_args(
    e: _EntryInput, state: _EntryState, price: Decimal, sector_reasons: Any
) -> dict[str, Any]:
    """EntryGatePolicy.check 인자 — 실제 판정과 가정 판정이 같은 값을 쓴다."""
    return dict(
        price=price,
        regime=e.regime,
        setting=e.setting,
        open_positions=len(state.held),
        already_held=any(p.symbol == e.target.symbol for p in state.held),
        provisional=e.target.provisional,
        momentum_count=e.checked.momentum_count,
        trend_gate_hit=e.checked.trend_gate_hit,
        sector_reasons=sector_reasons,
        extra_reasons=state.checks.reasons,
    )


def _gate_record(
    e: _EntryInput,
    state: _EntryState,
    lc: LevelCandidatesCheck,
    gate: GateResult,
    would_pass: bool | None,
    sector_record: dict[str, Any],
) -> dict[str, Any]:
    """ma_decision.gate — 키 순서는 저장 형식이다 (test_buy_entry_stages R1)."""
    return {
        **gate.to_dict(),
        **e.checked.evidence,
        "sector": sector_record,
        **state.checks.gate(),
        **lc.gate(),
        **_macro_gate(
            state.macro,
            e.setting,
            lc.verdict.score,
            e.regime,
            would_pass,
            gate.passed,
            legacy=state.legacy,
        ),
        "levels": state.levels,
    }


def _macro_gate(
    macro: MacroAdjustment | None,
    setting: MarketAnalysisSetting,
    score: int,
    regime: Regime,
    would_pass: bool | None = None,
    actual_pass: bool | None = None,
    *,
    legacy: MacroAdjustment | None = None,
) -> dict[str, Any]:
    """ma_decision.gate 의 macro 키 (design §3.5). 시세가 없으면 통과 여부는 None.

    legacy: 기존 규칙 결과 {value, codes} — 판정에는 쓰지 않는다 (Plan SC-3).
    """
    if macro is None:
        return {}
    old = (
        {}
        if legacy is None
        else {
            "legacy": {"value": legacy.value, "codes": [str(c) for c in legacy.codes]}
        }
    )
    return {
        "macro": {
            "mode": setting.macro_mode,
            **macro.to_dict(),
            **old,
            "score": score,
            "effective_score": effective_score(score, macro.value),
            "min_score": setting.min_score(regime.value),
            "would_pass": would_pass,
            "actual_pass": actual_pass,
        }
    }


def _fundamentals_block(text: str | None) -> str:
    """재무 확인(F1~F4) 재료 — 재무·기업 섹션 본문. 없으면 데이터 없음."""
    return f"[재무·기업 섹션 — 재무 확인 재료]\n{text or '데이터 없음'}"


@dataclass(frozen=True)
class _LevelInput:
    """가격 조건 진단 재료 — 판단이 받은 기술적 분석 섹션과 판단 사실."""

    technical: Any
    facts: JudgementFacts | None
    symbol: str | None


def _level_input(target: AnalysisTarget, result: Any) -> _LevelInput:
    return _LevelInput(
        technical=getattr(result, "technical", None),
        facts=getattr(result, "facts", None),
        symbol=target.symbol,
    )


def _technical_block(text: str | None) -> str:
    """손절가·목표가 재료 — 기술적 분석 섹션의 지지·저항. 없으면 데이터 없음."""
    return f"[기술적 분석 섹션 — 가격 수준 재료]\n{text or '데이터 없음'}"


def _join(first: str | None, second: str) -> str:
    return f"{first} · {second}" if first else second


def _with_gate(draft: DecisionDraft, key: str, value: dict[str, Any]) -> DecisionDraft:
    return _replace(draft, gate={**(draft.gate or {}), key: value})
