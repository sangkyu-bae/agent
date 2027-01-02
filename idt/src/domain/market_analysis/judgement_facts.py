"""판단 사실 — 값 타입 · 모멘텀 신호 · 추세 게이트 · 과열 · 거절 코드.

Design Ref: ma-judgement-criteria §3.1, §5.2, §5.3.
사실은 서버가 도구 결과에서 계산한다(application/facts.py).
이 모듈은 계산된 사실로 신호·게이트를 판정하는 순수 규칙만 둔다.
재료가 없으면 판정하지 않는다 — 신호는 켜지지 않고 게이트는 None(막지 않음).
신호 정의·임계값은 이 프로젝트에서 새로 정했다
(prism-insight 문장·수치표를 옮기지 않음).
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.financial_health import FinancialHealth
from src.domain.market_analysis.fundamental_server import EarningsFacts


class EvidenceStatus(StrEnum):
    OK = "OK"
    NOT_REQUESTED = "NOT_REQUESTED"
    """서버가 설정되지 않아 부르지 않았다."""
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    """불렀지만 실패했다."""
    NOT_IN_INPUT = "NOT_IN_INPUT"
    """응답은 왔지만 계산할 값이 부족하다(봉 수 부족 등)."""
    PROVISIONAL = "PROVISIONAL"
    """장중 미확정 봉 기준이다."""


class MomentumSignal(StrEnum):
    VOLUME_SURGE = "VOLUME_SURGE"
    SMART_MONEY = "SMART_MONEY"
    NEAR_HIGH = "NEAR_HIGH"
    SECTOR_UP = "SECTOR_UP"
    BREAKOUT = "BREAKOUT"


class RejectionCode(StrEnum):
    """매수 판단 에이전트의 미진입 사유 코드 (§5.2).

    목록 밖 값은 버린다.
    """

    SCORE_LOW = "SCORE_LOW"
    FUNDAMENTAL_FAIL = "FUNDAMENTAL_FAIL"
    MOMENTUM_LOW = "MOMENTUM_LOW"
    TREND_GATE = "TREND_GATE"
    OVERHEATED = "OVERHEATED"
    NEGATIVE_EVENT = "NEGATIVE_EVENT"
    NO_PRICE_LEVEL = "NO_PRICE_LEVEL"
    DATA_INSUFFICIENT = "DATA_INSUFFICIENT"


@dataclass(frozen=True)
class JudgementParams:
    """신호·게이트 임계값. `ma_setting.judgement_params`(JSON)로 항목별 덮어쓴다."""

    volume_surge: Decimal = Decimal("2.0")
    smart_days: int = 3
    near_high_pct: Decimal = Decimal("95")
    breakout_volume: Decimal = Decimal("1.5")
    trend_gate_gap_pct: Decimal = Decimal("-5")
    overheat_rsi: Decimal = Decimal("80")
    overheat_gap_pct: Decimal = Decimal("20")
    # ma-industry-f2 §3.2 — 재무 건전성(F2) 서버 판정 기준
    max_debt_ratio_pct: Decimal = Decimal("200")
    # ma-reentry-guard §3.2 — 손실 청산 후 재진입 냉각 (달력일·손실 청산 횟수)
    reentry_cooldown_days: int = 14
    reentry_max_losses: int = 1
    # ma-fundamental-gate §3.2 — 약세장 재무 게이트 허용 fail 수 (4 면 사실상 끔)
    fundamental_max_fails_bear: int = 0
    fundamental_max_fails_strong_bear: int = 0
    # ma-correlation-guard §3.2 — 보유 종목 동반 등락 (거래일·상관 문턱·묶음 한도)
    correlation_window: int = 60
    correlation_threshold: Decimal = Decimal("0.70")
    correlation_max_held: int = 1
    # ma-distribution-days §3.2 — 지수 분산일 (하락률 %·확정 거래일·기준 일수)
    distribution_decline_pct: Decimal = Decimal("0.20")
    distribution_window: int = 25
    distribution_threshold: int = 5
    # ma-server-f1-f3 §3.2 — F3 성장성 ROE 문턱(%)
    min_roe_pct: Decimal = Decimal("5")
    # ma-high-position §3.2 — 고점 대비 위치를 판정할 최소 일봉 수
    high_position_min_bars: int = 200

    @classmethod
    def keys(cls) -> frozenset[str]:
        return frozenset(f.name for f in fields(cls))

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> JudgementParams:
        """알려진 키만 받는다. 형식 오류는 ValueError (설정 검증이 먼저 막는다)."""
        if not raw:
            return cls()
        unknown = set(raw) - cls.keys()
        if unknown:
            raise ValueError(f"모르는 임계값: {', '.join(sorted(unknown))}")
        values: dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in raw:
                continue
            try:
                values[f.name] = (
                    int(raw[f.name])
                    if f.type in (int, "int")
                    else Decimal(str(raw[f.name]))
                )
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError(f"{f.name} 값이 숫자가 아닙니다") from exc
            if isinstance(values[f.name], Decimal) and not values[f.name].is_finite():
                raise ValueError(f"{f.name} 값이 숫자가 아닙니다")
        _check_ranges(values)
        return cls(**values)


# 범위가 정해진 임계값 — (최소, 최대) 포함
_RANGES: dict[str, tuple[Decimal | int, Decimal | int]] = {
    "reentry_cooldown_days": (1, 90),
    "reentry_max_losses": (1, 5),
    "fundamental_max_fails_bear": (0, 4),
    "fundamental_max_fails_strong_bear": (0, 4),
    # 대상 사전 수집이 250봉이라 수익률은 249개까지
    "correlation_window": (20, 249),
    "correlation_threshold": (Decimal("0.50"), Decimal("0.95")),
    "correlation_max_held": (1, 5),
    # 체제 단계가 KOSDAQ 61봉을 받으므로 기간은 60까지
    "distribution_decline_pct": (Decimal("0.10"), Decimal("1.00")),
    "distribution_window": (10, 60),
    "distribution_threshold": (1, 15),
    "min_roe_pct": (Decimal("0"), Decimal("100")),
    # 사전 수집이 250봉이라 그보다 크면 늘 '봉 부족'이 된다
    "high_position_min_bars": (60, 250),
}


def _check_ranges(values: dict[str, Any]) -> None:
    for name, (low, high) in _RANGES.items():
        if name in values and not low <= values[name] <= high:
            raise ValueError(f"{name} 값은 {low}~{high} 사이여야 합니다")


def _s(value: Any) -> Any:
    return str(value) if isinstance(value, Decimal) else value


@dataclass(frozen=True)
class JudgementFacts:
    close: Decimal | None
    ma: dict[int, Decimal | None]
    """5·20·60·120일 이동평균."""
    ma20_slope_pct: Decimal | None
    ma60_slope_pct: Decimal | None
    gap_ma20_pct: Decimal | None
    volume_ratio: Decimal | None
    rsi14: Decimal | None
    foreign_streak: int | None
    """연속 순매수(+) / 순매도(-) 일수."""
    institution_streak: int | None
    smart_streak: int | None
    """외국인+기관 합계 기준 연속 일수."""
    smart_net_5d: int | None
    """외국인+기관 5일 누적 순매수 금액(백만원)."""
    high_n: Decimal | None
    high_n_bars: int
    near_high_pct: Decimal | None
    breakout: bool | None
    sector_change_20d: Decimal | None
    board_change_20d: Decimal | None
    sector_above_ma20: bool | None
    provisional: bool
    status: dict[str, EvidenceStatus] = field(default_factory=dict)
    # ma-industry-f2 §3.2 — 금융업 판별·부채비율 (pass/fail 은 판단 시점 기준값으로)
    health: FinancialHealth | None = None
    # ma-server-f1-f3 §3.1 — F1·F3 서버 판정 재료. 프롬프트(to_dict)에는 싣지 않는다
    earnings: EarningsFacts | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            f.name: _s(getattr(self, f.name))
            for f in fields(self)
            if f.name != "earnings"
        }
        data["ma"] = {str(k): _s(v) for k, v in self.ma.items()}
        data["status"] = {k: str(v) for k, v in self.status.items()}
        data["health"] = self.health.to_dict() if self.health else None
        return data


def _at_least(value: Decimal | int | None, threshold: Decimal | int) -> bool:
    return value is not None and value >= threshold


def _sector_up(f: JudgementFacts) -> bool:
    if f.sector_change_20d is None or f.board_change_20d is None:
        return False
    beats = f.sector_change_20d > max(Decimal(0), f.board_change_20d)
    return beats and f.sector_above_ma20 is True


def momentum_signals(
    f: JudgementFacts, p: JudgementParams
) -> tuple[MomentumSignal, ...]:
    """켜진 신호(정의 순서).

    장중 미확정 봉이면 거래량 기반 신호 2개는 판정하지 않는다.
    """
    volume_ok = not f.provisional
    hits = {
        MomentumSignal.VOLUME_SURGE: volume_ok
        and _at_least(f.volume_ratio, p.volume_surge),
        MomentumSignal.SMART_MONEY: _at_least(f.smart_streak, p.smart_days),
        MomentumSignal.NEAR_HIGH: _at_least(f.near_high_pct, p.near_high_pct),
        MomentumSignal.SECTOR_UP: _sector_up(f),
        MomentumSignal.BREAKOUT: volume_ok
        and f.breakout is True
        and _at_least(f.volume_ratio, p.breakout_volume),
    }
    return tuple(signal for signal, hit in hits.items() if hit)


def trend_gate(f: JudgementFacts, p: JudgementParams) -> bool | None:
    """60일선 아래 + 20일선 하락 + 20일선 대비 gap 이하.

    재료가 없으면 None(막지 않음).
    """
    ma60 = f.ma.get(60)
    if (
        f.close is None
        or ma60 is None
        or f.ma20_slope_pct is None
        or f.gap_ma20_pct is None
    ):
        return None
    return (
        f.close < ma60
        and f.ma20_slope_pct < 0
        and f.gap_ma20_pct <= p.trend_gate_gap_pct
    )


def overheated(f: JudgementFacts, p: JudgementParams) -> bool | None:
    """RSI 과매수 + 20일선 대비 급등 + 외국인·기관 5일 순매도. 재료가 없으면 None."""
    if f.rsi14 is None or f.gap_ma20_pct is None or f.smart_net_5d is None:
        return None
    return (
        f.rsi14 >= p.overheat_rsi
        and f.gap_ma20_pct >= p.overheat_gap_pct
        and f.smart_net_5d < 0
    )
