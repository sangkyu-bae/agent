"""섹터 — 값 타입 · KSIC 보충표 · 섹터 한도 정책.

Design Ref: ma-judgement-criteria §0 O1, §3.1, §3.4, §5.3.
섹터는 KIS 종목 마스터의 지수업종(중분류 → 대분류)으로 정하고, 마스터가 비워 둔 종목
(코스닥 IT·소프트웨어 일부)은 DART 업종코드(KSIC) 앞 2자리로 보충한다.
같은 업종도 시장별 코드가 다르다(코스피 0013 · 코스닥 1028)
— 한도·분포는 **업종명**으로 묶는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from src.domain.market_analysis.finance_sector import REFINED_SECTOR_NAMES
from src.domain.market_analysis.setting import MarketAnalysisSetting

# KIS 업종 지수 마스터(idxcode.mst)의 업종명
# 2026-11-29 실제 파일 기준 (코스피·코스닥 합집합)
KIS_SECTOR_NAMES: frozenset[str] = frozenset(
    {
        "음식료·담배", "섬유·의류", "종이·목재", "화학", "제약", "비금속", "금속",
        "기계·장비", "전기·전자", "의료·정밀기기", "운송장비·부품", "유통", "전기·가스",
        "건설", "운송·창고", "통신", "금융", "증권", "보험", "일반서비스", "제조",
        "부동산", "IT 서비스", "오락·문화", "기타제조", "출판·매체복제",
    }
)  # fmt: skip

# KSIC 중분류(앞 2자리) → KIS 업종명. 표에 없으면 보충하지 않는다(§3.4).
KSIC_TO_SECTOR: dict[str, str] = {
    **dict.fromkeys(("58", "62", "63"), "IT 서비스"),
    "61": "통신",
    **dict.fromkeys(("59", "60", "90", "91"), "오락·문화"),
    "26": "전기·전자",
    "27": "의료·정밀기기",
    "21": "제약",
    "20": "화학",
    **dict.fromkeys(("28", "29"), "기계·장비"),
    **dict.fromkeys(("30", "31"), "운송장비·부품"),
    **dict.fromkeys(("10", "11", "12"), "음식료·담배"),
    **dict.fromkeys(("64", "65", "66"), "금융"),
    **dict.fromkeys(("41", "42"), "건설"),
    **dict.fromkeys(("45", "46", "47"), "유통"),
    **dict.fromkeys(("70", "71", "72", "73", "74", "75"), "일반서비스"),
}


# 업종명 → 시장별 업종 지수 코드 (idxcode.mst, 2026-11-29 실측). DART 보충 종목의
# 업종 지수 조회에 쓴다 — KIS 마스터로 정한 종목은 마스터 코드를 그대로 쓴다.
SECTOR_INDEX_CODES: dict[str, dict[str, str]] = {
    "kospi": {
        "음식료·담배": "0005", "섬유·의류": "0006", "종이·목재": "0007", "화학": "0008",
        "제약": "0009", "비금속": "0010", "금속": "0011", "기계·장비": "0012",
        "전기·전자": "0013", "의료·정밀기기": "0014", "운송장비·부품": "0015",
        "유통": "0016", "전기·가스": "0017", "건설": "0018", "운송·창고": "0019",
        "통신": "0020", "금융": "0021", "증권": "0024", "보험": "0025",
        "일반서비스": "0026", "제조": "0027", "부동산": "0028", "IT 서비스": "0029",
        "오락·문화": "0030",
    },
    "kosdaq": {
        "일반서비스": "1006", "제조": "1009", "건설": "1010", "유통": "1011",
        "운송·창고": "1013", "금융": "1014", "오락·문화": "1015",
        "음식료·담배": "1019", "섬유·의류": "1020", "종이·목재": "1021",
        "출판·매체복제": "1022", "화학": "1023", "제약": "1024", "비금속": "1025",
        "금속": "1026", "기계·장비": "1027", "전기·전자": "1028",
        "의료·정밀기기": "1029", "운송장비·부품": "1030", "기타제조": "1031",
        "통신": "1032", "IT 서비스": "1033",
    },
}  # fmt: skip


# Design Ref: sector-broad-overlap §0, §3.1 — 하위 업종 → 넓은 업종명.
# KIS 종목 마스터 지수업종 (대분류, 중분류) 쌍, 2026-11-30 실제 파일
# (kospi_code.mst · kosdaq_code.mst) 확인. 중분류가 없는 종목은 KIS 가 대분류
# 이름을 준다 — 그 이름은 하위 업종 전부와 겹친다.
# '금융'(하위 증권·보험)은 넣지 않는다: '금융' 대분류만 있는 종목은 대부분 사업
# 지주사(LG·SK·CJ 등)와 스팩·창투사라 증권·보험과 묶으면 엉뚱한 진입을 막는다
# (sector-broad-overlap analysis I-1). 다른 대분류는 중분류가 없다.
SECTOR_PARENT: dict[str, str] = dict.fromkeys(
    (
        "음식료·담배", "섬유·의류", "종이·목재", "화학", "제약", "비금속", "금속",
        "기계·장비", "전기·전자", "의료·정밀기기", "운송장비·부품", "기타제조",
        "출판·매체복제",
    ),
    "제조",
)  # fmt: skip


def sectors_overlap(a: str, b: str) -> bool:
    """같은 업종이거나, 한쪽이 다른 쪽의 넓은 업종명이면 겹친다.

    하위 업종끼리·서로 다른 넓은 업종끼리는 겹치지 않는다. 표에 없는 이름
    (이전 버전 자유 문장 섹터 등)은 정확히 같을 때만 겹친다.
    """
    return a == b or SECTOR_PARENT.get(a) == b or SECTOR_PARENT.get(b) == a


def overlapping_holdings(
    name: str | None, held: Sequence[str | None]
) -> dict[str, int]:
    """후보 업종(name)과 겹치는 보유 업종명 → 종목 수. 보유 순서를 따른다.

    name 이 None 이면 빈 dict — 섹터를 모르면 한도를 적용하지 않는다.
    섹터가 None 인 보유 포지션은 세지 않는다.
    """
    counts: dict[str, int] = {}
    if name is None:
        return counts
    for held_name in held:
        if held_name is not None and sectors_overlap(name, held_name):
            counts[held_name] = counts.get(held_name, 0) + 1
    return counts


def sector_index_code(board: str | None, name: str | None) -> str | None:
    if board is None or name is None:
        return None
    return SECTOR_INDEX_CODES.get(board, {}).get(name)


def sector_from_ksic(ksic: str | None) -> str | None:
    """DART `induty_code`(KSIC) → KIS 업종명.

    숫자 2자리 이상이 아니거나 표에 없으면 None.
    """
    code = (ksic or "").strip()
    if len(code) < 2 or not code[:2].isdigit():
        return None
    return KSIC_TO_SECTOR.get(code[:2])


@dataclass(frozen=True)
class SectorInfo:
    name: str | None
    """한도·분포 키 (예: '전기·전자'). 모르면 None."""
    code: str | None
    """시장별 업종 지수 코드 (예: '0013') — 지수 조회용."""
    source: str
    """'kis' | 'dart' | 'unknown'."""
    level: str | None
    """'mid' | 'large' | 'ksic' | None."""
    board: str | None = None
    """'kospi' | 'kosdaq' — 시장 지수 비교용. 업종을 몰라도 알 수 있다."""
    reason: str | None = None
    """미확인 사유 (Check I-1) — KIS 의 NOT_LISTED · MASTER_NO_SECTOR ·
    UNKNOWN_SECTOR_CODE, 조회 자체가 실패하면 SOURCE_UNAVAILABLE."""
    refined_from: str | None = None
    """ma-finance-sector-split §3.2 — 재분류 전 업종('금융'). 안 했으면 None."""
    rule: str | None = None
    """재분류 규칙 (FinanceRule 값)."""

    @classmethod
    def unknown(
        cls, board: str | None = None, *, reason: str | None = None
    ) -> SectorInfo:
        return cls(
            name=None,
            code=None,
            source="unknown",
            level=None,
            board=board,
            reason=reason,
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "name": self.name,
            "code": self.code,
            "source": self.source,
            "level": self.level,
            "board": self.board,
            "reason": self.reason,
            "refined_from": self.refined_from,
            "rule": self.rule,
        }


def _ratio(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class SectorConcentrationPolicy:
    @staticmethod
    def check(
        sector: SectorInfo,
        held: Sequence[str | None],
        setting: MarketAnalysisSetting,
    ) -> tuple[str, ...]:
        """보유 포지션 섹터명(held)에 새 종목을 더했을 때의 한도 사유.

        같은 섹터 수는 겹치는 보유 수다(`overlapping_holdings`).
        섹터를 모르면 막지 않는다 — 호출부가 SECTOR_UNKNOWN 을 정보로 남긴다.
        """
        if sector.name is None:
            return ()
        # Plan SC-1·SC-2: 넓은 업종명은 하위 업종과 겹친 것으로 센다 (양방향)
        same = sum(overlapping_holdings(sector.name, held).values())
        reasons: list[str] = []
        if same >= setting.max_same_sector:
            reasons.append(
                f"SECTOR_LIMIT({sector.name} {same}>={setting.max_same_sector})"
            )
        if len(held) >= setting.sector_ratio_min_positions:
            ratio = _ratio(Decimal(same + 1) / Decimal(len(held) + 1))
            if ratio > setting.max_sector_ratio:
                limit = _ratio(setting.max_sector_ratio)
                reasons.append(f"SECTOR_RATIO({sector.name} {ratio}>{limit})")
        return tuple(reasons)


UNKNOWN_SECTOR_LABEL = "미확인"
# ma-finance-sector-split §3.3 — 재분류 업종명(지주회사·스팩)도 이름 그대로 센다
_DISTRIBUTION_NAMES = KIS_SECTOR_NAMES | REFINED_SECTOR_NAMES


def sector_distribution(names: Sequence[str | None]) -> list[dict[str, object]]:
    """보유 포지션 섹터명 → 분포 (§4.2). 표준 업종명이 아니면 '미확인'으로 묶는다.

    이전 버전 포지션의 자유 문장 섹터('반도체' 등)도 '미확인'이다.
    """
    if not names:
        return []
    counts: dict[str, int] = {}
    for name in names:
        key = name if name in _DISTRIBUTION_NAMES else UNKNOWN_SECTOR_LABEL
        counts[key] = counts.get(key, 0) + 1
    total = Decimal(len(names))
    ordered = sorted(
        counts.items(), key=lambda kv: (-kv[1], kv[0] == UNKNOWN_SECTOR_LABEL)
    )
    return [
        {
            "sector": sector,
            "count": count,
            "ratio": float((Decimal(count) / total).quantize(Decimal("0.0001"))),
        }
        for sector, count in ordered
    ]
