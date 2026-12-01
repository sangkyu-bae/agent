"""재무 건전성(F2) 서버 판정 — 금융업 판별과 부채비율.

Design Ref: ma-industry-f2 §3.1 — LLM 이 업종 이름만 보고 정하던 F2 를 코드로 옮긴다.
금융업은 DART 업종코드(KSIC 앞자리, 지주회사 64992 제외)와 재무상태표 구조로 판별하고,
금융업에는 부채비율 기준을 적용하지 않는다. pass/fail 기준값은 판단 시점에 받는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

# 은행·저축(641), 투자기관(642), 기타 금융(649), 보험·연금(65), 금융 서비스(66)
FINANCIAL_KSIC_PREFIXES = ("641", "642", "649", "65", "66")
HOLDING_KSIC = "64992"  # 지주회사 — 금융업으로 보지 않는다
_SPLIT_ACCOUNTS = ("유동자산", "비유동자산", "유동부채", "비유동부채")
_DEBT, _EQUITY, _ASSETS = "부채총계", "자본총계", "자산총계"
_REPORT_LABEL = {"annual": "연간", "half": "반기", "q1": "1분기", "q3": "3분기"}
_FS_LABEL = {"CFS": "연결", "OFS": "별도"}
_MISSING, _IMPAIRED = "재무 누락", "자본잠식"


class F2Mode(StrEnum):
    """ma_setting.industry_f2_mode — off 계산 안 함 · shadow 기록만 · live 반영."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


@dataclass(frozen=True)
class FinancialHealth:
    financial: bool
    basis: str
    debt_ratio: Decimal | None
    period: str | None
    source: str | None
    missing_reason: str | None

    def to_dict(self) -> dict:
        return {
            "financial": self.financial,
            "basis": self.basis,
            "debt_ratio": None if self.debt_ratio is None else str(self.debt_ratio),
            "period": self.period,
            "source": self.source,
            "missing_reason": self.missing_reason,
        }


@dataclass(frozen=True)
class ServerF2:
    result: str  # pass | fail | no_data
    reason: str


def classify_financial(
    industry_code: str | None, bs: Mapping[str, int | None]
) -> tuple[bool, str]:
    """(금융업 여부, 근거). 코드가 먼저, 없거나 표에 없으면 재무상태표 구조."""
    code = (industry_code or "").strip()
    if code.startswith(HOLDING_KSIC):
        return False, f"KSIC {HOLDING_KSIC} 지주회사 — 일반"
    if code.startswith(FINANCIAL_KSIC_PREFIXES):
        return True, f"KSIC {code}"
    if _financial_structure(bs):
        return True, "재무상태표 유동/비유동 구분 없음"
    return False, f"KSIC {code}" if code else "판별 근거 없음"


def assess(
    industry_code: str | None,
    bs: Mapping[str, int | None],
    *,
    period: str | None,
    source: str | None,
) -> FinancialHealth:
    financial, basis = classify_financial(industry_code, bs)
    ratio, missing = (None, None) if financial else _debt_ratio(bs)
    return FinancialHealth(financial, basis, ratio, period, source, missing)


def server_f2(health: FinancialHealth, threshold: Decimal) -> ServerF2:
    if health.financial:
        return ServerF2("no_data", f"금융업({health.basis}) — 부채비율 기준 미적용")
    if health.missing_reason == _IMPAIRED:
        return ServerF2("fail", f"{_IMPAIRED} — 자본총계 0 이하 ({health.period})")
    if health.debt_ratio is None:
        return ServerF2("no_data", f"{_MISSING} — 부채총계·자본총계 없음")
    ratio, limit = plain_number(health.debt_ratio), plain_number(threshold)
    if health.debt_ratio < threshold:
        return ServerF2("pass", f"부채비율 {ratio}% < {limit}% ({health.period})")
    return ServerF2("fail", f"부채비율 {ratio}% ≥ {limit}% ({health.period})")


def period_label(year: int | None, report: str | None, fs: str | None) -> str:
    """'2025 연간, 연결' — 보고서 구분을 모르면 원문 그대로, 모르는 연도는 뺀다."""
    label = _REPORT_LABEL.get(report or "", report or "")
    head = " ".join(w for w in ("" if year is None else str(year), label) if w)
    return f"{head}, {_FS_LABEL[fs]}" if fs in _FS_LABEL else head


def _financial_structure(bs: Mapping[str, int | None]) -> bool:
    has_totals = bs.get(_ASSETS) is not None and bs.get(_DEBT) is not None
    return has_totals and all(bs.get(a) is None for a in _SPLIT_ACCOUNTS)


def _debt_ratio(bs: Mapping[str, int | None]) -> tuple[Decimal | None, str | None]:
    debt, equity = bs.get(_DEBT), bs.get(_EQUITY)
    if debt is None or equity is None:
        return None, _MISSING
    if equity <= 0:
        return None, _IMPAIRED
    ratio = Decimal(debt) / Decimal(equity) * 100
    return ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), None


def is_missing(health: FinancialHealth) -> bool:
    """총계가 없어 판정을 못 한 일반 기업 — 다른 기간 재무로 다시 볼 대상."""
    return not health.financial and health.missing_reason == _MISSING


def plain_number(value: Decimal) -> str:
    """200.00 → '200', 208.58 → '208.58'."""
    return format(value.normalize(), "f")
