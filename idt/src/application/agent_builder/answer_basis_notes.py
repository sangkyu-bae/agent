"""현재 값 답변에 기준일을 결정적으로 남긴다 (web-search-freshness Design §5.4).

검색 워커가 남긴 기준일 정보(`additional_kwargs[FRESHNESS_NOTES_KEY]`)를 읽어,
최종 답변 LLM이 기준일이나 최신 미확인 사실을 빼면 끝에 붙인다.
LLM 호출 없는 순수 함수만 둔다.
"""
from __future__ import annotations

import json
import re

from src.application.agent_builder.answer_file_links import (
    turn_file_links,
    turn_messages,
)
from src.domain.deep_search.freshness import (
    FRESHNESS_NOTES_KEY,
    mentions_date,
    mentions_value,
    value_units,
)

_UNCONFIRMED = "이후 변경 여부는 확인하지 못했습니다"
_NO_BASIS = "기준일을 확인하지 못했습니다"
_ADMITS_UNCONFIRMED = re.compile(r"확인하지\s*못|확인되지\s*않|미확인")
# 미확인 문구가 이 항목의 최신 여부를 말하는지 보는 낱말
_ABOUT_FRESHNESS = re.compile(r"이후|변경|최신|기준일")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_LABEL_FILLERS = frozenset({"현재", "현재값", "지금", "최신", "값"})
_CODE_FENCE = re.compile(r"^```\w*\s*|\s*```$")


def collect_basis_notes(messages: list | None) -> list[dict]:
    """이번 턴의 기준일 정보. 같은 요구를 다시 검색했으면 뒤의 결과를 쓴다."""
    collected: list[dict] = []
    for message in turn_messages(messages):
        extra = getattr(message, "additional_kwargs", None)
        notes = extra.get(FRESHNESS_NOTES_KEY) if isinstance(extra, dict) else None
        found = {
            str(n.get("label", "")): n
            for n in (notes if isinstance(notes, list) else []) if isinstance(n, dict)
        }
        collected = [
            n for n in collected
            if str(n.get("label", "")) not in found
            and not any(_replaces(later, n) for later in found.values())
        ] + list(found.values())
    return collected


def _replaces(later: dict, earlier: dict) -> bool:
    """재검색이 확인한 값이 앞의 미확인 값을 대신하는가.

    요구 설명은 검색마다 조금씩 달라지므로, 한쪽 낱말이 다른 쪽에 모두 들어 있고 단위가
    같으면 같은 항목으로 본다.
    """
    if earlier.get("confirmed") or not later.get("confirmed"):
        return False
    if str(later.get("as_of") or "") <= str(earlier.get("as_of") or ""):
        return False
    new, old = _label_words(later), _label_words(earlier)
    if not new or not old or not (new <= old or old <= new):
        return False
    value = str(earlier.get("value") or "")
    return not value or value_units(value) == value_units(str(later.get("value") or ""))


def _label_words(note: dict) -> set[str]:
    return set(str(note.get("label", "")).split()) - _LABEL_FILLERS


def append_basis_notes(answer: str, messages: list | None) -> str:
    """답변에 빠진 기준일·최신 미확인 문구를 끝에 붙인다."""
    if not (answer or "").strip() or _is_json(answer):
        return answer
    # 파일을 만든 턴은 본문이 문서 안에 있고, 기준일도 문서 재료에 들어 있다.
    if turn_file_links(messages):
        return answer
    notes = [
        n for n in collect_basis_notes(messages)
        if not n.get("value") or mentions_value(answer, str(n["value"]))
    ]
    lines = [(n, line) for n in notes if (line := _missing_line(answer, n))]
    if not lines:
        return answer
    if len(notes) == 1:
        extra = _sentence(lines[0][1])
    else:
        extra = "\n".join(
            ["기준일", *(f"- {n.get('label')}: {line}" for n, line in lines)]
        )
    return f"{answer.rstrip()}\n\n{extra}"


def _missing_line(answer: str, note: dict) -> str:
    """답변에 빠진 내용. 모두 적혀 있으면 빈 문자열."""
    admitted = _admits_unconfirmed(answer, note)
    as_of = str(note.get("as_of") or "")
    if not as_of:
        return "" if admitted else _NO_BASIS
    needs_warning = not note.get("confirmed") and not admitted
    if mentions_date(answer, as_of):
        return _UNCONFIRMED if needs_warning else ""
    return f"{as_of} ({_UNCONFIRMED})" if needs_warning else as_of


def _admits_unconfirmed(answer: str, note: dict) -> bool:
    """답변이 이 항목의 최신 여부를 확인하지 못했다고 밝혔는가.

    다른 항목에 대한 문장("물가 전망은 확인되지 않았습니다")은 치지 않는다.
    """
    value, as_of = str(note.get("value") or ""), str(note.get("as_of") or "")
    return any(
        not value
        or _ABOUT_FRESHNESS.search(sentence) is not None
        or mentions_value(sentence, value)
        or bool(as_of and mentions_date(sentence, as_of))
        for sentence in _SENTENCE_END.split(answer)
        if _ADMITS_UNCONFIRMED.search(sentence)
    )


def _sentence(line: str) -> str:
    return f"{line}." if line in (_UNCONFIRMED, _NO_BASIS) else f"기준일: {line}"


def _is_json(answer: str) -> bool:
    """웹훅·백그라운드가 JSON 으로 읽는 답변인가 — 줄을 붙이면 파싱이 깨진다."""
    body = _CODE_FENCE.sub("", answer.strip())
    if not body.startswith(("{", "[")):
        return False
    try:
        json.loads(body)
    except ValueError:
        return False
    return True
