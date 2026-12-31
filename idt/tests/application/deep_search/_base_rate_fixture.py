"""web-search-freshness Design §8.1 — 2026-11-29 기준금리 오답 실행의 검색 결과.

로컬 `ai_retrieval_source` 기록을 요약했다(본문 전문은 싣지 않는다).
당시 실제 값은 2026-11-26 인상으로 3.25% 였다.
"""
from __future__ import annotations

from datetime import date

from src.domain.deep_search.schemas import Evidence, Requirement

TODAY = date(2026, 11, 29)
REQUIREMENT = Requirement(id="r1", description="현재 한국은행 기준금리", current=True)

# (url, 값, 기준일, 확신도) — 검색 순위 순서
_ROWS = (
    ("https://bluesharehub.com/korea-base-rate-history", "3.00%", "2026-08-27", 0.9),
    ("https://jeongbo-inkan.tistory.com/entry/2025", "3.50%", "2025", 0.95),
    (
        "https://moneyscoop.co.kr/events/series/bok-rate.html",
        "2.75%",
        "2026-07-16",
        0.9,
    ),
    ("https://bullstory.io/blog/base-rate", "2.5%", "", 0.8),
    ("https://indavang.tistory.com/134", "3.5%", "2024-12-25", 0.8),
)
HIKE_URL = "https://www.mindlenews.com/news/articleViewAmp.html?idxno=23362"


def evidence(
    value: str, as_of: str = "", *, source: str = "https://e.example/a",
    confidence: float = 0.9, recent: bool = False,
) -> Evidence:
    return Evidence(
        requirement_id="r1", content=f"기준금리는 {value}", source=source,
        confidence=confidence, value=value, as_of=as_of, recent=recent,
    )


def november_29_results() -> list[Evidence]:
    return [
        evidence(value, as_of, source=url, confidence=conf)
        for url, value, as_of, conf in _ROWS
    ]


def hike_evidence(recent: bool = True) -> Evidence:
    return evidence(
        "연 3.25%", "2026-11-26", source=HIKE_URL, confidence=0.7, recent=recent
    )
