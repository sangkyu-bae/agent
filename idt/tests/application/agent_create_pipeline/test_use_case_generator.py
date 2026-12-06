"""파이프라인 CREATE 전 문서생성기 사전 검증.

builder-doc-type-guard Design §6.1 (T-9).
"""
import pytest
from src.domain.agent_create_pipeline.stages import PipelineStop
from src.domain.document_generator.exceptions import GenerationTypeRequiredError
from src.domain.tool_selection.schemas import ToolCandidate

from tests.application.agent_create_pipeline.test_use_case import (
    _drain,
    _outcome,
    _pipeline,
    _selection,
)

GENERATOR = "internal:document_generator"


def _with_generator():
    return _pipeline(
        candidates=(
            ToolCandidate(tool_id="internal:a", name="검색"),
            ToolCandidate(tool_id=GENERATOR, name="문서생성기"),
        ),
        selection=_selection(
            final=("internal:a", GENERATOR), selected=("internal:a", GENERATOR)
        ),
    )


async def test_generator_fails_before_create() -> None:
    use_case, fakes = _with_generator()
    with pytest.raises(GenerationTypeRequiredError):
        await _drain(use_case)
    assert fakes["create"].calls == []


async def test_stop_points_are_not_blocked() -> None:
    """위저드는 PROMPT 에서 멈추고 스튜디오로 저장한다 — 정지 지점은 막지 않는다."""
    use_case, fakes = _with_generator()
    outcome = _outcome(await _drain(use_case, stop_after=PipelineStop.TOOLS))
    assert outcome.status == "tools_proposed"
    assert fakes["create"].calls == []
