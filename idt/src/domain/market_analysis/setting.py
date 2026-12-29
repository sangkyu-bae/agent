"""시장 분석 모듈 설정 (ma_setting 단일 행).

Design Ref: stock-analysis-agents §1.3(Plan Q1~Q7 기본값), §3.3, §5.2.
env 가 아니라 DB 에 두고 화면에서 바꾼다 (Plan §8.3). 행이 없으면 defaults() 를 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

# mcp-kis-server scan_signals 규칙 7종 — D6: 기본은 전부
DEFAULT_SIGNAL_RULES: tuple[str, ...] = (
    "ma_cross",
    "rsi_threshold",
    "bollinger_break",
    "macd_cross",
    "volume_spike",
    "gap",
    "closing_strength",
)
DEFAULT_RANKING_KINDS: tuple[str, ...] = ("volume", "fluctuation", "volume_power")
DEFAULT_ROUND_TIMES: tuple[str, ...] = ("10:00", "14:00", "18:10")


def _default_min_scores() -> dict[str, int]:
    return {"strong_bull": 5, "bull": 6, "neutral": 6, "bear": 7, "strong_bear": 8}


def _default_min_momentum() -> dict[str, int]:
    """ma-judgement-criteria §3.2 — 하락 체제일수록 모멘텀 신호를 더 요구한다."""
    return {"strong_bull": 1, "bull": 1, "neutral": 1, "bear": 2, "strong_bear": 2}


def _default_extra_confirmation() -> dict[str, int]:
    """ma-extra-confirmation §3.2 — 약세·강한 약세만 확인 요소 1개를 요구한다."""
    return {"strong_bull": 0, "bull": 0, "neutral": 0, "bear": 1, "strong_bear": 1}


def _default_high_position() -> dict[str, Decimal]:
    """ma-high-position §3.2 — 강세 둘은 키가 없어 판정하지 않는다."""
    return {r: Decimal("70") for r in ("neutral", "bear", "strong_bear")}


@dataclass(frozen=True)
class PriceLimits:
    """ma-regime-price-limits §3.1 — 한 체제의 진입 가격 조건."""

    min_rr: Decimal
    max_stop_pct: Decimal
    overridden: bool  # 이 체제에 덮어쓰기가 있음 — 사유 문자열에 체제 표시


@dataclass(frozen=True)
class MarketAnalysisSetting:
    # Plan FR-01: 자동 분석 스위치 — 꺼진 채로 시작한다
    enabled: bool = False
    round_times: tuple[str, ...] = DEFAULT_ROUND_TIMES
    # Plan FR-02: 비용 사고 방지 상한 (M8 실측 후 조정)
    max_per_round: int = 20
    max_per_day: int = 50
    max_concurrent_stocks: int = 2
    max_concurrent_runs: int = 4
    signal_rules: tuple[str, ...] = DEFAULT_SIGNAL_RULES
    rule_params: dict[str, Any] | None = None
    ranking_kinds: tuple[str, ...] = DEFAULT_RANKING_KINDS
    ranking_limit: int = 30
    condition_seqs: tuple[str, ...] = ()
    intraday_entry_allowed: bool = True
    slot_count: int = 10
    min_score_by_regime: dict[str, int] = field(default_factory=_default_min_scores)
    min_rr: Decimal = Decimal("2.00")
    max_stop_pct: Decimal = Decimal("7.00")
    min_stop_pct: Decimal = Decimal("2.00")
    # ma-regime-price-limits §3.1 (V116) — 체제별 덮어쓰기, 없는 체제는 위 값
    min_rr_by_regime: dict[str, Decimal] = field(default_factory=dict)
    max_stop_pct_by_regime: dict[str, Decimal] = field(default_factory=dict)
    max_principles: int = 10
    # DD9: 원칙 후보는 비활성으로 저장, 운영자가 켠다
    principle_auto_activate: bool = False
    run_as_user_id: str | None = None
    kis_server_id: str | None = None
    dart_server_id: str | None = None
    perplexity_server_id: str | None = None
    # ma-judgement-criteria §3.2 — 섹터 한도 (종목 수 + 비율)
    max_same_sector: int = 3
    max_sector_ratio: Decimal = Decimal("0.30")
    sector_ratio_min_positions: int = 4
    # 체제별 최소 모멘텀 신호 수, 신호·게이트 임계값(None 이면 JudgementParams 기본값)
    min_momentum_by_regime: dict[str, int] = field(
        default_factory=_default_min_momentum
    )
    judgement_params: dict[str, Any] | None = None
    # 청산 — 목표가는 마일스톤 (§5.4)
    # 트레일링·추세 약화는 late_exit_time 이후 회차에서만
    trail_activation_pct: Decimal = Decimal("5.00")
    trail_pct_bull: Decimal = Decimal("8.00")
    trail_pct_other: Decimal = Decimal("5.00")
    trend_exit_down_days: int = 3
    late_exit_time: str = "14:00"
    # macro-sector-brief §3.4 — 시장 브리프 보정 (기본 기록만)
    macro_mode: str = "shadow"
    macro_bars: int = 20
    macro_top_n: int = 3
    macro_bottom_n: int = 3
    # design §12 O1 — 순위·보정 기준 market|median (둘 다 강도표에 남는다)
    macro_basis: str = "median"
    # ma-industry-f2 §3.5 (V110) — 재무 건전성(F2) 서버 판정 off|shadow|live
    industry_f2_mode: str = "shadow"
    # ma-reentry-guard §3.3 (V111) — 손실 청산 후 재진입 냉각 off|shadow|live
    reentry_mode: str = "shadow"
    # ma-fundamental-gate §3.3 (V112) — 약세장 재무 미달 게이트 off|shadow|live
    fundamental_gate_mode: str = "shadow"
    # ma-journal-recall §3.3 (V113) — 비슷한 과거 거래 주입 off|shadow|on
    journal_recall_mode: str = "shadow"
    # ma-correlation-guard §3.3 — 보유 종목 동반 등락 게이트 off|shadow|live
    correlation_mode: str = "shadow"
    # ma-distribution-days §3.3 — 시장 분산일 게이트 off|shadow|live
    distribution_mode: str = "shadow"
    # ma-extra-confirmation §3.2 (V119) — 약세 체제 추가 확인 off|shadow|live
    extra_confirmation_mode: str = "shadow"
    extra_confirmation_by_regime: dict[str, int] = field(
        default_factory=_default_extra_confirmation
    )
    # ma-missing-price-levels §3.4 (V123) — 서버 가격 후보 off|shadow|live
    level_candidates_mode: str = "shadow"
    # ma-high-position §3.2 (V125) — 고점 대비 최소 비율(%), 키 없는 체제는 판정 안 함
    high_position_mode: str = "shadow"
    high_position_by_regime: dict[str, Decimal] = field(
        default_factory=_default_high_position
    )
    # ma-server-f1-f3 §3.3 (V117) — 재무 확인 F1·F3 서버 판정 off|shadow|live
    fundamental_server_mode: str = "shadow"
    # ma-position-sizing §3.2 (V118) — 진입 비중 축소 off|shadow|live
    position_sizing_mode: str = "shadow"
    reduced_slot_weight: Decimal = Decimal("0.50")
    sizing_score_margin: int = 0

    @classmethod
    def defaults(cls) -> MarketAnalysisSetting:
        return cls()

    def min_score(self, regime: str) -> int:
        """체제별 최소 매수 점수 — 진입 게이트·비중 정책이 같이 쓰는 결정 지점."""
        return self.min_score_by_regime.get(regime, 10)

    def price_limits(self, regime: str | None) -> PriceLimits:
        """ma-regime-price-limits §3.1 — 체제의 손익비·최대 손절폭 (결정 지점 하나)."""
        rr = self.min_rr_by_regime.get(regime) if regime else None
        stop = self.max_stop_pct_by_regime.get(regime) if regime else None
        return PriceLimits(
            min_rr=self.min_rr if rr is None else rr,
            max_stop_pct=self.max_stop_pct if stop is None else stop,
            overridden=rr is not None or stop is not None,
        )
