"""시장 브리프 — 업종 강도 · 필터 · 보정 정책.

macro-sector-brief design §3.1, §3.2 (D1~D8).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from src.domain.market_analysis.judgement_facts import EvidenceStatus
from src.domain.market_analysis.macro_brief import (
    AdjustmentCode,
    BriefFilterPolicy,
    BriefMode,
    MacroAdjustmentPolicy,
    MarketBrief,
    RiskEvent,
    SectorStrength,
    SectorStrengthPolicy,
    StrengthBasis,
)
from src.domain.market_analysis.sector import SectorInfo

D = Decimal
DAY = date(2026, 12, 1)
OK = EvidenceStatus.OK


# ── D1 수익률 ──────────────────────────────────────────────────────────────


def test_d1_change_needs_bars_plus_one_closes():
    assert SectorStrengthPolicy.change([D("100")] * 20, 20) is None


def test_d1_change_is_percent_over_n_bars():
    closes = [D("100")] + [D("101")] * 19 + [D("110")]
    assert SectorStrengthPolicy.change(closes, 20) == D("10.00")


def test_d1_change_zero_base_is_none():
    assert SectorStrengthPolicy.change([D("0"), D("1")], 1) is None


# ── D2 순위 ────────────────────────────────────────────────────────────────


def _row(board, sector, rel, status=OK, rank=None):
    return SectorStrength(
        board=board,
        sector=sector,
        code="0000",
        change_pct=None if rel is None else D(rel),
        rel_pct=None if rel is None else D(rel),
        rank=rank,
        status=status,
    )


def test_d2_rank_is_per_board_descending_and_skips_missing():
    rows = [
        _row("kospi", "화학", "1"),
        _row("kospi", "금속", "3"),
        _row("kosdaq", "화학", "5"),
        _row("kospi", "건설", None, EvidenceStatus.SOURCE_UNAVAILABLE),
        _row("kosdaq", "제약", "-2"),
    ]
    ranked = {(r.board, r.sector): r.rank for r in SectorStrengthPolicy.rank(rows)}
    assert ranked == {
        ("kospi", "금속"): 1,
        ("kospi", "화학"): 2,
        ("kospi", "건설"): None,
        ("kosdaq", "화학"): 1,
        ("kosdaq", "제약"): 2,
    }


def test_d2_ties_break_by_sector_name():
    rows = [_row("kospi", "화학", "1"), _row("kospi", "건설", "1")]
    ranked = SectorStrengthPolicy.rank(rows)
    # 입력 순서는 그대로 두고 순위만 매긴다
    assert {r.sector: r.rank for r in ranked} == {"건설": 1, "화학": 2}


# ── D3~D7 보정 ─────────────────────────────────────────────────────────────


def _brief(rows, events=()):
    return MarketBrief(
        id=7,
        round_id=1,
        trade_date=DAY,
        provisional=False,
        bars=20,
        board_change={"kospi": D("1"), "kosdaq": D("0")},
        strengths=tuple(SectorStrengthPolicy.rank(rows)),
        risk_events=tuple(events),
        themes=(),
        summary=None,
        llm_status=OK,
        research_status=OK,
        dropped={},
    )


# kospi 6개 업종: 금속 > 화학 > 건설 > 제약 > 통신 > 유통 (상위·하위 2)
KOSPI = [
    _row("kospi", "금속", "4"),
    _row("kospi", "화학", "2"),
    _row("kospi", "건설", "0.5"),
    _row("kospi", "제약", "-0.5"),
    _row("kospi", "통신", "-2"),
    _row("kospi", "유통", "-4"),
]


def _sector(name, board="kospi"):
    return SectorInfo(name=name, code="0000", source="kis", level="mid", board=board)


def _decide(sector, brief, trend=False, top=2, bottom=2):
    return MacroAdjustmentPolicy.decide(
        sector, brief, top_n=top, bottom_n=bottom, trend_gate_hit=trend
    )


def _risk(*sectors, severity="high"):
    return RiskEvent(
        title="규제",
        severity=severity,
        affected_sectors=tuple(sectors),
        source_date=DAY,
        source=None,
    )


def test_top_strength_gives_plus_one():
    adj = _decide(_sector("금속"), _brief(KOSPI))
    assert (adj.value, adj.codes, adj.brief_id) == (
        1,
        (AdjustmentCode.TOP_STRENGTH,),
        7,
    )


def test_bottom_strength_gives_minus_one():
    adj = _decide(_sector("유통"), _brief(KOSPI))
    assert (adj.value, adj.codes) == (-1, (AdjustmentCode.BOTTOM_STRENGTH,))


def test_middle_sector_is_zero():
    assert _decide(_sector("건설"), _brief(KOSPI)).value == 0


def test_d3_top_rank_without_positive_rel_is_zero():
    rows = [_row("kospi", "금속", "-1"), _row("kospi", "화학", "-2")]
    adj = _decide(_sector("금속"), _brief(rows), top=1, bottom=0)
    assert adj.value == 0 and AdjustmentCode.TOP_STRENGTH not in adj.codes


def test_bottom_rank_without_negative_rel_is_zero():
    rows = [_row("kospi", "금속", "3"), _row("kospi", "화학", "1")]
    adj = _decide(_sector("화학"), _brief(rows), top=0, bottom=1)
    assert adj.value == 0


def test_d4_top_and_high_risk_conflict_minus_wins():
    adj = _decide(_sector("금속"), _brief(KOSPI, [_risk("금속")]))
    assert adj.value == -1
    assert set(adj.codes) == {AdjustmentCode.TOP_STRENGTH, AdjustmentCode.RISK_HIGH}


def test_medium_risk_is_ignored():
    adj = _decide(_sector("건설"), _brief(KOSPI, [_risk("건설", severity="medium")]))
    assert adj.value == 0


def test_d5_trend_gate_blocks_plus():
    adj = _decide(_sector("금속"), _brief(KOSPI), trend=True)
    assert adj.value == 0
    assert adj.codes == (
        AdjustmentCode.TOP_STRENGTH,
        AdjustmentCode.PLUS_BLOCKED_TREND_GATE,
    )


def test_trend_gate_does_not_block_minus():
    assert _decide(_sector("유통"), _brief(KOSPI), trend=True).value == -1


def test_d6_uses_the_stocks_own_board():
    rows = [*KOSPI, _row("kosdaq", "금속", "-3"), _row("kosdaq", "제약", "3")]
    adj = _decide(_sector("금속", board="kosdaq"), _brief(rows), top=1, bottom=1)
    assert adj.value == -1


def test_d7_zero_n_turns_the_rule_off():
    assert _decide(_sector("금속"), _brief(KOSPI), top=0).value == 0
    assert _decide(_sector("유통"), _brief(KOSPI), bottom=0).value == 0


def test_no_brief():
    adj = _decide(_sector("금속"), None)
    assert (adj.value, adj.codes, adj.brief_id) == (0, (AdjustmentCode.NO_BRIEF,), None)


@pytest.mark.parametrize("sector", [None, SectorInfo.unknown("kospi")])
def test_unknown_sector(sector):
    adj = _decide(sector, _brief(KOSPI, [_risk("금속")]))
    assert (adj.value, adj.codes) == (0, (AdjustmentCode.SECTOR_UNKNOWN,))


def test_unranked_sector_still_takes_risk():
    rows = [*KOSPI, _row("kospi", "보험", None, EvidenceStatus.SOURCE_UNAVAILABLE)]
    adj = _decide(_sector("보험"), _brief(rows, [_risk("보험")]))
    assert adj.value == -1
    assert adj.codes == (AdjustmentCode.SECTOR_NOT_RANKED, AdjustmentCode.RISK_HIGH)


def test_missing_board_skips_strength_rules():
    adj = _decide(_sector("금속", board=None), _brief(KOSPI))
    assert (adj.value, adj.codes) == (0, (AdjustmentCode.SECTOR_NOT_RANKED,))


def test_adjustment_to_dict():
    adj = _decide(_sector("금속"), _brief(KOSPI))
    assert adj.to_dict() == {"value": 1, "codes": ["TOP_STRENGTH"], "brief_id": 7}


def test_brief_mode_values():
    assert [m.value for m in BriefMode] == ["off", "shadow", "live"]


# ── D8 LLM 출력 필터 ───────────────────────────────────────────────────────

RESEARCH = "2026-11-30 화학 업종 규제 발표 … 2026-11-28 반도체 수출 호조"


def _event(**kw):
    base = {
        "title": "화학 규제",
        "severity": "high",
        "affected_sectors": ["화학"],
        "source_date": "2026-11-30",
        "source": "연합",
    }
    base.update(kw)
    return base


def _filter(events=(), themes=()):
    return BriefFilterPolicy.filter(
        list(events), list(themes), trade_date=DAY, research_text=RESEARCH
    )


def test_d8_valid_event_passes():
    events, _, dropped = _filter([_event(evidence="2026-11-30 화학 업종 규제 발표")])
    assert events == (
        RiskEvent(
            title="화학 규제",
            severity="high",
            affected_sectors=("화학",),
            source_date=date(2026, 11, 30),
            source="연합",
            raw_severity="high",
            downgrade=None,
            evidence="2026-11-30 화학 업종 규제 발표",
            confirmed_sectors=("화학",),
        ),
    )
    assert dropped == {"sector": 0, "severity": 0, "date": 0}


# ── macro-brief-high-scope §3.2·§3.3 (D-13 ~ D-15) ─────────────────────────


def test_high_without_evidence_is_kept_as_medium_with_the_reason():
    """Design §6: 강등된 이벤트는 버리지 않는다 — 화면·요약에 남는다."""
    (event,), _, dropped = _filter([_event()])
    assert (event.severity, event.raw_severity) == ("medium", "high")
    assert event.downgrade == "EVIDENCE_MISSING"
    assert event.confirmed_sectors == ()
    assert dropped == {"sector": 0, "severity": 0, "date": 0}


def test_evidence_is_clipped():
    (event,), _, _ = _filter([_event(evidence="가" * 400)])
    assert len(event.evidence) == 300


RATE_QUOTE = "한국은행은 기준금리를 3.25%로 인상했다"
CHIP_QUOTE = "S. Korea's chip export boom increasingly reliant on U.S.-led supply chain"
FUND_QUOTE = "금융당국, 증안펀드 10조7,600억원 납입 요청 논의"
SAMPLE_RESEARCH = (
    f"2026-11-29 {RATE_QUOTE}. 2026-11-30 {CHIP_QUOTE}. 2026-11-29 {FUND_QUOTE}."
)
RATE = ["금융", "보험", "부동산", "건설", "유통"]
NOV29, NOV30 = "2026-11-29", "2026-11-30"
SAMPLE_EVENTS = [  # 2026-11-30 브리프 id 2·3 의 high 이벤트 4건
    _event(title="금리", affected_sectors=RATE, source_date=NOV29,
           evidence=RATE_QUOTE),
    _event(title="반도체", affected_sectors=["전기·전자", "제조"], source_date=NOV30,
           evidence=CHIP_QUOTE),
    _event(title="금리2", affected_sectors=RATE, source_date=NOV29,
           evidence=RATE_QUOTE),
    _event(title="증안펀드", affected_sectors=["증권", "금융"], source_date=NOV29,
           evidence=FUND_QUOTE),
]  # fmt: skip


def test_d13_sample_high_events_four_to_one():
    """Plan SC-1: 표본 high 4건 중 감점에 쓰이는 것은 반도체 1건(전기·전자)뿐."""
    events, _, _ = BriefFilterPolicy.filter(
        SAMPLE_EVENTS, [], trade_date=DAY, research_text=SAMPLE_RESEARCH
    )
    assert [e.raw_severity for e in events] == ["high"] * 4
    kept = [(e.title, e.confirmed_sectors) for e in events if e.severity == "high"]
    assert kept == [("반도체", ("전기·전자",))]
    assert [e.downgrade for e in events] == [
        "TOO_MANY_SECTORS",
        None,
        "TOO_MANY_SECTORS",
        "SECTOR_NOT_IN_EVIDENCE",
    ]


def test_d14_legacy_rule_still_sees_the_downgraded_event():
    events, _, _ = BriefFilterPolicy.filter(
        SAMPLE_EVENTS[:1], [], trade_date=DAY, research_text=SAMPLE_RESEARCH
    )
    brief = _brief(KOSPI, events)
    new = _decide(_sector("건설"), brief, top=0, bottom=0)
    old = MacroAdjustmentPolicy.legacy(
        _sector("건설"), brief, top_n=0, bottom_n=0, trend_gate_hit=False
    )
    assert (new.value, new.codes) == (0, ())
    assert (old.value, old.codes) == (-1, (AdjustmentCode.RISK_HIGH,))


def test_high_applies_only_to_confirmed_sectors():
    event = replace(
        _risk("건설", "부동산"), raw_severity="high", confirmed_sectors=("건설",)
    )
    brief = _brief(KOSPI, [event])
    assert _decide(_sector("건설"), brief, top=0, bottom=0).value == -1
    assert _decide(_sector("부동산"), brief, top=0, bottom=0).value == 0


def test_d15_old_rows_without_new_fields_keep_the_old_meaning():
    brief = _brief(KOSPI, [_risk("건설")])
    assert _decide(_sector("건설"), brief, top=0, bottom=0).value == -1
    legacy = MacroAdjustmentPolicy.legacy(
        _sector("건설"), brief, top_n=0, bottom_n=0, trend_gate_hit=False
    )
    assert legacy.value == -1


def test_risk_event_to_dict_carries_the_new_fields():
    event = replace(_risk("건설"), raw_severity="high", downgrade="TOO_MANY_SECTORS",
                    evidence="인용", confirmed_sectors=())  # fmt: skip
    assert event.to_dict() == {
        "title": "규제",
        "severity": "high",
        "affected_sectors": ["건설"],
        "source_date": DAY.isoformat(),
        "source": None,
        "raw_severity": "high",
        "downgrade": "TOO_MANY_SECTORS",
        "evidence": "인용",
        "confirmed_sectors": [],
    }
    assert _risk("건설").to_dict()["confirmed_sectors"] is None


def test_d8_unknown_sector_names_are_dropped_one_by_one():
    events, _, dropped = _filter([_event(affected_sectors=["화학", "반도체"])])
    assert events[0].affected_sectors == ("화학",)
    assert dropped["sector"] == 1


def test_d8_event_without_known_sector_is_dropped():
    events, _, dropped = _filter([_event(affected_sectors=["반도체"])])
    assert events == () and dropped["sector"] == 1


def test_d8_bad_severity_is_dropped():
    events, _, dropped = _filter([_event(severity="critical")])
    assert events == () and dropped["severity"] == 1


@pytest.mark.parametrize(
    "source_date",
    [
        "2026-12-02",  # 미래
        "2026-11-20",  # 7일 초과
        "11/30",  # 형식 오류
        "2026-11-29",  # 원문에 없는 날짜
        None,
    ],
)
def test_d8_bad_or_invented_dates_are_dropped(source_date):
    events, _, dropped = _filter([_event(source_date=source_date)])
    assert events == () and dropped["date"] == 1


def test_d8_caps_events_and_themes():
    events, themes, _ = _filter(
        [_event(title=f"e{i}") for i in range(8)],
        [
            {"name": f"t{i}", "sectors": ["화학"], "source_date": "2026-11-28"}
            for i in range(8)
        ],
    )
    assert len(events) == BriefFilterPolicy.MAX_EVENTS
    assert len(themes) == BriefFilterPolicy.MAX_THEMES


def test_d8_theme_keeps_known_sectors_and_optional_date():
    _, themes, _ = _filter(
        themes=[
            {"name": "수출", "sectors": ["전기·전자", "반도체"], "source_date": None},
            {"name": "빈 테마", "sectors": ["반도체"]},
        ]
    )
    assert [(t.name, t.sectors, t.source_date) for t in themes] == [
        ("수출", ("전기·전자",), None)
    ]


def test_d8_non_mapping_items_are_ignored():
    events, themes, _ = _filter(["문자열", 3], [None])
    assert events == () and themes == ()


@pytest.mark.parametrize(
    "research",
    [
        "한국은행은 11월 26일 기준금리를 인상",
        "2026.11.26 금리 인상",
        "2026. 11. 26 금리 인상",
        "2026/11/26 금리 인상",
        "2026년 11월 26일 금리 인상",
    ],
)
def test_d8_date_written_in_other_korean_forms_counts_as_evidence(research):
    """실측(2026-11-30): 본문은 '11월 26일' 표기, ISO 는 출처 목록에만 있었다."""
    events, _, _ = BriefFilterPolicy.filter(
        [_event(source_date="2026-11-26")], [], trade_date=DAY, research_text=research
    )
    assert len(events) == 1


def test_d8_other_day_in_text_is_not_evidence():
    events, _, dropped = BriefFilterPolicy.filter(
        [_event(source_date="2026-11-26")],
        [],
        trade_date=DAY,
        research_text="11월 6일 발표, 2026.11.2 공시",
    )
    assert events == () and dropped["date"] == 1


# ── O1·O2 (design §12, 사용자 결정 2026-11-30) ───────────────────────────────


def _chg(board, sector, change):
    return SectorStrength(
        board=board,
        sector=sector,
        code="0000",
        change_pct=D(change),
        rel_pct=D(change) - D("-10"),  # 시장 −10%
        rank=None,
        status=OK,
    )


# 시장이 한 업종에 끌려 −10% — 시장 대비로는 전부 양수, 중앙값 대비로는 반반
SKEWED = [
    _chg("kospi", "금속", "-1"),
    _chg("kospi", "화학", "-2"),
    _chg("kospi", "건설", "-3"),
    _chg("kospi", "제약", "-4"),
    _chg("kospi", "전기·전자", "-15"),
    _chg("kospi", "제조", "-9"),  # 집계 지수
]


def test_o1_median_relative_is_always_filled():
    rows = {r.sector: r for r in SectorStrengthPolicy.rank(SKEWED)}
    # 중앙값(제조 제외 5개): −3
    assert rows["금속"].rel_median_pct == D("2.00")
    assert rows["전기·전자"].rel_median_pct == D("-12.00")
    assert rows["금속"].to_dict()["rel_median_pct"] == 2.0


def test_o1_median_basis_ranks_by_median_relative():
    rows = SectorStrengthPolicy.rank(SKEWED, basis=StrengthBasis.MEDIAN)
    brief = replace(_brief(rows), strengths=tuple(rows), basis=StrengthBasis.MEDIAN)
    assert _decide(_sector("금속"), brief, top=1, bottom=2).value == 1
    assert _decide(_sector("제약"), brief, top=1, bottom=2).value == -1


def test_o1_market_basis_keeps_old_behaviour():
    rows = SectorStrengthPolicy.rank(SKEWED, basis=StrengthBasis.MARKET)
    brief = replace(_brief(rows), strengths=tuple(rows), basis=StrengthBasis.MARKET)
    # 시장 대비로는 하위 2개도 rel > 0 → −1 없음
    assert _decide(_sector("제약"), brief, top=1, bottom=2).value == 0


def test_o2_aggregate_sector_is_not_ranked_nor_in_median():
    rows = {r.sector: r for r in SectorStrengthPolicy.rank(SKEWED)}
    assert rows["제조"].rank is None
    assert rows["제조"].change_pct == D("-9")
    assert sorted(r.rank for r in rows.values() if r.rank) == [1, 2, 3, 4, 5]


def test_o2_aggregate_sector_stock_gets_only_risk_rules():
    rows = SectorStrengthPolicy.rank(SKEWED)
    brief = replace(_brief(rows), strengths=tuple(rows))
    adj = _decide(_sector("제조"), brief, top=5, bottom=5)
    assert adj.codes == (AdjustmentCode.SECTOR_NOT_RANKED,)


def test_m1_laggards_with_n_larger_than_ranked_rows():
    """Check M-1: n 이 순위 매긴 업종 수보다 커도 음수 슬라이스로 잘리지 않는다."""
    rows = SectorStrengthPolicy.rank(SKEWED, basis=StrengthBasis.MEDIAN)
    brief = replace(_brief(rows), strengths=tuple(rows), basis=StrengthBasis.MEDIAN)
    names = [s.sector for s in brief.laggards("kospi", 6)]  # 순위 5개 < 6
    assert names == ["전기·전자", "제약"]  # 중앙값 아래 전부, 약한 순서
    assert [s.sector for s in brief.leaders("kospi", 6)] == ["금속", "화학"]
