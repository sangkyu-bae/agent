"""판단 사실 계산 — 도구 응답 → JudgementFacts.

Design Ref: ma-judgement-criteria §2.2, §3.1, §3.5.
- 입력은 prefetch 결과(KIS 응답 원형).
  모델이 원자료에서 다시 계산하지 않도록 서버가 계산한다.
- 계산은 Decimal, 퍼센트·평균은 소수 둘째 자리(ROUND_HALF_UP).
- 재료가 없으면 None 과 근거 상태 코드를 남긴다 — 예외를 던지지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from src.application.market_analysis.evidence import amount, amount_pair, filing_of
from src.domain.market_analysis.financial_health import (
    FinancialHealth,
    assess,
    is_missing,
    period_label,
)
from src.domain.market_analysis.fundamental_server import (
    AccountKind,
    Amounts,
    EarningsFacts,
    account_kind,
)
from src.domain.market_analysis.judgement_facts import (
    EvidenceStatus,
    JudgementFacts,
    JudgementParams,
    momentum_signals,
    overheated,
    trend_gate,
)
from src.domain.market_analysis.report import EvidenceKey
from src.domain.market_analysis.runtime import ToolOutcome
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting

MA_PERIODS = (5, 20, 60, 120)
SLOPE_BARS = 5
CHANGE_BARS = 20
BREAKOUT_BARS = 20
SUM_DAYS = 5
_HUNDRED = Decimal(100)
_STATUS_KEYS = {
    "daily": EvidenceKey.DAILY,
    "indicators": EvidenceKey.INDICATORS,
    "investor": EvidenceKey.INVESTOR,
    "sector_index": EvidenceKey.SECTOR_INDEX,
    "board_index": EvidenceKey.BOARD_INDEX,
}


@dataclass(frozen=True)
class _Bar:
    close: Decimal
    high: Decimal
    volume: int
    provisional: bool


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dec(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None


def _pct(now: Decimal, base: Decimal | None) -> Decimal | None:
    if base is None or base == 0:
        return None
    return _q2((now / base - 1) * _HUNDRED)


def _bars(outcome: ToolOutcome | None) -> list[_Bar]:
    payload = None if outcome is None or outcome.is_error else outcome.payload
    rows = payload.get("bars") if isinstance(payload, dict) else None
    bars: list[_Bar] = []
    for row in rows or []:
        close = _dec(row.get("close")) if isinstance(row, dict) else None
        if close is None:
            continue
        volume = row.get("volume")
        bars.append(
            _Bar(
                close=close,
                high=_dec(row.get("high")) or close,
                volume=volume if isinstance(volume, int) else 0,
                provisional=bool(row.get("provisional")),
            )
        )
    return bars


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / Decimal(len(values))


def _ma(closes: list[Decimal], period: int, back: int = 0) -> Decimal | None:
    end = len(closes) - back
    if end < period:
        return None
    return _q2(_mean(closes[end - period : end]))


def _status(outcome: ToolOutcome | None, enough: bool) -> EvidenceStatus:
    if outcome is None:
        return EvidenceStatus.NOT_REQUESTED
    if outcome.is_error:
        return EvidenceStatus.SOURCE_UNAVAILABLE
    return EvidenceStatus.OK if enough else EvidenceStatus.NOT_IN_INPUT


# ── 일봉 ───────────────────────────────────────────────────────────────────


def _price_facts(bars: list[_Bar]) -> dict[str, Any]:
    closes = [b.close for b in bars]
    close = closes[-1] if closes else None
    ma = {p: _ma(closes, p) for p in MA_PERIODS}
    facts: dict[str, Any] = {
        "close": close,
        "ma": ma,
        "ma20_slope_pct": _slope(closes, 20),
        "ma60_slope_pct": _slope(closes, 60),
        "gap_ma20_pct": None if close is None else _pct(close, ma[20]),
        "volume_ratio": _volume_ratio(bars),
        "high_n": max((b.high for b in bars), default=None),
        "high_n_bars": len(bars),
        "breakout": _breakout(bars),
    }
    high = facts["high_n"]
    facts["near_high_pct"] = (
        None if close is None or not high else _q2(close / high * _HUNDRED)
    )
    return facts


def _slope(closes: list[Decimal], period: int) -> Decimal | None:
    now, before = _ma(closes, period), _ma(closes, period, back=SLOPE_BARS)
    return None if now is None else _pct(now, before)


def _volume_ratio(bars: list[_Bar]) -> Decimal | None:
    if len(bars) < CHANGE_BARS + 1:
        return None
    base = _mean([Decimal(b.volume) for b in bars[-(CHANGE_BARS + 1) : -1]])
    return None if base == 0 else _q2(Decimal(bars[-1].volume) / base)


def _breakout(bars: list[_Bar]) -> bool | None:
    if len(bars) < BREAKOUT_BARS + 1:
        return None
    return bars[-1].close > max(b.high for b in bars[-(BREAKOUT_BARS + 1) : -1])


# ── 지표 · 수급 ────────────────────────────────────────────────────────────


def _rsi(outcome: ToolOutcome | None) -> Decimal | None:
    payload = None if outcome is None or outcome.is_error else outcome.payload
    values = payload.get("values") if isinstance(payload, dict) else None
    rsi = (values or {}).get("rsi") if isinstance(values, dict) else None
    value = _dec(rsi.get("rsi")) if isinstance(rsi, dict) else None
    return None if value is None else _q2(value)


def _streak(series: list[Decimal]) -> int | None:
    """마지막 날부터 같은 부호가 이어진 일수. 순매수 +, 순매도 -, 0 이면 0."""
    if not series:
        return None
    sign = (series[-1] > 0) - (series[-1] < 0)
    if sign == 0:
        return 0
    count = 0
    for value in reversed(series):
        if (value > 0) - (value < 0) != sign:
            break
        count += 1
    return sign * count


def _flow_rows(outcome: ToolOutcome | None) -> list[tuple[Decimal, Decimal]]:
    payload = None if outcome is None or outcome.is_error else outcome.payload
    days = payload.get("days") if isinstance(payload, dict) else None
    rows: list[tuple[Decimal | None, Decimal | None]] = [
        (_dec(d.get("foreign_net_amount")), _dec(d.get("institution_net_amount")))
        for d in days or []
        if isinstance(d, dict)
    ]
    while rows and rows[-1] == (None, None):  # 장 종료 전 당일 빈 행
        rows.pop()
    return [(f or Decimal(0), n or Decimal(0)) for f, n in rows]


def _flow_facts(rows: list[tuple[Decimal, Decimal]]) -> dict[str, Any]:
    smart = [f + n for f, n in rows]
    return {
        "foreign_streak": _streak([f for f, _ in rows]),
        "institution_streak": _streak([n for _, n in rows]),
        "smart_streak": _streak(smart),
        "smart_net_5d": int(sum(smart[-SUM_DAYS:], Decimal(0))) if smart else None,
    }


# ── 업종 · 시장 지수 ───────────────────────────────────────────────────────


def _index_change(bars: list[_Bar]) -> Decimal | None:
    if len(bars) < CHANGE_BARS + 1:
        return None
    return _pct(bars[-1].close, bars[-(CHANGE_BARS + 1)].close)


def _above_ma20(bars: list[_Bar]) -> bool | None:
    if len(bars) < CHANGE_BARS:
        return None
    return bars[-1].close > _mean([b.close for b in bars[-CHANGE_BARS:]])


# ── 조립 ───────────────────────────────────────────────────────────────────


def _statuses(
    outcomes: dict[EvidenceKey, ToolOutcome],
    enough: dict[str, bool],
    daily_provisional: bool,
) -> dict[str, EvidenceStatus]:
    status = {
        name: _status(outcomes.get(key), enough[name])
        for name, key in _STATUS_KEYS.items()
    }
    if daily_provisional and status["daily"] is EvidenceStatus.OK:
        status["daily"] = EvidenceStatus.PROVISIONAL
    return status


def compute_facts(
    outcomes: dict[EvidenceKey, ToolOutcome], *, provisional: bool
) -> JudgementFacts:
    daily = _bars(outcomes.get(EvidenceKey.DAILY))
    sector = _bars(outcomes.get(EvidenceKey.SECTOR_INDEX))
    board = _bars(outcomes.get(EvidenceKey.BOARD_INDEX))
    flows = _flow_rows(outcomes.get(EvidenceKey.INVESTOR))
    rsi = _rsi(outcomes.get(EvidenceKey.INDICATORS))
    daily_provisional = bool(daily) and daily[-1].provisional
    enough = {
        "daily": len(daily) >= CHANGE_BARS,
        "indicators": rsi is not None,
        "investor": bool(flows),
        "sector_index": len(sector) > CHANGE_BARS,
        "board_index": len(board) > CHANGE_BARS,
    }
    return JudgementFacts(
        **_price_facts(daily),
        rsi14=rsi,
        **_flow_facts(flows),
        sector_change_20d=_index_change(sector),
        board_change_20d=_index_change(board),
        sector_above_ma20=_above_ma20(sector),
        provisional=provisional or daily_provisional,
        status=_statuses(outcomes, enough, daily_provisional),
        health=(health := _health(outcomes)),
        earnings=_earnings(outcomes, health),
    )


# ── ma-industry-f2 §3.3 — 금융업 판별·부채비율 (DART 추가 호출 없음) ──

_FIN_SOURCES = (
    (EvidenceKey.DART_FINANCIALS_LATEST, "dart_financials_latest"),
    (EvidenceKey.DART_FINANCIALS, "dart_financials"),
)


def _health(outcomes: dict[EvidenceKey, ToolOutcome]) -> FinancialHealth | None:
    """최신 정기보고서 재무상태표, 없거나 총계가 빠지면 연간.

    실패해도 판단 사실은 계속 계산한다.
    """
    try:
        code = _payload(outcomes.get(EvidenceKey.DART_CORP)).get("industry_code")
        first: FinancialHealth | None = None
        for key, source in _FIN_SOURCES:
            payload = _payload(outcomes.get(key))
            bs = _balance_sheet(payload)
            if not bs:
                continue
            period = period_label(
                payload.get("year"), payload.get("report"), payload.get("fs")
            )
            health = assess(code, bs, period=period, source=source)
            if not is_missing(health):
                return health
            first = first or health
        return first or assess(code, {}, period=None, source=None)
    except Exception:  # noqa: BLE001 — 재무 판정 실패가 다른 사실 계산을 막지 않는다
        return None


def _payload(outcome: ToolOutcome | None) -> dict[str, Any]:
    if outcome is None or outcome.is_error or not isinstance(outcome.payload, dict):
        return {}
    return outcome.payload


def _balance_sheet(payload: dict[str, Any]) -> dict[str, int | None]:
    return {
        str(item.get("account")): amount(item.get("current_amount"))
        for item in payload.get("items") or []
        if isinstance(item, dict) and item.get("statement") == "BS"
    }


# ── ma-server-f1-f3 §3.1 — F1·F3 손익 묶음 (DART 추가 호출 없음) ──


def _earnings(
    outcomes: dict[EvidenceKey, ToolOutcome], health: FinancialHealth | None
) -> EarningsFacts | None:
    """최신 정기보고서(누적)·연간 손익과 연간 자본총계. 실패해도 다른 사실은 계속."""
    try:
        latest = _payload(outcomes.get(EvidenceKey.DART_FINANCIALS_LATEST))
        annual = _payload(outcomes.get(EvidenceKey.DART_FINANCIALS))
        li, ai = _income(latest), _income(annual)
        equity = _balance_sheet(annual).get("자본총계")
        net = ai.get(AccountKind.NET_INCOME)
        return EarningsFacts(
            latest_period=_label(latest) if li else None,
            latest_operating=li.get(AccountKind.OPERATING),
            latest_revenue=li.get(AccountKind.REVENUE),
            annual_period=_label(annual) if ai or equity is not None else None,
            annual_operating=ai.get(AccountKind.OPERATING),
            annual_revenue=ai.get(AccountKind.REVENUE),
            annual_net_income=None if net is None else net.current,
            annual_equity=equity,
            financial=health is not None and health.financial,
        )
    except Exception:  # noqa: BLE001 — 손익 수집 실패가 다른 사실 계산을 막지 않는다
        return None


def _income(payload: dict[str, Any]) -> dict[AccountKind, Amounts]:
    """계정 종류별 첫 줄 — 당기순이익은 회사마다 같은 값이 두 줄 온다(§1.1)."""
    filing = filing_of(payload)
    found: dict[AccountKind, Amounts] = {}
    for item in payload.get("items") or []:
        if not isinstance(item, dict) or item.get("statement") != "IS":
            continue
        kind = account_kind(str(item.get("account") or ""))
        if kind is None or kind in found:
            continue
        found[kind] = Amounts(*amount_pair(item, filing))
    return found


def _label(payload: dict[str, Any]) -> str | None:
    filing = filing_of(payload)
    return None if filing is None else filing.label()


def judgement_params(setting: MarketAnalysisSetting) -> JudgementParams:
    """설정 검증이 형식을 막지만, 저장된 값이 깨져 있어도 회차는 기본값으로 계속한다."""
    try:
        return JudgementParams.from_dict(setting.judgement_params)
    except ValueError:
        return JudgementParams()


def sector_status(sector: SectorInfo | None) -> EvidenceStatus:
    """섹터 근거 상태 (Check I-1)."""
    if sector is None:
        return EvidenceStatus.NOT_REQUESTED
    if sector.name:
        return EvidenceStatus.OK
    if sector.reason == "SOURCE_UNAVAILABLE":
        return EvidenceStatus.SOURCE_UNAVAILABLE
    return EvidenceStatus.NOT_IN_INPUT


def judgement_summary(
    facts: JudgementFacts,
    params: JudgementParams,
    sector: SectorInfo | None = None,
) -> dict[str, Any]:
    """머리 사실 JSON 에 실을 요약 (§3.5)."""
    data = facts.to_dict()
    status = data.pop("status")
    status["sector"] = str(sector_status(sector))
    return {
        "judgement_facts": data,
        "evidence_status": status,
        "signals_code": [s.value for s in momentum_signals(facts, params)],
        "trend_gate": trend_gate(facts, params),
        "overheated": overheated(facts, params),
    }
