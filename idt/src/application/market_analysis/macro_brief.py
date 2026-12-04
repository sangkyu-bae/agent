"""시장 브리프 단계 — 회차 ①-1 (체제 계산 직후).

Design Ref: macro-sector-brief §2.1, §6, §11.
강도표(코드) → Perplexity research 1회(서버) → market_brief 역할 실행(도구 없음)
→ JSON 파싱 → 도메인 필터(허용 업종·심각도·검색 원문 날짜) → 저장.
- Plan SC-6: 검색은 서버가 회차당 최대 1회. 에이전트에게 검색 도구를 주지 않는다.
- Plan SC-5: 이 단계의 어떤 실패도 회차를 멈추지 않는다 — 예외·시간 초과는 빈 결과.
- 역할 미매핑이면 검색도 하지 않고 강도표만으로 브리프를 만든다(읽을 에이전트가 없다).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

from src.application.market_analysis.bounded import bounded
from src.application.market_analysis.evidence import RESEARCH_MAX, _body, _clip
from src.application.market_analysis.ports import (
    AgentRunner,
    BriefStore,
    MarketTools,
    RoleAgentStore,
    StructuredExtractor,
)
from src.application.market_analysis.sector_strength import (
    SectorStrengthService,
    StrengthSnapshot,
    describe,
)
from src.application.market_analysis.verdict_parser import BriefModel, parse_brief
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import (
    BriefFilterPolicy,
    BriefMode,
    MarketBrief,
    SectorStrength,
)
from src.domain.market_analysis.runtime import ToolOutcome, ToolSource
from src.domain.market_analysis.sector import KIS_SECTOR_NAMES
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.domain.market_analysis.value_objects import AgentRole

MACRO_TIMEOUT_S = 90
MACRO_GRACE_S = 10
RESEARCH_TEXT_MAX = 12_000
_ZERO = Decimal("0")


@dataclass(frozen=True)
class BriefOutcome:
    brief: MarketBrief | None
    index_bars: dict[str, ToolOutcome] = field(default_factory=dict)
    tokens: int = 0
    cost_usd: Decimal = _ZERO

    @classmethod
    def empty(cls) -> BriefOutcome:
        return cls(brief=None)


@dataclass(frozen=True)
class _Research:
    text: str
    status: EvidenceStatus
    cost_usd: Decimal = _ZERO


@dataclass(frozen=True)
class _Llm:
    model: BriefModel | None
    status: EvidenceStatus
    run_id: str | None = None
    tokens: int = 0
    cost_usd: Decimal = _ZERO


def research_query(trade_date: date) -> str:
    return (
        f"{trade_date:%Y-%m-%d} 한국 증시 업종별 주요 이슈와 리스크 "
        "(금리·환율·정책·수출·원자재·지정학)"
    )


class MacroBriefService:
    def __init__(
        self,
        *,
        strength: SectorStrengthService,
        tools: MarketTools,
        runner: AgentRunner,
        roles: RoleAgentStore,
        briefs: BriefStore,
        extractor: StructuredExtractor | None,
        logger: LoggerInterface,
        timeout_s: float = MACRO_TIMEOUT_S,
        grace_s: float = MACRO_GRACE_S,
    ) -> None:
        self._grace_s = grace_s
        self._strength = strength
        self._tools = tools
        self._runner = runner
        self._roles = roles
        self._briefs = briefs
        self._extractor = extractor
        self._logger = logger
        self._timeout_s = timeout_s

    async def build(
        self,
        *,
        round_id: int,
        trade_date: date,
        setting: MarketAnalysisSetting,
        market_context: str,
        request_id: str,
    ) -> BriefOutcome:
        if setting.macro_mode == BriefMode.OFF:
            return BriefOutcome.empty()
        # ma-round-stall-guard §3.7 — wait_for 는 취소된 작업이 끝날 때까지 기다려
        # 회차 474 에서 브리프 뒤로 넘어가지 않았다. 상한·유예 뒤 반드시 반환한다.
        outcome = await bounded(
            self._build(round_id, trade_date, setting, market_context, request_id),
            limit_s=self._timeout_s,
            grace_s=self._grace_s,
            label=f"brief round={round_id}",
            logger=self._logger,
            request_id=request_id,
        )
        if outcome.ok and outcome.value is not None:
            return outcome.value
        # Plan SC-5: 브리프가 회차를 멈추지 않는다 (bounded 가 이미 경고를 남겼다)
        return BriefOutcome.empty()

    async def _build(
        self,
        round_id: int,
        trade_date: date,
        setting: MarketAnalysisSetting,
        market_context: str,
        request_id: str,
    ) -> BriefOutcome:
        agent_id = (await self._roles.get_all(request_id)).get(AgentRole.MARKET_BRIEF)
        # 실측(2026-11-30) 67초 — 검색은 강도표가 필요 없으므로 지수 조회와 동시에 돈다
        snapshot, research = await asyncio.gather(
            self._strength.collect(setting, request_id=request_id),
            self._research(agent_id, trade_date, setting, request_id),
        )
        llm = await self._llm(
            agent_id, snapshot, research, setting, market_context, request_id
        )
        brief = _brief(round_id, trade_date, setting, snapshot, research, llm)
        brief = await self._save(brief, llm, research, request_id)
        return BriefOutcome(
            brief=brief,
            index_bars=snapshot.index_bars,
            tokens=llm.tokens,
            cost_usd=llm.cost_usd + research.cost_usd,
        )

    async def _research(
        self,
        agent_id: str | None,
        trade_date: date,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> _Research:
        if not agent_id or not setting.perplexity_server_id:
            return _Research("", EvidenceStatus.NOT_REQUESTED)
        outcome = await self._tools.call(
            source=ToolSource.PERPLEXITY,
            server_id=setting.perplexity_server_id,
            tool="research",
            args={
                "query": research_query(trade_date),
                "recency": "day",
                "max_results": RESEARCH_MAX,
            },
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
        if outcome.is_error:
            return _Research("", EvidenceStatus.SOURCE_UNAVAILABLE, outcome.cost_usd)
        text = _clip(_body(outcome), RESEARCH_TEXT_MAX)
        return _Research(text, EvidenceStatus.OK, outcome.cost_usd)

    async def _llm(
        self,
        agent_id: str | None,
        snapshot: StrengthSnapshot,
        research: _Research,
        setting: MarketAnalysisSetting,
        market_context: str,
        request_id: str,
    ) -> _Llm:
        if not agent_id:
            return _Llm(None, EvidenceStatus.NOT_REQUESTED)
        outcome = await self._runner.run(
            agent_id=agent_id,
            query="오늘 회차의 시장 브리프 — 지침의 JSON 코드블록 하나로만 답하라.",
            reference_context=_context(snapshot, research, setting, market_context),
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
            grounding=AgentRole.MARKET_BRIEF in AgentRole.grounding_roles(),
        )
        cost = (outcome.run_id, outcome.tokens, outcome.cost_usd)
        if outcome.failed:
            return _Llm(None, EvidenceStatus.SOURCE_UNAVAILABLE, *cost)
        model = await parse_brief(
            outcome.answer, self._extractor, request_id=request_id
        )
        status = EvidenceStatus.OK if model else EvidenceStatus.SOURCE_UNAVAILABLE
        return _Llm(model, status, *cost)

    async def _save(
        self, brief: MarketBrief, llm: _Llm, research: _Research, request_id: str
    ) -> MarketBrief:
        try:
            brief_id = await self._briefs.save(
                brief,
                run_id=llm.run_id,
                tokens=llm.tokens,
                cost_usd=llm.cost_usd + research.cost_usd,
                request_id=request_id,
                research_text=research.text or None,  # Plan FR-07
            )
        except Exception as e:  # noqa: BLE001 — 저장 실패여도 보정은 이 브리프로 계속
            self._logger.warning(
                "market_analysis brief not saved",
                exception=e,
                request_id=request_id,
                round_id=brief.round_id,
            )
            return brief
        return replace(brief, id=brief_id)


_BOARDS = ("kospi", "kosdaq")


def _pick(row: SectorStrength) -> dict[str, Any]:
    return {
        "sector": row.sector,
        "rank": row.rank,
        "change_pct": None if row.change_pct is None else float(row.change_pct),
        "rel_pct": None if row.rel_pct is None else float(row.rel_pct),
        "rel_median_pct": (
            None if row.rel_median_pct is None else float(row.rel_median_pct)
        ),
    }


def brief_view(
    brief: MarketBrief | None, setting: MarketAnalysisSetting, *, compact: bool
) -> dict[str, Any] | None:
    """회차 상세·대시보드의 brief 객체 (design §4.2).

    상위·하위는 서버가 설정값 N 과 부호 조건으로 고른다.
    화면이 보정 규칙을 다시 구현하지 않게 하려는 것이다.
    compact 면 강도표 전체(strengths)를 뺀다(대시보드 응답 크기).
    """
    if brief is None:
        return None
    view: dict[str, Any] = {
        "id": brief.id,
        "round_id": brief.round_id,
        "trade_date": brief.trade_date.isoformat(),
        "provisional": brief.provisional,
        "bars": brief.bars,
        "basis": str(brief.basis),
        "mode": setting.macro_mode,
        "board_change": {
            k: None if v is None else float(v) for k, v in brief.board_change.items()
        },
        "top": {
            b: [_pick(r) for r in brief.leaders(b, setting.macro_top_n)]
            for b in _BOARDS
        },
        "bottom": {
            b: [_pick(r) for r in brief.laggards(b, setting.macro_bottom_n)]
            for b in _BOARDS
        },
        "ranked": {b: brief.ranked_count(b) for b in _BOARDS},
        "risk_events": [e.to_dict() for e in brief.risk_events],
        "themes": [t.to_dict() for t in brief.themes],
        "summary": brief.summary,
        "llm_status": str(brief.llm_status),
        "research_status": str(brief.research_status),
        "dropped": dict(brief.dropped),
        "downgraded": _downgraded(brief),
    }
    if not compact:
        view["strengths"] = [s.to_dict() for s in brief.strengths]
    return view


def _downgraded(brief: MarketBrief) -> dict[str, int]:
    """high 강등 사유별 건수 — 저장하지 않고 이벤트에서 센다 (design §3.4 O4)."""
    counts: dict[str, int] = {}
    for event in brief.risk_events:
        if event.downgrade:
            counts[event.downgrade] = counts.get(event.downgrade, 0) + 1
    return counts


def _context(
    snapshot: StrengthSnapshot,
    research: _Research,
    setting: MarketAnalysisSetting,
    market_context: str,
) -> str:
    research_block = (
        research.text if research.text else f"데이터 없음 ({research.status})"
    )
    return "\n\n".join(
        [
            market_context or "[시장 체제] 데이터 없음",
            describe(snapshot, setting.macro_bars, setting.macro_basis),
            "[허용 업종명]\n" + " · ".join(sorted(KIS_SECTOR_NAMES)),
            f"[검색 결과 — {research.status}]\n{research_block}",
        ]
    )


def _brief(
    round_id: int,
    trade_date: date,
    setting: MarketAnalysisSetting,
    snapshot: StrengthSnapshot,
    research: _Research,
    llm: _Llm,
) -> MarketBrief:
    model = llm.model
    events, themes, dropped = BriefFilterPolicy.filter(
        [e.model_dump() for e in model.risk_events] if model else [],
        [t.model_dump() for t in model.themes] if model else [],
        trade_date=trade_date,
        research_text=research.text,
    )
    return MarketBrief(
        id=None,
        round_id=round_id,
        trade_date=trade_date,
        provisional=snapshot.provisional,
        bars=setting.macro_bars,
        board_change=dict(snapshot.board_change),
        strengths=snapshot.rows,
        risk_events=events,
        themes=themes,
        summary=(model.summary or None) if model else None,
        llm_status=llm.status,
        research_status=research.status,
        dropped=dropped,
        basis=setting.macro_basis,
    )
