"""GroundingOutcome — 직답 판정 결과 한 줄 요약 (direct-answer-grounding-policy T1)."""

from src.domain.hallucination.grounding_outcome import GroundingOutcome


def test_judged_renders_counts():
    out = GroundingOutcome(judged=True, high=2, stripped=1)
    assert out.render() == "grounding=judged high=2 stripped=1"


def test_skipped_renders_reason():
    assert GroundingOutcome.skipped("off").render() == "grounding=skipped reason=off"


def test_skipped_has_no_counts():
    out = GroundingOutcome.skipped("no_sources")
    assert (out.judged, out.high, out.stripped) == (False, 0, 0)
