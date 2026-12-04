"""가상 계좌 결정론 정책 — 체제 · 진입 게이트 · 청산 · 성과.

Design Ref: stock-analysis-agents §6,
§1.1-2(판단은 재현 가능하게 — LLM 숫자는 입력일 뿐).
게이트의 가격은 판단 시점 시세(get_quote)다. 진입·청산 여부를 LLM 이 정하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal

from src.domain.market_analysis.setting import MarketAnalysisSetting, PriceLimits
from src.domain.market_analysis.value_objects import Regime

_TWO = Decimal("0.01")
_FOUR = Decimal("0.0001")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    return value.quantize(_FOUR, rounding=ROUND_HALF_UP)


# ── 판단 출력 (에이전트 JSON 을 검증한 뒤의 값) ─────────────────────────────


@dataclass(frozen=True)
class BuyVerdict:
    score: int
    decision: Literal["enter", "skip"]
    target_price: Decimal | None
    stop_loss: Decimal | None
    investment_period: str | None
    rationale: str
    skip_reason: str | None
    # ma-judgement-criteria §5.2 — 섹터는 서버가 정한다(모델 값 없음)
    fundamental_check: dict[str, dict[str, str]] | None = None
    momentum_signal_count: int | None = None
    """모델이 센 신호 수 — 서버 판정과 다르면 서버 값을 쓴다 (§5.3)."""
    rejection_codes: tuple[str, ...] = ()
    unknown_codes: tuple[str, ...] = ()
    """허용 목록 밖이라 버린 미진입 사유 (측정용)."""


@dataclass(frozen=True)
class SellVerdict:
    action: Literal["hold", "sell", "adjust"]
    new_target_price: Decimal | None
    new_stop_loss: Decimal | None
    confidence: int
    reason: str


# ── 체제 ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RegimeResult:
    regime: Regime
    close: Decimal | None
    ma20: Decimal | None
    ma60: Decimal | None
    r20: Decimal | None
    insufficient: bool


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, _ZERO) / Decimal(len(values))


class RegimePolicy:
    STRONG_PCT = Decimal("5")

    @staticmethod
    def decide(closes: list[Decimal]) -> RegimeResult:
        """KOSPI 종가(오래된 순). C·MA20·MA60·20일 수익률 R20 로 5단계 (Design §6)."""
        if len(closes) < 60:
            last = closes[-1] if closes else None
            return RegimeResult(Regime.NEUTRAL, last, None, None, None, True)
        c = closes[-1]
        ma20 = _mean(closes[-20:])
        ma60 = _mean(closes[-60:])
        r20 = (c / closes[-21] - 1) * _HUNDRED
        strong = RegimePolicy.STRONG_PCT
        if c > ma20 > ma60 and r20 >= strong:
            regime = Regime.STRONG_BULL
        elif c < ma20 < ma60 and r20 <= -strong:
            regime = Regime.STRONG_BEAR
        elif c > ma20 and ma20 >= ma60:
            regime = Regime.BULL
        elif c < ma20 and ma20 < ma60:
            regime = Regime.BEAR
        else:
            regime = Regime.NEUTRAL
        return RegimeResult(regime, c, _q2(ma20), _q2(ma60), _q2(r20), False)


# ── 진입 게이트 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reasons: tuple[str, ...]
    price: Decimal
    rr: Decimal | None
    stop_pct: Decimal | None

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "reasons": list(self.reasons),
            "price": str(self.price),
            "rr": None if self.rr is None else str(self.rr),
            "stop_pct": None if self.stop_pct is None else str(self.stop_pct),
        }


class EntryGatePolicy:
    @staticmethod
    def check(
        verdict: BuyVerdict,
        *,
        price: Decimal,
        regime: Regime,
        setting: MarketAnalysisSetting,
        open_positions: int,
        already_held: bool,
        provisional: bool,
        momentum_count: int | None = None,
        trend_gate_hit: bool | None = None,
        sector_reasons: tuple[str, ...] = (),
        score_adjustment: int = 0,
        extra_reasons: tuple[str, ...] = (),
    ) -> GateResult:
        """모든 조건을 검사해 사유를 쌓는다 — 하나라도 있으면 진입하지 않는다.

        ma-judgement-criteria §5.3: 모멘텀 신호 수·추세 게이트는 서버가 계산한 사실이다.
        None 이면 판정하지 않는다(재료 없음 · 구 호출부).
        macro-sector-brief §3.3: score_adjustment(시장 브리프 보정)는 최소 점수 비교에만
        쓴다. 0 이면 기존 결과(사유 문자열 포함)와 같다.
        """
        reasons: list[str] = []
        if verdict.decision != "enter":
            reasons.append("DECISION_SKIP")
        minimum = setting.min_score_by_regime.get(regime.value, 10)
        score = effective_score(verdict.score, score_adjustment)
        if score < minimum:
            reasons.append(f"SCORE_BELOW_MIN({score}<{minimum}, {regime.value})")
        limits = setting.price_limits(regime.value)  # ma-regime-price-limits §5.1
        level_reasons, rr, stop_pct = _level_reasons(
            verdict, price, setting, limits, regime.value
        )
        reasons += level_reasons
        if open_positions >= setting.slot_count:
            reasons.append("NO_SLOT")
        if already_held:
            reasons.append("ALREADY_HELD")
        if provisional and not setting.intraday_entry_allowed:
            reasons.append("INTRADAY_ENTRY_OFF")
        reasons += _criteria_reasons(regime, setting, momentum_count, trend_gate_hit)
        reasons += (*sector_reasons, *extra_reasons)  # 재진입·재무 게이트: live 만
        return GateResult(not reasons, tuple(reasons), price, rr, stop_pct)


def effective_score(score: int, adjustment: int) -> int:
    """보정 점수 — 1~10 으로 자른다 (macro-sector-brief §3.3)."""
    return max(1, min(10, score + adjustment))


def _level_reasons(
    verdict: BuyVerdict,
    price: Decimal,
    setting: MarketAnalysisSetting,
    limits: PriceLimits,
    regime: str,
) -> tuple[list[str], Decimal | None, Decimal | None]:
    """목표가·손절가 위치 · 손절폭 · 손익비 (사유, 손익비, 손절폭)."""
    target, stop = verdict.target_price, verdict.stop_loss
    if target is None or stop is None:
        return ["PRICE_LEVELS_MISSING"], None, None
    if not stop < price < target:
        return ["LEVELS_INVALID"], None, None
    stop_pct = _q2((price - stop) / price * _HUNDRED)
    rr = _q2((target - price) / (price - stop))
    # 덮어쓴 체제만 사유에 체제를 붙인다 — 없으면 기존 문자열 그대로
    tag = f", {regime}" if limits.overridden else ""
    reasons: list[str] = []
    if stop_pct > limits.max_stop_pct:
        reasons.append(f"STOP_TOO_WIDE({stop_pct}>{_q2(limits.max_stop_pct)}{tag})")
    if stop_pct < setting.min_stop_pct:
        reasons.append(f"STOP_TOO_TIGHT({stop_pct}<{_q2(setting.min_stop_pct)})")
    if rr < limits.min_rr:
        reasons.append(f"RR_BELOW_MIN({rr}<{_q2(limits.min_rr)}{tag})")
    return reasons, rr, stop_pct


def _criteria_reasons(
    regime: Regime,
    setting: MarketAnalysisSetting,
    momentum_count: int | None,
    trend_gate_hit: bool | None,
) -> list[str]:
    reasons: list[str] = []
    if momentum_count is not None:
        need = setting.min_momentum_by_regime.get(regime.value, 0)
        if momentum_count < need:
            reasons.append(
                f"MOMENTUM_BELOW_MIN({momentum_count}<{need}, {regime.value})"
            )
    if trend_gate_hit is True:
        reasons.append("TREND_GATE")
    return reasons


# ── 청산 ──────────────────────────────────────────────────────────────────


class ExitReason(StrEnum):
    TARGET = "target"
    """이전 버전 청산 사유 — 과거 행에만 남는다.

    ma-judgement-criteria §5.4: 목표가는 마일스톤이다.
    """
    STOP = "stop"
    JUDGE = "judge"
    TRAIL = "trail"
    TREND = "trend"


_BULL_REGIMES = frozenset({Regime.STRONG_BULL, Regime.BULL})


@dataclass(frozen=True)
class ExitInput:
    price: Decimal
    entry_price: Decimal
    stop_loss: Decimal
    peak_price: Decimal
    regime: Regime
    late_round: bool
    """회차 시각 >= setting.late_exit_time — 트레일링·추세 약화는 이때만 청산한다."""
    trend_weak: bool | None


class ExitPolicy:
    @staticmethod
    def decide(x: ExitInput, setting: MarketAnalysisSetting) -> ExitReason | None:
        """손절 → 트레일링 → 추세 약화 (§5.4). 목표가 도달은 청산이 아니다."""
        if x.price <= x.stop_loss:
            return ExitReason.STOP
        if not x.late_round:
            return None
        if ExitPolicy._trailing_hit(x, setting):
            return ExitReason.TRAIL
        if x.trend_weak is True:
            return ExitReason.TREND
        return None

    @staticmethod
    def _trailing_hit(x: ExitInput, setting: MarketAnalysisSetting) -> bool:
        activation = x.entry_price * (1 + setting.trail_activation_pct / _HUNDRED)
        if x.peak_price < activation:
            return False
        band = (
            setting.trail_pct_bull
            if x.regime in _BULL_REGIMES
            else setting.trail_pct_other
        )
        return x.price <= x.peak_price * (1 - band / _HUNDRED)

    @staticmethod
    def target_reached(*, price: Decimal, target: Decimal) -> bool:
        """마일스톤 기록용 (ma_position.target_hit_at)."""
        return price >= target

    @staticmethod
    def trend_weakening(
        closes: list[Decimal],
        volumes: list[int],
        *,
        avg_volume20: Decimal | None,
        ma20: Decimal | None,
        down_days: int,
    ) -> bool | None:
        """진입일부터의 종가·거래량(오래된 순). 마지막 down_days 일 연속 하락 +
        그 기간 평균 거래량 >= 20일 평균 + 마지막 종가 < MA20. 재료가 없으면 None."""
        if len(closes) < down_days + 1 or avg_volume20 is None or ma20 is None:
            return None
        tail = closes[-(down_days + 1) :]
        falling = all(later < earlier for earlier, later in zip(tail, tail[1:]))
        recent = volumes[-down_days:]
        heavy = Decimal(sum(recent)) / Decimal(len(recent)) >= avg_volume20
        return falling and heavy and closes[-1] < ma20


class StopRatchet:
    @staticmethod
    def apply(old: Decimal, new: Decimal | None, *, price: Decimal) -> Decimal:
        """손절가는 올리기만 한다 (§5.4).

        새 값이 더 높고 현재가보다 낮을 때만 바꾼다.
        """
        if new is None or new <= old or new >= price:
            return old
        return new


# ── 성과 ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PerformanceSummary:
    closed: int
    wins: int
    win_rate: Decimal
    avg_profit_rate: Decimal
    avg_holding_days: Decimal
    realized_cum_rate: Decimal


class PerformancePolicy:
    @staticmethod
    def profit_rate(entry: Decimal, exit_price: Decimal) -> Decimal:
        return _q4((exit_price / entry - 1) * _HUNDRED)

    @staticmethod
    def holding_days(entry_at: datetime, exit_at: datetime) -> int:
        return (exit_at.date() - entry_at.date()).days

    @staticmethod
    def summary(
        closed: list[tuple[Decimal, Decimal]],
        *,
        slot_count: int,
        holding_days: list[int],
    ) -> PerformanceSummary:
        """closed = [(실현 수익률 %, 슬롯 비중)]. 실현 수익만 누적한다(복리 아님)."""
        if not closed:
            return PerformanceSummary(0, 0, _ZERO, _ZERO, _ZERO, _ZERO)
        wins = sum(1 for rate, _ in closed if rate > 0)
        cum = sum((rate * weight for rate, weight in closed), _ZERO) / Decimal(
            slot_count
        )
        avg = sum((rate for rate, _ in closed), _ZERO) / Decimal(len(closed))
        days = (
            (Decimal(sum(holding_days)) / Decimal(len(holding_days))).quantize(
                Decimal("0.1")
            )
            if holding_days
            else _ZERO
        )
        return PerformanceSummary(
            closed=len(closed),
            wins=wins,
            win_rate=_q2(Decimal(wins) / Decimal(len(closed)) * _HUNDRED),
            avg_profit_rate=_q4(avg),
            avg_holding_days=days,
            realized_cum_rate=_q4(cum),
        )


# ── 저장 값 (포트가 주고받는 타입) ──────────────────────────────────────────


@dataclass(frozen=True)
class Position:
    id: int
    symbol: str
    name: str | None
    sector: str | None
    slot_weight: Decimal
    entry_price: Decimal
    entry_at: datetime
    target_price: Decimal
    stop_loss: Decimal
    buy_decision_id: int | None = None
    buy_rationale: str | None = None
    # ma-judgement-criteria §3.3 (V106)
    sector_code: str | None = None
    sector_source: str | None = None
    peak_price: Decimal | None = None
    target_hit_at: datetime | None = None


@dataclass(frozen=True)
class ClosedTrade:
    profit_rate: Decimal
    slot_weight: Decimal
    holding_days: int


@dataclass(frozen=True)
class DecisionDraft:
    """ma_decision 1행. 매수 보류(skip)는 관심종목으로 화면에 나온다."""

    kind: Literal["buy", "sell"]
    symbol: str
    name: str | None
    decision: str
    created_at: datetime
    report_id: int | None = None
    position_id: int | None = None
    score: int | None = None
    target_price: Decimal | None = None
    stop_loss: Decimal | None = None
    investment_period: str | None = None
    sector: str | None = None
    sector_code: str | None = None
    confidence: int | None = None
    rationale: str | None = None
    skip_reason: str | None = None
    gate: dict | None = None
    principles_used: tuple[int, ...] = ()
    price_at_decision: Decimal | None = None
    regime: str | None = None
    provisional: bool = False
    run_id: str | None = None


@dataclass(frozen=True)
class ActivePrinciple:
    id: int
    text: str
