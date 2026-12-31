"""답변 기준일 보정 — web-search-freshness Design §5.4 (T14)."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from src.application.agent_builder.answer_basis_notes import (
    append_basis_notes,
    collect_basis_notes,
)
from src.application.image_generation.answer_links import FILES_PATH_PREFIX
from src.domain.deep_search.freshness import FRESHNESS_NOTES_KEY

UNCONFIRMED = "이후 변경 여부는 확인하지 못했습니다"


def _note(value="3.25%", as_of="2026-11-26", confirmed=True, label="기준금리") -> dict:
    return {"label": label, "value": value, "as_of": as_of, "confirmed": confirmed}


def _worker(*notes: dict, content: str = "검색결과") -> AIMessage:
    return AIMessage(
        content=content,
        name="web",
        additional_kwargs={FRESHNESS_NOTES_KEY: list(notes)},
    )


def _turn(*notes: dict) -> list:
    return [HumanMessage(content="금리?"), _worker(*notes), AIMessage(content="답")]


def test_missing_date_is_appended():
    """SC-3: 모델이 기준일을 빼도 답변에 남는다."""
    assert append_basis_notes("연 3.25%입니다.", _turn(_note())) == (
        "연 3.25%입니다.\n\n기준일: 2026-11-26"
    )


@pytest.mark.parametrize("date", ["2026-11-26", "2026.11.26", "2026년 11월 26일"])
def test_stated_date_is_not_repeated(date):
    answer = f"{date} 기준 연 3.25%입니다."
    assert append_basis_notes(answer, _turn(_note())) == answer


@pytest.mark.parametrize("partial", ["11월 26일", "2026년", "2026-11-2", "2026-11-25"])
def test_other_or_partial_date_does_not_count(partial):
    answer = f"{partial} 기준 3.25%"
    assert append_basis_notes(answer, _turn(_note())).endswith("기준일: 2026-11-26")


@pytest.mark.parametrize(("as_of", "stated"), [
    ("2026-11", "2026년 11월"), ("2026-11", "2026-11-26"), ("2026", "2026년"),
])
def test_coarse_basis_accepts_same_period(as_of, stated):
    answer = f"{stated} 기준 3.25%"
    assert append_basis_notes(answer, _turn(_note(as_of=as_of))) == answer


def test_unconfirmed_value_says_so():
    """SC-1: 최신 미확인을 답변에 밝힌다."""
    note = _note(value="3.00%", as_of="2026-08-27", confirmed=False)
    assert append_basis_notes("연 3.00%입니다.", _turn(note)) == (
        f"연 3.00%입니다.\n\n기준일: 2026-08-27 ({UNCONFIRMED})"
    )


def test_unconfirmed_with_date_gets_only_the_warning():
    note = _note(value="3.00%", as_of="2026-08-27", confirmed=False)
    answer = "2026-08-27 기준 3.00%입니다."
    assert append_basis_notes(answer, _turn(note)) == f"{answer}\n\n{UNCONFIRMED}."


def test_unconfirmed_fully_stated_is_unchanged():
    note = _note(value="3.00%", as_of="2026-08-27", confirmed=False)
    answer = "2026-08-27 기준 3.00%이며 이후 변경은 확인하지 못했습니다."
    assert append_basis_notes(answer, _turn(note)) == answer


@pytest.mark.parametrize("value", ["", "3.25%"])
def test_unknown_basis_date(value):
    note = _note(value=value, as_of="", confirmed=False)
    assert append_basis_notes("3.25%입니다.", _turn(note)) == (
        "3.25%입니다.\n\n기준일을 확인하지 못했습니다."
    )


@pytest.mark.parametrize(("value", "answer", "mentioned"), [
    ("3.25%", "연 3.25 퍼센트입니다", True), ("1,350원", "1350원입니다", True),
    ("홍 길동", "대표는 홍길동입니다", True), ("제22대 홍길동", "홍길동입니다", True),
    ("3.25%", "13.25%입니다", False), ("3억", "3조입니다", False),
    ("3.25%", "확인할 수 없습니다", False),
    ("기준금리 3.25%", "기준금리를 확인할 수 없습니다", False),
    ("기준금리 3.25%", "연 3.25%입니다", True), ("0.25%", "0.25%p 올렸습니다", False),
    ("0.25%", "0.25퍼센트포인트 올렸습니다", False),
    ("제22대 대통령 홍길동", "홍길동 대통령입니다", True),
])
def test_only_when_answer_states_the_value(value, answer, mentioned):
    result = append_basis_notes(answer, _turn(_note(value=value)))
    assert (result != answer) is mentioned


def test_several_notes_become_a_labelled_list():
    notes = (
        _note(),
        _note(value="1,350원", as_of="2026-11-28", confirmed=False, label="환율"),
    )
    assert append_basis_notes("3.25%, 1,350원", _turn(*notes)) == (
        "3.25%, 1,350원\n\n기준일\n- 기준금리: 2026-11-26\n"
        f"- 환율: 2026-11-28 ({UNCONFIRMED})"
    )


def test_later_search_replaces_same_label():
    messages = [
        HumanMessage(content="q"),
        _worker(_note(as_of="2026-10-01", confirmed=False)), _worker(_note()),
    ]
    assert append_basis_notes("3.25%", messages) == "3.25%\n\n기준일: 2026-11-26"


def test_previous_turn_notes_are_ignored():
    messages = [
        *_turn(_note()),
        HumanMessage(content="고마워"),
        AIMessage(content="네"),
    ]
    assert append_basis_notes("3.25%였습니다", messages) == "3.25%였습니다"


def test_file_answer_is_left_alone():
    link = f"다운로드: [a.docx]({FILES_PATH_PREFIX}{'a' * 32})"
    messages = [
        HumanMessage(content="q"),
        _worker(_note()),
        AIMessage(content=link, name="doc"),
    ]
    assert append_basis_notes("3.25% 보고서", messages) == "3.25% 보고서"


@pytest.mark.parametrize(
    "answer", ['{"rate": "3.25%"}', '```json\n{"rate": "3.25%"}\n```']
)
def test_json_answer_is_left_alone(answer):
    """웹훅 등에서 JSON 으로 읽는 답변을 깨뜨리지 않는다."""
    assert append_basis_notes(answer, _turn(_note())) == answer


@pytest.mark.parametrize("messages", [[], None, [{"role": "user", "content": "q"}]])
def test_no_notes(messages):
    assert append_basis_notes("3.25%", messages) == "3.25%"


def test_empty_answer_is_left_alone():
    assert append_basis_notes("", _turn(_note(value=""))) == ""


def test_collect_ignores_malformed_notes():
    broken = AIMessage(
        content="x", name="w", additional_kwargs={FRESHNESS_NOTES_KEY: "bad"}
    )
    messages = [HumanMessage(content="q"), broken, _worker("bad", _note())]
    assert collect_basis_notes(messages) == [_note()]


def _stale(**kwargs) -> dict:
    return _note(value="3.00%", as_of="2026-08-27", confirmed=False, **kwargs)


@pytest.mark.parametrize(("tail", "warned"), [
    ("물가 전망은 확인되지 않았습니다.", True),
    ("이후 변경 여부는 확인하지 못했습니다.", False),
    ("최신 결정은 확인되지 않았습니다.", False),
])
def test_g6_only_a_related_sentence_counts_as_warning(tail, warned):
    answer = f"2026-08-27 기준 연 3.00%입니다. {tail}"
    result = append_basis_notes(answer, _turn(_stale()))
    assert (result != answer) is warned


def test_g5_spacing_does_not_hide_the_basis():
    note = _note(value="3억원", as_of="2026-08-27", confirmed=False, label="한도")
    assert "2026-08-27" in append_basis_notes("한도는 3억 원입니다.", _turn(note))


def _searched(*notes: dict) -> list:
    return [HumanMessage(content="q"), *(_worker(n) for n in notes)]


def test_g12_confirmed_research_replaces_the_stale_note():
    """재검색에서 요구 설명이 달라져도 옛 값의 미확인 문구가 남지 않는다."""
    messages = _searched(
        _stale(label="현재 기준금리"), _note(label="한국은행 기준금리 현재값"),
    )
    answer = "3.00%에서 3.25%로 인상됐습니다."
    assert append_basis_notes(answer, messages) == f"{answer}\n\n기준일: 2026-11-26"


@pytest.mark.parametrize(
    "later",
    [
        {"label": "한국은행 물가상승률"},
        {"label": "한국은행 기준금리", "confirmed": False},
        {"label": "한국은행 기준금리", "as_of": "2026-08-01"},
        {"label": "한국은행 기준금리 인상 폭", "value": "0.25%p"},
    ],
)
def test_g12_other_items_keep_their_notes(later):
    messages = _searched(_stale(label="현재 기준금리"), _note(**later))
    assert len(collect_basis_notes(messages)) == 2
