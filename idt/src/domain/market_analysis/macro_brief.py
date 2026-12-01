"""시장 브리프 — 업종 강도 · LLM 출력 필터 · 매수 점수 보정 (순수 규칙).

Design Ref: macro-sector-brief §3.1, §3.2.
- 가점(+1)은 업종지수 계산(강도표)으로만 준다. 같은 강도표면 결과가 항상 같다.
- 감점(−1)은 강도 하위이거나, 검색 근거가 있는 심각도 high 리스크의 피해 업종일 때.
- LLM 출력은 허용 업종명 · 심각도 · 출처 날짜(검색 원문에 실제로 있는 날짜)로 거른다.
기준 문장·수치는 이 프로젝트에서 새로 정했다(prism-insight 문장·수치를 옮기지 않음).
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_risk import AGGREGATE_SECTORS, HighRiskPolicy
from src.domain.market_analysis.sector import KIS_SECTOR_NAMES, SectorInfo

_TWO = Decimal("0.01")
_HUNDRED = Decimal("100")
SEVERITIES = frozenset({"high", "medium", "low"})
# AGGREGATE_SECTORS 는 macro_risk 로 옮겼다(high 업종 수에도 쓴다).
# 이 모듈 경로로도 계속 import 된다.


class BriefMode(StrEnum):
    """ma_setting.macro_mode — off: 만들지 않음 · shadow: 기록만 · live: 진입에 반영."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


class StrengthBasis(StrEnum):
    """순위·보정에 쓰는 상대 강도 기준 (design §12 O1). 둘 다 강도표에 남는다."""

    MARKET = "market"
    """업종 수익률 − 시장 지수 수익률. 시장이 한 업종에 끌리면 한쪽으로 쏠린다."""
    MEDIAN = "median"
    """업종 수익률 − 같은 시장 업종 수익률 중앙값."""


class AdjustmentCode(StrEnum):
    TOP_STRENGTH = "TOP_STRENGTH"
    """시장별 강도 상위 N 이고 시장보다 강함 → +1 후보."""
    BOTTOM_STRENGTH = "BOTTOM_STRENGTH"
    """시장별 강도 하위 N 이고 시장보다 약함 → −1."""
    RISK_HIGH = "RISK_HIGH"
    """심각도 high 리스크 이벤트의 피해 업종 → −1."""
    PLUS_BLOCKED_TREND_GATE = "PLUS_BLOCKED_TREND_GATE"
    """+1 후보지만 추세 게이트에 걸림 → 0."""
    SECTOR_UNKNOWN = "SECTOR_UNKNOWN"
    SECTOR_NOT_RANKED = "SECTOR_NOT_RANKED"
    """그 업종(또는 시장) 지수가 없어 강도 규칙을 적용하지 못함."""
    NO_BRIEF = "NO_BRIEF"


@dataclass(frozen=True)
class SectorStrength:
    board: str
    """'kospi' | 'kosdaq'."""
    sector: str
    """KIS 업종명."""
    code: str
    """업종 지수 코드."""
    change_pct: Decimal | None
    """업종 N봉 수익률(%)."""
    rel_pct: Decimal | None
    """업종 N봉 수익률 − 시장 N봉 수익률 (%p)."""
    rank: int | None
    """시장 안 순위 (1 = 가장 강함). rel_pct 가 없으면 None."""
    status: EvidenceStatus
    rel_median_pct: Decimal | None = None
    """업종 N봉 수익률 − 같은 시장 업종 수익률 중앙값 (%p). 집계 지수는 None."""

    def rel(self, basis: str) -> Decimal | None:
        return self.rel_median_pct if basis == StrengthBasis.MEDIAN else self.rel_pct

    def to_dict(self) -> dict[str, Any]:
        return {
            "board": self.board,
            "sector": self.sector,
            "code": self.code,
            "change_pct": _num(self.change_pct),
            "rel_pct": _num(self.rel_pct),
            "rel_median_pct": _num(self.rel_median_pct),
            "rank": self.rank,
            "status": str(self.status),
        }


@dataclass(frozen=True)
class RiskEvent:
    title: str
    severity: str
    """최종 심각도 — high 검증에서 강등되면 medium (macro-brief-high-scope §3.2)."""
    affected_sectors: tuple[str, ...]
    source_date: date
    source: str | None
    raw_severity: str | None = None
    """LLM 이 낸 심각도. None 이면 severity 와 같다(검증 이전 행)."""
    downgrade: str | None = None
    """macro_risk.DowngradeCode — 강등 사유."""
    evidence: str | None = None
    """검색 원문 인용 (300자 이내)."""
    confirmed_sectors: tuple[str, ...] | None = None
    """high 감점 대상 업종. None 이면 affected_sectors(검증 이전 행)."""

    @property
    def penalized_sectors(self) -> tuple[str, ...]:
        """새 규칙의 감점 대상 — 최종 high 이고 인용에서 확인된 업종."""
        if self.severity != "high":
            return ()
        if self.confirmed_sectors is None:
            return self.affected_sectors
        return self.confirmed_sectors

    @property
    def legacy_penalized_sectors(self) -> tuple[str, ...]:
        """기존 규칙의 감점 대상 — LLM 원래 심각도가 high 면 피해 업종 전체."""
        high = (self.raw_severity or self.severity) == "high"
        return self.affected_sectors if high else ()

    def to_dict(self) -> dict[str, Any]:
        confirmed = self.confirmed_sectors
        return {
            "title": self.title,
            "severity": self.severity,
            "affected_sectors": list(self.affected_sectors),
            "source_date": self.source_date.isoformat(),
            "source": self.source,
            "raw_severity": self.raw_severity,
            "downgrade": self.downgrade,
            "evidence": self.evidence,
            "confirmed_sectors": None if confirmed is None else list(confirmed),
        }


@dataclass(frozen=True)
class Theme:
    name: str
    sectors: tuple[str, ...]
    source_date: date | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sectors": list(self.sectors),
            "source_date": self.source_date.isoformat() if self.source_date else None,
        }


@dataclass(frozen=True)
class MarketBrief:
    id: int | None
    round_id: int
    trade_date: date
    provisional: bool
    bars: int
    board_change: dict[str, Decimal | None]
    strengths: tuple[SectorStrength, ...]
    risk_events: tuple[RiskEvent, ...]
    themes: tuple[Theme, ...]
    summary: str | None
    llm_status: EvidenceStatus
    """OK | NOT_REQUESTED(역할 미매핑) | SOURCE_UNAVAILABLE(실행·파싱 실패)."""
    research_status: EvidenceStatus
    dropped: dict[str, int]
    """필터로 버린 항목 수 {"sector", "severity", "date"}."""
    basis: str = StrengthBasis.MARKET
    """rank 를 매긴 기준 (StrengthBasis)."""

    def strength_of(self, board: str, sector: str) -> SectorStrength | None:
        return next(
            (s for s in self.strengths if s.board == board and s.sector == sector),
            None,
        )

    def ranked_count(self, board: str) -> int:
        return sum(1 for s in self.strengths if s.board == board and s.rank)

    def _ranked(self, board: str) -> list[SectorStrength]:
        rows = [s for s in self.strengths if s.board == board and s.rank]
        return sorted(rows, key=lambda s: s.rank or 0)

    def leaders(self, board: str, n: int) -> list[SectorStrength]:
        """+1 후보 — 순위 n 안이고 기준 값이 양수 (보정 규칙과 같은 조건)."""
        top = self._ranked(board)[: max(0, n)]
        return [s for s in top if (s.rel(self.basis) or 0) > 0]

    def laggards(self, board: str, n: int) -> list[SectorStrength]:
        """−1 대상 — 하위 n 안이고 기준 값이 음수. 약한 순서."""
        ranked = self._ranked(board)
        tail = ranked[max(0, len(ranked) - n) :] if n > 0 else []
        return [s for s in reversed(tail) if (s.rel(self.basis) or 0) < 0]


@dataclass(frozen=True)
class MacroAdjustment:
    value: int
    """−1 | 0 | +1."""
    codes: tuple[AdjustmentCode, ...]
    brief_id: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "codes": [str(c) for c in self.codes],
            "brief_id": self.brief_id,
        }


def _num(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


# ── 강도 ──────────────────────────────────────────────────────────────────


class SectorStrengthPolicy:
    @staticmethod
    def change(closes: Sequence[Decimal], bars: int) -> Decimal | None:
        """종가(오래된 순)의 N봉 수익률(%). 봉이 N+1개 미만이거나 기준이 0이면 None."""
        if bars < 1 or len(closes) < bars + 1:
            return None
        base = closes[-1 - bars]
        if base == 0:
            return None
        pct = (closes[-1] / base - 1) * _HUNDRED
        return pct.quantize(_TWO, rounding=ROUND_HALF_UP)

    @staticmethod
    def rank(
        rows: Sequence[SectorStrength], basis: str = StrengthBasis.MARKET
    ) -> list[SectorStrength]:
        """중앙값 대비를 채우고 시장별로 basis 기준 내림차순 순위(동률은 업종명 순).

        입력 순서는 유지한다. 기준 값이 없거나 집계 지수인 행은 rank None.
        """
        rows = [_with_median(r, _medians(rows)) for r in rows]
        ranks: dict[tuple[str, str], int] = {}
        for board in sorted({r.board for r in rows}):
            scored = [r for r in rows if r.board == board and _rankable(r, basis)]
            scored.sort(key=lambda r: (-(r.rel(basis) or 0), r.sector))
            ranks.update(
                {(r.board, r.sector): i for i, r in enumerate(scored, start=1)}
            )
        return [replace(r, rank=ranks.get((r.board, r.sector))) for r in rows]


def _rankable(row: SectorStrength, basis: str) -> bool:
    return row.sector not in AGGREGATE_SECTORS and row.rel(basis) is not None


def _medians(rows: Sequence[SectorStrength]) -> dict[str, Decimal]:
    """시장별 업종 수익률 중앙값 (집계 지수 제외)."""
    out: dict[str, Decimal] = {}
    for board in {r.board for r in rows}:
        changes = [
            r.change_pct
            for r in rows
            if r.board == board
            and r.change_pct is not None
            and r.sector not in AGGREGATE_SECTORS
        ]
        if changes:
            out[board] = Decimal(statistics.median(changes))
    return out


def _with_median(row: SectorStrength, medians: dict[str, Decimal]) -> SectorStrength:
    median = medians.get(row.board)
    if row.change_pct is None or median is None or row.sector in AGGREGATE_SECTORS:
        return replace(row, rel_median_pct=None)
    rel = (row.change_pct - median).quantize(_TWO, rounding=ROUND_HALF_UP)
    return replace(row, rel_median_pct=rel)


# ── LLM 출력 필터 ─────────────────────────────────────────────────────────


def _sectors(raw: Any) -> tuple[tuple[str, ...], int]:
    """(허용 업종명, 버린 수)."""
    names = [str(n).strip() for n in raw] if isinstance(raw, list) else []
    known = tuple(dict.fromkeys(n for n in names if n in KIS_SECTOR_NAMES))
    return known, len(names) - len(known)


def _written_in(day: date, text: str) -> bool:
    """검색 원문에 그 날짜가 어떤 표기로든 적혀 있는가.

    실측(2026-11-30): Perplexity 본문은 '11월 26일' 표기, ISO 는 출처 목록에만 있었다.
    ISO·점·빗금·'년 월 일'·'월 일' 표기를 받는다. 뒤에 숫자가 붙으면(26 ≠ 2) 아니다.
    """
    y, m, d = day.year, day.month, day.day
    patterns = (
        rf"{y}\s*[-./]\s*0?{m}\s*[-./]\s*0?{d}(?!\d)",
        rf"{y}\s*년\s*0?{m}\s*월\s*0?{d}\s*일",
        rf"(?<!\d)0?{m}\s*월\s*0?{d}\s*일",
    )
    return any(re.search(p, text) for p in patterns)


def _source_date(raw: Any, trade_date: date, research_text: str) -> date | None:
    """형식이 맞고, 7일 안이고, 검색 원문에 실제로 적힌 날짜만."""
    text = str(raw or "").strip()
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None
    oldest = trade_date - timedelta(days=BriefFilterPolicy.MAX_AGE_DAYS)
    if not oldest <= day <= trade_date or not _written_in(day, research_text):
        return None
    return day


def _optional_text(raw: Any, limit: int) -> str | None:
    text = str(raw).strip() if raw is not None else ""
    return text[:limit] or None


class BriefFilterPolicy:
    MAX_EVENTS = 5
    MAX_THEMES = 5
    MAX_AGE_DAYS = 7
    TITLE_MAX = 200

    @staticmethod
    def filter(
        events: Sequence[Any],
        themes: Sequence[Any],
        *,
        trade_date: date,
        research_text: str,
    ) -> tuple[tuple[RiskEvent, ...], tuple[Theme, ...], dict[str, int]]:
        dropped = {"sector": 0, "severity": 0, "date": 0}
        kept = [
            e
            for raw in events
            if isinstance(raw, Mapping)
            and (e := _event(raw, trade_date, research_text, dropped)) is not None
        ]
        kept_themes = [
            t
            for raw in themes
            if isinstance(raw, Mapping)
            and (t := _theme(raw, trade_date, research_text)) is not None
        ]
        return (
            tuple(kept[: BriefFilterPolicy.MAX_EVENTS]),
            tuple(kept_themes[: BriefFilterPolicy.MAX_THEMES]),
            dropped,
        )


def _event(
    raw: Mapping[str, Any],
    trade_date: date,
    research_text: str,
    dropped: dict[str, int],
) -> RiskEvent | None:
    sectors, unknown = _sectors(raw.get("affected_sectors"))
    dropped["sector"] += unknown
    if not sectors:
        dropped["sector"] += 0 if unknown else 1
        return None
    severity = str(raw.get("severity") or "").strip().lower()
    if severity not in SEVERITIES:
        dropped["severity"] += 1
        return None
    day = _source_date(raw.get("source_date"), trade_date, research_text)
    title = _optional_text(raw.get("title"), BriefFilterPolicy.TITLE_MAX)
    if day is None or title is None:
        dropped["date"] += 1
        return None
    return RiskEvent(
        title=title,
        affected_sectors=sectors,
        source_date=day,
        source=_optional_text(raw.get("source"), BriefFilterPolicy.TITLE_MAX),
        **_verified(severity, sectors, raw.get("evidence"), research_text),
    )


def _verified(
    severity: str, sectors: tuple[str, ...], raw_evidence: Any, research_text: str
) -> dict[str, Any]:
    """macro-brief-high-scope §3.1 — high 는 원문으로 확인될 때만 유지한다."""
    evidence = _optional_text(raw_evidence, HighRiskPolicy.EVIDENCE_MAX)
    verdict = HighRiskPolicy.verify(
        severity=severity,
        sectors=sectors,
        evidence=evidence,
        research_text=research_text,
    )
    return {
        "severity": verdict.severity,
        "raw_severity": severity,
        "downgrade": None if verdict.downgrade is None else str(verdict.downgrade),
        "evidence": evidence,
        "confirmed_sectors": verdict.confirmed_sectors,
    }


def _theme(
    raw: Mapping[str, Any], trade_date: date, research_text: str
) -> Theme | None:
    sectors, _ = _sectors(raw.get("sectors"))
    name = _optional_text(raw.get("name"), BriefFilterPolicy.TITLE_MAX)
    if not sectors or name is None:
        return None
    raw_day = raw.get("source_date")
    day = _source_date(raw_day, trade_date, research_text) if raw_day else None
    return Theme(name=name, sectors=sectors, source_date=day)


# ── 보정 ──────────────────────────────────────────────────────────────────


def _strength_codes(
    sector: SectorInfo, brief: MarketBrief, top_n: int, bottom_n: int
) -> tuple[AdjustmentCode, ...]:
    row = brief.strength_of(sector.board, sector.name or "") if sector.board else None
    rel = row.rel(brief.basis) if row is not None else None
    if row is None or row.rank is None or rel is None:
        return (AdjustmentCode.SECTOR_NOT_RANKED,)
    if row.rank <= top_n and rel > 0:
        return (AdjustmentCode.TOP_STRENGTH,)
    floor = brief.ranked_count(row.board) - bottom_n
    if bottom_n > 0 and row.rank > floor and rel < 0:
        return (AdjustmentCode.BOTTOM_STRENGTH,)
    return ()


def _risk_codes(
    sector: SectorInfo, brief: MarketBrief, *, legacy: bool
) -> tuple[AdjustmentCode, ...]:
    """macro-brief-high-scope §3.3 — 새 규칙은 확인된 업종, legacy 는 LLM 원래 판정."""
    hit = any(
        sector.name in (e.legacy_penalized_sectors if legacy else e.penalized_sectors)
        for e in brief.risk_events
    )
    return (AdjustmentCode.RISK_HIGH,) if hit else ()


_MINUS = frozenset({AdjustmentCode.BOTTOM_STRENGTH, AdjustmentCode.RISK_HIGH})


class MacroAdjustmentPolicy:
    @staticmethod
    def decide(
        sector: SectorInfo | None,
        brief: MarketBrief | None,
        *,
        top_n: int,
        bottom_n: int,
        trend_gate_hit: bool | None,
        legacy: bool = False,
    ) -> MacroAdjustment:
        """design §3.2 표 — minus 가 하나라도 있으면 −1.

        plus 는 추세 게이트가 막는다. legacy 면 high 검증 이전 규칙으로 계산한다.
        """
        if brief is None:
            return MacroAdjustment(0, (AdjustmentCode.NO_BRIEF,), None)
        if sector is None or sector.name is None:
            return MacroAdjustment(0, (AdjustmentCode.SECTOR_UNKNOWN,), brief.id)
        codes = _strength_codes(sector, brief, top_n, bottom_n) + _risk_codes(
            sector, brief, legacy=legacy
        )
        if _MINUS.intersection(codes):
            return MacroAdjustment(-1, codes, brief.id)
        if AdjustmentCode.TOP_STRENGTH not in codes:
            return MacroAdjustment(0, codes, brief.id)
        if trend_gate_hit is True:
            blocked = (*codes, AdjustmentCode.PLUS_BLOCKED_TREND_GATE)
            return MacroAdjustment(0, blocked, brief.id)
        return MacroAdjustment(1, codes, brief.id)

    @staticmethod
    def legacy(
        sector: SectorInfo | None,
        brief: MarketBrief | None,
        *,
        top_n: int,
        bottom_n: int,
        trend_gate_hit: bool | None,
    ) -> MacroAdjustment:
        """high 검증 이전 규칙 결과 — gate.macro.legacy 기록용 (Plan FR-08)."""
        return MacroAdjustmentPolicy.decide(
            sector,
            brief,
            top_n=top_n,
            bottom_n=bottom_n,
            trend_gate_hit=trend_gate_hit,
            legacy=True,
        )


def parse_decimal(value: Any) -> Decimal | None:
    """저장된 JSON 숫자 → Decimal (저장소 복원용)."""
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
