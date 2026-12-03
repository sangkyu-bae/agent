"""비슷한 과거 거래 — 매수·매도 판단 조립 (고르기 규칙은 domain.journal_recall).

Design Ref: ma-journal-recall §3.4·§3.5 — 저널 후보 하나로 참고 자료 블록과 gate 기록을
만든다. 블록은 사실만 담고 지시 문장은 넣지 않는다(규칙은 활성 원칙이 맡는다).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from src.application.market_analysis.ports import JournalRecallReader
from src.application.market_analysis.regime import REGIME_LABELS
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.journal_recall import (
    JournalCase,
    PickedCase,
    RecallMode,
    pick_cases,
)
from src.domain.market_analysis.reentry import EXIT_LABELS, kst_day
from src.domain.market_analysis.setting import MarketAnalysisSetting

LOOKUP_FAILED = "저널 조회 실패"
RECALL_CANDIDATES = 50
HEAD = "[비슷한 과거 거래 — 청산 저널 요약. 참고 사례]"
ONE_LINE_MAX = 120
LESSON_MAX = 80
LESSONS = 2
_MATCH_TEXT = {
    "same_symbol": "같은 종목",
    "same_sector": "같은 섹터",
    "same_regime": "같은 체제",
}
_CENT = Decimal("0.01")
_NONE = "—"


def recall_enabled(
    reader: JournalRecallReader | None, setting: MarketAnalysisSetting
) -> bool:
    """저장소가 있고 모드가 off 가 아닐 때만 조회 (미주입은 off 처럼 — 기록 없음)."""
    return reader is not None and setting.journal_recall_mode != RecallMode.OFF


async def load_cases(
    reader: JournalRecallReader, logger: LoggerInterface, request_id: str
) -> list[JournalCase] | None:
    """§6 — 조회 실패는 None (판단은 계속)."""
    try:
        return await reader.recall_cases(limit=RECALL_CANDIDATES, request_id=request_id)
    except Exception as e:  # noqa: BLE001 — 저널 조회가 판단을 막지 않는다
        logger.warning(
            "market_analysis journal recall lookup failed",
            exception=e,
            request_id=request_id,
        )
        return None


@dataclass(frozen=True)
class JournalRecallCheck:
    """참고 자료 블록(on·고른 것 있음)과 gate.journal_recall 기록(off 면 None)."""

    block: str = ""
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"journal_recall": self.record}


def check_journal_recall(
    cases: Sequence[JournalCase] | None,
    *,
    symbol: str,
    sector: str | None,
    regime: str | None,
    setting: MarketAnalysisSetting,
) -> JournalRecallCheck:
    """cases 가 None 이면 조회 실패 — 블록 없이 기록만 (Design §6)."""
    mode = setting.journal_recall_mode
    if mode == RecallMode.OFF:
        return JournalRecallCheck()
    if cases is None:
        return JournalRecallCheck(record={"mode": mode, "error": LOOKUP_FAILED})
    picked = pick_cases(cases, symbol=symbol, sector=sector, regime=regime)
    record = {
        "mode": mode,
        "candidates": len(cases),
        "picked": [_picked_dict(p) for p in picked],
    }
    show = mode == RecallMode.ON and picked
    return JournalRecallCheck(render_recall_block(picked) if show else "", record)


def render_recall_block(picked: Sequence[PickedCase]) -> str:
    lines = [HEAD]
    for p in picked:
        lines += _case_lines(p)
    return "\n".join(lines)


def _case_lines(p: PickedCase) -> list[str]:
    c = p.case
    regime = REGIME_LABELS.get(c.entry_regime or "", c.entry_regime or _NONE)
    rate = _NONE if c.profit_rate is None else f"{c.profit_rate.quantize(_CENT)}%"
    days = _NONE if c.holding_days is None else f"{c.holding_days}일"
    exit_label = EXIT_LABELS.get(c.exit_reason or "", c.exit_reason or _NONE)
    head = (
        f"- {kst_day(c.exit_at)} 청산 · {c.name or c.symbol}({c.symbol})"
        f" · 진입 체제 {regime} · {exit_label}"
        f" · {rate} · 보유 {days} · 매칭: {'·'.join(_MATCH_TEXT[m] for m in p.match)}"
    )
    lines = [head]
    if c.one_line:
        lines.append(f"  요약: {c.one_line[:ONE_LINE_MAX]}")
    lessons = [x[:LESSON_MAX] for x in c.lessons[:LESSONS]]
    if lessons:
        lines.append(f"  교훈: {' / '.join(lessons)}")
    return lines


def _picked_dict(p: PickedCase) -> dict[str, Any]:
    return {
        "journal_id": p.case.journal_id,
        "symbol": p.case.symbol,
        "score": p.score,
        "match": list(p.match),
    }
