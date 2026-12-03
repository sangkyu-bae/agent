"""비슷한 과거 거래 — 모드·블록·gate 기록 (ma-journal-recall Design §3.4·§3.5, R2)."""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal

from src.application.market_analysis.journal_recall_check import (
    LOOKUP_FAILED,
    check_journal_recall,
)
from src.domain.market_analysis.journal_recall import JournalCase
from src.domain.market_analysis.setting import MarketAnalysisSetting

HC = JournalCase(
    journal_id=2,
    symbol="060560",
    name="HC홈센타",
    sector=None,
    entry_regime="strong_bear",
    exit_at=datetime(2026, 11, 26, 16, 15),  # KST 11-27 01:15
    exit_reason="stop",
    profit_rate=Decimal("-9.4200"),
    holding_days=0,
    one_line="약세장 속 단기 기술 신호만 근거로 진입했다가 "
    + "같은 날 손절가 이탈로 청산" * 10,
    lessons=("변동성 대비 손절 폭이 좁았다", "시장 환경을 먼저 본다", "세 번째 교훈"),
)
SS = JournalCase(
    journal_id=1,
    symbol="005930",
    name="[E2E] 삼성전자",
    sector=None,
    entry_regime=None,
    exit_at=datetime(2026, 11, 26, 8, 24),
    exit_reason="stop",
    profit_rate=None,
    holding_days=None,
    one_line=None,
    lessons=(),
)


def _setting(mode):
    return dataclasses.replace(
        MarketAnalysisSetting.defaults(), journal_recall_mode=mode
    )


def _check(mode, cases=(HC, SS), symbol="111111", regime="strong_bear"):
    return check_journal_recall(
        cases, symbol=symbol, sector=None, regime=regime, setting=_setting(mode)
    )


def test_off_does_nothing():
    c = _check("off")
    assert (c.block, c.record, c.gate()) == ("", None, {})


def test_shadow_records_without_a_block():
    c = _check("shadow")
    assert c.block == ""
    assert c.gate() == {
        "journal_recall": {
            "mode": "shadow",
            "candidates": 2,
            "picked": [
                {
                    "journal_id": 2,
                    "symbol": "060560",
                    "score": 1,
                    "match": ["same_regime"],
                }
            ],
        }
    }


def test_on_renders_facts_only():
    c = _check("on")
    lines = c.block.splitlines()
    assert lines[0] == "[비슷한 과거 거래 — 청산 저널 요약. 참고 사례]"
    assert lines[1] == (
        "- 2026-11-27 청산 · HC홈센타(060560) · 진입 체제 강한 하락 · 손절가 도달"
        " · -9.42% · 보유 0일 · 매칭: 같은 체제"
    )
    assert (
        lines[2].startswith("  요약: 약세장 속")
        and len(lines[2]) == len("  요약: ") + 120
    )
    assert lines[3] == "  교훈: 변동성 대비 손절 폭이 좁았다 / 시장 환경을 먼저 본다"
    assert len(lines) == 4  # 세 번째 교훈은 넣지 않는다
    assert c.record["picked"][0]["journal_id"] == 2


def test_on_missing_values_and_same_symbol():
    c = _check("on", symbol="005930", regime=None)
    assert c.block.splitlines()[1] == (
        "- 2026-11-26 청산 · [E2E] 삼성전자(005930) · 진입 체제 — · 손절가 도달"
        " · — · 보유 — · 매칭: 같은 종목"
    )
    assert len(c.block.splitlines()) == 2  # 요약·교훈 없음


def test_nothing_picked_means_no_block_but_a_record():
    c = _check("on", regime="bull")
    assert c.block == ""
    assert c.record == {"mode": "on", "candidates": 2, "picked": []}


def test_lookup_failure():
    c = _check("on", cases=None)
    assert c.block == ""
    assert c.record == {"mode": "on", "error": LOOKUP_FAILED}
