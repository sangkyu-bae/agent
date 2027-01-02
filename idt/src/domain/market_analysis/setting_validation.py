"""설정 검증 — 값의 범위와 형식 (module-8, `PUT /settings`).

Design Ref: stock-analysis-agents §5.2 — 회차 시각 HH:MM 1~6개 · 상한 1~200 · 동시 1~8 ·
slot_count 1~20 · 규칙은 KIS 7종 안. 서버 id·실행 사용자가 실제로 쓸 수 있는지는
application 이 플랫폼 조회로 따로 확인한다(외부 의존이라 여기 두지 않는다).
결과는 필드 → 사유. 비어 있으면 통과.
"""

from __future__ import annotations

import re
from decimal import Decimal

from src.domain.market_analysis.correlation import CorrelationMode
from src.domain.market_analysis.distribution import DistributionMode
from src.domain.market_analysis.extra_confirmation import ExtraConfirmationMode
from src.domain.market_analysis.financial_health import F2Mode
from src.domain.market_analysis.fundamental_gate import FundamentalGateMode
from src.domain.market_analysis.high_position import HighPositionMode
from src.domain.market_analysis.journal_recall import RecallMode
from src.domain.market_analysis.judgement_facts import JudgementParams
from src.domain.market_analysis.level_candidates import LevelCandidatesMode
from src.domain.market_analysis.macro_brief import BriefMode, StrengthBasis
from src.domain.market_analysis.position_sizing import SizingMode
from src.domain.market_analysis.reentry import ReentryMode
from src.domain.market_analysis.setting import (
    DEFAULT_RANKING_KINDS,
    DEFAULT_SIGNAL_RULES,
    MarketAnalysisSetting,
)
from src.domain.market_analysis.value_objects import Regime

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
ALLOWED_RULES = frozenset(DEFAULT_SIGNAL_RULES)
ALLOWED_RANKINGS = frozenset(DEFAULT_RANKING_KINDS)


def _range(errors: dict[str, str], name: str, value: int, low: int, high: int) -> None:
    if not low <= value <= high:
        errors[name] = f"{low}~{high} 사이여야 합니다"


class SettingValidationPolicy:
    @staticmethod
    def validate(s: MarketAnalysisSetting) -> dict[str, str]:
        errors: dict[str, str] = {}
        times = list(s.round_times)
        if not 1 <= len(times) <= 6:
            errors["round_times"] = "회차 시각은 1~6개여야 합니다"
        elif any(not _HHMM.match(t) for t in times):
            errors["round_times"] = "회차 시각은 HH:MM 형식이어야 합니다"
        elif len(set(times)) != len(times):
            errors["round_times"] = "같은 회차 시각이 두 번 있습니다"

        _range(errors, "max_per_round", s.max_per_round, 1, 200)
        _range(errors, "max_per_day", s.max_per_day, 1, 200)
        if "max_per_round" not in errors and "max_per_day" not in errors:
            if s.max_per_round > s.max_per_day:
                errors["max_per_round"] = "회차 상한은 하루 상한보다 클 수 없습니다"
        _range(errors, "max_concurrent_stocks", s.max_concurrent_stocks, 1, 8)
        _range(errors, "max_concurrent_runs", s.max_concurrent_runs, 1, 8)
        _range(errors, "slot_count", s.slot_count, 1, 20)
        _range(errors, "ranking_limit", s.ranking_limit, 1, 100)
        _range(errors, "max_principles", s.max_principles, 0, 30)

        if not s.signal_rules:
            errors["signal_rules"] = "신호 규칙을 하나 이상 골라야 합니다"
        elif unknown := sorted(set(s.signal_rules) - ALLOWED_RULES):
            errors["signal_rules"] = f"모르는 규칙: {', '.join(unknown)}"
        if unknown := sorted(set(s.ranking_kinds) - ALLOWED_RANKINGS):
            errors["ranking_kinds"] = f"모르는 순위 종류: {', '.join(unknown)}"
        if not s.ranking_kinds and not s.condition_seqs:
            errors["ranking_kinds"] = "순위 종류나 조건검색 중 하나는 있어야 합니다"

        regimes = {r.value for r in Regime}
        scores = s.min_score_by_regime
        if set(scores) != regimes:
            errors["min_score_by_regime"] = "체제 5개의 최소 점수를 모두 정해야 합니다"
        elif any(not 1 <= int(v) <= 10 for v in scores.values()):
            errors["min_score_by_regime"] = "최소 점수는 1~10 사이여야 합니다"

        _price_errors(errors, s)
        _judgement_errors(errors, s)
        _macro_errors(errors, s)
        _sizing_errors(errors, s)
        return errors


def _price_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """손익비·손절폭 기본값과 체제별 덮어쓰기 (Analysis G-5 — validate 에서 분리)."""
    if not Decimal("0.5") <= s.min_rr <= Decimal("10"):
        errors["min_rr"] = "0.5~10 사이여야 합니다"
    if not Decimal("0.5") <= s.min_stop_pct <= Decimal("30"):
        errors["min_stop_pct"] = "0.5~30 사이여야 합니다"
    if not Decimal("0.5") <= s.max_stop_pct <= Decimal("30"):
        errors["max_stop_pct"] = "0.5~30 사이여야 합니다"
    if (
        "min_stop_pct" not in errors
        and "max_stop_pct" not in errors
        and s.min_stop_pct > s.max_stop_pct
    ):
        errors["min_stop_pct"] = "최소 손절폭이 최대 손절폭보다 큽니다"
    _regime_price_errors(errors, s)


def _regime_price_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """ma-regime-price-limits §5.5 — 체제별 손익비·최대 손절폭 덮어쓰기."""
    regimes = {r.value for r in Regime}
    rr, stop = s.min_rr_by_regime, s.max_stop_pct_by_regime
    if set(rr) - regimes:
        errors["min_rr_by_regime"] = "알 수 없는 체제가 있습니다"
    elif any(not Decimal("0.5") <= v <= Decimal("10") for v in rr.values()):
        errors["min_rr_by_regime"] = "체제별 손익비는 0.5~10 사이여야 합니다"
    if set(stop) - regimes:
        errors["max_stop_pct_by_regime"] = "알 수 없는 체제가 있습니다"
    elif any(not Decimal("0.5") <= v <= Decimal("30") for v in stop.values()):
        errors["max_stop_pct_by_regime"] = "체제별 최대 손절폭은 0.5~30 사이여야 합니다"
    elif any(v < s.min_stop_pct for v in stop.values()):
        errors["max_stop_pct_by_regime"] = "최소 손절폭보다 작은 체제가 있습니다"


def _pct(
    errors: dict[str, str], name: str, value: Decimal, low: str, high: str
) -> None:
    if not Decimal(low) <= value <= Decimal(high):
        errors[name] = f"{low}~{high} 사이여야 합니다"


def _extra_confirmation_errors(
    errors: dict[str, str], s: MarketAnalysisSetting
) -> None:
    """ma-extra-confirmation §3.2 — 모드 세 값, 체제 키는 Regime 값만, 개수 0~2."""
    if s.extra_confirmation_mode not in {m.value for m in ExtraConfirmationMode}:
        errors["extra_confirmation_mode"] = "off·shadow·live 중 하나여야 합니다"
    counts = s.extra_confirmation_by_regime
    if not set(counts) <= {r.value for r in Regime}:
        errors["extra_confirmation_by_regime"] = "알 수 없는 체제가 있습니다"
    elif any(not 0 <= int(v) <= 2 for v in counts.values()):
        errors["extra_confirmation_by_regime"] = "필요 개수는 0~2 사이여야 합니다"


def _high_position_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """ma-high-position §3.2 — 모드 세 값, 체제 키는 Regime 값만, 비율 30~95."""
    if s.high_position_mode not in {m.value for m in HighPositionMode}:
        errors["high_position_mode"] = "off·shadow·live 중 하나여야 합니다"
    limits = s.high_position_by_regime
    if not set(limits) <= {r.value for r in Regime}:
        errors["high_position_by_regime"] = "알 수 없는 체제가 있습니다"
    elif any(not Decimal("30") <= v <= Decimal("95") for v in limits.values()):
        errors["high_position_by_regime"] = "고점 대비 기준은 30~95 사이여야 합니다"


def _judgement_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """ma-judgement-criteria §3.2 — 섹터 한도 · 모멘텀 하한 · 임계값 · 청산."""
    _range(errors, "max_same_sector", s.max_same_sector, 1, 20)
    _pct(errors, "max_sector_ratio", s.max_sector_ratio, "0.1", "1.0")
    _range(errors, "sector_ratio_min_positions", s.sector_ratio_min_positions, 1, 20)
    momentum = s.min_momentum_by_regime
    if set(momentum) != {r.value for r in Regime}:
        errors["min_momentum_by_regime"] = (
            "체제 5개의 최소 신호 수를 모두 정해야 합니다"
        )
    elif any(not 0 <= int(v) <= 5 for v in momentum.values()):
        errors["min_momentum_by_regime"] = "최소 신호 수는 0~5 사이여야 합니다"
    try:
        JudgementParams.from_dict(s.judgement_params)
    except ValueError as exc:
        errors["judgement_params"] = str(exc)
    _pct(errors, "trail_activation_pct", s.trail_activation_pct, "0", "50")
    _pct(errors, "trail_pct_bull", s.trail_pct_bull, "0.5", "50")
    _pct(errors, "trail_pct_other", s.trail_pct_other, "0.5", "50")
    _range(errors, "trend_exit_down_days", s.trend_exit_down_days, 2, 10)
    if not _HHMM.match(s.late_exit_time):
        errors["late_exit_time"] = "HH:MM 형식이어야 합니다"


def _macro_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """macro-sector-brief §4.2 — 모드 · 강도 봉 수 · 상위/하위 N (0 이면 그 규칙 끔)."""
    if s.macro_mode not in {m.value for m in BriefMode}:
        errors["macro_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-industry-f2 §3.5 — 같은 세 값
    if s.industry_f2_mode not in {m.value for m in F2Mode}:
        errors["industry_f2_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-server-f1-f3 §3.3 — F2 와 같은 세 값
    if s.fundamental_server_mode not in {m.value for m in F2Mode}:
        errors["fundamental_server_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-reentry-guard §3.3 — 같은 세 값
    if s.reentry_mode not in {m.value for m in ReentryMode}:
        errors["reentry_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-fundamental-gate §3.3 — 같은 세 값
    if s.fundamental_gate_mode not in {m.value for m in FundamentalGateMode}:
        errors["fundamental_gate_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-journal-recall §3.3 — on 은 live 가 아니다
    if s.journal_recall_mode not in {m.value for m in RecallMode}:
        errors["journal_recall_mode"] = "off·shadow·on 중 하나여야 합니다"
    # ma-correlation-guard §3.3 — 같은 세 값
    if s.correlation_mode not in {m.value for m in CorrelationMode}:
        errors["correlation_mode"] = "off·shadow·live 중 하나여야 합니다"
    # ma-distribution-days §3.3 — 같은 세 값
    if s.distribution_mode not in {m.value for m in DistributionMode}:
        errors["distribution_mode"] = "off·shadow·live 중 하나여야 합니다"
    _extra_confirmation_errors(errors, s)
    _high_position_errors(errors, s)
    # ma-missing-price-levels §4.2 — 같은 세 값
    if s.level_candidates_mode not in {m.value for m in LevelCandidatesMode}:
        errors["level_candidates_mode"] = "off·shadow·live 중 하나여야 합니다"
    _range(errors, "macro_bars", s.macro_bars, 5, 60)
    _range(errors, "macro_top_n", s.macro_top_n, 0, 10)
    _range(errors, "macro_bottom_n", s.macro_bottom_n, 0, 10)
    if s.macro_basis not in {b.value for b in StrengthBasis}:
        errors["macro_basis"] = "market·median 중 하나여야 합니다"


def _sizing_errors(errors: dict[str, str], s: MarketAnalysisSetting) -> None:
    """ma-position-sizing §3.2 — 모드 · 축소 비중 0.10~1.00(소수 2자리) · 여유 0~2."""
    if s.position_sizing_mode not in {m.value for m in SizingMode}:
        errors["position_sizing_mode"] = "off·shadow·live 중 하나여야 합니다"
    _pct(errors, "reduced_slot_weight", s.reduced_slot_weight, "0.10", "1.00")
    exponent = s.reduced_slot_weight.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        errors["reduced_slot_weight"] = "소수 둘째 자리까지 입력합니다"
    _range(errors, "sizing_score_margin", s.sizing_score_margin, 0, 2)
