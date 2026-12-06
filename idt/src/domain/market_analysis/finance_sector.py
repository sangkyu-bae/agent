"""'금융' 대분류 재분류 — DART 업종코드(KSIC)와 회사명으로 실제 성격을 가린다.

Design Ref: ma-finance-sector-split §1.1·§3.1 — KIS 가 업종을 '금융' 대분류로만
준 종목은 대부분 사업 지주사·스팩이다. 판별 입력은 DART `find_corp` 의 회사명과 KSIC 다
(섹터 확정 코드는 종목 코드만 받는다). 규칙은 위에서부터 처음 맞는 것을 쓴다.
아래 표현·접두는 업종 분류 기준이며 운영 설정값이 아니다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

HOLDING = "지주회사"
SPAC = "스팩"
FINANCE = "금융"
SECURITIES = "증권"
INSURANCE = "보험"
# KIS 종목 마스터에 없는 업종명 — 업종 지수·브리프 허용 업종명 목록에 없다
REFINED_SECTOR_NAMES: frozenset[str] = frozenset({HOLDING, SPAC})

_SPAC_NAME = re.compile(r"스팩|기업인수목적")
_FINANCE_NAME = re.compile(r"금융")
_HOLDING_NAME = re.compile(r"홀딩스|지주")
_SECURITIES_KSIC = ("6612",)
_INSURANCE_KSIC = ("65", "662")
_HOLDING_KSIC = ("64992",)


class FinanceRule(StrEnum):
    SPAC_NAME = "spac_name"
    KSIC_SECURITIES = "ksic_securities"
    KSIC_INSURANCE = "ksic_insurance"
    FINANCE_NAME = "finance_name"
    HOLDING = "holding"
    OTHER = "other"


@dataclass(frozen=True)
class FinanceClass:
    name: str
    rule: FinanceRule


def classify_finance(ksic: str | None, corp_name: str | None) -> FinanceClass | None:
    """KSIC·회사명 → 업종. 둘 다 없으면 None(재분류하지 않음)."""
    code, corp = (ksic or "").strip(), (corp_name or "").strip()
    if not code and not corp:
        return None
    if _SPAC_NAME.search(corp):
        return FinanceClass(SPAC, FinanceRule.SPAC_NAME)
    if code.startswith(_SECURITIES_KSIC):
        return FinanceClass(SECURITIES, FinanceRule.KSIC_SECURITIES)
    if code.startswith(_INSURANCE_KSIC):
        return FinanceClass(INSURANCE, FinanceRule.KSIC_INSURANCE)
    # 금융지주(KSIC 64992)는 은행과 같은 업종 — 지주 규칙보다 먼저 (사용자 결정)
    if _FINANCE_NAME.search(corp):
        return FinanceClass(FINANCE, FinanceRule.FINANCE_NAME)
    if code.startswith(_HOLDING_KSIC) or _HOLDING_NAME.search(corp):
        return FinanceClass(HOLDING, FinanceRule.HOLDING)
    return FinanceClass(FINANCE, FinanceRule.OTHER)


def common_share_code(symbol: str) -> str | None:
    """우선주 → 보통주 코드(끝자리 '0'). 6자리가 아니거나 이미 보통주면 None."""
    code = (symbol or "").strip()
    if len(code) != 6 or code.endswith("0"):
        return None
    return code[:-1] + "0"
