"""채택 출처 대조 — web-search-freshness Design §4.2 (T11)."""

import pytest
from src.domain.web_search.policy import SourceAdoptionPolicy

A, B = "https://www.bok.or.kr/a?id=1&x=2", "https://e.example/b"


@pytest.mark.parametrize("source", [
    A, "http://bok.or.kr/a?id=1&x=2", "https://WWW.BOK.or.kr/a?id=1&amp;x=2",
    "https://www.bok.or.kr/a/?id=1&x=2", "https://www.bok.or.kr/a?id=1&x=2#top",
])
def test_same_page_notations_match(source):
    assert SourceAdoptionPolicy.decide({"1": A, "2": B}, [source]) == {
        "1": True,
        "2": False,
    }


def test_percent_encoding_matches():
    rows = {"1": "https://e.example/%EA%B8%88%EB%A6%AC"}
    assert SourceAdoptionPolicy.decide(rows, ["https://e.example/금리"]) == {"1": True}


def test_query_string_distinguishes_documents():
    assert SourceAdoptionPolicy.decide(
        {"1": A}, ["https://www.bok.or.kr/a?id=9&x=2"]
    ) == {
        "1": None,
    }


def test_no_match_decides_nothing():
    assert SourceAdoptionPolicy.decide({"1": A}, ["https://other.example/"]) == {
        "1": None
    }
    assert SourceAdoptionPolicy.decide({"1": ""}, [""]) == {"1": None}


def test_unknown_adoption_differs_from_no_adoption():
    """원문을 넘겨 알 수 없는 것(None)과 하나도 채택하지 않은 것([])은 다르다 (G7)."""
    assert SourceAdoptionPolicy.decide({"1": A}, None) == {"1": None}
    assert SourceAdoptionPolicy.decide({"1": A}, []) == {"1": False}


def test_only_rows_of_this_search_are_in_scope():
    rows = {"1": A, "2": B, "3": ""}
    assert SourceAdoptionPolicy.within(rows, ["http://bok.or.kr/a?id=1&x=2"]) == {
        "1": A
    }
    assert SourceAdoptionPolicy.within(rows, [""]) == {}


def test_unresolved_source_leaves_others_undecided():
    """출처를 기관명으로만 적은 근거가 있으면 나머지를 미사용으로 단정하지 않는다."""
    assert SourceAdoptionPolicy.decide({"1": A, "2": B}, [A, "한국은행"]) == {
        "1": True, "2": None,
    }


def test_malformed_url_does_not_raise():
    assert SourceAdoptionPolicy.decide({"1": "http://[bad", "2": B}, [B]) == {
        "1": False, "2": True,
    }
