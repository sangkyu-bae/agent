"""판정 루프에 계산 블록 보정 적용 — grounding-computed-values Design §2.1, T-8·T-9."""
from types import SimpleNamespace

import pytest
from src.application.agent_builder.workflow_compiler import (
    _render_small_sheets,
    _render_table_compute,
)
from src.application.hallucination.grounded_generation import GroundedGenerator
from src.domain.hallucination.computed_values import (
    RESULT_SHEET_MARKER,
    TABLE_COMPUTE_MARKER,
)
from src.domain.hallucination.grounding import (
    GroundingJudgePort,
    GroundingVerdict,
    UnsupportedClaim,
)

SOURCES = f"[table_compute_worker]\n{TABLE_COMPUTE_MARKER}\n합계 |  |  | 6,840 | 7,367"
ANSWER = "실적 합계는 **7,367백만원**입니다. 목표 합계는 6,840백만원입니다."


class FakeJudge(GroundingJudgePort):
    def __init__(self, verdicts):
        self.verdicts = list(verdicts)

    async def judge(self, **kwargs):
        return self.verdicts.pop(0)


class RecordingLogger:
    def __init__(self):
        self.records: list[tuple[str, dict]] = []

    def __getattr__(self, level):
        def _log(msg, **kw):
            self.records.append((msg, kw))
        return _log


class TestLoopComputed:  # T-8
    @pytest.mark.asyncio
    async def test_계산_값_주장은_재작성하지_않는다(self):
        verdict = GroundingVerdict(unsupported_claims=(
            UnsupportedClaim(span=ANSWER, reason="확인되지 않음", severity="high"),
        ))
        outputs = [ANSWER, "다시 쓴 답"]
        feedbacks: list[str] = []

        async def generate(feedback: str) -> str:
            feedbacks.append(feedback)
            return outputs.pop(0)

        logger = RecordingLogger()
        gen = GroundedGenerator(
            FakeJudge([verdict]), logger, enabled=True, corpus_max_chars=1000,
        )
        result = await gen.run(
            generate=generate, question="q", sources=SOURCES,
            max_retries=1, target="answer", request_id="r",
        )
        assert result.text == ANSWER
        assert result.attempts == 1 and result.stripped is False
        assert feedbacks == [""]
        judged = [kw for msg, kw in logger.records if msg == "grounding judged"]
        assert judged[0]["computed_dropped"] == 1
        assert judged[0]["high_count"] == 0


class TestMarkerContract:  # T-9
    def test_표_계산_렌더_머리말이_domain_상수(self):
        sheet = SimpleNamespace(name="s", columns=("a",), rows=(("1",),))
        result = SimpleNamespace(sheets=(sheet,), cut_sheets=(), total_rows={})
        assert _render_table_compute(result).splitlines()[0] == TABLE_COMPUTE_MARKER

    def test_결과_시트_렌더_머리말이_domain_상수(self):
        sheet = SimpleNamespace(name="s", columns=("a",), rows=(("1",),))
        assert _render_small_sheets([sheet])[0] == RESULT_SHEET_MARKER


class TestTableComputeNotes:
    """excel-join-reject-surface §3.6 (T9): 메모는 계산 블록 밖(빈 줄 뒤)에 ⚠️ 줄로."""

    def _result(self, notes):
        sheet = SimpleNamespace(name="s", columns=("a",), rows=(("1,234",),))
        return SimpleNamespace(
            sheets=(sheet,), cut_sheets=(), total_rows={}, notes=notes,
        )

    def test_notes_after_blank_line_with_mark(self):
        from src.domain.hallucination.computed_values import computed_numbers

        text = _render_table_compute(
            self._result(("처음 계획한 연산은 실행하지 않았습니다 — 5,678행",)),
        )
        block, _, tail = text.partition("\n\n")
        assert tail == "⚠️ 처음 계획한 연산은 실행하지 않았습니다 — 5,678행"
        assert block.splitlines()[0] == TABLE_COMPUTE_MARKER
        # 메모 안 숫자는 계산 값으로 세지 않는다
        assert computed_numbers(text) == frozenset({"1234"})

    def test_no_notes_output_unchanged(self):
        with_empty = _render_table_compute(self._result(()))
        sheet = SimpleNamespace(name="s", columns=("a",), rows=(("1,234",),))
        legacy = SimpleNamespace(sheets=(sheet,), cut_sheets=(), total_rows={})
        assert with_empty == _render_table_compute(legacy)
        assert "\n\n" not in with_empty
