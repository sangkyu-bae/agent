"""시장 분석 저장소 — module-1: 설정 조회.

Design Ref: stock-analysis-agents §3.3 ma_setting. 행이 없으면 기본값을 돌려준다
(V101 이 기본 행을 넣지만, 테스트·빈 DB 에서도 모듈이 동작해야 한다).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.setting import MarketAnalysisSetting
from src.infrastructure.market_analysis.models import MaSettingModel

SETTING_ROW_ID = 1


def _to_setting(row: MaSettingModel) -> MarketAnalysisSetting:
    return MarketAnalysisSetting(
        enabled=bool(row.enabled),
        round_times=tuple(row.round_times or ()),
        max_per_round=row.max_per_round,
        max_per_day=row.max_per_day,
        max_concurrent_stocks=row.max_concurrent_stocks,
        max_concurrent_runs=row.max_concurrent_runs,
        signal_rules=tuple(row.signal_rules or ()),
        rule_params=row.rule_params,
        ranking_kinds=tuple(row.ranking_kinds or ()),
        ranking_limit=row.ranking_limit,
        condition_seqs=tuple(str(s) for s in (row.condition_seqs or ())),
        intraday_entry_allowed=bool(row.intraday_entry_allowed),
        slot_count=row.slot_count,
        min_score_by_regime={
            k: int(v) for k, v in (row.min_score_by_regime or {}).items()
        },
        min_rr=Decimal(str(row.min_rr)),
        max_stop_pct=Decimal(str(row.max_stop_pct)),
        min_stop_pct=Decimal(str(row.min_stop_pct)),
        max_principles=row.max_principles,
        principle_auto_activate=bool(row.principle_auto_activate),
        run_as_user_id=row.run_as_user_id,
        kis_server_id=row.kis_server_id,
        dart_server_id=row.dart_server_id,
        perplexity_server_id=row.perplexity_server_id,
        **_judgement_fields(row),
    )


def _judgement_fields(row: MaSettingModel) -> dict:
    """ma-judgement-criteria §3.2 — V106 컬럼. JSON NULL 은 도메인 기본값."""
    defaults = MarketAnalysisSetting.defaults()
    momentum = row.min_momentum_by_regime
    return {
        "max_same_sector": row.max_same_sector,
        "max_sector_ratio": Decimal(str(row.max_sector_ratio)),
        "sector_ratio_min_positions": row.sector_ratio_min_positions,
        "min_momentum_by_regime": (
            {k: int(v) for k, v in momentum.items()}
            if momentum
            else dict(defaults.min_momentum_by_regime)
        ),
        "judgement_params": row.judgement_params or None,
        "trail_activation_pct": Decimal(str(row.trail_activation_pct)),
        "trail_pct_bull": Decimal(str(row.trail_pct_bull)),
        "trail_pct_other": Decimal(str(row.trail_pct_other)),
        "trend_exit_down_days": row.trend_exit_down_days,
        "late_exit_time": row.late_exit_time,
        # macro-sector-brief §3.4 (V108)
        "macro_mode": row.macro_mode or defaults.macro_mode,
        "macro_bars": row.macro_bars,
        "macro_top_n": row.macro_top_n,
        "macro_bottom_n": row.macro_bottom_n,
        "macro_basis": row.macro_basis or defaults.macro_basis,
        # ma-industry-f2 §3.5 (V110)
        "industry_f2_mode": row.industry_f2_mode or defaults.industry_f2_mode,
        # ma-reentry-guard §3.3 (V111)
        "reentry_mode": row.reentry_mode or defaults.reentry_mode,
        # ma-fundamental-gate §3.3 (V112)
        "fundamental_gate_mode": row.fundamental_gate_mode
        or defaults.fundamental_gate_mode,
        # ma-journal-recall §3.3 (V113)
        "journal_recall_mode": row.journal_recall_mode or defaults.journal_recall_mode,
        "correlation_mode": row.correlation_mode or defaults.correlation_mode,
        "distribution_mode": row.distribution_mode or defaults.distribution_mode,
        # ma-server-f1-f3 §3.4 (V117)
        "fundamental_server_mode": row.fundamental_server_mode
        or defaults.fundamental_server_mode,
        # ma-position-sizing §3.3 (V118)
        "position_sizing_mode": row.position_sizing_mode
        or defaults.position_sizing_mode,
        "reduced_slot_weight": _decimal_or(
            row.reduced_slot_weight, defaults.reduced_slot_weight
        ),
        "sizing_score_margin": row.sizing_score_margin
        if row.sizing_score_margin is not None
        else defaults.sizing_score_margin,
        # ma-extra-confirmation §3.3 (V119) — JSON NULL 은 도메인 기본값
        "extra_confirmation_mode": row.extra_confirmation_mode
        or defaults.extra_confirmation_mode,
        "extra_confirmation_by_regime": _int_map(row.extra_confirmation_by_regime)
        or dict(defaults.extra_confirmation_by_regime),
        # ma-missing-price-levels §3.4 (V123)
        "level_candidates_mode": row.level_candidates_mode
        or defaults.level_candidates_mode,
        # ma-high-position §3.2 (V125) — {} 는 '판정 안 함', NULL·깨진 JSON 은 기본값
        "high_position_mode": row.high_position_mode or defaults.high_position_mode,
        "high_position_by_regime": _decimal_map(row.high_position_by_regime)
        if isinstance(row.high_position_by_regime, dict)
        else dict(defaults.high_position_by_regime),
        # ma-regime-price-limits §3.2 (V116) — NULL 은 덮어쓰기 없음
        "min_rr_by_regime": _decimal_map(row.min_rr_by_regime),
        "max_stop_pct_by_regime": _decimal_map(row.max_stop_pct_by_regime),
    }


def _decimal_or(raw: Any, default: Decimal) -> Decimal:
    return default if raw is None else Decimal(str(raw))


def _int_map(raw: dict | None) -> dict[str, int]:
    return {str(k): int(v) for k, v in (raw or {}).items()}


def _decimal_map(raw: dict | None) -> dict[str, Decimal]:
    """체제 → 값. 깨진 값은 건너뛴다(키가 없는 것과 같다) — 회차가 멈추지 않게."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Decimal] = {}
    for key, value in raw.items():
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            continue
        if number.is_finite():  # Analysis G-2 — NaN·무한은 비교에서 예외
            out[str(key)] = number
    return out


class SettingRepository:
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def get(self, request_id: str) -> MarketAnalysisSetting:
        try:
            row = (
                await self._session.execute(
                    select(MaSettingModel).where(MaSettingModel.id == SETTING_ROW_ID)
                )
            ).scalar_one_or_none()
        except Exception as e:
            self._logger.error(
                "market_analysis setting read failed",
                exception=e,
                request_id=request_id,
            )
            raise
        if row is None:
            return MarketAnalysisSetting.defaults()
        return _to_setting(row)


def _setting_values(s: MarketAnalysisSetting) -> dict:
    return {
        "enabled": s.enabled,
        "round_times": list(s.round_times),
        "max_per_round": s.max_per_round,
        "max_per_day": s.max_per_day,
        "max_concurrent_stocks": s.max_concurrent_stocks,
        "max_concurrent_runs": s.max_concurrent_runs,
        "signal_rules": list(s.signal_rules),
        "rule_params": s.rule_params,
        "ranking_kinds": list(s.ranking_kinds),
        "ranking_limit": s.ranking_limit,
        "condition_seqs": list(s.condition_seqs),
        "intraday_entry_allowed": s.intraday_entry_allowed,
        "slot_count": s.slot_count,
        "min_score_by_regime": dict(s.min_score_by_regime),
        "min_rr": s.min_rr,
        "max_stop_pct": s.max_stop_pct,
        "min_stop_pct": s.min_stop_pct,
        "max_principles": s.max_principles,
        "principle_auto_activate": s.principle_auto_activate,
        "run_as_user_id": s.run_as_user_id,
        "kis_server_id": s.kis_server_id,
        "dart_server_id": s.dart_server_id,
        "perplexity_server_id": s.perplexity_server_id,
        "max_same_sector": s.max_same_sector,
        "max_sector_ratio": s.max_sector_ratio,
        "sector_ratio_min_positions": s.sector_ratio_min_positions,
        "min_momentum_by_regime": dict(s.min_momentum_by_regime),
        "judgement_params": s.judgement_params,
        "trail_activation_pct": s.trail_activation_pct,
        "trail_pct_bull": s.trail_pct_bull,
        "trail_pct_other": s.trail_pct_other,
        "trend_exit_down_days": s.trend_exit_down_days,
        "late_exit_time": s.late_exit_time,
        "macro_mode": s.macro_mode,
        "macro_bars": s.macro_bars,
        "macro_top_n": s.macro_top_n,
        "macro_bottom_n": s.macro_bottom_n,
        "macro_basis": s.macro_basis,
        "industry_f2_mode": s.industry_f2_mode,
        "reentry_mode": s.reentry_mode,
        "fundamental_gate_mode": s.fundamental_gate_mode,
        "journal_recall_mode": s.journal_recall_mode,
        "correlation_mode": s.correlation_mode,
        "distribution_mode": s.distribution_mode,
        "fundamental_server_mode": s.fundamental_server_mode,
        "position_sizing_mode": s.position_sizing_mode,
        "reduced_slot_weight": s.reduced_slot_weight,
        "sizing_score_margin": s.sizing_score_margin,
        "extra_confirmation_mode": s.extra_confirmation_mode,
        "extra_confirmation_by_regime": dict(s.extra_confirmation_by_regime),
        "level_candidates_mode": s.level_candidates_mode,
        # 문자열로 저장 — JSON 숫자 변환 없이 소수 그대로
        "high_position_mode": s.high_position_mode,
        "high_position_by_regime": {
            k: str(v) for k, v in s.high_position_by_regime.items()
        },
        "min_rr_by_regime": {k: str(v) for k, v in s.min_rr_by_regime.items()} or None,
        "max_stop_pct_by_regime": {
            k: str(v) for k, v in s.max_stop_pct_by_regime.items()
        }
        or None,
    }


class SessionSettingWriter:
    """application.ports.SettingWriter —
    module-8. 단일 행(id=1)을 덮어쓴다(없으면 만든다)."""

    def __init__(
        self, session_factory: Callable[[], Any], logger: LoggerInterface
    ) -> None:
        self._sf = session_factory
        self._logger = logger

    async def save(
        self, setting: MarketAnalysisSetting, *, updated_by: str, request_id: str
    ) -> None:
        values = {
            **_setting_values(setting),
            "updated_by": updated_by[:100],
            "updated_at": datetime.now(UTC).replace(tzinfo=None),
        }
        async with self._sf() as session, session.begin():
            row = await session.get(MaSettingModel, SETTING_ROW_ID)
            if row is None:
                session.add(MaSettingModel(id=SETTING_ROW_ID, **values))
            else:
                for key, value in values.items():
                    setattr(row, key, value)
