"""ma-finance-sector-split §3.1 — '금융' 대분류 재분류 규칙 (domain 순수 함수)."""

from __future__ import annotations

import pytest
from src.domain.market_analysis.finance_sector import (
    FINANCE,
    HOLDING,
    REFINED_SECTOR_NAMES,
    SPAC,
    FinanceRule,
    classify_finance,
    common_share_code,
)


@pytest.mark.parametrize(
    ("ksic", "corp", "name", "rule"),
    [
        ("66199", "케이비제32호기업인수목적(주)", SPAC, FinanceRule.SPAC_NAME),
        (None, "신영스팩12호", SPAC, FinanceRule.SPAC_NAME),
        ("66121", "LS증권(주)", "증권", FinanceRule.KSIC_SECURITIES),
        ("65110", "OO생명보험(주)", "보험", FinanceRule.KSIC_INSURANCE),
        ("66202", "에이플러스에셋어드바이저(주)", "보험", FinanceRule.KSIC_INSURANCE),
        ("64992", "(주)신한금융지주회사", FINANCE, FinanceRule.FINANCE_NAME),
        ("64992", "(주)LG", HOLDING, FinanceRule.HOLDING),
        ("649", "오리온홀딩스(주)", HOLDING, FinanceRule.HOLDING),
        ("64121", "(주)카카오뱅크", FINANCE, FinanceRule.OTHER),
        ("649", "캡스톤파트너스(주)", FINANCE, FinanceRule.OTHER),
        ("649", "(주)효성", FINANCE, FinanceRule.OTHER),  # 알려진 한계 (Design §1.1)
        ("64209", "DSC인베스트먼트(주)", FINANCE, FinanceRule.OTHER),
    ],
)
def test_classify_finance(ksic, corp, name, rule):
    got = classify_finance(ksic, corp)
    assert (got.name, got.rule) == (name, rule)


def test_finance_name_comes_before_holding():
    """금융지주(KSIC 64992)는 회사명 '금융' 이 먼저 — 은행과 같은 업종 (사용자 결정)."""
    assert classify_finance("64992", "(주)KB금융지주").name == FINANCE


def test_spac_name_comes_before_ksic():
    assert classify_finance("64992", "OO기업인수목적").name == SPAC


@pytest.mark.parametrize("ksic,corp", [(None, None), ("", ""), (None, "")])
def test_nothing_to_go_on_is_none(ksic, corp):
    assert classify_finance(ksic, corp) is None


def test_ksic_only_without_corp_name():
    assert classify_finance("64992", None).name == HOLDING
    assert classify_finance("66121", None).name == "증권"


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("003555", "003550"),
        ("00104K", "001040"),
        ("003550", None),
        ("0220W0", None),  # 끝자리 '0' — 보통주로 본다
        ("12345", None),
    ],
)
def test_common_share_code(symbol, expected):
    assert common_share_code(symbol) == expected


def test_refined_names_are_the_two_new_ones():
    assert REFINED_SECTOR_NAMES == frozenset({HOLDING, SPAC})
