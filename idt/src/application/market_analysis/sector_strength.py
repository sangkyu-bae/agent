"""업종 강도 수집 — 코스피·코스닥 전 업종 지수 + 시장 지수 → 시장별 강도표.

Design Ref: macro-sector-brief §2.1, §3.1, §6.
- 회차마다 한 번. 업종 지수 46개 + 시장 지수 2개를 동시 호출 상한 안에서 조회한다.
- 업종 하나가 실패해도 나머지로 계속한다 — 실패 업종은 순위에서 빠지고 상태가 남는다.
- 받은 봉(ToolOutcome)은 지수 코드별로 돌려준다.
  같은 회차의 종목 분석이 다시 조회하지 않게.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from src.application.market_analysis.evidence import BOARD_INDEXES, INDEX_BARS
from src.application.market_analysis.ports import MarketTools
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import SectorStrength, SectorStrengthPolicy
from src.domain.market_analysis.runtime import ToolOutcome, ToolSource
from src.domain.market_analysis.sector import SECTOR_INDEX_CODES
from src.domain.market_analysis.setting import MarketAnalysisSetting

INDEX_CONCURRENCY = 12
"""KIS 호출 한도를 넘지 않게 지수 조회를 동시에 몇 개까지 보낼지.

실측: 8 일 때 48회 15.7초 → 12 (브리프 단계 60초 안쪽으로)."""


@dataclass(frozen=True)
class StrengthSnapshot:
    rows: tuple[SectorStrength, ...] = ()
    board_change: dict[str, Decimal | None] = field(default_factory=dict)
    provisional: bool = False
    index_bars: dict[str, ToolOutcome] = field(default_factory=dict)
    """지수 코드('0013', 'KOSPI' …) → 조회 결과. 종목 분석 사전 수집이 재사용한다."""


@dataclass(frozen=True)
class _Series:
    closes: list[Decimal]
    provisional: bool
    status: EvidenceStatus


def _series(outcome: ToolOutcome) -> _Series:
    if outcome.is_error:
        return _Series([], False, EvidenceStatus.SOURCE_UNAVAILABLE)
    bars = outcome.payload.get("bars") if isinstance(outcome.payload, dict) else None
    rows = [b for b in bars if isinstance(b, dict)] if isinstance(bars, list) else []
    closes: list[Decimal] = []
    for bar in rows:
        try:
            closes.append(Decimal(str(bar.get("close"))))
        except (InvalidOperation, ValueError):
            return _Series([], False, EvidenceStatus.NOT_IN_INPUT)
    provisional = bool(rows and rows[-1].get("provisional"))
    status = EvidenceStatus.PROVISIONAL if provisional else EvidenceStatus.OK
    return _Series(
        closes, provisional, status if closes else EvidenceStatus.NOT_IN_INPUT
    )


def _row(
    board: str,
    sector: str,
    code: str,
    series: _Series,
    board_change: Decimal | None,
    bars: int,
) -> SectorStrength:
    change = SectorStrengthPolicy.change(series.closes, bars)
    status = series.status
    if change is None and status is not EvidenceStatus.SOURCE_UNAVAILABLE:
        status = EvidenceStatus.NOT_IN_INPUT
    rel = None if change is None or board_change is None else change - board_change
    return SectorStrength(
        board=board,
        sector=sector,
        code=code,
        change_pct=change,
        rel_pct=rel,
        rank=None,
        status=status,
    )


class SectorStrengthService:
    def __init__(
        self,
        *,
        tools: MarketTools,
        logger: LoggerInterface,
        concurrency: int = INDEX_CONCURRENCY,
    ) -> None:
        self._tools = tools
        self._logger = logger
        self._slots = max(1, concurrency)

    async def collect(
        self, setting: MarketAnalysisSetting, *, request_id: str
    ) -> StrengthSnapshot:
        if not setting.kis_server_id:
            return StrengthSnapshot()
        bars = setting.macro_bars
        outcomes = await self._fetch(setting, max(INDEX_BARS, bars + 1), request_id)
        series = {code: _series(o) for code, o in outcomes.items()}
        board_change = {
            board: SectorStrengthPolicy.change(series[index].closes, bars)
            for board, index in BOARD_INDEXES.items()
        }
        rows = [
            _row(board, name, code, series[code], board_change[board], bars)
            for board, codes in SECTOR_INDEX_CODES.items()
            for name, code in codes.items()
        ]
        failed = sum(1 for r in rows if r.change_pct is None)
        if failed:
            self._logger.warning(
                "market_analysis sector strength partial",
                request_id=request_id,
                failed=failed,
                total=len(rows),
            )
        return StrengthSnapshot(
            rows=tuple(SectorStrengthPolicy.rank(rows, setting.macro_basis)),
            board_change=board_change,
            provisional=any(s.provisional for s in series.values()),
            index_bars=outcomes,
        )

    async def _fetch(
        self, setting: MarketAnalysisSetting, limit: int, request_id: str
    ) -> dict[str, ToolOutcome]:
        codes = [*BOARD_INDEXES.values()] + [
            code for codes in SECTOR_INDEX_CODES.values() for code in codes.values()
        ]
        slots = asyncio.Semaphore(self._slots)

        async def one(code: str) -> ToolOutcome:
            async with slots:
                return await self._tools.call(
                    source=ToolSource.KIS,
                    server_id=setting.kis_server_id or "",
                    tool="get_index_history",
                    args={"index": code, "interval": "D", "limit": limit},
                    run_as_user_id=setting.run_as_user_id or "",
                    request_id=request_id,
                )

        results = await asyncio.gather(*(one(c) for c in codes))
        return dict(zip(codes, results, strict=True))


_BASIS_TEXT = {"median": "중앙값 대비", "market": "시장 대비"}
_BASIS_TITLE = {"median": "업종 중앙값 대비", "market": "시장 지수 대비"}


def describe(snapshot: StrengthSnapshot, bars: int, basis: str = "market") -> str:
    """참고 자료용 강도표 — 순위 기준(basis) 값으로 시장별 순위 순.

    Check I-1: 화면·보정과 같은 기준 값을 인용하게 한다. 순위 없는 업종은 뒤에.
    """
    title = _BASIS_TITLE.get(basis, basis)
    lines = [f"[업종 강도 — 서버 계산 · {bars}봉 수익률 · {title} %p 순위]"]
    for board, label in (("kospi", "코스피"), ("kosdaq", "코스닥")):
        change = snapshot.board_change.get(board)
        head = f"{change:+}%" if change is not None else "데이터 없음"
        lines.append(f"{label} 시장 {head}")
        rows = [r for r in snapshot.rows if r.board == board]
        rows.sort(key=lambda r: (r.rank is None, r.rank or 0, r.sector))
        lines += [_describe_row(r, basis) for r in rows]
    return "\n".join(lines)


def _describe_row(r: SectorStrength, basis: str) -> str:
    rel = r.rel(basis)
    if r.rank is None or rel is None:
        reason = (
            "순위 제외" if r.change_pct is not None else f"데이터 없음 ({r.status})"
        )
        return f"  -  {r.sector}: {reason}"
    text = _BASIS_TEXT.get(basis, basis)
    return f"  {r.rank:>2}. {r.sector} {r.change_pct:+}% ({text} {rel:+}%p)"
