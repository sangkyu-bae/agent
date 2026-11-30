"""GroundingEditPolicy.strip_sentences — 코드 펜스 보호 (reference-direct-answer T1~T4).

Design Ref: reference-direct-answer §8.2 — 판단 역할의 ```json 블록이 문장 제거로
깨지면 파서가 실패한다. 펜스 안 매치는 지우지 않는다.
"""

from src.domain.hallucination.grounding import UnsupportedClaim
from src.domain.hallucination.grounding_edit import GroundingEditPolicy


def _claim(span: str) -> UnsupportedClaim:
    return UnsupportedClaim(span=span, reason="근거 없음", severity="high")


FENCED = (
    "판단 근거를 정리했다.\n\n"
    "```json\n"
    '{"decision": "buy", "reason": "영업이익이 3년 연속 늘었다. 부채비율은 80%다."}\n'
    "```"
)


def test_span_only_inside_fence_is_not_stripped():
    out = GroundingEditPolicy.strip_sentences(FENCED, [_claim("부채비율은 80%다.")])
    assert out == FENCED


def test_span_outside_fence_is_stripped_and_fence_kept_byte_identical():
    text = "근거 없는 주장이다. 나머지는 맞다.\n\n" + FENCED
    claims = [_claim("근거 없는 주장이다."), _claim("부채비율은 80%다.")]
    out = GroundingEditPolicy.strip_sentences(text, claims)
    assert "근거 없는 주장이다." not in out
    assert "나머지는 맞다." in out
    fence = FENCED[FENCED.index("```json"):]
    assert fence in out


def test_strip_does_not_spread_into_fence_without_blank_line():
    text = '주장 문장이다\n```json\n{"a": 1}\n```'
    out = GroundingEditPolicy.strip_sentences(text, [_claim("주장 문장이다")])
    assert out == '```json\n{"a": 1}\n```'


def test_no_fence_behaves_as_before():
    text = "첫 문장이다. 지울 문장이다. 끝 문장이다."
    out = GroundingEditPolicy.strip_sentences(text, [_claim("지울 문장이다.")])
    assert out == "첫 문장이다. 끝 문장이다."


def test_unclosed_fence_protects_until_end():
    text = "앞 문장이다.\n\n```json\n{\"reason\": \"지울 후보다. 끝.\"}"
    out = GroundingEditPolicy.strip_sentences(text, [_claim("지울 후보다.")])
    assert out == text
