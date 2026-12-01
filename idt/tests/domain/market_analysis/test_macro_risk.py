"""시장 브리프 high 리스크 검증 — 업종 수 · 원문 인용 · 업종 언급.

Design Ref: macro-brief-high-scope §3.1, §8.2 (D-1~D-12).
표본 원문은 2026-11-30 실측 브리프(id 1~3)의 출처 제목·기사 문장으로 만든 합성 텍스트다
(그때 검색 원문은 저장되지 않았다).
"""

from __future__ import annotations

import json

import pytest
from src.domain.market_analysis.macro_risk import (
    SECTOR_ALIASES,
    DowngradeCode,
    HighRiskPolicy,
    HighRiskVerdict,
    mentioned_sectors,
    quote_pieces,
)
from src.domain.market_analysis.sector import KIS_SECTOR_NAMES

RATE_SECTORS = ("금융", "보험", "부동산", "건설", "유통")

RESEARCH_271 = (
    "Korea markets week ahead, Nov. 30–Dec. 4: exports, U.S. payrolls. "
    "한국은행은 11월 26일 기준금리를 3.25%로 인상했다. 차입 비용이 오르며 "
    "건설사와 부동산 개발 업체의 자금 부담이 커질 수 있다. "
    "S. Korea's chip export boom increasingly reliant on U.S.-led supply chain, "
    "the BOK said on 2026-11-30."
)
RESEARCH_270 = (
    "KFT 모닝 브리프 2026.11.30 — 오늘 꼭 알아야 할 국내외 경제뉴스. "
    "한국은행, 기준금리 3.25%로 인상. "
    "금융당국, 증안펀드 10조7,600억원 납입 요청 논의."
)


def _verify(sectors, evidence, research=RESEARCH_271, severity="high"):
    return HighRiskPolicy.verify(
        severity=severity,
        sectors=tuple(sectors),
        evidence=evidence,
        research_text=research,
    )


def _down(code):
    return HighRiskVerdict(severity="medium", downgrade=code, confirmed_sectors=())


# ── 표본 (D-1 ~ D-4) ──────────────────────────────────────────────────────


@pytest.mark.parametrize("research", [RESEARCH_271, RESEARCH_270])
def test_d1_d2_rate_hike_on_five_sectors_is_market_wide(research):
    verdict = _verify(
        RATE_SECTORS, "한국은행은 11월 26일 기준금리를 3.25%로 인상했다", research
    )
    assert verdict == _down(DowngradeCode.TOO_MANY_SECTORS)


def test_d3_chip_warning_keeps_high_for_the_quoted_sector_only():
    """집계 지수 '제조'는 업종 수에 세지 않는다 — 전기·전자 1개."""
    verdict = _verify(
        ("전기·전자", "제조"),
        "S. Korea's chip export boom increasingly reliant on U.S.-led supply chain",
    )
    assert verdict == HighRiskVerdict("high", None, ("전기·전자",))


def test_d4_policy_body_name_is_not_the_finance_sector():
    """'금융당국'은 금융 업종 언급이 아니고, '증안펀드'에는 '증권'이 없다."""
    verdict = _verify(
        ("증권", "금융"),
        "금융당국, 증안펀드 10조7,600억원 납입 요청 논의",
        RESEARCH_270,
    )
    assert verdict == _down(DowngradeCode.SECTOR_NOT_IN_EVIDENCE)


# ── 인용 (D-5 ~ D-7, D-10) ────────────────────────────────────────────────


@pytest.mark.parametrize("evidence", [None, "", "   ", "건설사 부담"])
def test_d5_missing_or_too_short_quote(evidence):
    assert _verify(("건설",), evidence) == _down(DowngradeCode.EVIDENCE_MISSING)


def test_d6_rewritten_quote_is_not_found():
    verdict = _verify(("건설",), "금리 인상으로 건설사의 자금 조달이 매우 어려워졌다")
    assert verdict == _down(DowngradeCode.EVIDENCE_NOT_FOUND)


def test_d6_empty_research_cannot_confirm_anything():
    verdict = _verify(("건설",), "건설사와 부동산 개발 업체의 자금 부담", research="")
    assert verdict == _down(DowngradeCode.EVIDENCE_NOT_FOUND)


def test_d7_elided_quote_needs_every_piece_in_the_source():
    verdict = _verify(
        ("건설",),
        "한국은행은 11월 26일 기준금리를 … 건설사와 부동산 개발 업체의 자금 부담",
    )
    assert verdict.severity == "high"
    broken = _verify(
        ("건설",), "한국은행은 11월 26일 기준금리를 ... 건설사의 자금 사정이 나빠졌다고"
    )
    assert broken.downgrade == DowngradeCode.EVIDENCE_NOT_FOUND


def test_d10_quotes_spacing_and_width_are_normalized():
    verdict = _verify(
        ("건설",), "“건설사와   부동산 개발 업체의 자금 부담이 커질 수 있다.”"
    )
    assert verdict.severity == "high"


def test_quote_pieces_strip_edges_and_split_on_ellipsis():
    assert quote_pieces(
        " ‘가나다라마바사아자차카타파하’… 하나둘셋넷다섯여섯일곱여덟. "
    ) == (
        "가나다라마바사아자차카타파하",
        "하나둘셋넷다섯여섯일곱여덟",
    )
    assert quote_pieces(None) == ()


# ── 업종 언급 (D-8, D-11, D-12) ───────────────────────────────────────────


def test_d8_partly_quoted_sectors_keep_high_for_those_only():
    verdict = _verify(
        ("건설", "부동산"), "건설사와 부동산 개발 업체의 자금 부담이 커질 수 있다"
    )
    assert verdict.confirmed_sectors == ("건설", "부동산")
    only = _verify(
        ("건설", "유통"), "건설사와 부동산 개발 업체의 자금 부담이 커질 수 있다"
    )
    assert only == HighRiskVerdict("high", None, ("건설",))


def test_d9_medium_and_low_are_not_checked():
    assert _verify(RATE_SECTORS, None, severity="medium") == HighRiskVerdict(
        "medium", None, ()
    )
    assert _verify(("건설",), None, severity="low").downgrade is None


@pytest.mark.parametrize(
    ("text", "sector", "expected"),
    [
        ("비금속 광물 수요 둔화", "금속", False),
        ("철강 수요 둔화와 비금속", "금속", True),
        ("운송장비 수출 부진", "기계·장비", False),
        ("운송장비 수출 부진", "운송·창고", False),
        ("운송장비 수출 부진", "운송장비·부품", True),
        ("Autonomous driving rules tighten", "운송장비·부품", False),
        ("Automakers face tariffs", "운송장비·부품", True),
        ("Chipmakers face export curbs", "전기·전자", True),
        ("반도체를 비롯한 수출", "전기·전자", True),
        ("증권가에서는 우려", "증권", False),
        ("Banks raise lending rates", "금융", True),
        ("IT서비스 업체 수주", "IT 서비스", True),
        ("전기가스 요금 인상", "전기·가스", True),
    ],
)
def test_d11_aliases_and_exclusions(text, sector, expected):
    assert (mentioned_sectors((sector,), text) == (sector,)) is expected


def test_d12_alias_table_covers_exactly_the_kis_sectors():
    assert set(SECTOR_ALIASES) == set(KIS_SECTOR_NAMES)


def test_evidence_limit_is_shared():
    assert HighRiskPolicy.EVIDENCE_MAX == 300
    assert HighRiskPolicy.MAX_HIGH_SECTORS == 2


# ── analysis G-1 — 검색 결과가 payload 면 원문은 json.dumps 문자열이다 ─────

ARTICLE = (
    '정부는 "화학 업종 배출 규제"를 내년부터 강화한다고 밝혔다.\n'
    "화학 업체들의 비용 부담이 커질 전망이다.\t업계는 반발했다. 파일은 C:\\new 폴더"
)
# evidence._body 와 같은 방식 (ensure_ascii=False, 공백 없는 구분자)
JSON_RESEARCH = json.dumps(
    {"results": [{"title": "화학 규제", "snippet": ARTICLE}]},
    ensure_ascii=False,
    separators=(",", ":"),
)


@pytest.mark.parametrize(
    "evidence",
    [
        '정부는 "화학 업종 배출 규제"를 내년부터 강화한다고 밝혔다',
        "강화한다고 밝혔다. 화학 업체들의 비용 부담이 커질 전망이다",
        "화학 업체들의 비용 부담이 커질 전망이다. 업계는 반발했다",
    ],
)
def test_g1_quote_matches_json_escaped_research(evidence):
    """원문의 따옴표·줄바꿈·탭 이스케이프가 정당한 인용을 막지 않는다."""
    verdict = _verify(("화학",), evidence, research=JSON_RESEARCH)
    assert verdict == HighRiskVerdict("high", None, ("화학",))


def test_g1_escaped_backslash_is_not_read_as_a_newline():
    """원문의 백슬래시+n 은 JSON 에서 백슬래시 두 개 + n — 줄바꿈으로 풀면 안 된다."""
    quote = (
        "화학 업체들의 비용 부담이 커질 전망이다. 업계는 반발했다. 파일은 C:\\new 폴더"
    )
    assert "\\" in quote and "\n" not in quote  # 인용 값에 실제 백슬래시가 있다
    verdict = _verify(("화학",), quote, research=JSON_RESEARCH)
    assert verdict == HighRiskVerdict("high", None, ("화학",))


def test_d10_full_width_characters_are_normalized():
    verdict = _verify(
        ("건설",), "건설사와 부동산 개발 업체의 자금 부담이 커질 수 있다．"
    )
    assert verdict.severity == "high"
