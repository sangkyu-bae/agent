"""모듈 설정 저장소 (SQLite 실제 세션) —
stock-analysis-agents design §3.3 ma_setting."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy import null
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.infrastructure.market_analysis.models import MaSettingModel
from src.infrastructure.market_analysis.repositories import SettingRepository
from src.infrastructure.persistence.models.base import Base


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(c, tables=[MaSettingModel.__table__])
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


async def test_missing_row_returns_defaults(factory):
    async with factory() as session:
        repo = SettingRepository(session, MagicMock())
        assert await repo.get("r") == MarketAnalysisSetting.defaults()


async def test_reads_stored_row(factory):
    async with factory() as session:
        session.add(
            MaSettingModel(
                id=1,
                enabled=True,
                round_times=["09:30", "18:10"],
                max_per_round=5,
                max_per_day=12,
                max_concurrent_stocks=1,
                max_concurrent_runs=2,
                signal_rules=["volume_spike"],
                rule_params={"volume_spike": {"ratio": 3}},
                ranking_kinds=["volume"],
                ranking_limit=20,
                condition_seqs=["0"],
                intraday_entry_allowed=False,
                slot_count=8,
                min_score_by_regime={
                    "strong_bull": 4,
                    "bull": 5,
                    "neutral": 6,
                    "bear": 7,
                    "strong_bear": 9,
                },
                min_rr=Decimal("1.50"),
                max_stop_pct=Decimal("6.00"),
                min_stop_pct=Decimal("1.00"),
                max_principles=5,
                principle_auto_activate=True,
                run_as_user_id="7",
                kis_server_id="kis-1",
                dart_server_id=None,
                perplexity_server_id="pplx-1",
                updated_by="7",
                updated_at=datetime(2026, 11, 26, 1, 0, 0),
            )
        )
        await session.commit()

    async with factory() as session:
        s = await SettingRepository(session, MagicMock()).get("r")
    assert s.enabled is True
    assert s.round_times == ("09:30", "18:10")
    assert (s.max_per_round, s.max_per_day, s.slot_count) == (5, 12, 8)
    assert s.signal_rules == ("volume_spike",)
    assert s.rule_params == {"volume_spike": {"ratio": 3}}
    assert s.condition_seqs == ("0",)
    assert s.min_score_by_regime["strong_bear"] == 9
    assert s.min_rr == Decimal("1.50")
    assert s.principle_auto_activate is True
    assert (s.run_as_user_id, s.kis_server_id, s.dart_server_id) == ("7", "kis-1", None)


async def test_judgement_criteria_fields_round_trip(factory):
    """ma-judgement-criteria §3.2·§3.3 — V106 컬럼이 저장·조회된다."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        max_same_sector=2,
        max_sector_ratio=Decimal("0.25"),
        sector_ratio_min_positions=5,
        min_momentum_by_regime={
            "strong_bull": 0,
            "bull": 1,
            "neutral": 1,
            "bear": 2,
            "strong_bear": 3,
        },
        judgement_params={"volume_surge": "2.5"},
        trail_activation_pct=Decimal("6.00"),
        trail_pct_bull=Decimal("9.00"),
        trail_pct_other=Decimal("4.00"),
        trend_exit_down_days=4,
        late_exit_time="13:30",
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        assert await SettingRepository(session, MagicMock()).get("r") == setting


async def test_rows_written_before_v106_get_the_new_defaults(factory):
    """V106 의 NOT NULL DEFAULT 와 JSON NULL → 도메인 기본값."""
    async with factory() as session:
        session.add(
            MaSettingModel(
                id=1,
                enabled=False,
                round_times=["10:00"],
                signal_rules=["volume_spike"],
                ranking_kinds=["volume"],
                condition_seqs=[],
                min_score_by_regime=dict(
                    MarketAnalysisSetting.defaults().min_score_by_regime
                ),
                min_rr=Decimal("2.00"),
                max_stop_pct=Decimal("7.00"),
                min_stop_pct=Decimal("2.00"),
                updated_at=datetime(2026, 11, 29),
            )
        )
        await session.commit()
        got = await SettingRepository(session, MagicMock()).get("r")
    defaults = MarketAnalysisSetting.defaults()
    assert got.min_momentum_by_regime == defaults.min_momentum_by_regime
    assert got.max_same_sector == 3 and got.late_exit_time == "14:00"
    assert got.judgement_params is None


async def test_macro_brief_fields_round_trip(factory):
    """macro-sector-brief §3.4 — V108 설정 컬럼이 저장·조회된다."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        macro_mode="live",
        macro_bars=10,
        macro_top_n=2,
        macro_bottom_n=0,
        macro_basis="market",
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        assert await SettingRepository(session, MagicMock()).get("r") == setting


async def test_rows_written_before_v108_get_macro_defaults(factory):
    async with factory() as session:
        session.add(
            MaSettingModel(
                id=1,
                enabled=False,
                round_times=["10:00"],
                signal_rules=["volume_spike"],
                ranking_kinds=["volume"],
                condition_seqs=[],
                min_score_by_regime=dict(
                    MarketAnalysisSetting.defaults().min_score_by_regime
                ),
                min_rr=Decimal("2.00"),
                max_stop_pct=Decimal("7.00"),
                min_stop_pct=Decimal("2.00"),
                updated_at=datetime(2026, 11, 30),
            )
        )
        await session.commit()
        got = await SettingRepository(session, MagicMock()).get("r")
    assert (got.macro_mode, got.macro_bars, got.macro_top_n, got.macro_bottom_n) == (
        "shadow",
        20,
        3,
        3,
    )
    assert got.macro_basis == "median"


async def test_industry_f2_mode_round_trip_and_default(factory):
    """ma-industry-f2 §3.5 — V110 컬럼 저장·조회, 비어 있으면 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().industry_f2_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), industry_f2_mode="live"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.industry_f2_mode == "live"


async def test_reentry_mode_round_trip_and_default(factory):
    """ma-reentry-guard §3.3 — V111 컬럼 저장·조회, 비어 있으면 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().reentry_mode == "shadow"
    setting = dataclasses.replace(MarketAnalysisSetting.defaults(), reentry_mode="live")
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.reentry_mode == "live"


async def test_fundamental_gate_mode_round_trip_and_default(factory):
    """ma-fundamental-gate §3.3 — V112 컬럼 저장·조회, 비어 있으면 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().fundamental_gate_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), fundamental_gate_mode="live"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.fundamental_gate_mode == "live"


async def test_journal_recall_mode_round_trip_and_default(factory):
    """ma-journal-recall §3.3 — V113 컬럼 저장·조회, 비어 있으면 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().journal_recall_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), journal_recall_mode="on"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.journal_recall_mode == "on"


async def test_correlation_mode_round_trip_and_default(factory):
    """ma-correlation-guard §3.3 — V114 컬럼 저장·조회, 기본 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().correlation_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), correlation_mode="live"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.correlation_mode == "live"


async def test_distribution_mode_round_trip_and_default(factory):
    """ma-distribution-days §3.3 — V115 컬럼 저장·조회, 기본 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().distribution_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), distribution_mode="live"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.distribution_mode == "live"


async def test_regime_price_limits_round_trip(factory):
    """ma-regime-price-limits §3.2 — V116 JSON 저장·조회, 빈 dict ↔ NULL, 소수 유지."""
    import dataclasses
    from decimal import Decimal

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    writer = SessionSettingWriter(factory, MagicMock())
    await writer.save(MarketAnalysisSetting.defaults(), updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.min_rr_by_regime == {} and got.max_stop_pct_by_regime == {}
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        min_rr_by_regime={"strong_bear": Decimal("2.55")},
        max_stop_pct_by_regime={"bull": Decimal("9.5")},
    )
    await writer.save(setting, updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.min_rr_by_regime == {"strong_bear": Decimal("2.55")}
    assert got.max_stop_pct_by_regime == {"bull": Decimal("9.5")}


def test_regime_price_limits_skip_broken_values():
    """ma-regime-price-limits §7 — 깨진 값은 건너뛰고 기본값(회차가 멈추지 않게)."""
    from src.infrastructure.market_analysis.repositories import _decimal_map

    assert _decimal_map({"bull": "2.5", "bear": "abc", "neutral": None}) == {
        "bull": __import__("decimal").Decimal("2.5")
    }
    assert _decimal_map(None) == {}
    # Analysis G-2 — 무한·NaN·dict 아닌 JSON 도 건너뛴다(게이트 비교 예외 방지)
    assert _decimal_map({"bull": "NaN", "bear": "Infinity"}) == {}
    assert _decimal_map(["bull", 2]) == {}


async def test_fundamental_server_mode_round_trip_and_default(factory):
    """ma-server-f1-f3 §3.4 — V117 컬럼 저장·조회, 기본 shadow."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    assert MarketAnalysisSetting.defaults().fundamental_server_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), fundamental_server_mode="live"
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.fundamental_server_mode == "live"


async def test_position_sizing_round_trip_and_default(factory):
    """ma-position-sizing §3.3 — V118 컬럼 3개 저장·조회."""
    import dataclasses
    from decimal import Decimal

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        position_sizing_mode="live",
        reduced_slot_weight=Decimal("0.35"),
        sizing_score_margin=2,
    )
    await SessionSettingWriter(factory, MagicMock()).save(
        setting, updated_by="7", request_id="r"
    )
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert (got.position_sizing_mode, got.reduced_slot_weight) == (
        "live",
        Decimal("0.35"),
    )
    assert got.sizing_score_margin == 2


async def test_extra_confirmation_round_trip_and_default(factory):
    """ma-extra-confirmation §3.3 — V119 모드·체제별 개수 저장·조회, NULL 은 기본값."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    writer = SessionSettingWriter(factory, MagicMock())
    await writer.save(MarketAnalysisSetting.defaults(), updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.extra_confirmation_mode == "shadow"
    assert got.extra_confirmation_by_regime["strong_bear"] == 1
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(),
        extra_confirmation_mode="live",
        extra_confirmation_by_regime={"bear": 2, "strong_bear": 0},
    )
    await writer.save(setting, updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.extra_confirmation_mode == "live"
    assert got.extra_confirmation_by_regime == {"bear": 2, "strong_bear": 0}


async def test_level_candidates_mode_round_trip_and_default(factory):
    """ma-missing-price-levels §3.4 — V123 모드 저장·조회, 기본 shadow (A4)."""
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    writer = SessionSettingWriter(factory, MagicMock())
    await writer.save(MarketAnalysisSetting.defaults(), updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.level_candidates_mode == "shadow"
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), level_candidates_mode="live"
    )
    await writer.save(setting, updated_by="7", request_id="r")
    async with factory() as session:
        got = await SettingRepository(session, MagicMock()).get("r")
    assert got.level_candidates_mode == "live"


async def test_level_candidates_mode_empty_column_falls_back_to_shadow(factory):
    """A4 — 열이 비어 있으면 도메인 기본값(shadow)."""
    import dataclasses

    from sqlalchemy import select
    from src.infrastructure.market_analysis.models import MaSettingModel
    from src.infrastructure.market_analysis.repositories import (
        SessionSettingWriter,
        _to_setting,
    )

    writer = SessionSettingWriter(factory, MagicMock())
    setting = dataclasses.replace(
        MarketAnalysisSetting.defaults(), level_candidates_mode="live"
    )
    await writer.save(setting, updated_by="7", request_id="r")
    async with factory() as session:
        row = (await session.execute(select(MaSettingModel))).scalars().one()
        row.level_candidates_mode = None  # 저장하지 않고 변환만 본다
        assert _to_setting(row).level_candidates_mode == "shadow"


async def _saved_high_position(factory, **kw) -> MarketAnalysisSetting:
    import dataclasses

    from src.infrastructure.market_analysis.repositories import SessionSettingWriter

    setting = dataclasses.replace(MarketAnalysisSetting.defaults(), **kw)
    writer = SessionSettingWriter(factory, MagicMock())
    await writer.save(setting, updated_by="7", request_id="r")
    async with factory() as session:
        return await SettingRepository(session, MagicMock()).get("r")


async def test_high_position_round_trip_keeps_empty_apart_from_default(factory):
    """ma-high-position §3.2 S1 — {} 는 '모든 체제 판정 안 함', NULL 만 기본값."""
    default = MarketAnalysisSetting.defaults().high_position_by_regime
    got = await _saved_high_position(factory)
    assert (got.high_position_mode, got.high_position_by_regime) == ("shadow", default)
    got = await _saved_high_position(
        factory,
        high_position_mode="live",
        high_position_by_regime={"neutral": Decimal("65.5")},
    )
    assert got.high_position_mode == "live"
    assert got.high_position_by_regime == {"neutral": Decimal("65.5")}
    got = await _saved_high_position(factory, high_position_by_regime={})
    assert got.high_position_by_regime == {}


@pytest.mark.parametrize(
    "stored",
    # V125 직후 행은 SQL NULL — 열에 None 을 넣으면 JSON 'null' 이 저장돼 다른 경우다
    [null(), None, ["neutral"], "70", {"neutral": "65", "bear": "깨짐"}],
    ids=["sql-null", "json-null", "list", "text", "one-broken"],
)
async def test_high_position_null_and_broken_values(factory, stored):
    from sqlalchemy import update

    await _saved_high_position(factory, high_position_by_regime={})
    async with factory() as session:
        await session.execute(
            update(MaSettingModel).values(high_position_by_regime=stored)
        )
        await session.commit()
        got = await SettingRepository(session, MagicMock()).get("r")
    default = MarketAnalysisSetting.defaults().high_position_by_regime
    expected = {"neutral": Decimal("65")} if isinstance(stored, dict) else default
    assert got.high_position_by_regime == expected
