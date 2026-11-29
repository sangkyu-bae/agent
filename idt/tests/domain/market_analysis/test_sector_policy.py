"""섹터 — KSIC 보충표 · 섹터 한도 정책 (ma-judgement-criteria design §3.1, §3.4, §5.3).

섹터 한도·분포는 업종명으로 묶는다
(코스피 0013 / 코스닥 1028 이 같은 '전기·전자', §0 O1-c).
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from src.domain.market_analysis.sector import (
    KIS_SECTOR_NAMES,
    KSIC_TO_SECTOR,
    SECTOR_INDEX_CODES,
    SectorConcentrationPolicy,
    SectorInfo,
    sector_from_ksic,
    sector_index_code,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

SETTING = MarketAnalysisSetting.defaults()  # 같은 섹터 3종목 · 30% · 보유 4종목부터
ELEC = SectorInfo(name="전기·전자", code="0013", source="kis", level="mid")


def _check(sector: SectorInfo, held: list[str | None], setting=SETTING):
    return SectorConcentrationPolicy.check(sector, held, setting)


# ── 한도 ───────────────────────────────────────────────────────────────────


def test_room_left_in_the_sector_passes():
    assert _check(ELEC, ["전기·전자", "전기·전자"]) == ()


def test_the_fourth_stock_of_one_sector_is_blocked():
    reasons = _check(ELEC, ["전기·전자"] * 3)
    assert reasons == ("SECTOR_LIMIT(전기·전자 3>=3)",)


def test_kospi_and_kosdaq_codes_of_the_same_name_count_together():
    kosdaq = dataclasses.replace(ELEC, code="1028")
    assert _check(kosdaq, ["전기·전자"] * 3) == ("SECTOR_LIMIT(전기·전자 3>=3)",)


def test_ratio_is_checked_only_from_the_minimum_holdings():
    # 보유 3종목 중 같은 섹터 1 → (1+1)/(3+1)=0.50 이지만 보유 4 미만이라 검사 안 함
    assert _check(ELEC, ["전기·전자", "금융", "제약"]) == ()


def test_ratio_over_the_limit_is_blocked():
    # 보유 4종목 중 같은 섹터 1 → (1+1)/(4+1)=0.40 > 0.30
    reasons = _check(ELEC, ["전기·전자", "금융", "제약", "화학"])
    assert reasons == ("SECTOR_RATIO(전기·전자 0.40>0.30)",)


def test_ratio_at_the_limit_passes():
    setting = dataclasses.replace(SETTING, max_sector_ratio=Decimal("0.40"))
    assert _check(ELEC, ["전기·전자", "금융", "제약", "화학"], setting) == ()


def test_both_reasons_can_apply():
    reasons = _check(ELEC, ["전기·전자"] * 3 + ["금융"])
    assert reasons == (
        "SECTOR_LIMIT(전기·전자 3>=3)",
        "SECTOR_RATIO(전기·전자 0.80>0.30)",
    )


def test_an_unknown_sector_is_never_blocked():
    unknown = SectorInfo(name=None, code=None, source="unknown", level=None)
    assert _check(unknown, ["전기·전자"] * 5) == ()


def test_free_text_sectors_of_old_positions_do_not_match():
    """이전 버전 포지션의 자유 문장('반도체')은 표준 업종명과 다르다.

    같은 섹터로 세지 않는다.
    """
    assert _check(ELEC, ["반도체", "반도체", "반도체"]) == ()


# ── KSIC 보충표 (코스닥 업종 공백) ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("ksic", "name"),
    [
        ("58221", "IT 서비스"),
        ("62010", "IT 서비스"),
        ("63120", "IT 서비스"),
        ("61220", "통신"),
        ("26110", "전기·전자"),
        ("21210", "제약"),
        ("64992", "금융"),
    ],
)
def test_ksic_division_maps_to_a_kis_sector_name(ksic: str, name: str):
    assert sector_from_ksic(ksic) == name


@pytest.mark.parametrize("ksic", [None, "", "9", "99999", "ab123"])
def test_unmapped_ksic_is_none(ksic):
    assert sector_from_ksic(ksic) is None


def test_every_ksic_target_is_a_kis_index_sector_name():
    """보충표 이름이 KIS 지수 마스터 업종명과 다르면 한도에서 따로 세진다 (§3.4)."""
    assert set(KSIC_TO_SECTOR.values()) <= KIS_SECTOR_NAMES


# ── 업종명 → 시장별 지수 코드 (DART 보충 종목의 업종 지수 조회용) ──────────


def test_board_index_codes_follow_the_kis_index_master():
    assert sector_index_code("kosdaq", "IT 서비스") == "1033"
    assert sector_index_code("kospi", "IT 서비스") == "0029"
    assert sector_index_code("kospi", "전기·전자") == "0013"
    assert sector_index_code("kosdaq", "전기·전자") == "1028"
    assert (
        sector_index_code("kosdaq", "증권") is None
    )  # 코스닥에는 증권 업종 지수가 없다
    assert sector_index_code(None, "제약") is None


def test_every_board_index_name_is_a_kis_sector_name():
    for codes in SECTOR_INDEX_CODES.values():
        assert set(codes) <= KIS_SECTOR_NAMES


def test_every_ksic_target_has_a_kosdaq_index():
    """보충은 코스닥 공백용이다 — 보충 업종명은 코스닥 지수 코드가 있어야 한다."""
    assert set(KSIC_TO_SECTOR.values()) <= set(SECTOR_INDEX_CODES["kosdaq"])


def test_sector_info_serializes_with_board():
    info = SectorInfo("전기·전자", "0013", "kis", "mid", "kospi")
    assert info.to_dict() == {
        "name": "전기·전자",
        "code": "0013",
        "source": "kis",
        "level": "mid",
        "board": "kospi",
        "reason": None,
    }


# ── 대시보드 섹터 분포 (§4.2) ─────────────────────────────────────────────


def test_distribution_groups_standard_names_and_folds_the_rest():
    from src.domain.market_analysis.sector import sector_distribution

    rows = sector_distribution(
        ["전기·전자", "전기·전자", "금융", "반도체", None, "전기·전자"]
    )
    assert rows == [
        {"sector": "전기·전자", "count": 3, "ratio": 0.5},
        {"sector": "미확인", "count": 2, "ratio": 0.3333},
        {"sector": "금융", "count": 1, "ratio": 0.1667},
    ]
    assert sector_distribution([]) == []
