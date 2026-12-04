"""재무 확인 F1(수익성)·F3(성장성) 서버 판정.

Design Ref: ma-server-f1-f3 §3.1 — 숫자로 정해지는 F1·F3 를 코드로 옮긴다.
- F1: 최신 정기보고서 누적 영업이익(없으면 연간) > 0.
- F3: 누적 매출이 전년 같은 기간보다 크거나(없으면 연간 대 전기),
  연간 ROE(첫 당기순이익 ÷ 기말 자본총계 × 100) ≥ 문턱. 금융업은 ROE 만.
  매출이 줄었는데 ROE 를 모르면 정할 수 없다(no_data).
- 계정 이름은 실측(31종목)에서 변형이 적어 접두 일치로 충분했다(§1.1).
금액·문턱은 판단 시점에 받는다 — 이 모듈은 값을 저장하지 않는다.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from src.domain.market_analysis.financial_health import plain_number

_EOK = Decimal(100_000_000)
_HUNDRED = Decimal(100)
_Q2 = Decimal("0.01")


class AccountKind(StrEnum):
    OPERATING = "operating"
    REVENUE = "revenue"
    NET_INCOME = "net_income"


def account_kind(name: str) -> AccountKind | None:
    """'영업이익(손실)'·'당기순이익(손실)' 같은 표기 차이를 접두로 묶는다."""
    n = (name or "").strip()
    if n.startswith("영업이익"):
        return AccountKind.OPERATING
    if n == "매출액":
        return AccountKind.REVENUE
    if n.startswith("당기순이익"):
        return AccountKind.NET_INCOME
    return None


@dataclass(frozen=True)
class Amounts:
    current: int | None
    """누적(분기·반기) 또는 당기(연간)."""
    previous: int | None
    """전년 같은 기간 누적 또는 전기."""

    @property
    def complete(self) -> bool:
        return self.current is not None and self.previous is not None


@dataclass(frozen=True)
class EarningsFacts:
    latest_period: str | None
    latest_operating: Amounts | None
    latest_revenue: Amounts | None
    annual_period: str | None
    annual_operating: Amounts | None
    annual_revenue: Amounts | None
    annual_net_income: int | None
    annual_equity: int | None
    financial: bool

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ServerCheck:
    result: str  # pass | fail | no_data
    reason: str
    basis: str | None = None
    """F3 만 — 'revenue' | 'roe'."""
    roe: Decimal | None = None


def format_won(value: int) -> str:
    """1억 이상은 '44.1억 원', 미만은 '50,000,000원'."""
    if abs(value) < _EOK:
        return f"{value:,}원"
    eok = (Decimal(value) / _EOK).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{eok:,.1f}억 원"


def server_f1(e: EarningsFacts) -> ServerCheck:
    for period, amounts in (
        (e.latest_period, e.latest_operating),
        (e.annual_period, e.annual_operating),
    ):
        if amounts is None or amounts.current is None:
            continue
        value = amounts.current
        word = "흑자" if value > 0 else "적자"
        result = "pass" if value > 0 else "fail"
        return ServerCheck(result, f"{period} 영업이익 {format_won(value)} — {word}")
    return ServerCheck("no_data", "계정 없음: 영업이익")


def server_f3(e: EarningsFacts, min_roe_pct: Decimal) -> ServerCheck:
    roe = annual_roe(e)
    if e.financial:
        return _roe_check(e, roe, min_roe_pct, "금융업 — ")
    found = _revenue(e)
    if found is None:
        return _roe_check(e, roe, min_roe_pct, "")
    period, amounts, word = found
    cur, prev = amounts.current, amounts.previous
    if cur > prev:  # type: ignore[operator]  # complete 로 걸렀다
        return ServerCheck(
            "pass",
            f"{period} 매출 {format_won(cur)} — {word} {format_won(prev)} 대비"
            f"{_rate(cur, prev)}",
            basis="revenue",
        )
    down = f"매출 감소{_paren(_rate(cur, prev))}"
    if roe is None:
        return ServerCheck("no_data", f"{period} {down} · ROE 계산 불가")
    return _roe_check(e, roe, min_roe_pct, f"{down} · ")


def annual_roe(e: EarningsFacts) -> Decimal | None:
    """연간 당기순이익 ÷ 기말 자본총계 × 100 (소수 둘째 자리). 자본 0 이하면 없음."""
    if e.annual_net_income is None or not e.annual_equity or e.annual_equity <= 0:
        return None
    value = Decimal(e.annual_net_income) / Decimal(e.annual_equity) * _HUNDRED
    return value.quantize(_Q2, rounding=ROUND_HALF_UP)


def _roe_check(
    e: EarningsFacts, roe: Decimal | None, threshold: Decimal, head: str
) -> ServerCheck:
    if roe is None:
        # Analysis G-2 — 금융업은 매출을 보지 않으므로 ROE 만 적는다
        missing = "계정 없음: ROE" if e.financial else "계정 없음: 매출액 비교·ROE"
        return ServerCheck("no_data", f"{head}{missing}" if e.financial else missing)
    ok = roe >= threshold
    sign = "≥" if ok else "<"
    reason = (
        f"{head}{e.annual_period} ROE {plain_number(roe)}% {sign} "
        f"{plain_number(threshold)}%"
    )
    return ServerCheck("pass" if ok else "fail", reason, basis="roe", roe=roe)


def _revenue(e: EarningsFacts) -> tuple[str | None, Amounts, str] | None:
    if e.latest_revenue is not None and e.latest_revenue.complete:
        return e.latest_period, e.latest_revenue, "전년 같은 기간"
    if e.annual_revenue is not None and e.annual_revenue.complete:
        return e.annual_period, e.annual_revenue, "전기"
    return None


def _rate(current: int, previous: int) -> str:
    """' +20.00%' — 기준이 0 이하면 비율이 뜻이 없어 빈 문자열."""
    if previous <= 0:
        return ""
    rate = (Decimal(current - previous) / Decimal(previous) * _HUNDRED).quantize(
        _Q2, rounding=ROUND_HALF_UP
    )
    return f" {'+' if rate >= 0 else ''}{rate}%"


def _paren(rate: str) -> str:
    return f"({rate.strip()})" if rate else ""
